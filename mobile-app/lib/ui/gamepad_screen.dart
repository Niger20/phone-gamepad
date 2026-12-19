/// Pantalla principal del control horizontal replicando `diseno/Control para PC.html`.
library;

import 'package:flutter/material.dart';

import '../../network/udp_client.dart';
import '../../protocol/gamepad_packet.dart';
import 'theme.dart';
import 'widgets/analog_stick.dart';
import 'widgets/dpad_widget.dart';
import 'widgets/tactile_button.dart';

class GamepadScreen extends StatefulWidget {
  const GamepadScreen({
    super.key,
    required this.target,
    this.autoConnect = true,
  });

  final ConnectionTarget target;
  final bool autoConnect;

  @override
  State<GamepadScreen> createState() => _GamepadScreenState();
}

class _GamepadScreenState extends State<GamepadScreen>
    with WidgetsBindingObserver {
  UdpGamepadClient? _client;
  late GamepadProfile _profile;
  bool _connected = false;
  int? _rttMs;
  String? _error;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _profile = widget.target.profile;
    if (widget.autoConnect) {
      _connect();
    }
  }

  Future<void> _connect() async {
    final client = UdpGamepadClient(
      target: widget.target,
      sendHz: 100,
      onRttChanged: (ms) {
        if (!mounted) return;
        setState(() => _rttMs = ms);
      },
    );
    _client = client;
    try {
      await client.start();
      if (!mounted) return;
      setState(() {
        _connected = true;
        _error = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _connected = false;
        _error = e.toString();
      });
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) {
      _client?.resetInputs(sendPacket: true);
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _client?.dispose();
    super.dispose();
  }

  void _toggleProfile(GamepadProfile next) {
    setState(() => _profile = next);
    _client?.setProfile(next);
  }

  void _setButton(int mask, bool pressed) {
    _client?.setButton(mask, pressed);
  }

  void _openQuickMenu() {
    showDialog<void>(
      context: context,
      builder: (ctx) {
        return Dialog(
          backgroundColor: PadColors.surface,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
            side: const BorderSide(color: PadColors.border),
          ),
          child: Padding(
            padding: const EdgeInsets.all(18),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 320),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    'Jugador ${widget.target.slotId} · ${widget.target.host}:${widget.target.udpPort}',
                    style: const TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                      color: PadColors.textHi,
                    ),
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 14),
                  Row(
                    children: [
                      Expanded(
                        child: ElevatedButton(
                          style: ElevatedButton.styleFrom(
                            backgroundColor: _profile == GamepadProfile.xbox360
                                ? PadColors.accent
                                : PadColors.well,
                            foregroundColor: _profile == GamepadProfile.xbox360
                                ? Colors.black
                                : PadColors.textHi,
                          ),
                          onPressed: () {
                            _toggleProfile(GamepadProfile.xbox360);
                            Navigator.of(ctx).pop();
                          },
                          child: const Text('Xbox 360'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: ElevatedButton(
                          style: ElevatedButton.styleFrom(
                            backgroundColor: _profile == GamepadProfile.ds4
                                ? PadColors.accent
                                : PadColors.well,
                            foregroundColor: _profile == GamepadProfile.ds4
                                ? Colors.black
                                : PadColors.textHi,
                          ),
                          onPressed: () {
                            _toggleProfile(GamepadProfile.ds4);
                            Navigator.of(ctx).pop();
                          },
                          child: const Text('PlayStation'),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  OutlinedButton(
                    style: OutlinedButton.styleFrom(
                      foregroundColor: PadColors.danger,
                      side: const BorderSide(color: PadColors.danger),
                    ),
                    onPressed: () {
                      Navigator.of(ctx).pop();
                      Navigator.of(context).pop();
                    },
                    child: const Text('Desconectar'),
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  Widget _buildStatusPill() {
    final statusText = _error != null
        ? 'Error UDP'
        : _connected
            ? (_rttMs != null
                ? 'Conectado · J${widget.target.slotId} · $_rttMs ms'
                : 'Conectado a PC · J${widget.target.slotId}')
            : (widget.autoConnect ? 'Conectando...' : 'Vista previa');

    return GestureDetector(
      onTap: _openQuickMenu,
      child: Container(
        height: 32,
        padding: const EdgeInsets.symmetric(horizontal: 14),
        decoration: BoxDecoration(
          color: PadColors.surfacePill,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: PadColors.border),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 8,
              height: 8,
              decoration: BoxDecoration(
                color: _error != null ? PadColors.danger : PadColors.accent,
                shape: BoxShape.circle,
                boxShadow: [
                  BoxShadow(
                    color: (_error != null ? PadColors.danger : PadColors.accent)
                        .withValues(alpha: 0.9),
                    blurRadius: 10,
                  ),
                ],
              ),
            ),
            const SizedBox(width: 8),
            Text(
              statusText,
              style: const TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w500,
                color: PadColors.textMuted,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildFaceDiamond(double diamondSize, bool isDs4) {
    final btnSize = diamondSize * 0.35;
    final mid = (diamondSize - btnSize) / 2;

    Widget label(String xbox, PadIconType psIcon, {bool primary = false}) {
      if (isDs4) {
        return PadIcon(
          type: psIcon,
          size: btnSize * 0.43,
          color: primary ? Colors.black : PadColors.textHi,
        );
      }
      return Text(
        xbox,
        style: TextStyle(
          fontSize: btnSize * 0.39,
          fontWeight: FontWeight.w700,
          color: primary ? Colors.black : PadColors.textHi,
        ),
      );
    }

    return SizedBox(
      width: diamondSize,
      height: diamondSize,
      child: Stack(
        children: [
          Positioned(
            left: mid,
            top: 0,
            child: TactileButton(
              width: btnSize,
              height: btnSize,
              isCircle: true,
              semanticLabel: isDs4 ? 'Triángulo' : 'Y',
              onChanged: (p) => _setButton(ButtonMask.btnNorth, p),
              child: label('Y', PadIconType.psTriangle),
            ),
          ),
          Positioned(
            left: 0,
            top: mid,
            child: TactileButton(
              width: btnSize,
              height: btnSize,
              isCircle: true,
              semanticLabel: isDs4 ? 'Cuadrado' : 'X',
              onChanged: (p) => _setButton(ButtonMask.btnWest, p),
              child: label('X', PadIconType.psSquare),
            ),
          ),
          Positioned(
            right: 0,
            top: mid,
            child: TactileButton(
              width: btnSize,
              height: btnSize,
              isCircle: true,
              semanticLabel: isDs4 ? 'Círculo' : 'B',
              onChanged: (p) => _setButton(ButtonMask.btnEast, p),
              child: label('B', PadIconType.psCircle),
            ),
          ),
          Positioned(
            left: mid,
            bottom: 0,
            child: TactileButton(
              width: btnSize,
              height: btnSize,
              isCircle: true,
              isPrimary: true,
              semanticLabel: isDs4 ? 'Equis' : 'A',
              onChanged: (p) => _setButton(ButtonMask.btnSouth, p),
              child: label('A', PadIconType.psCross, primary: true),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildStickWithThumb({
    required double size,
    required bool isLeft,
  }) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        AnalogStick(
          size: size,
          onChanged: (x, y) {
            if (isLeft) {
              _client?.setLeftStick(x, y);
            } else {
              _client?.setRightStick(x, y);
            }
          },
        ),
        const SizedBox(height: 4),
        TactileButton(
          width: 34,
          height: 20,
          borderRadius: BorderRadius.circular(10),
          semanticLabel: isLeft ? 'L3' : 'R3',
          onChanged: (p) => _setButton(
            isLeft ? ButtonMask.btnL3 : ButtonMask.btnR3,
            p,
          ),
          child: Text(
            isLeft ? 'L3' : 'R3',
            style: const TextStyle(
              fontSize: 10,
              fontWeight: FontWeight.w700,
              color: PadColors.textMuted,
            ),
          ),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final isDs4 = _profile == GamepadProfile.ds4;

    return Scaffold(
      backgroundColor: PadColors.bg,
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, constraints) {
            final w = constraints.maxWidth;
            final h = constraints.maxHeight;
            final shoulderH = (h * 0.115).clamp(36.0, 44.0);
            final shoulderW = (w * 0.135).clamp(80.0, 120.0);
            final bodyH = (h - 56).clamp(200.0, 1000.0);
            final stickSize = (bodyH * 0.36).clamp(88.0, 124.0);
            final dpadSize = (bodyH * 0.39).clamp(96.0, 132.0);
            final diamondSize = (bodyH * 0.47).clamp(112.0, 160.0);
            final sideW = w * 0.36;

            return Column(
              children: [
                // Fila superior de hombros y estado
                SizedBox(
                  height: 54,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.center,
                      children: [
                        TactileButton(
                          width: shoulderW,
                          height: shoulderH,
                          borderTopAccent: true,
                          borderRadius: const BorderRadius.vertical(
                            top: Radius.circular(14),
                            bottom: Radius.circular(10),
                          ),
                          onChanged: (p) => _client?.setTrigger(
                            isLeft: true,
                            value: p ? 255 : 0,
                          ),
                          child: Text(
                            isDs4 ? 'L2' : 'LT',
                            style: const TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w700,
                              letterSpacing: 1.1,
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        TactileButton(
                          width: shoulderW,
                          height: shoulderH,
                          borderRadius: const BorderRadius.horizontal(
                            left: Radius.circular(22),
                            right: Radius.circular(10),
                          ),
                          onChanged: (p) => _setButton(ButtonMask.btnLb, p),
                          child: Text(
                            isDs4 ? 'L1' : 'LB',
                            style: const TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w700,
                              letterSpacing: 1.1,
                            ),
                          ),
                        ),
                        const Spacer(),
                        _buildStatusPill(),
                        const Spacer(),
                        TactileButton(
                          width: shoulderW,
                          height: shoulderH,
                          borderRadius: const BorderRadius.horizontal(
                            left: Radius.circular(10),
                            right: Radius.circular(22),
                          ),
                          onChanged: (p) => _setButton(ButtonMask.btnRb, p),
                          child: Text(
                            isDs4 ? 'R1' : 'RB',
                            style: const TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w700,
                              letterSpacing: 1.1,
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        TactileButton(
                          width: shoulderW,
                          height: shoulderH,
                          borderTopAccent: true,
                          borderRadius: const BorderRadius.vertical(
                            top: Radius.circular(14),
                            bottom: Radius.circular(10),
                          ),
                          onChanged: (p) => _client?.setTrigger(
                            isLeft: false,
                            value: p ? 255 : 0,
                          ),
                          child: Text(
                            isDs4 ? 'R2' : 'RT',
                            style: const TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w700,
                              letterSpacing: 1.1,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),

                // Cuerpo principal (3 clusters)
                Expanded(
                  child: Row(
                    children: [
                      // Cluster izquierdo (Xbox: stick arriba / cruceta abajo; DS4: cruceta arriba / stick abajo)
                      SizedBox(
                        width: sideW,
                        child: Stack(
                          children: [
                            Positioned(
                              left: 16,
                              top: isDs4 ? bodyH * 0.05 : bodyH * 0.07,
                              child: isDs4
                                  ? DpadWidget(
                                      size: dpadSize,
                                      onMaskChanged: (m) =>
                                          _client?.setDpadMask(m),
                                    )
                                  : _buildStickWithThumb(
                                      size: stickSize,
                                      isLeft: true,
                                    ),
                            ),
                            Positioned(
                              right: 12,
                              bottom: 10,
                              child: isDs4
                                  ? _buildStickWithThumb(
                                      size: stickSize,
                                      isLeft: true,
                                    )
                                  : DpadWidget(
                                      size: dpadSize,
                                      onMaskChanged: (m) =>
                                          _client?.setDpadMask(m),
                                    ),
                            ),
                          ],
                        ),
                      ),

                      // Centro
                      Expanded(
                        child: Column(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            if (isDs4) ...[
                              TactileButton(
                                width: (w * 0.24).clamp(130.0, 208.0),
                                height: (bodyH * 0.31).clamp(64.0, 108.0),
                                backgroundColor: PadColors.touchpad,
                                borderRadius: BorderRadius.circular(16),
                                semanticLabel: 'Panel táctil',
                                onChanged: (p) =>
                                    _setButton(ButtonMask.btnExtra, p),
                                child: Align(
                                  alignment: Alignment.bottomCenter,
                                  child: Container(
                                    margin: const EdgeInsets.only(bottom: 10),
                                    width: 36,
                                    height: 3,
                                    decoration: BoxDecoration(
                                      color: PadColors.accent,
                                      borderRadius: BorderRadius.circular(2),
                                    ),
                                  ),
                                ),
                              ),
                              const SizedBox(height: 12),
                            ],
                            Row(
                              mainAxisAlignment: MainAxisAlignment.center,
                              children: [
                                TactileButton(
                                  width: isDs4 ? 64 : 44,
                                  height: isDs4 ? 40 : 44,
                                  isCircle: !isDs4,
                                  borderRadius: BorderRadius.circular(20),
                                  semanticLabel: isDs4 ? 'Crear' : 'View',
                                  onChanged: (p) =>
                                      _setButton(ButtonMask.btnBack, p),
                                  child: isDs4
                                      ? const Text(
                                          'Crear',
                                          style: TextStyle(
                                            fontSize: 11,
                                            fontWeight: FontWeight.w600,
                                            color: PadColors.textHi,
                                          ),
                                        )
                                      : const PadIcon(
                                          type: PadIconType.xboxView,
                                          size: 18,
                                        ),
                                ),
                                const SizedBox(width: 10),
                                TactileButton(
                                  width: isDs4 ? 52 : 58,
                                  height: isDs4 ? 52 : 58,
                                  isCircle: true,
                                  accentBorderColor: PadColors.accent,
                                  accentBorderWidth: 2,
                                  glow: true,
                                  semanticLabel: isDs4 ? 'Botón PS' : 'Guía',
                                  onChanged: (p) =>
                                      _setButton(ButtonMask.btnGuide, p),
                                  child: const PadIcon(
                                    type: PadIconType.guideCircle,
                                    size: 26,
                                  ),
                                ),
                                const SizedBox(width: 10),
                                TactileButton(
                                  width: isDs4 ? 68 : 44,
                                  height: isDs4 ? 40 : 44,
                                  isCircle: !isDs4,
                                  borderRadius: BorderRadius.circular(20),
                                  semanticLabel: isDs4 ? 'Opciones' : 'Menú',
                                  onChanged: (p) =>
                                      _setButton(ButtonMask.btnStart, p),
                                  child: isDs4
                                      ? const Text(
                                          'Opciones',
                                          style: TextStyle(
                                            fontSize: 11,
                                            fontWeight: FontWeight.w600,
                                            color: PadColors.textHi,
                                          ),
                                        )
                                      : const PadIcon(
                                          type: PadIconType.xboxMenu,
                                          size: 18,
                                        ),
                                ),
                              ],
                            ),
                            SizedBox(height: isDs4 ? 12 : 28),
                            TactileButton(
                              width: 56,
                              height: 42,
                              borderRadius: BorderRadius.circular(21),
                              semanticLabel:
                                  isDs4 ? 'Micrófono' : 'Compartir captura',
                              onChanged: (p) =>
                                  _setButton(ButtonMask.btnExtra, p),
                              child: PadIcon(
                                type: isDs4
                                    ? PadIconType.mic
                                    : PadIconType.xboxShare,
                                size: 18,
                              ),
                            ),
                          ],
                        ),
                      ),

                      // Cluster derecho: diamante arriba-der, stick abajo-izq
                      SizedBox(
                        width: sideW,
                        child: Stack(
                          children: [
                            Positioned(
                              right: 16,
                              top: bodyH * 0.03,
                              child: _buildFaceDiamond(diamondSize, isDs4),
                            ),
                            Positioned(
                              left: 12,
                              bottom: 10,
                              child: _buildStickWithThumb(
                                size: stickSize,
                                isLeft: false,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}
