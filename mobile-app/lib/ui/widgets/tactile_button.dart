/// Botones multitáctiles e íconos vectoriales exactos de `Control para PC.html`.
library;

import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../theme.dart';

class TactileButton extends StatefulWidget {
  const TactileButton({
    super.key,
    required this.onChanged,
    required this.child,
    this.width,
    this.height,
    this.borderRadius,
    this.isCircle = false,
    this.isPrimary = false,
    this.borderTopAccent = false,
    this.accentBorderWidth = 1.0,
    this.accentBorderColor,
    this.backgroundColor,
    this.glow = false,
    this.semanticLabel,
  });

  final ValueChanged<bool> onChanged;
  final Widget child;
  final double? width;
  final double? height;
  final BorderRadius? borderRadius;
  final bool isCircle;
  final bool isPrimary;
  final bool borderTopAccent;
  final double accentBorderWidth;
  final Color? accentBorderColor;
  final Color? backgroundColor;
  final bool glow;
  final String? semanticLabel;

  @override
  State<TactileButton> createState() => _TactileButtonState();
}

class _TactileButtonState extends State<TactileButton> {
  final Set<int> _activePointers = <int>{};

  bool get _pressed => _activePointers.isNotEmpty;

  void _press(int pointer) {
    final wasPressed = _pressed;
    _activePointers.add(pointer);
    if (!wasPressed) {
      setState(() {});
      widget.onChanged(true);
    }
  }

  void _release(int pointer) {
    if (!_activePointers.remove(pointer)) return;
    if (!_pressed) {
      setState(() {});
      widget.onChanged(false);
    }
  }

  @override
  void dispose() {
    if (_pressed) {
      widget.onChanged(false);
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final bg = _pressed
        ? PadColors.accentPress
        : (widget.isPrimary
            ? PadColors.accent
            : (widget.backgroundColor ?? PadColors.surface));

    final borderColor = _pressed
        ? PadColors.accent
        : (widget.isPrimary
            ? PadColors.accentHi
            : (widget.accentBorderColor ?? PadColors.border));

    final Border border = Border.all(
      color: borderColor,
      width: _pressed ? 2 : widget.accentBorderWidth,
    );

    final shadows = <BoxShadow>[
      if (_pressed)
        BoxShadow(
          color: PadColors.accent.withValues(alpha: 0.55),
          blurRadius: 22,
          spreadRadius: 1,
        )
      else if (widget.isPrimary || widget.glow)
        BoxShadow(
          color: PadColors.accent.withValues(alpha: widget.isPrimary ? 0.45 : 0.40),
          blurRadius: 22,
        ),
    ];

    final radius = widget.borderRadius ?? BorderRadius.circular(14);
    final Widget content = widget.borderTopAccent && !_pressed
        ? ClipRRect(
            borderRadius: radius,
            child: Stack(
              fit: StackFit.expand,
              children: [
                Center(child: widget.child),
                const Positioned(
                  top: 0,
                  left: 0,
                  right: 0,
                  height: 3,
                  child: ColoredBox(color: PadColors.accent),
                ),
              ],
            ),
          )
        : Center(child: widget.child);

    return Semantics(
      button: true,
      label: widget.semanticLabel,
      child: Listener(
        behavior: HitTestBehavior.opaque,
        onPointerDown: (e) => _press(e.pointer),
        onPointerUp: (e) => _release(e.pointer),
        onPointerCancel: (e) => _release(e.pointer),
        child: AnimatedScale(
          scale: _pressed ? 0.95 : 1.0,
          duration: const Duration(milliseconds: 60),
          child: Container(
            width: widget.width,
            height: widget.height,
            decoration: BoxDecoration(
              color: bg,
              shape: widget.isCircle ? BoxShape.circle : BoxShape.rectangle,
              borderRadius: widget.isCircle ? null : radius,
              border: border,
              boxShadow: shadows,
            ),
            child: content,
          ),
        ),
      ),
    );
  }
}

/// Iconos vectoriales exactos extraídos de los SVG de `diseno/Control para PC.html`.
enum PadIconType {
  dpadArrow,
  psTriangle,
  psSquare,
  psCircle,
  psCross,
  xboxView,
  xboxMenu,
  xboxShare,
  guideCircle,
  mic,
}

class PadIcon extends StatelessWidget {
  const PadIcon({
    super.key,
    required this.type,
    this.size = 20,
    this.color = PadColors.textHi,
    this.rotationTurns = 0,
  });

  final PadIconType type;
  final double size;
  final Color color;
  final double rotationTurns;

  @override
  Widget build(BuildContext context) {
    final paint = CustomPaint(
      size: Size.square(size),
      painter: _PadIconPainter(type: type, color: color),
    );
    if (rotationTurns == 0) return paint;
    return Transform.rotate(
      angle: rotationTurns * 2 * math.pi,
      child: paint,
    );
  }
}

class _PadIconPainter extends CustomPainter {
  const _PadIconPainter({required this.type, required this.color});

  final PadIconType type;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;

    final fill = Paint()
      ..color = color
      ..style = PaintingStyle.fill;

    Paint stroke(double width, {StrokeCap cap = StrokeCap.round}) => Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = width
      ..strokeCap = cap
      ..strokeJoin = StrokeJoin.round;

    switch (type) {
      case PadIconType.dpadArrow:
        final p = Path()
          ..moveTo(w * 0.5, h * 0.1875)
          ..lineTo(w * 0.8125, h * 0.6875)
          ..lineTo(w * 0.1875, h * 0.6875)
          ..close();
        canvas.drawPath(p, fill);

      case PadIconType.psTriangle:
        final p = Path()
          ..moveTo(w * 0.5, h * 0.166)
          ..lineTo(w * 0.833, h * 0.75)
          ..lineTo(w * 0.166, h * 0.75)
          ..close();
        canvas.drawPath(p, stroke(w * 0.10));

      case PadIconType.psSquare:
        final rect = RRect.fromRectAndRadius(
          Rect.fromLTWH(w * 0.1875, h * 0.1875, w * 0.625, h * 0.625),
          Radius.circular(w * 0.0625),
        );
        canvas.drawRRect(rect, stroke(w * 0.10));

      case PadIconType.psCircle:
        canvas.drawCircle(Offset(w * 0.5, h * 0.5), w * 0.3125, stroke(w * 0.10));

      case PadIconType.psCross:
        final s = stroke(w * 0.12);
        canvas.drawLine(Offset(w * 0.23, h * 0.23), Offset(w * 0.77, h * 0.77), s);
        canvas.drawLine(Offset(w * 0.77, h * 0.23), Offset(w * 0.23, h * 0.77), s);

      case PadIconType.xboxView:
        final s = stroke(w * 0.09);
        final r1 = RRect.fromRectAndRadius(
          Rect.fromLTWH(w * 0.11, h * 0.28, w * 0.5, h * 0.5),
          Radius.circular(w * 0.08),
        );
        canvas.drawRRect(r1, s);
        final p = Path()
          ..moveTo(w * 0.33, h * 0.28)
          ..lineTo(w * 0.33, h * 0.19)
          ..quadraticBezierTo(w * 0.33, h * 0.11, w * 0.42, h * 0.11)
          ..lineTo(w * 0.81, h * 0.11)
          ..quadraticBezierTo(w * 0.89, h * 0.11, w * 0.89, h * 0.19)
          ..lineTo(w * 0.89, h * 0.58)
          ..quadraticBezierTo(w * 0.89, h * 0.67, w * 0.81, h * 0.67)
          ..lineTo(w * 0.61, h * 0.67);
        canvas.drawPath(p, s);

      case PadIconType.xboxMenu:
        final s = stroke(w * 0.10);
        canvas.drawLine(Offset(w * 0.17, h * 0.28), Offset(w * 0.83, h * 0.28), s);
        canvas.drawLine(Offset(w * 0.17, h * 0.50), Offset(w * 0.83, h * 0.50), s);
        canvas.drawLine(Offset(w * 0.17, h * 0.72), Offset(w * 0.83, h * 0.72), s);

      case PadIconType.xboxShare:
        final s = stroke(w * 0.09);
        canvas.drawLine(Offset(w * 0.5, h * 0.67), Offset(w * 0.5, h * 0.14), s);
        final arrow = Path()
          ..moveTo(w * 0.31, h * 0.33)
          ..lineTo(w * 0.5, h * 0.14)
          ..lineTo(w * 0.69, h * 0.33);
        canvas.drawPath(arrow, s);
        final tray = Path()
          ..moveTo(w * 0.17, h * 0.56)
          ..lineTo(w * 0.17, h * 0.81)
          ..quadraticBezierTo(w * 0.17, h * 0.89, w * 0.25, h * 0.89)
          ..lineTo(w * 0.75, h * 0.89)
          ..quadraticBezierTo(w * 0.83, h * 0.89, w * 0.83, h * 0.81)
          ..lineTo(w * 0.83, h * 0.56);
        canvas.drawPath(tray, s);

      case PadIconType.guideCircle:
        canvas.drawCircle(Offset(w * 0.5, h * 0.5), w * 0.35, stroke(w * 0.08));
        final dot = Paint()
          ..color = PadColors.accent
          ..style = PaintingStyle.fill;
        canvas.drawCircle(Offset(w * 0.5, h * 0.5), w * 0.10, dot);

      case PadIconType.mic:
        final s = stroke(w * 0.09);
        final capsule = RRect.fromRectAndRadius(
          Rect.fromLTWH(w * 0.36, h * 0.08, w * 0.28, h * 0.50),
          Radius.circular(w * 0.14),
        );
        canvas.drawRRect(capsule, s);
        final arc = Rect.fromCircle(center: Offset(w * 0.5, h * 0.47), radius: w * 0.30);
        canvas.drawArc(arc, 0, math.pi, false, s);
        canvas.drawLine(Offset(w * 0.5, h * 0.77), Offset(w * 0.5, h * 0.92), s);
    }
  }

  @override
  bool shouldRepaint(covariant _PadIconPainter oldDelegate) {
    return oldDelegate.type != type || oldDelegate.color != color;
  }
}
