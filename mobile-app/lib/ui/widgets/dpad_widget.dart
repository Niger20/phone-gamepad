/// Cruceta 3×3 exacta de `diseno/Control para PC.html` con soporte multitáctil de 8 direcciones.
library;

import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../protocol/gamepad_packet.dart';
import '../theme.dart';
import 'tactile_button.dart';

class DpadWidget extends StatefulWidget {
  const DpadWidget({
    super.key,
    required this.size,
    required this.onMaskChanged,
  });

  final double size;
  final ValueChanged<int> onMaskChanged;

  @override
  State<DpadWidget> createState() => _DpadWidgetState();
}

class _DpadWidgetState extends State<DpadWidget> {
  int? _pointerId;
  int _mask = 0;

  void _setMask(int next) {
    if (next == _mask) return;
    setState(() => _mask = next);
    widget.onMaskChanged(next);
  }

  void _updateFromLocal(Offset localPos) {
    final half = widget.size / 2;
    final nx = (localPos.dx - half) / half;
    final ny = (localPos.dy - half) / half;
    if (math.sqrt(nx * nx + ny * ny) < 0.22) {
      _setMask(0);
      return;
    }

    final deg = math.atan2(-ny, nx) * 180.0 / math.pi;
    var next = 0;
    if (deg > 22.5 && deg < 157.5) next |= ButtonMask.dpadUp;
    if (deg < -22.5 && deg > -157.5) next |= ButtonMask.dpadDown;
    if (deg > -67.5 && deg < 67.5) next |= ButtonMask.dpadRight;
    if (deg > 112.5 || deg < -112.5) next |= ButtonMask.dpadLeft;
    _setMask(next);
  }

  void _release() {
    _pointerId = null;
    _setMask(0);
  }

  Widget _arm({
    required bool active,
    required BorderRadius radius,
    required double rotationTurns,
  }) {
    return Container(
      decoration: BoxDecoration(
        color: active ? PadColors.accentPress : PadColors.surface,
        borderRadius: radius,
        border: Border.all(
          color: active ? PadColors.accent : PadColors.border,
          width: active ? 2 : 1,
        ),
        boxShadow: active
            ? [
                BoxShadow(
                  color: PadColors.accent.withValues(alpha: 0.55),
                  blurRadius: 18,
                ),
              ]
            : null,
      ),
      alignment: Alignment.center,
      child: PadIcon(
        type: PadIconType.dpadArrow,
        size: widget.size * 0.13,
        color: PadColors.textHi,
        rotationTurns: rotationTurns,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final cell = widget.size / 3;
    final r = Radius.circular(widget.size * 0.09);

    return Listener(
      behavior: HitTestBehavior.opaque,
      onPointerDown: (e) {
        if (_pointerId != null) return;
        _pointerId = e.pointer;
        _updateFromLocal(e.localPosition);
      },
      onPointerMove: (e) {
        if (e.pointer != _pointerId) return;
        _updateFromLocal(e.localPosition);
      },
      onPointerUp: (e) {
        if (e.pointer == _pointerId) _release();
      },
      onPointerCancel: (e) {
        if (e.pointer == _pointerId) _release();
      },
      child: SizedBox(
        width: widget.size,
        height: widget.size,
        child: Stack(
          children: [
            Positioned(
              left: cell,
              top: 0,
              width: cell,
              height: cell,
              child: _arm(
                active: (_mask & ButtonMask.dpadUp) != 0,
                radius: BorderRadius.vertical(top: r),
                rotationTurns: 0,
              ),
            ),
            Positioned(
              left: 0,
              top: cell,
              width: cell,
              height: cell,
              child: _arm(
                active: (_mask & ButtonMask.dpadLeft) != 0,
                radius: BorderRadius.horizontal(left: r),
                rotationTurns: -0.25,
              ),
            ),
            Positioned(
              left: cell,
              top: cell,
              width: cell,
              height: cell,
              child: Container(
                decoration: BoxDecoration(
                  color: PadColors.surface,
                  border: Border.all(color: PadColors.border, width: 1),
                ),
                alignment: Alignment.center,
                child: Container(
                  width: 8,
                  height: 8,
                  decoration: const BoxDecoration(
                    color: PadColors.accent,
                    shape: BoxShape.circle,
                  ),
                ),
              ),
            ),
            Positioned(
              left: cell * 2,
              top: cell,
              width: cell,
              height: cell,
              child: _arm(
                active: (_mask & ButtonMask.dpadRight) != 0,
                radius: BorderRadius.horizontal(right: r),
                rotationTurns: 0.25,
              ),
            ),
            Positioned(
              left: cell,
              top: cell * 2,
              width: cell,
              height: cell,
              child: _arm(
                active: (_mask & ButtonMask.dpadDown) != 0,
                radius: BorderRadius.vertical(bottom: r),
                rotationTurns: 0.5,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
