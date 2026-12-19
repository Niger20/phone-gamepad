# Control para PC (`phone-gamepad`)

Convierte tu teléfono —o los de tus amigos— en controles inalámbricos de **Xbox 360** o **PlayStation (DualShock 4)** para jugar en Windows. Compatible con **Steam**, **Xbox Game Pass**, juegos locales y emuladores.

Juega desde el **navegador de tu teléfono** sin instalar nada (funciona en Android y iPhone), o instala la **app de Android** para tener la menor latencia posible.

---

## Qué puedes hacer

- **Hasta 10 jugadores al mismo tiempo:** agrega o quita controles desde tu PC cuando los necesites con los botones **`2P`**, **`4P`**, **`6P`** o **`10P`**.
- **Conexión por código QR:** cada jugador escanea su propio QR desde la cámara del teléfono y queda listo para jugar.
- **Xbox o PlayStation en un toque:** cambia el tipo de control al instante desde la PC o desde el mismo teléfono (incluye panel táctil en modo PlayStation).
- **Seguro para tus partidas:** si un teléfono se bloquea o pierde Wi-Fi, el programa suelta todos los botones automáticamente para que tu personaje no se quede caminando solo.
- **Panel visual en tu PC:** ve en vivo qué jugadores están conectados, desde qué medio entraron (navegador o app) y amplía cualquier QR en pantalla completa para que todos lo escaneen fácilmente.

---

## Antes de empezar

Necesitas una PC con **Windows 10 u 11** y dos herramientas gratuitas (se instalan una sola vez):

1. **Driver de controles virtuales (ViGEmBus):** abre PowerShell y ejecuta:
   ```powershell
   winget install --id ViGEm.ViGEmBus
   ```
   *(O descárgalo desde la página oficial de [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases). Si te pide reiniciar la PC, reiníciala una vez.)*
2. **Python 3.11 o superior:** descárgalo desde [python.org](https://www.python.org/downloads/) (o con `winget install --id Python.Python.3.13`).

---

## Cómo empezar a jugar (3 pasos)

### 1. Descarga y prepara el programa (solo la primera vez)
Abre PowerShell dentro de la carpeta del proyecto y ejecuta:

```powershell
git clone https://github.com/Niger20/phone-gamepad.git
cd phone-gamepad
py -3.13 -m venv pc-server\.venv
pc-server\.venv\Scripts\python.exe -m pip install -r pc-server\requirements.txt
```

### 2. Ábrelo con doble clic
Haz doble clic en **`iniciar_control_pc.bat`**.

Se abrirá una ventana negra y, en tu navegador de la PC, aparecerá automáticamente el **Panel de Control** en **`http://localhost:8080/host`**.

### 3. Conecta los teléfonos
1. Asegúrate de que los teléfonos estén en el **mismo Wi-Fi** que tu PC.
2. En el panel de la PC, pulsa **`+ Agregar jugador`** (o **`2P` / `4P` / `6P` / `10P`**).
3. Toca cualquier **código QR** si quieres ampliarlo y escanéalo con la cámara de cada teléfono.
4. En la parte superior del panel (**En línea ahora**) verás aparecer cada jugador conforme se conecta.

¡Listo! Ya puedes abrir tu juego o probar los botones en Windows escribiendo `joy.cpl` en el menú Inicio.

---

## Usar el control en el teléfono

### Opción A — Desde el navegador (Android y iPhone, sin instalar nada)
1. Abre la cámara, escanea el QR de tu jugador y abre el enlace **`http://...`**.
2. **Gira el teléfono en horizontal** para jugar cómodamente con ambos pulgares.
3. Toca la pastilla superior **`Conectado a PC · J1`** para:
   - Cambiar entre **Xbox** y **PlayStation**.
   - Activar **Pantalla completa**.
   - Reconectar si cambiaste de app.

### Opción B — Con la App de Android (respuesta más rápida)
1. Descarga el archivo **`.apk`** desde la sección **Releases** de este repositorio (o pulsa **QR App Android** en el panel de tu PC si lo compilaste).
2. Instálalo en tu teléfono Android.
3. Abre la app y pulsa **`Escanear QR`** (o **`Buscar PC`** para encontrar automáticamente tu computadora en el Wi-Fi).

---

## ¿Vas a jugar con 5 a 10 personas?

Windows solo permite conectar **4 controles de Xbox 360** al mismo tiempo. Por eso el panel asigna automáticamente:
- **Jugadores 1 a 4:** modo **Xbox 360**.
- **Jugadores 5 a 10:** modo **PlayStation (DualShock 4)**, que sí permite llegar hasta 10 controles a la vez.

También puedes cambiar el modo de cualquier jugador manualmente desde su tarjeta en el panel.

---

## Solución de problemas comunes

### El teléfono no logra abrir la página (`ERR_ADDRESS_UNREACHABLE` o tarda en cargar)
- Comprueba que el teléfono esté en el **mismo Wi-Fi** que la PC, con **datos móviles y VPN apagados**.
- Revisa que la dirección empiece por **`http://`** y no por `https://`.
- **Si el Wi-Fi de tu casa bloquea la conexión entre equipos:** activa la **Zona con cobertura inalámbrica móvil** en Windows (*Configuración → Red e Internet*), conecta los teléfonos al Wi-Fi de tu PC y elige la dirección **`192.168.137.x`** en el menú **Red QR** del panel.
- Si es la primera vez y el Firewall de Windows pregunta, permite el acceso. O abre PowerShell como Administrador y ejecuta:
  ```powershell
  New-NetFirewallRule -DisplayName "Phone Gamepad Web 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Private,Public
  New-NetFirewallRule -DisplayName "Phone Gamepad UDP 5554-5564" -Direction Inbound -Protocol UDP -LocalPort 5554-5564 -Action Allow -Profile Private,Public
  ```

### El juego no detecta el control virtual
- Verifica que **ViGEmBus** esté instalado y funcionando: abre PowerShell y ejecuta `sc.exe query ViGEmBus` (debe mostrar `RUNNING`).
- Abre el menú Inicio, escribe `joy.cpl` y confirma que aparece el control mientras el teléfono está conectado.

### Un botón se quedó pegado o quiero empezar de cero
- En el panel de la PC, pulsa **`Reset`** en la tarjeta de ese jugador o **`Limpiar vacíos`** para quitar los controles que no se estén usando.

---

<details>
<summary>¿Eres desarrollador?</summary>

- Especificación del protocolo de comunicación: [protocol/spec.md](protocol/spec.md)
- Plan del proyecto y compilación del APK: [PLAN.md](PLAN.md)
- Código del servidor PC: `pc-server/`
- Código del control web y Panel Host: `web-mvp/`
- Código de la app Android (Flutter): `mobile-app/`

</details>

## Licencia

Uso libre bajo la licencia [MIT](LICENSE).
