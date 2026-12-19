"use strict";

const serverMeta = document.getElementById("server-meta");
const pillConnected = document.getElementById("pill-connected");
const pillSlots = document.getElementById("pill-slots");
const ipSelect = document.getElementById("ip-select");
const btnApkQr = document.getElementById("btn-apk-qr");
const onlineStrip = document.getElementById("online-strip");
const btnAddOne = document.getElementById("btn-add-one");
const bulkCountInput = document.getElementById("bulk-count");
const btnCreateBulk = document.getElementById("btn-create-bulk");
const btnCleanup = document.getElementById("btn-cleanup");
const alertBox = document.getElementById("alert-box");
const slotsGrid = document.getElementById("slots-grid");
const slotsSummary = document.getElementById("slots-summary");

const qrModal = document.getElementById("qr-modal");
const qrModalTitle = document.getElementById("qr-modal-title");
const qrModalSub = document.getElementById("qr-modal-sub");
const qrModalImg = document.getElementById("qr-modal-img");
const qrModalLink = document.getElementById("qr-modal-link");
const qrModalClose = document.getElementById("qr-modal-close");

let selectedIp = null;
let lastRenderedSignature = "";
let alertTimer = null;
let latestApkUrl = null;

function showAlert(message) {
  if (!message) {
    alertBox.classList.add("hidden");
    alertBox.textContent = "";
    return;
  }
  alertBox.textContent = message;
  alertBox.classList.remove("hidden");
  if (alertTimer) clearTimeout(alertTimer);
  alertTimer = setTimeout(() => {
    alertBox.classList.add("hidden");
  }, 5000);
}

function ipParam() {
  return selectedIp ? `&ip=${encodeURIComponent(selectedIp)}` : "";
}

async function apiRequest(method, url) {
  const res = await fetch(url, { method, cache: "no-store" });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Error HTTP ${res.status}`);
  }
  return data;
}

function transportLabel(slot) {
  if (!slot.connected) return "Esperando";
  if (slot.transport === "web") return "Web";
  if (slot.transport === "udp") return "App UDP";
  return "Conectado";
}

function openQrModal(title, subtitle, qrSrc, linkUrl) {
  qrModalTitle.textContent = title;
  qrModalSub.textContent = subtitle;
  qrModalImg.src = qrSrc;
  qrModalLink.href = linkUrl;
  qrModalLink.textContent = linkUrl;
  qrModal.classList.remove("hidden");
}

function closeQrModal() {
  qrModal.classList.add("hidden");
}

qrModalClose.addEventListener("click", closeQrModal);
qrModal.addEventListener("click", (e) => {
  if (e.target === qrModal) closeQrModal();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeQrModal();
});

btnApkQr.addEventListener("click", () => {
  if (!latestApkUrl) return;
  const qrSrc = `/api/qr?data=${encodeURIComponent(latestApkUrl)}`;
  openQrModal(
    "App Android (UDP 100 Hz)",
    "Escanea para descargar e instalar el APK en tu teléfono",
    qrSrc,
    latestApkUrl
  );
});

function renderIpOptions(localIps, primaryIp) {
  const currentOptions = Array.from(ipSelect.options).map((o) => o.value).join("|");
  const nextOptions = localIps.join("|");
  if (currentOptions !== nextOptions) {
    ipSelect.innerHTML = "";
    if (localIps.length === 0) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "localhost";
      ipSelect.appendChild(opt);
    } else {
      for (const ip of localIps) {
        const opt = document.createElement("option");
        opt.value = ip;
        opt.textContent = ip.startsWith("192.168.137.") ? `${ip} (Hotspot)` : ip;
        ipSelect.appendChild(opt);
      }
    }
  }
  if (!selectedIp || (localIps.length > 0 && !localIps.includes(selectedIp))) {
    selectedIp = primaryIp || localIps[0] || "";
  }
  ipSelect.value = selectedIp;
}

function renderOnlineStrip(slots) {
  const online = slots.filter((s) => s.connected);
  onlineStrip.innerHTML = "";
  if (online.length === 0) {
    const empty = document.createElement("span");
    empty.className = "online-empty";
    empty.textContent = "Ningún jugador conectado todavía — escanea un QR abajo para unirte.";
    onlineStrip.appendChild(empty);
    return;
  }

  for (const slot of online) {
    const chip = document.createElement("span");
    chip.className = "online-chip";
    const dot = document.createElement("span");
    dot.className = "dot";
    const prof = slot.profile === "ds4" ? "PlayStation" : "Xbox 360";
    const ipTxt = slot.client_ip ? ` · ${slot.client_ip}` : "";
    chip.append(
      dot,
      document.createTextNode(`J${slot.slot_id} · ${prof} · ${transportLabel(slot)}${ipTxt}`)
    );
    onlineStrip.appendChild(chip);
  }
}

function createSlotCard(slot) {
  const card = document.createElement("article");
  card.className = `slot-card${slot.connected ? " connected" : ""}`;
  card.dataset.slotId = String(slot.slot_id);

  // Header de tarjeta
  const top = document.createElement("div");
  top.className = "slot-top";

  const titleWrap = document.createElement("div");
  const title = document.createElement("div");
  title.className = "slot-title";
  title.textContent = `Jugador ${slot.slot_id}`;
  const sub = document.createElement("div");
  sub.className = "slot-sub";
  sub.textContent = slot.connected && slot.client_ip ? slot.client_ip : `UDP ${slot.udp_port}`;
  titleWrap.append(title, sub);

  const pill = document.createElement("span");
  pill.className = `status-pill${slot.connected ? " online" : ""}`;
  const dot = document.createElement("span");
  dot.className = "dot";
  pill.append(dot, document.createTextNode(transportLabel(slot)));
  top.append(titleWrap, pill);

  // QR ampliable
  const qrFrame = document.createElement("div");
  qrFrame.className = "qr-frame";
  qrFrame.title = "Clic para ampliar el código QR";
  if (slot.qr_svg_url) {
    const img = document.createElement("img");
    img.src = slot.qr_svg_url;
    img.alt = `QR Jugador ${slot.slot_id}`;
    qrFrame.appendChild(img);
    qrFrame.addEventListener("click", () => {
      openQrModal(
        `Jugador ${slot.slot_id} · ${slot.profile === "ds4" ? "PlayStation" : "Xbox 360"}`,
        `Escanea desde el navegador o la app Android (UDP ${slot.udp_port})`,
        slot.qr_svg_url,
        slot.url || ""
      );
    });
  } else {
    qrFrame.textContent = "Sin IP LAN";
  }

  // Selector segmentado Xbox / PlayStation
  const seg = document.createElement("div");
  seg.className = "seg-switch";
  const btnXbox = document.createElement("button");
  btnXbox.type = "button";
  btnXbox.className = `seg-btn${slot.profile === "xbox" ? " active" : ""}`;
  btnXbox.textContent = "Xbox 360";
  const btnDs4 = document.createElement("button");
  btnDs4.type = "button";
  btnDs4.className = `seg-btn${slot.profile === "ds4" ? " active" : ""}`;
  btnDs4.textContent = "PlayStation";

  const changeProfile = async (next) => {
    if (next === slot.profile) return;
    try {
      await apiRequest("PATCH", `/api/slots/${slot.slot_id}?profile=${next}${ipParam()}`);
      showAlert("");
      lastRenderedSignature = "";
      await refreshInfo();
    } catch (err) {
      showAlert(err.message);
    }
  };
  btnXbox.addEventListener("click", () => changeProfile("xbox"));
  btnDs4.addEventListener("click", () => changeProfile("ds4"));
  seg.append(btnXbox, btnDs4);

  // URL
  const link = document.createElement("a");
  link.className = "slot-url";
  link.href = slot.url || `/?slot=${slot.slot_id}&profile=${slot.profile}`;
  link.target = "_blank";
  link.rel = "noopener";
  link.textContent = slot.url || `/?slot=${slot.slot_id}&udp=${slot.udp_port}`;

  // Telemetría compacta
  const meta = document.createElement("div");
  meta.className = "slot-meta";
  meta.innerHTML = `<span>Puerto UDP: <strong>${slot.udp_port}</strong></span><span>Paquetes: <strong>${slot.packets_accepted}</strong></span>`;

  // Acciones
  const actions = document.createElement("div");
  actions.className = "slot-actions";

  const btnOpen = document.createElement("a");
  btnOpen.className = "btn btn-sm";
  btnOpen.href = `/?slot=${slot.slot_id}&profile=${slot.profile}`;
  btnOpen.target = "_blank";
  btnOpen.rel = "noopener";
  btnOpen.textContent = "Abrir Web";

  const btnCopy = document.createElement("button");
  btnCopy.type = "button";
  btnCopy.className = "btn btn-sm";
  btnCopy.textContent = "Copiar";
  btnCopy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(slot.url || link.href);
      const prev = btnCopy.textContent;
      btnCopy.textContent = "Copiado";
      setTimeout(() => {
        btnCopy.textContent = prev;
      }, 1200);
    } catch (_err) {
      showAlert("No se pudo copiar el enlace al portapapeles.");
    }
  });

  const btnReset = document.createElement("button");
  btnReset.type = "button";
  btnReset.className = "btn btn-sm";
  btnReset.textContent = "Reset";
  btnReset.addEventListener("click", async () => {
    try {
      await apiRequest("PATCH", `/api/slots/${slot.slot_id}?action=reset${ipParam()}`);
      await refreshInfo();
    } catch (err) {
      showAlert(err.message);
    }
  });

  const btnDelete = document.createElement("button");
  btnDelete.type = "button";
  btnDelete.className = "btn btn-sm btn-danger";
  btnDelete.textContent = "×";
  btnDelete.title = `Quitar Jugador ${slot.slot_id}`;
  btnDelete.setAttribute("aria-label", `Quitar Jugador ${slot.slot_id}`);
  btnDelete.addEventListener("click", async () => {
    try {
      await apiRequest("DELETE", `/api/slots/${slot.slot_id}?_=1${ipParam()}`);
      lastRenderedSignature = "";
      await refreshInfo();
    } catch (err) {
      showAlert(err.message);
    }
  });

  actions.append(btnOpen, btnCopy, btnReset, btnDelete);
  card.append(top, qrFrame, seg, link, meta, actions);
  return card;
}

function renderSlots(slots, maxSlots) {
  const onlineCount = slots.filter((s) => s.connected).length;
  pillConnected.classList.toggle("active", onlineCount > 0);
  pillConnected.lastElementChild.textContent =
    onlineCount === 1 ? "1 conectado" : `${onlineCount} conectados`;
  pillSlots.textContent = `${slots.length} / ${maxSlots} controles`;
  slotsSummary.textContent = `${slots.length} / ${maxSlots} controles activos · ${onlineCount} en línea`;

  renderOnlineStrip(slots);

  const sig = JSON.stringify(slots.map((s) => [s.slot_id, s.profile, s.udp_port, s.url]));
  if (sig !== lastRenderedSignature) {
    slotsGrid.innerHTML = "";
    if (slots.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent =
        "No hay controles activos. Usa '+ Agregar jugador' o los presets 2P / 4P / 6P / 10P arriba.";
      slotsGrid.appendChild(empty);
    } else {
      for (const slot of slots) {
        slotsGrid.appendChild(createSlotCard(slot));
      }
    }
    lastRenderedSignature = sig;
    return;
  }

  for (const slot of slots) {
    const card = slotsGrid.querySelector(`[data-slot-id="${slot.slot_id}"]`);
    if (!card) continue;
    card.classList.toggle("connected", slot.connected);
    const sub = card.querySelector(".slot-sub");
    if (sub) {
      sub.textContent = slot.connected && slot.client_ip ? slot.client_ip : `UDP ${slot.udp_port}`;
    }
    const pill = card.querySelector(".status-pill");
    if (pill) {
      pill.classList.toggle("online", slot.connected);
      pill.lastChild.textContent = transportLabel(slot);
    }
    const meta = card.querySelector(".slot-meta");
    if (meta) {
      meta.innerHTML = `<span>Puerto UDP: <strong>${slot.udp_port}</strong></span><span>Paquetes: <strong>${slot.packets_accepted}</strong></span>`;
    }
  }
}

async function refreshInfo() {
  try {
    const query = selectedIp ? `?ip=${encodeURIComponent(selectedIp)}` : "";
    const info = await apiRequest("GET", `/api/info${query}`);
    renderIpOptions(info.local_ips || [], info.primary_ip);

    const mode = info.simulate ? "Simulado" : "ViGEmBus";
    const disc = info.discovery_port ? ` · Discovery UDP ${info.discovery_port}` : "";
    serverMeta.textContent = `${info.hostname} · ${mode}${disc}`;
    bulkCountInput.max = String(info.max_slots || 10);

    latestApkUrl = info.apk_download_url || null;
    btnApkQr.classList.toggle("hidden", !latestApkUrl);

    renderSlots(info.slots || [], info.max_slots || 10);
  } catch (err) {
    serverMeta.textContent = `Sin conexión con el servidor (${err.message})`;
  }
}

ipSelect.addEventListener("change", () => {
  selectedIp = ipSelect.value;
  lastRenderedSignature = "";
  refreshInfo();
});

btnAddOne.addEventListener("click", async () => {
  try {
    await apiRequest("POST", `/api/slots?count=1&profile=auto${ipParam()}`);
    showAlert("");
    lastRenderedSignature = "";
    await refreshInfo();
  } catch (err) {
    showAlert(err.message);
  }
});

btnCreateBulk.addEventListener("click", async () => {
  const count = Math.max(1, Math.min(10, parseInt(bulkCountInput.value || "1", 10)));
  try {
    await apiRequest("POST", `/api/slots?count=${count}&profile=auto${ipParam()}`);
    showAlert("");
    lastRenderedSignature = "";
    await refreshInfo();
  } catch (err) {
    showAlert(err.message);
  }
});

document.querySelectorAll("[data-target-count]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const target = parseInt(btn.dataset.targetCount, 10);
    try {
      await apiRequest("POST", `/api/slots?target=${target}&profile=auto${ipParam()}`);
      showAlert("");
      lastRenderedSignature = "";
      await refreshInfo();
    } catch (err) {
      showAlert(err.message);
    }
  });
});

btnCleanup.addEventListener("click", async () => {
  try {
    await apiRequest("POST", `/api/slots?action=cleanup${ipParam()}`);
    showAlert("");
    lastRenderedSignature = "";
    await refreshInfo();
  } catch (err) {
    showAlert(err.message);
  }
});

refreshInfo();
window.setInterval(refreshInfo, 1500);
