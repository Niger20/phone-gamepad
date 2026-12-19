"use strict";

/**
 * Control Web Multitáctil (Fases 3 y 4) - phone-gamepad
 * Protocolo sincronizado con protocol/spec.md:
 *   16 bytes, Little-Endian, struct <HBHhhhhBBB, magic 0x4750 ("GP")
 * Soporta múltiples slots independientes vía `?slot=N&profile=xbox|ds4`.
 */

const PACKET_SIZE = 16;
const PACKET_MAGIC = 0x4750;

const PROFILE = {
  XBOX: 0,
  DS4: 1,
};

// Máscara de 16 bits canónica (protocol/spec.md)
const BTN = {
  south: 0x0001, // Xbox A / DS4 Cross
  east: 0x0002, // Xbox B / DS4 Circle
  west: 0x0004, // Xbox X / DS4 Square
  north: 0x0008, // Xbox Y / DS4 Triangle
  lb: 0x0010, // LB / L1
  rb: 0x0020, // RB / R1
  back: 0x0040, // Back / Share
  start: 0x0080, // Start / Options
  l3: 0x0100, // L3
  r3: 0x0200, // R3
  guide: 0x0400, // Guide / PS
  dpadUp: 0x0800,
  dpadDown: 0x1000,
  dpadLeft: 0x2000,
  dpadRight: 0x4000,
  extra: 0x8000, // Reservado Xbox / DS4 Touchpad click
};

const SEND_HZ = 60;
const SEND_INTERVAL_MS = 1000 / SEND_HZ;
const DEADZONE = 0.10;
const DPAD_DEADZONE = 0.22;
const RECONNECT_DELAY_MS = 1500;

const urlParams = new URLSearchParams(window.location.search);
const parsedSlot = parseInt(urlParams.get("slot") || "1", 10);
const SLOT_ID = Number.isFinite(parsedSlot) && parsedSlot >= 1 ? parsedSlot : 1;
const INITIAL_PROFILE = (urlParams.get("profile") || "xbox").toLowerCase() === "ds4" ? "ds4" : "xbox";

const state = {
  profile: INITIAL_PROFILE === "ds4" ? PROFILE.DS4 : PROFILE.XBOX,
  buttons: 0,
  lx: 0,
  ly: 0,
  rx: 0,
  ry: 0,
  lt: 0,
  rt: 0,
  seq: 0,
};

// Referencias UI
const statusPill = document.getElementById("status-pill");
const connDot = document.getElementById("conn-dot");
const connText = document.getElementById("conn-text");
const quickMenu = document.getElementById("quick-menu");
const closeMenuBtn = document.getElementById("close-menu");
const menuSlotTitle = document.getElementById("menu-slot-title");
const telemetryMini = document.getElementById("telemetry-mini");
const profileXboxBtn = document.getElementById("profile-xbox");
const profileDs4Btn = document.getElementById("profile-ds4");
const fullscreenBtn = document.getElementById("fullscreen-btn");
const reconnectBtn = document.getElementById("reconnect-btn");
const dismissRotateBtn = document.getElementById("dismiss-rotate");

menuSlotTitle.textContent = `Jugador ${SLOT_ID} · Configuración`;

function safeCapture(el, pointerId) {
  try {
    el.setPointerCapture?.(pointerId);
  } catch (_err) {
    // Fallback silencioso en WebViews que no permiten captura
  }
}

function clamp(value, min, max) {
  if (value < min) return min;
  if (value > max) return max;
  return value;
}

function axisToInt16(norm) {
  const clamped = clamp(norm, -1, 1);
  return clamped >= 0 ? Math.round(clamped * 32767) : Math.round(clamped * 32768);
}

function applyCircularDeadzone(rawX, rawY, deadzone) {
  const mag = Math.hypot(rawX, rawY);
  if (mag <= deadzone) {
    return { x: 0, y: 0 };
  }
  const clampedMag = Math.min(mag, 1);
  const scaled = (clampedMag - deadzone) / (1 - deadzone);
  const scale = scaled / mag;
  return { x: rawX * scale, y: rawY * scale };
}

function encodePacket(current) {
  const buffer = new ArrayBuffer(PACKET_SIZE);
  const view = new DataView(buffer);
  view.setUint16(0, PACKET_MAGIC, true);
  view.setUint8(2, current.profile & 0xff);
  view.setUint16(3, current.buttons & 0xffff, true);
  view.setInt16(5, clamp(current.lx, -32768, 32767), true);
  view.setInt16(7, clamp(current.ly, -32768, 32767), true);
  view.setInt16(9, clamp(current.rx, -32768, 32767), true);
  view.setInt16(11, clamp(current.ry, -32768, 32767), true);
  view.setUint8(13, clamp(current.lt, 0, 255));
  view.setUint8(14, clamp(current.rt, 0, 255));
  view.setUint8(15, current.seq & 0xff);
  return buffer;
}

const BTN_LABELS = [
  [BTN.south, "A"],
  [BTN.east, "B"],
  [BTN.west, "X"],
  [BTN.north, "Y"],
  [BTN.lb, "LB"],
  [BTN.rb, "RB"],
  [BTN.back, "VIEW"],
  [BTN.start, "MENU"],
  [BTN.l3, "L3"],
  [BTN.r3, "R3"],
  [BTN.guide, "PS"],
  [BTN.dpadUp, "↑"],
  [BTN.dpadDown, "↓"],
  [BTN.dpadLeft, "←"],
  [BTN.dpadRight, "→"],
  [BTN.extra, "PAD"],
];

let currentHz = 0;

function updateTelemetry() {
  if (!telemetryMini) return;
  const active = [];
  for (const [mask, label] of BTN_LABELS) {
    if (state.buttons & mask) active.push(label);
  }
  if (state.lt > 0) active.push("LT");
  if (state.rt > 0) active.push("RT");
  if (active.length === 0 && state.lx === 0 && state.ly === 0 && state.rx === 0 && state.ry === 0) {
    telemetryMini.textContent = `En reposo · ${currentHz} Hz · Slot ${SLOT_ID}`;
    return;
  }
  telemetryMini.textContent = `${active.join(" ")} · L(${(state.lx / 32767).toFixed(1)},${(state.ly / 32767).toFixed(1)})`;
}

// --- WebSocket multi-slot sin IPs fijas ---
let ws = null;
let reconnectTimer = null;
let replacedByNewer = false;
let sentInWindow = 0;
let lastRateTs = performance.now();

function buildWebSocketUrl() {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws?slot=${encodeURIComponent(String(SLOT_ID))}`;
}

function setConnectionUi(status, label) {
  connDot.classList.remove("connected", "disconnected");
  if (status === "connected") {
    connDot.classList.add("connected");
  } else if (status === "disconnected") {
    connDot.classList.add("disconnected");
  }
  connText.textContent = label;
}

function sendCurrentPacket() {
  if (!ws || ws.readyState !== WebSocket.OPEN) {
    return;
  }
  state.seq = (state.seq + 1) & 0xff;
  ws.send(encodePacket(state));
  sentInWindow += 1;

  const now = performance.now();
  const elapsed = now - lastRateTs;
  if (elapsed >= 1000) {
    currentHz = Math.round((sentInWindow * 1000) / elapsed);
    sentInWindow = 0;
    lastRateTs = now;
    if (!quickMenu.classList.contains("hidden")) {
      updateTelemetry();
    }
  }
}

function scheduleReconnect() {
  if (replacedByNewer || reconnectTimer !== null) return;
  reconnectTimer = window.setTimeout(() => {
    reconnectTimer = null;
    connectWebSocket();
  }, RECONNECT_DELAY_MS);
}

function connectWebSocket() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
    return;
  }
  replacedByNewer = false;
  setConnectionUi("connecting", `Conectando J${SLOT_ID}...`);
  const socket = new WebSocket(buildWebSocketUrl());
  socket.binaryType = "arraybuffer";
  ws = socket;

  socket.addEventListener("open", () => {
    state.seq = 0;
    setConnectionUi("connected", `Conectado a PC · J${SLOT_ID}`);
    sentInWindow = 0;
    lastRateTs = performance.now();
    sendCurrentPacket();
  });

  socket.addEventListener("close", (event) => {
    if (ws === socket) {
      ws = null;
    }
    currentHz = 0;
    if (event.code === 1000 && event.reason === "Replaced by newer controller") {
      replacedByNewer = true;
      setConnectionUi("disconnected", `Reemplazado · J${SLOT_ID}`);
      return;
    }
    if (event.code === 1008) {
      replacedByNewer = true;
      setConnectionUi("disconnected", `Slot ${SLOT_ID} no activo`);
      return;
    }
    setConnectionUi("disconnected", "Desconectado");
    scheduleReconnect();
  });

  socket.addEventListener("error", () => {
    setConnectionUi("disconnected", "Error WS");
  });
}

// --- Menú rápido y cambio de perfil ---
statusPill.addEventListener("click", () => {
  updateTelemetry();
  quickMenu.classList.remove("hidden");
});

closeMenuBtn.addEventListener("click", () => {
  quickMenu.classList.add("hidden");
});

quickMenu.addEventListener("click", (e) => {
  if (e.target === quickMenu) {
    quickMenu.classList.add("hidden");
  }
});

reconnectBtn.addEventListener("click", () => {
  quickMenu.classList.add("hidden");
  if (ws) {
    try {
      ws.close();
    } catch (_err) {}
    ws = null;
  }
  connectWebSocket();
});

function setProfile(profileName) {
  const isDs4 = profileName === "ds4";
  state.profile = isDs4 ? PROFILE.DS4 : PROFILE.XBOX;
  document.body.dataset.profile = isDs4 ? "ds4" : "xbox";

  profileXboxBtn.classList.toggle("active", !isDs4);
  profileDs4Btn.classList.toggle("active", isDs4);

  document.querySelectorAll("[data-label-xbox][data-label-ds4]").forEach((el) => {
    el.textContent = isDs4 ? el.dataset.labelDs4 : el.dataset.labelXbox;
  });

  sendCurrentPacket();
}

profileXboxBtn.addEventListener("click", () => setProfile("xbox"));
profileDs4Btn.addEventListener("click", () => setProfile("ds4"));

// --- Botones digitales multitáctiles ---
const activeButtonPointers = new Map();

function bindDigitalButton(el) {
  const key = el.dataset.btn;
  const mask = BTN[key];
  if (!mask) return;

  const pointers = new Set();
  activeButtonPointers.set(el, { mask, pointers });

  const release = (pointerId) => {
    if (!pointers.delete(pointerId)) return;
    if (pointers.size === 0) {
      state.buttons &= ~mask;
      el.classList.remove("active");
      sendCurrentPacket();
    }
  };

  el.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    safeCapture(el, e.pointerId);
    pointers.add(e.pointerId);
    state.buttons |= mask;
    el.classList.add("active");
    sendCurrentPacket();
  });

  el.addEventListener("pointerup", (e) => release(e.pointerId));
  el.addEventListener("pointercancel", (e) => release(e.pointerId));
  el.addEventListener("lostpointercapture", (e) => release(e.pointerId));
}

document.querySelectorAll("[data-btn]").forEach(bindDigitalButton);

// --- Gatillos LT/RT (L2/R2) ---
const activeTriggerPointers = new Map();

function bindTrigger(el) {
  const field = el.dataset.trigger;
  const pointers = new Set();
  activeTriggerPointers.set(el, { field, pointers });

  const release = (pointerId) => {
    if (!pointers.delete(pointerId)) return;
    if (pointers.size === 0) {
      state[field] = 0;
      el.classList.remove("active");
      sendCurrentPacket();
    }
  };

  el.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    safeCapture(el, e.pointerId);
    pointers.add(e.pointerId);
    state[field] = 255;
    el.classList.add("active");
    sendCurrentPacket();
  });

  el.addEventListener("pointerup", (e) => release(e.pointerId));
  el.addEventListener("pointercancel", (e) => release(e.pointerId));
  el.addEventListener("lostpointercapture", (e) => release(e.pointerId));
}

document.querySelectorAll("[data-trigger]").forEach(bindTrigger);

// --- Joysticks analógicos multitáctiles con zona muerta ---
const stickResets = [];

function bindJoystick(stickEl, knobEl, xField, yField) {
  let activePointerId = null;
  let originX = 0;
  let originY = 0;
  let maxRadius = 36;

  const resetStick = () => {
    activePointerId = null;
    state[xField] = 0;
    state[yField] = 0;
    knobEl.style.transform = "translate(0px, 0px)";
    stickEl.classList.remove("active");
  };
  stickResets.push(resetStick);

  const updateFromPointer = (clientX, clientY) => {
    const dx = clientX - originX;
    const dy = clientY - originY;
    const rawX = dx / maxRadius;
    const rawY = dy / maxRadius;
    const dist = Math.hypot(rawX, rawY);
    const clampedDist = Math.min(dist, 1);

    const visualX = dist > 0 ? (rawX / dist) * clampedDist * maxRadius : 0;
    const visualY = dist > 0 ? (rawY / dist) * clampedDist * maxRadius : 0;
    knobEl.style.transform = `translate(${visualX.toFixed(1)}px, ${visualY.toFixed(1)}px)`;

    const filtered = applyCircularDeadzone(rawX, rawY, DEADZONE);
    // protocol/spec.md: +X derecha, +Y arriba
    state[xField] = axisToInt16(filtered.x);
    state[yField] = axisToInt16(-filtered.y);
  };

  stickEl.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    if (activePointerId !== null) return;
    const rect = stickEl.getBoundingClientRect();
    originX = rect.left + rect.width / 2;
    originY = rect.top + rect.height / 2;
    maxRadius = Math.max(22, rect.width * 0.3);
    activePointerId = e.pointerId;
    safeCapture(stickEl, e.pointerId);
    stickEl.classList.add("active");
    updateFromPointer(e.clientX, e.clientY);
  });

  stickEl.addEventListener("pointermove", (e) => {
    if (e.pointerId !== activePointerId) return;
    e.preventDefault();
    updateFromPointer(e.clientX, e.clientY);
  });

  const endHandler = (e) => {
    if (e.pointerId !== activePointerId) return;
    resetStick();
    sendCurrentPacket();
  };

  stickEl.addEventListener("pointerup", endHandler);
  stickEl.addEventListener("pointercancel", endHandler);
  stickEl.addEventListener("lostpointercapture", endHandler);
}

bindJoystick(
  document.getElementById("stick-left"),
  document.getElementById("knob-left"),
  "lx",
  "ly"
);
bindJoystick(
  document.getElementById("stick-right"),
  document.getElementById("knob-right"),
  "rx",
  "ry"
);

// --- D-Pad táctil 3×3 continuo de 8 direcciones ---
const dpadEl = document.getElementById("dpad");
const dpadArms = {
  up: dpadEl.querySelector('[data-dir="up"]'),
  down: dpadEl.querySelector('[data-dir="down"]'),
  left: dpadEl.querySelector('[data-dir="left"]'),
  right: dpadEl.querySelector('[data-dir="right"]'),
};
const DPAD_ALL_MASK = BTN.dpadUp | BTN.dpadDown | BTN.dpadLeft | BTN.dpadRight;
let dpadPointerId = null;

function setDpadMask(up, down, left, right) {
  const prev = state.buttons & DPAD_ALL_MASK;
  state.buttons &= ~DPAD_ALL_MASK;
  if (up) state.buttons |= BTN.dpadUp;
  if (down) state.buttons |= BTN.dpadDown;
  if (left) state.buttons |= BTN.dpadLeft;
  if (right) state.buttons |= BTN.dpadRight;

  dpadArms.up.classList.toggle("active", up);
  dpadArms.down.classList.toggle("active", down);
  dpadArms.left.classList.toggle("active", left);
  dpadArms.right.classList.toggle("active", right);
  if ((state.buttons & DPAD_ALL_MASK) !== prev) {
    sendCurrentPacket();
  }
}

function updateDpadFromPointer(clientX, clientY) {
  const rect = dpadEl.getBoundingClientRect();
  const nx = (clientX - (rect.left + rect.width / 2)) / (rect.width / 2);
  const ny = (clientY - (rect.top + rect.height / 2)) / (rect.height / 2);

  if (Math.hypot(nx, ny) < DPAD_DEADZONE) {
    setDpadMask(false, false, false, false);
    return;
  }

  const deg = (Math.atan2(-ny, nx) * 180) / Math.PI;
  const up = deg > 22.5 && deg < 157.5;
  const down = deg < -22.5 && deg > -157.5;
  const right = deg > -67.5 && deg < 67.5;
  const left = deg > 112.5 || deg < -112.5;
  setDpadMask(up, down, left, right);
}

function resetDpad() {
  dpadPointerId = null;
  setDpadMask(false, false, false, false);
}

dpadEl.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  if (dpadPointerId !== null) return;
  dpadPointerId = e.pointerId;
  safeCapture(dpadEl, e.pointerId);
  updateDpadFromPointer(e.clientX, e.clientY);
});

dpadEl.addEventListener("pointermove", (e) => {
  if (e.pointerId !== dpadPointerId) return;
  e.preventDefault();
  updateDpadFromPointer(e.clientX, e.clientY);
});

dpadEl.addEventListener("pointerup", (e) => {
  if (e.pointerId === dpadPointerId) resetDpad();
});
dpadEl.addEventListener("pointercancel", (e) => {
  if (e.pointerId === dpadPointerId) resetDpad();
});
dpadEl.addEventListener("lostpointercapture", (e) => {
  if (e.pointerId === dpadPointerId) resetDpad();
});

// --- Reset seguro ---
function resetAllInputs() {
  state.buttons = 0;
  state.lx = 0;
  state.ly = 0;
  state.rx = 0;
  state.ry = 0;
  state.lt = 0;
  state.rt = 0;

  activeButtonPointers.forEach(({ pointers }, el) => {
    pointers.clear();
    el.classList.remove("active");
  });
  activeTriggerPointers.forEach(({ pointers }, el) => {
    pointers.clear();
    el.classList.remove("active");
  });
  stickResets.forEach((fn) => fn());
  resetDpad();
  sendCurrentPacket();
}

document.addEventListener("visibilitychange", () => {
  if (document.hidden) resetAllInputs();
});
window.addEventListener("blur", resetAllInputs);
window.addEventListener("pagehide", resetAllInputs);
document.addEventListener("contextmenu", (e) => e.preventDefault());

// --- Pantalla completa y bloqueo horizontal opcional ---
fullscreenBtn.addEventListener("click", async () => {
  try {
    if (!document.fullscreenElement) {
      await document.documentElement.requestFullscreen?.();
      await screen.orientation?.lock?.("landscape").catch(() => {});
      fullscreenBtn.textContent = "Salir";
    } else {
      await document.exitFullscreen?.();
      fullscreenBtn.textContent = "Pantalla completa";
    }
  } catch (_err) {
    // Algunos navegadores móviles restringen Fullscreen API
  }
});

document.addEventListener("fullscreenchange", () => {
  fullscreenBtn.textContent = document.fullscreenElement ? "Salir" : "Pantalla completa";
});

dismissRotateBtn.addEventListener("click", () => {
  document.body.classList.add("ignore-portrait");
});

// --- Escalado proporcional exacto 844×390 ---
const BASE_WIDTH = 844;
const BASE_HEIGHT = 390;

function updatePadScale() {
  const vw = window.innerWidth || BASE_WIDTH;
  const vh = window.innerHeight || BASE_HEIGHT;
  const scale = Math.min(vw / BASE_WIDTH, vh / BASE_HEIGHT);
  document.documentElement.style.setProperty("--pad-scale", scale.toFixed(4));
}

window.addEventListener("resize", updatePadScale);
window.addEventListener("orientationchange", () => setTimeout(updatePadScale, 60));

// --- Arranque ---
updatePadScale();
setProfile(INITIAL_PROFILE);
connectWebSocket();
window.setInterval(sendCurrentPacket, SEND_INTERVAL_MS);
