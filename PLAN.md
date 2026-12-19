# Plan de Implementación: Teléfono como Control de PC (Xbox / PlayStation)

Este plan está diseñado para ejecutarse paso a paso en **Google Antigravity** (usando `/plan` o como contexto de workspace). Cada fase incluye archivos esperados y criterios de verificación concretos para que el agente valide su trabajo antes de avanzar.

## 1. Objetivo y Alcance

Construir un sistema de baja latencia que permita usar un teléfono Android (o navegador móvil en el MVP) como un control de **Xbox 360 (XInput)** o **DualShock 4** reconocido de forma nativa por Windows (Steam, Xbox Game Pass y emuladores), con soporte opcional para Linux (`uinput`).

- **Conexión principal:** Wi-Fi local por UDP con emparejamiento por QR / mDNS.
- **Conexión sin latencia (Android):** Cable USB mediante `adb reverse`.
- **Perfiles soportados:** Xbox 360 y DualShock 4 intercambiables en caliente.
- **Extras incluidos en fases finales:** Vibración háptica (rumble), giroscopio y editor de botones.

## 2. Stack Tecnológico

| Componente | Tecnología | Motivo |
| :--- | :--- | :--- |
| **Servidor PC** | Python 3.11+ (`vgamepad`, `asyncio`, `qrcode`) | Rápido de iterar, soporta Xbox 360 y DS4 vía ViGEmBus en Windows |
| **Driver Virtual (Windows)** | ViGEmBus | Emula hardware real a nivel de kernel sin wrappers extra |
| **Driver Virtual (Linux)** | `python-evdev` / `uinput` | Compatibilidad nativa en distribuciones Linux |
| **Cliente MVP (Prueba rápida)** | HTML5 + Canvas/Touch + WebSocket (servido por el PC) | Permite probar el mando en minutos sin compilar APK |
| **App Móvil Definitiva** | Flutter (Dart) con sockets `RawDatagramSocket` (UDP) | Multitáctil fluido, vibración nativa, giroscopio y compilación a APK |

## 3. Estructura del Repositorio

```text
phone-gamepad/
├── AGENTS.md                  # Reglas persistentes para Antigravity
├── PLAN.md                    # Este archivo de plan maestro
├── protocol/
│   └── spec.md                # Definición del paquete binario (16 bytes)
├── pc-server/
│   ├── requirements.txt
│   ├── main.py                # Punto de entrada (servidor UDP + WS + QR)
│   ├── gamepad_driver.py      # Abstracción ViGEmBus (Xbox360 / DS4)
│   ├── packet_parser.py       # Decodificador binario con struct
│   ├── discovery.py           # Broadcast UDP / mDNS y generación de QR
│   ├── failsafe.py            # Watchdog que suelta botones tras 400 ms
│   └── tests/
│       └── test_parser.py     # Pruebas unitarias del protocolo
├── web-mvp/
│   ├── index.html             # Control táctil horizontal para pruebas rápidas
│   ├── styles.css
│   └── gamepad.js             # Captura multitáctil y envío por WebSocket
└── mobile-app/                # Proyecto Flutter (Fase 4 en adelante)
    └── lib/
        ├── main.dart
        ├── network/           # Cliente UDP, handshake y reconexión
        ├── protocol/          # Serializador binario de 16 bytes
        └── ui/                # Joysticks, botones ABXY/PS y editor de layout
```

## 4. Reglas del Workspace para Antigravity (`AGENTS.md`)

Copia estas reglas en un archivo `AGENTS.md` en la raíz del proyecto para que Antigravity las mantenga activas en cada tarea:

- **Protocolo inmutable:** Todo cambio en los offsets de bytes del paquete UDP debe actualizar simultáneamente `protocol/spec.md`, `pc-server/packet_parser.py` y `mobile-app/lib/protocol/`.
- **Seguridad de entrada (Failsafe):** Si pasan más de `400 ms` sin recibir paquetes válidos del teléfono, el servidor debe resetear todos los botones y ejes a `0` inmediatamente.
- **Sin IPs fijas:** Nunca dejar direcciones IP locales quemadas en el código; usar detección dinámica de interfaz de red, mDNS o entrada por QR.
- **Verificación obligatoria:** Antes de marcar una fase como completa, ejecutar las pruebas unitarias (`pytest`) y confirmar que no existan errores de sintaxis ni excepciones al iniciar el servidor.
- **Trabajo por fases:** Implementar una sola fase a la vez y esperar confirmación antes de iniciar la siguiente.

## 5. Especificación del Protocolo Binario

### Paquete Teléfono -> PC (16 bytes, Little-Endian, formato `<HBHhhhhBBB`)

| Offset | Tamaño | Tipo | Campo | Rango / Descripción |
| :--- | :--- | :--- | :--- | :--- |
| `0` | 2 bytes | `uint16` | `magic` | `0x4750` (`"GP"`) para validar paquete |
| `2` | 1 byte | `uint8` | `profile` | `0` = Xbox 360, `1` = DualShock 4 |
| `3` | 2 bytes | `uint16` | `buttons` | Máscara de bits para 16 botones digitales |
| `5` | 2 bytes | `int16` | `lx` | Joystick izquierdo eje X (`-32768` a `32767`) |
| `7` | 2 bytes | `int16` | `ly` | Joystick izquierdo eje Y (`-32768` a `32767`) |
| `9` | 2 bytes | `int16` | `rx` | Joystick derecho eje X (`-32768` a `32767`) |
| `11` | 2 bytes | `int16` | `ry` | Joystick derecho eje Y (`-32768` a `32767`) |
| `13` | 1 byte | `uint8` | `lt` | Gatillo izquierdo L2/LT (`0` a `255`) |
| `14` | 1 byte | `uint8` | `rt` | Gatillo derecho R2/RT (`0` a `255`) |
| `15` | 1 byte | `uint8` | `seq` | Número de secuencia cíclico (`0` a `255`) para descartar paquetes viejos |

### Paquete PC -> Teléfono: Vibración (4 bytes, `<HBB`)

| Offset | Tamaño | Tipo | Campo | Descripción |
| :--- | :--- | :--- | :--- | :--- |
| `0` | 2 bytes | `uint16` | `magic` | `0x524D` (`"RM"`) |
| `2` | 1 byte | `uint8` | `large_motor` | Intensidad motor grave (`0` a `255`) |
| `3` | 1 byte | `uint8` | `small_motor` | Intensidad motor agudo (`0` a `255`) |

## 6. Fases de Implementación

### Fase 1: Emulador Virtual y Pruebas Base en PC
- [ ] Inicializar el repositorio, `AGENTS.md` y el entorno virtual de Python en `pc-server/`.
- [ ] Instalar `vgamepad`, `pytest`, `websockets` y `qrcode`.
- [ ] Implementar `pc-server/gamepad_driver.py` con soporte para instanciar `VX360Gamepad` y `VDS4Gamepad`, alternar perfil y resetear estado.
- [ ] Crear un script de diagnóstico `pc-server/test_virtual_pad.py` que mueva los ejes en círculo y presione botones A/B/X/Y secuencialmente.
- **Verificación:** Ejecutar `python pc-server/test_virtual_pad.py` con `joy.cpl` abierto en Windows y confirmar movimiento real de ejes y botones.

### Fase 2: Protocolo Binario, Servidor UDP y Failsafe
- [ ] Implementar `pc-server/packet_parser.py` siguiendo exactamente la tabla de 16 bytes y el control de secuencia `seq`.
- [ ] Escribir pruebas unitarias en `pc-server/tests/test_parser.py` (paquetes válidos, corruptos, fuera de orden y límites `int16`).
- [ ] Implementar el servidor `asyncio` en `pc-server/main.py` escuchando en UDP (puerto `5555`) y un watchdog en `pc-server/failsafe.py` que libere el mando tras `400 ms` de inactividad.
- **Verificación:** Ejecutar `pytest pc-server/tests/` en verde y simular paquetes UDP locales verificando que el failsafe limpia los inputs al detener el emisor.

### Fase 3: Prototipo Web Multitáctil (MVP Jugable)
- [ ] Agregar un servidor HTTP + WebSocket ligero en `pc-server/main.py` (puerto `8080`) que sirva `web-mvp/` y muestre un código QR en consola con la URL local.
- [ ] Construir `web-mvp/index.html`, `styles.css` y `gamepad.js` con layout horizontal, pantalla completa, joysticks analógicos multitáctiles con zona muerta y selector visual Xbox / PlayStation.
- [ ] Traducir los eventos táctiles al paquete binario de 16 bytes y enviarlos a `60 Hz`.
- **Verificación:** Escanear el QR desde el teléfono en la misma red Wi-Fi, abrir un juego o `gamepad-tester.com` en la PC y confirmar respuesta inmediata en todos los botones y sticks.

### Fase 4: App Móvil Nativa en Flutter (UDP Real)
- [ ] Inicializar el proyecto Flutter en `mobile-app/` bloqueado en orientación `landscapeLeft` / `landscapeRight`.
- [ ] Implementar el serializador de 16 bytes en Dart y el cliente UDP (`RawDatagramSocket`) enviando a `100 Hz`.
- [ ] Construir los widgets personalizados: joystick analógico con retorno suave, D-pad direccional, botones ABXY / Triángulo-Círculo-Cruz-Cuadrado y gatillos superiores.
- [ ] Integrar escáner de QR o autodescubrimiento UDP en red local para conectar en un toque.
- **Verificación:** Ejecutar `flutter analyze` y `flutter test` sin errores, instalar la app en el teléfono y medir latencia de ida y vuelta en red local (objetivo: menos de `10 ms`).

### Fase 5: Modo USB (`adb reverse`), Vibración y Giroscopio
- [ ] Agregar un script en `pc-server/usb_connect.bat` (y `.sh`) que ejecute `adb reverse` para túnel directo por cable USB sin depender del Wi-Fi.
- [ ] Registrar el callback de vibración en `vgamepad` para enviar el paquete de 4 bytes al teléfono y disparar la vibración háptica en Flutter.
- [ ] Añadir lectura opcional de giroscopio en `mobile-app/` mapeable al joystick derecho (apuntado) o izquierdo (volante).
- **Verificación:** Probar conexión con Wi-Fi apagado y cable USB conectado; confirmar vibración en el teléfono al recibir daño en un juego o en un test de rumble.

### Fase 6: Personalización y Empaquetado Final
- [ ] Agregar un modo de edición en la app móvil para mover, redimensionar y guardar posiciones de botones por juego en almacenamiento local.
- [ ] Empaquetar `pc-server` como ejecutable con icono en la bandeja del sistema (`pystray` + `PyInstaller`) y regla sugerida para el Firewall de Windows.
- [ ] Compilar el APK release (`flutter build apk --release`).
- **Verificación:** Iniciar el ejecutable en Windows sin consola abierta, conectar el APK instalado y validar una sesión continua de 10 minutos en Steam o emulador sin desconexiones.

## 7. Cómo Arrancar este Plan en Antigravity

1. Crea una carpeta vacía `phone-gamepad/`, guarda este archivo como `PLAN.md` y crea `AGENTS.md` con las reglas de la sección 4.
2. Abre la carpeta como workspace en **Google Antigravity**.
3. En el chat del agente, ejecuta el comando `/plan` con este prompt:

```text
/plan Lee PLAN.md y AGENTS.md. Vamos a construir este proyecto fase por fase.
Genera el plan de implementación detallado solo para la Fase 1 y la Fase 2,
verifica si ViGEmBus y Python están instalados en el sistema y detente para
mi aprobación antes de pasar a la Fase 3.
```

4. Revisa el artefacto de plan que genera Antigravity, deja comentarios si quieres cambiar algún puerto o librería y haz clic en **Proceed**.
