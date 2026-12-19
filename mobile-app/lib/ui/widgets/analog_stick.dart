/// Joystick analógico multitáctil con zona muerta circular y retorno suave.
library;

import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../theme.dart';

class AnalogStick extends StatefulWidget {
  const AnalogStick({
    super.key,
    required this.size,
    required this.onChanged,
    this.deadzone = 0.10,
  });

  final double size;
  final void Function(double normX, double normY) onChanged;
  final double deadzone;

  @override
  State<AnalogStick> createState() => _AnalogStickState();
}

class _AnalogStickState extends State<AnalogStick>
    with SingleTickerProviderStateMixin {
  int? _pointerId;
  Offset _visualOffset = Offset.zero;
  late final AnimationController _returnController;
  Offset _returnFrom = Offset.zero;

  double get _maxRadius => widget.size * 0.28;

  @override
  void initState() {
    super.initState();
    _returnController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 90),
    )..addListener(() {
        final t = Curves.easeOut.transform(_returnController.value);
        setState(() {
          _visualOffset = Offset.lerp(_returnFrom, Offset.zero, t) ?? Offset.zero;
        });
      });
  }

  @override
  void dispose() {
    _returnController.dispose();
    super.dispose();
  }

  void _updateFromLocal(Offset localPos) {
    final center = Offset(widget.size / 2, widget.size / 2);
    final delta = localPos - center;
    final rawX = delta.dx / _maxRadius;
    final rawY = delta.dy / _maxRadius;
    final mag = math.sqrt(rawX * rawX + rawY * rawY);
    final clampedMag = mag > 1.0 ? 1.0 : mag;

    final visual = mag > 0
        ? Offset((rawX / mag) * clampedMag * _maxRadius,
            (rawY / mag) * clampedMag * _maxRadius)
        : Offset.zero;

    setState(() {
      _visualOffset = visual;
    });

    if (mag <= widget.deadzone) {
      widget.onChanged(0, 0);
      return;
    }

    final scaled = (clampedMag - widget.deadzone) / (1.0 - widget.deadzone);
    final fx = (rawX / mag) * scaled;
    final fy = (rawY / mag) * scaled;
    // protocol/spec.md: +X derecha, +Y arriba (en pantalla +Y es abajo)
    widget.onChanged(fx, -fy);
  }

  void _release() {
    _pointerId = null;
    widget.onChanged(0, 0);
    _returnFrom = _visualOffset;
    _returnController.forward(from: 0);
  }

  @override
  Widget build(BuildContext context) {
    final knobSize = widget.size * 0.60;
    final active = _pointerId != null;

    return Listener(
      behavior: HitTestBehavior.opaque,
      onPointerDown: (e) {
        if (_pointerId != null) return;
        _returnController.stop();
        _pointerId = e.pointer;
        _updateFromLocal(e.localPosition);
      },
      onPointerMove: (e) {
        if (e.pointer != _pointerId) return;
        _updateFromLocal(e.localPosition);
      },
      onPointerUp: (e) {
        if (e.pointer != _pointerId) return;
        _release();
      },
      onPointerCancel: (e) {
        if (e.pointer != _pointerId) return;
        _release();
      },
      child: Container(
        width: widget.size,
        height: widget.size,
        decoration: BoxDecoration(
          color: PadColors.well,
          shape: BoxShape.circle,
          border: Border.all(
            color: active ? PadColors.accent : PadColors.border,
            width: 1,
          ),
        ),
        child: Center(
          child: Transform.translate(
            offset: _visualOffset,
            child: Container(
              width: knobSize,
              height: knobSize,
              decoration: BoxDecoration(
                color: active ? PadColors.accentPress : PadColors.knob,
                shape: BoxShape.circle,
                border: Border.all(color: PadColors.accent, width: 3),
                boxShadow: [
                  BoxShadow(
                    color: PadColors.accent.withValues(alpha: active ? 0.65 : 0.35),
                    blurRadius: active ? 28 : 24,
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
