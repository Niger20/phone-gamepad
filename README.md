# Phone Gamepad (`Control para PC`)

Convierte uno o varios teléfonos (hasta **10 jugadores simultáneos**) en controles virtuales nativos de **Xbox 360 (XInput)** o **DualShock 4** para Windows, reconocidos directamente por Steam, Xbox Game Pass y emuladores.

Funciona desde el **navegador móvil** (sin instalar nada, vía WebSocket a `60 Hz`) o desde la **app nativa Android en Flutter** (vía UDP directo a `100 Hz` con medición de latencia RTT y autodescubrimiento en red local), con emparejamiento por **código QR** desde un **Panel Host web** en la PC.

---

## Características principales

- **Doble perfil en caliente:** **Xbox 360** y **DualShock 4** (emulados a nivel de kernel con `ViGEmBus`).
- **Multi-control a petición (1 a 10 jugadores):** crea, resetea o elimina controles en vivo desde `http://localhost:8080/host` con presets rápidos (`2P`, `4P`, `6P`, `10P`) y un QR independiente por jugador.
  - *Nota de Windows:* XInput admite hasta **4 controles Xbox 360** simultáneos; del jugador **5 al 10** se asigna automáticamente **DualShock 4**.
- **Dos formas de jugar:**
  - **Web móvil (`60 Hz`):** diseño OLED negro `#000000` + azul `#2d7bff` fiel a `844×390` escalado proporcionalmente a cualquier pantalla horizontal.
  - **App Android en Flutter (`100 Hz`):** protocolo binario UDP directo, escáner QR, búsqueda automática en Wi-Fi (`Discovery UDP 5554`), panel táctil DS4 y medición RTT en milisegundos.
- **Seguridad de entrada (Failsafe):** watchdog independiente de **`400 ms`** por control que suelta todos los botones y centra todos los ejes si se pierde la señal.
- **Sin IPs fijas:** detección dinámica de interfaces LAN (incluyendo Hotspot móvil de Windows), selección de red en el Panel Host y QR SVG ampliable.
- **Compilación limpia con Docker:** incluye `Dockerfile` y script PowerShell para analizar, probar y compilar el APK sin instalar Flutter SDK ni Android Studio en Windows.

---

## Arquitectura

```mermaid
flowchart LR
    Web["Navegador móvil<br/>web-mvp (60 Hz WS)"] --> Host["pc-server/main.py<br/>HTTP/WS 8080 · UDP 5555..5564<br/>Discovery UDP 5554"]
    App["App Android Flutter<br/>mobile-app (100 Hz UDP)"] --> Host
    Panel["Panel Host PC<br/>/host (hasta 10 QRs)"] <--> Host
    Host --> Sessions["session_manager.py<br/>Parser + Failsafe 400 ms por slot"]
    Sessions --> Driver["gamepad_driver.py<br/>VX360Gamepad / VDS4Gamepad"]
    Driver --> ViGEm["ViGEmBus (Kernel Driver)<br/>Windows XInput / DS4"]
```

| Componente | Tecnología | Puerto por defecto |
| :--- | :--- | :--- |
| **Servidor PC + Panel Host** | Python 3.11+ (`asyncio`, `vgamepad`, `websockets`, `qrcode`) | HTTP/WS `8080` |
| **Entradas de mando UDP** | Protocolo binario 16 bytes (`<HBHhhhhBBB`) | UDP `5555..5564` |
| **Autodescubrimiento LAN** | Broadcast UDP (`PHONE_GAMEPAD_DISCOVER`) | UDP `5554` |
| **Driver Virtual Windows** | [ViGEmBus](https://github.com/nefarius/ViGEmBus) | Kernel |
| **Control Web Móvil** | HTML5 / CSS3 / JS (`Pointer Events`) | Servido en `/` |
| **App Móvil Nativa** | Flutter / Dart (`RawDatagramSocket`, `mobile_scanner`) | APK Android |

---

## Requisitos

- **Windows 10 / 11** con [**ViGEmBus**](https://github.com/nefarius/ViGEmBus) instalado y en ejecución (`sc.exe query ViGEmBus` → `RUNNING`):
  ```powershell
  winget install --id ViGEm.ViGEmBus
  ```
- **Python 3.11+** (recomendado Python 3.13).
- *(Opcional)* **Docker Desktop** si deseas compilar el APK de Android desde `mobile-app/` sin instalar Flutter ni Android Studio.

---

## Instalación rápida (PC)

```powershell
git clone https://github.com/Niger20/phone-gamepad.git
cd phone-gamepad

py -3.13 -m venv pc-server\.venv
pc-server\.venv\Scripts\python.exe -m pip install -r pc-server\requirements.txt
```

### Iniciar el servidor y el Panel Host

- **Opción 1 (doble clic):** abre `iniciar_control_pc.bat`.
- **Opción 2 (terminal):**
  ```powershell
  pc-server\.venv\Scripts\python.exe pc-server\main.py
  ```

El navegador de tu PC abrirá automáticamente **`http://localhost:8080/host`**:
1. Elige la interfaz de red correcta (**Wi-Fi** o **Hotspot de Windows** `192.168.137.x`).
2. Pulsa **`+ Agregar jugador`** o los presets **`2P` / `4P` / `6P` / `10P`**.
3. Escanea el QR de cada jugador desde el navegador móvil o desde la app Android.
4. La barra **En línea ahora** mostrará en vivo qué jugadores están conectados, su perfil, transporte (`Web` / `App UDP`) e IP.

#### Opciones útiles de CLI

| Flag | Descripción | Por defecto |
| :--- | :--- | :--- |
| `--port` / `--udp-port` | Puerto UDP base (`slot N = base + N - 1`) | `5555` |
| `--web-port` | Puerto HTTP + WebSocket + Panel Host | `8080` |
| `--discovery-port` | Puerto UDP para autodescubrimiento LAN | `5554` |
| `--slots` | Cantidad inicial de controles a crear (`0..10`) | `1` |
| `--timeout-ms` | Tiempo de inactividad antes del failsafe | `400` |
| `--no-browser` | No abre automáticamente el Panel Host | `false` |
| `--no-web` | Ejecuta únicamente el servidor UDP | `false` |
| `--simulate` | Modo simulado en memoria (sin `ViGEmBus`) | `false` |

---

## App Android (Flutter + Docker)

El proyecto incluye una configuración Docker lista con `ghcr.io/cirruslabs/flutter:stable`:

```powershell
.\mobile-app\flutter_docker.ps1 pub get
.\mobile-app\flutter_docker.ps1 analyze
.\mobile-app\flutter_docker.ps1 test
.\mobile-app\flutter_docker.ps1 build apk --release
```

El APK compilado queda en:
`mobile-app/build/app/outputs/flutter-apk/app-release.apk`

Cuando el APK existe, el Panel Host muestra automáticamente el botón **QR App Android** para descargarlo directamente desde `http://<IP_PC>:8080/download/app.apk`.

---

## Protocolo Binario (16 bytes)

Todos los clientes (Web y Flutter) envían exactamente el mismo paquete **Little-Endian** (`<HBHhhhhBBB`, magic `0x4750` `"GP"`):

| Offset | Tamaño | Tipo | Campo | Descripción |
| :---: | :---: | :--- | :--- | :--- |
| `0` | 2 B | `uint16` | `magic` | `0x4750` (`"GP"`) |
| `2` | 1 B | `uint8` | `profile` | `0` = Xbox 360, `1` = DualShock 4 |
| `3` | 2 B | `uint16` | `buttons` | Máscara de 16 bits (ABXY/PS, LB/RB, Start/Back, L3/R3, Guide/PS, D-Pad, Touchpad) |
| `5..12` | 8 B | `4 × int16` | `lx, ly, rx, ry` | Ejes analógicos (`-32768..32767`, `+X` derecha, `+Y` arriba) |
| `13..14` | 2 B | `2 × uint8` | `lt, rt` | Gatillos `LT/L2` y `RT/R2` (`0..255`) |
| `15` | 1 B | `uint8` | `seq` | Número de secuencia cíclico (`0..255`) |

Consulta la especificación completa y el mapeo de bits en [protocol/spec.md](protocol/spec.md).

---

## Pruebas

```powershell
# Pruebas unitarias e integración del servidor PC (protocolo, WS, 10 slots, QR, discovery y failsafe)
pc-server\.venv\Scripts\pytest.exe -v

# Diagnóstico de hardware virtual (verificable en joy.cpl)
pc-server\.venv\Scripts\python.exe pc-server\test_virtual_pad.py --profile xbox --duration 10

# Pruebas de la app Flutter (en Docker)
.\mobile-app\flutter_docker.ps1 test
```

---

## Solución de problemas de red

- **El teléfono muestra `ERR_ADDRESS_UNREACHABLE`:** confirma que teléfono y PC estén en la misma red (sin VPN ni datos móviles). Si el router activa *AP Isolation*, activa la **Zona con cobertura inalámbrica móvil** en Windows, conecta tu teléfono al hotspot de la PC y selecciona la IP `192.168.137.x` en el selector **Red QR** del Panel Host.
- **El Firewall de Windows bloquea la conexión:** abre PowerShell como Administrador y permite los puertos TCP `8080` y UDP `5554-5564`:
  ```powershell
  New-NetFirewallRule -DisplayName "Phone Gamepad Web 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Private,Public
  New-NetFirewallRule -DisplayName "Phone Gamepad UDP 5554-5564" -Direction Inbound -Protocol UDP -LocalPort 5554-5564 -Action Allow -Profile Private,Public
  ```

---

## Estado del proyecto (Roadmap)

- [x] **Fase 1:** Emulador virtual `ViGEmBus` (Xbox 360 / DualShock 4) y diagnóstico.
- [x] **Fase 2:** Protocolo binario de 16 bytes, servidor UDP y failsafe de `400 ms`.
- [x] **Fase 3:** Control web multitáctil (`60 Hz` WebSocket) con diseño OLED personalizado y QR dinámico.
- [x] **Fase 4:** Panel Host web multi-control (hasta 10 jugadores) + App móvil nativa en Flutter (UDP `100 Hz`, RTT, escáner QR y Docker).
- [ ] **Fase 5:** Modo USB (`adb reverse`), vibración háptica (rumble) y giroscopio.
- [ ] **Fase 6:** Editor de posiciones de botones por juego y empaquetado ejecutable con bandeja del sistema en Windows.

---

## Licencia

Distribuido bajo la licencia [MIT](LICENSE).
