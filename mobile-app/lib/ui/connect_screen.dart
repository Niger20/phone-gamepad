/// Pantalla de conexión: escáner QR, autodescubrimiento UDP o ingreso manual.
library;

import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../network/udp_client.dart';
import '../protocol/gamepad_packet.dart';
import 'gamepad_screen.dart';
import 'theme.dart';

class ConnectScreen extends StatefulWidget {
  const ConnectScreen({super.key});

  @override
  State<ConnectScreen> createState() => _ConnectScreenState();
}

class _ConnectScreenState extends State<ConnectScreen> {
  final TextEditingController _hostController = TextEditingController();
  final TextEditingController _portController =
      TextEditingController(text: '5555');

  GamepadProfile _manualProfile = GamepadProfile.xbox360;
  bool _searching = false;
  String? _statusMsg;
  List<DiscoveredServer> _servers = const [];

  @override
  void dispose() {
    _hostController.dispose();
    _portController.dispose();
    super.dispose();
  }

  void _openGamepad(ConnectionTarget target) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => GamepadScreen(target: target),
      ),
    );
  }

  Future<void> _discover() async {
    setState(() {
      _searching = true;
      _statusMsg = 'Buscando PC en tu red Wi-Fi...';
    });
    try {
      final results = await UdpGamepadClient.discoverServers();
      if (!mounted) return;
      setState(() {
        _servers = results;
        _statusMsg = results.isEmpty
            ? 'No se encontraron servidores. Verifica Wi-Fi/Hotspot o escanea el QR.'
            : '${results.length} PC encontrada(s). Elige un jugador:';
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _statusMsg = 'Error al buscar: $e');
    } finally {
      if (mounted) {
        setState(() => _searching = false);
      }
    }
  }

  Future<void> _scanQr() async {
    final scanned = await Navigator.of(context).push<String>(
      MaterialPageRoute<String>(builder: (_) => const _QrScannerPage()),
    );
    if (scanned == null || !mounted) return;
    final target = ConnectionTarget.fromQrString(scanned);
    if (target == null) {
      setState(() => _statusMsg = 'El QR no contiene una URL de control válida.');
      return;
    }
    _openGamepad(target);
  }

  void _connectManual() {
    final host = _hostController.text.trim();
    final port = int.tryParse(_portController.text.trim()) ?? 5555;
    if (host.isEmpty) {
      setState(() => _statusMsg = 'Ingresa la IP de tu PC o escanea el QR.');
      return;
    }
    final slot = port >= 5555 && port <= 5564 ? port - 5554 : 1;
    _openGamepad(
      ConnectionTarget(
        host: host,
        udpPort: port,
        slotId: slot,
        profile: _manualProfile,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: PadColors.bg,
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 14),
          child: Row(
            children: [
              // Columna izquierda: título y acciones rápidas
              Expanded(
                flex: 5,
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Container(
                          width: 10,
                          height: 10,
                          decoration: const BoxDecoration(
                            color: PadColors.accent,
                            shape: BoxShape.circle,
                            boxShadow: [
                              BoxShadow(
                                color: PadColors.accent,
                                blurRadius: 12,
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 10),
                        const Text(
                          'Control para PC',
                          style: TextStyle(
                            fontSize: 22,
                            fontWeight: FontWeight.w700,
                            color: PadColors.textHi,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    const Text(
                      'UDP directo a 100 Hz · Hasta 10 jugadores',
                      style: TextStyle(
                        fontSize: 12,
                        color: PadColors.textMuted,
                      ),
                    ),
                    const SizedBox(height: 18),
                    Row(
                      children: [
                        Expanded(
                          child: ElevatedButton.icon(
                            style: ElevatedButton.styleFrom(
                              backgroundColor: PadColors.accent,
                              foregroundColor: Colors.black,
                              padding: const EdgeInsets.symmetric(vertical: 14),
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(14),
                              ),
                            ),
                            onPressed: _scanQr,
                            icon: const Icon(Icons.qr_code_scanner),
                            label: const Text(
                              'Escanear QR',
                              style: TextStyle(fontWeight: FontWeight.w700),
                            ),
                          ),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: OutlinedButton.icon(
                            style: OutlinedButton.styleFrom(
                              foregroundColor: PadColors.textHi,
                              side: const BorderSide(color: PadColors.border),
                              backgroundColor: PadColors.surface,
                              padding: const EdgeInsets.symmetric(vertical: 14),
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(14),
                              ),
                            ),
                            onPressed: _searching ? null : _discover,
                            icon: const Icon(Icons.wifi_find),
                            label: Text(
                              _searching ? 'Buscando...' : 'Buscar PC',
                              style: const TextStyle(fontWeight: FontWeight.w600),
                            ),
                          ),
                        ),
                      ],
                    ),
                    if (_statusMsg != null) ...[
                      const SizedBox(height: 10),
                      Text(
                        _statusMsg!,
                        style: const TextStyle(
                          fontSize: 12,
                          color: PadColors.textMuted,
                        ),
                      ),
                    ],
                    if (_servers.isNotEmpty) ...[
                      const SizedBox(height: 10),
                      Expanded(
                        child: ListView(
                          children: [
                            for (final srv in _servers)
                              for (final slot in srv.slots)
                                Container(
                                  margin: const EdgeInsets.only(bottom: 8),
                                  decoration: BoxDecoration(
                                    color: PadColors.surface,
                                    borderRadius: BorderRadius.circular(12),
                                    border: Border.all(color: PadColors.border),
                                  ),
                                  child: ListTile(
                                    dense: true,
                                    title: Text(
                                      'Jugador ${slot.slotId} · ${slot.profile.label}',
                                      style: const TextStyle(
                                        fontWeight: FontWeight.w600,
                                        color: PadColors.textHi,
                                      ),
                                    ),
                                    subtitle: Text(
                                      '${srv.hostname} (${srv.host}:${slot.udpPort})',
                                      style: const TextStyle(
                                        fontSize: 11,
                                        color: PadColors.textMuted,
                                      ),
                                    ),
                                    trailing: const Icon(
                                      Icons.chevron_right,
                                      color: PadColors.accent,
                                    ),
                                    onTap: () => _openGamepad(
                                      ConnectionTarget(
                                        host: srv.host,
                                        udpPort: slot.udpPort,
                                        slotId: slot.slotId,
                                        profile: slot.profile,
                                      ),
                                    ),
                                  ),
                                ),
                          ],
                        ),
                      ),
                    ],
                  ],
                ),
              ),
              const SizedBox(width: 24),
              // Columna derecha: conexión manual
              Expanded(
                flex: 4,
                child: Container(
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: PadColors.surface,
                    borderRadius: BorderRadius.circular(18),
                    border: Border.all(color: PadColors.border),
                  ),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      const Text(
                        'Conexión manual (UDP)',
                        style: TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w700,
                          color: PadColors.textHi,
                        ),
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: _hostController,
                        style: const TextStyle(fontSize: 13),
                        keyboardType: TextInputType.url,
                        decoration: InputDecoration(
                          labelText: 'IP de la PC',
                          filled: true,
                          fillColor: PadColors.well,
                          isDense: true,
                          border: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(10),
                            borderSide: const BorderSide(color: PadColors.border),
                          ),
                        ),
                      ),
                      const SizedBox(height: 10),
                      Row(
                        children: [
                          Expanded(
                            child: TextField(
                              controller: _portController,
                              style: const TextStyle(fontSize: 13),
                              keyboardType: TextInputType.number,
                              decoration: InputDecoration(
                                labelText: 'Puerto UDP',
                                filled: true,
                                fillColor: PadColors.well,
                                isDense: true,
                                border: OutlineInputBorder(
                                  borderRadius: BorderRadius.circular(10),
                                  borderSide:
                                      const BorderSide(color: PadColors.border),
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(width: 10),
                          DropdownButton<GamepadProfile>(
                            value: _manualProfile,
                            dropdownColor: PadColors.surface,
                            items: GamepadProfile.values
                                .map(
                                  (p) => DropdownMenuItem(
                                    value: p,
                                    child: Text(p.label,
                                        style: const TextStyle(fontSize: 13)),
                                  ),
                                )
                                .toList(),
                            onChanged: (p) {
                              if (p != null) {
                                setState(() => _manualProfile = p);
                              }
                            },
                          ),
                        ],
                      ),
                      const SizedBox(height: 14),
                      ElevatedButton(
                        style: ElevatedButton.styleFrom(
                          backgroundColor: PadColors.accentPress,
                          foregroundColor: PadColors.textHi,
                          side: const BorderSide(color: PadColors.accent),
                          padding: const EdgeInsets.symmetric(vertical: 12),
                          shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(12),
                          ),
                        ),
                        onPressed: _connectManual,
                        child: const Text(
                          'Conectar',
                          style: TextStyle(fontWeight: FontWeight.w700),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _QrScannerPage extends StatefulWidget {
  const _QrScannerPage();

  @override
  State<_QrScannerPage> createState() => _QrScannerPageState();
}

class _QrScannerPageState extends State<_QrScannerPage> {
  bool _done = false;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: PadColors.bg,
      appBar: AppBar(
        backgroundColor: PadColors.surface,
        title: const Text('Escanea el QR de la PC'),
      ),
      body: MobileScanner(
        onDetect: (capture) {
          if (_done) return;
          for (final barcode in capture.barcodes) {
            final raw = barcode.rawValue;
            if (raw != null && raw.isNotEmpty) {
              _done = true;
              Navigator.of(context).pop(raw);
              return;
            }
          }
        },
      ),
    );
  }
}
