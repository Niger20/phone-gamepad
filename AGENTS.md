# Reglas del Workspace (`AGENTS.md`)

Estas reglas aplican a todas las tareas del proyecto **Teléfono como Control de PC (`phone-gamepad`)**:

- **Protocolo inmutable:** Todo cambio en los offsets de bytes del paquete UDP debe actualizar simultáneamente `protocol/spec.md`, `pc-server/packet_parser.py` y `mobile-app/lib/protocol/` (cuando exista a partir de la Fase 4).
- **Seguridad de entrada (Failsafe):** Si pasan más de `400 ms` sin recibir paquetes válidos del teléfono, el servidor debe resetear todos los botones y ejes a `0` inmediatamente.
- **Sin IPs fijas:** Nunca dejar direcciones IP locales quemadas en el código; usar detección dinámica de interfaz de red, mDNS o entrada por QR.
- **Verificación obligatoria:** Antes de marcar una fase como completa, ejecutar las pruebas unitarias (`pytest`) y confirmar que no existan errores de sintaxis ni excepciones al iniciar el servidor.
- **Trabajo por fases:** Implementar una sola fase a la vez (o las fases explícitamente aprobadas por el usuario) y esperar confirmación antes de iniciar la siguiente.
