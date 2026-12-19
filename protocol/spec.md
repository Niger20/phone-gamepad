# Especificación del Protocolo Binario (`phone-gamepad`)

Todos los enteros multi-byte se codifican en orden **Little-Endian** (`<` en Python `struct`).

---

## 1. Paquete Teléfono → PC: Estado del Mando (16 bytes)

Formato `struct`: **`<HBHhhhhBBB`** (`size = 16` bytes; 10 campos: `H` + `B` + `H` + `4×h` + `3×B`)

| Offset | Tamaño | Tipo | Campo | Rango / Descripción |
| :---: | :---: | :--- | :--- | :--- |
| `0` | 2 bytes | `uint16` | `magic` | `0x4750` (`"GP"` en little-endian: bytes `0x50, 0x47`) |
| `2` | 1 byte | `uint8` | `profile` | `0` = Xbox 360 (`XInput`), `1` = DualShock 4 |
| `3` | 2 bytes | `uint16` | `buttons` | Máscara de bits para 16 botones digitales |
| `5` | 2 bytes | `int16` | `lx` | Joystick izquierdo eje X (`-32768` = izquierda, `0` = centro, `32767` = derecha) |
| `7` | 2 bytes | `int16` | `ly` | Joystick izquierdo eje Y (`-32768` = abajo, `0` = centro, `32767` = arriba) |
| `9` | 2 bytes | `int16` | `rx` | Joystick derecho eje X (`-32768` = izquierda, `0` = centro, `32767` = derecha) |
| `11` | 2 bytes | `int16` | `ry` | Joystick derecho eje Y (`-32768` = abajo, `0` = centro, `32767` = arriba) |
| `13` | 1 byte | `uint8` | `lt` | Gatillo izquierdo LT / L2 (`0` a `255`) |
| `14` | 1 byte | `uint8` | `rt` | Gatillo derecho RT / R2 (`0` a `255`) |
| `15` | 1 byte | `uint8` | `seq` | Número de secuencia cíclico (`0` a `255`) para descartar paquetes duplicados o viejos |

---

## 2. Máscara de Botones (`buttons`, `uint16`)

| Bit | Máscara Hex | Nombre Canónico | Xbox 360 (`XUSB_BUTTON`) | DualShock 4 (`DS4_BUTTON` / `DPAD` / `SPECIAL`) |
| :---: | :---: | :--- | :--- | :--- |
| `0` | `0x0001` | `BTN_SOUTH` | `A` | `CROSS` (Cruz) |
| `1` | `0x0002` | `BTN_EAST` | `B` | `CIRCLE` (Círculo) |
| `2` | `0x0004` | `BTN_WEST` | `X` | `SQUARE` (Cuadrado) |
| `3` | `0x0008` | `BTN_NORTH` | `Y` | `TRIANGLE` (Triángulo) |
| `4` | `0x0010` | `BTN_LB` | `LEFT_SHOULDER` (LB) | `SHOULDER_LEFT` (L1) |
| `5` | `0x0020` | `BTN_RB` | `RIGHT_SHOULDER` (RB) | `SHOULDER_RIGHT` (R1) |
| `6` | `0x0040` | `BTN_BACK` | `BACK` / View | `SHARE` |
| `7` | `0x0080` | `BTN_START` | `START` / Menu | `OPTIONS` |
| `8` | `0x0100` | `BTN_L3` | `LEFT_THUMB` (L3) | `THUMB_LEFT` (L3) |
| `9` | `0x0200` | `BTN_R3` | `RIGHT_THUMB` (R3) | `THUMB_RIGHT` (R3) |
| `10` | `0x0400` | `BTN_GUIDE` | `GUIDE` | `SPECIAL_BUTTON_PS` |
| `11` | `0x0800` | `DPAD_UP` | `DPAD_UP` | D-Pad Norte / NE / NW |
| `12` | `0x1000` | `DPAD_DOWN` | `DPAD_DOWN` | D-Pad Sur / SE / SW |
| `13` | `0x2000` | `DPAD_LEFT` | `DPAD_LEFT` | D-Pad Oeste / NW / SW |
| `14` | `0x4000` | `DPAD_RIGHT` | `DPAD_RIGHT` | D-Pad Este / NE / SE |
| `15` | `0x8000` | `BTN_EXTRA` | *(Reservado / ignorado)* | `SPECIAL_BUTTON_TOUCHPAD` |

---

## 3. Convención de Ejes y D-Pad

- **Xbox 360:** Los valores `int16` de `lx, ly, rx, ry` se pasan directamente a `VX360Gamepad.left_joystick` / `right_joystick` (`+X` derecha, `+Y` arriba).
- **DualShock 4:** `VDS4Gamepad.left_joystick` / `right_joystick` esperan valores `uint8` (`0..255`, neutro `128`) con `0` arriba y `255` abajo en `Y`, por lo que el servidor convierte `int16` → `uint8` (`0` → `128`) e invierte el eje `Y` para mantener el mismo comportamiento entre ambos perfiles.
- **Contradicciones de D-Pad:** Si se envían simultáneamente `DPAD_UP` y `DPAD_DOWN`, se anulan mutuamente en eje vertical; lo mismo ocurre con `DPAD_LEFT` y `DPAD_RIGHT` en eje horizontal.

---

## 4. Control de Secuencia (`seq`) y Failsafe

- Sea `delta = (seq - last_seq) & 0xFF`:
  - Primer paquete recibido tras arranque o reset de failsafe: **aceptado**.
  - `1 <= delta <= 128`: paquete más reciente → **aceptado** y `last_seq = seq`.
  - `delta == 0` o `delta > 128`: paquete duplicado o fuera de orden (viejo) → **descartado** sin refrescar el failsafe.
- **Failsafe:** Si transcurren más de **`400 ms`** sin recibir paquetes válidos y aceptados, el servidor resetea todos los botones y ejes a `0` inmediatamente y reinicia el rastreador de secuencia (`last_seq = None`).

---

## 5. Paquete PC → Teléfono: Vibración / Rumble (4 bytes)

Formato `struct`: **`<HBB`** (`size = 4` bytes) *(reservado para Fase 5)*

| Offset | Tamaño | Tipo | Campo | Descripción |
| :---: | :---: | :--- | :--- | :--- |
| `0` | 2 bytes | `uint16` | `magic` | `0x524D` (`"RM"` en little-endian: bytes `0x4D, 0x52`) |
| `2` | 1 byte | `uint8` | `large_motor` | Intensidad motor grave (`0` a `255`) |
| `3` | 1 byte | `uint8` | `small_motor` | Intensidad motor agudo (`0` a `255`) |
