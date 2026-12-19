/// Tokens visuales exactos de `diseno/Control para PC.html`.
library;

import 'package:flutter/material.dart';

abstract final class PadColors {
  static const Color bg = Color(0xFF000000);
  static const Color surface = Color(0xFF0D1017);
  static const Color surfacePill = Color(0xFF0B0E14);
  static const Color well = Color(0xFF06070A);
  static const Color knob = Color(0xFF0F131B);
  static const Color touchpad = Color(0xFF07080B);
  static const Color border = Color(0xFF1D2535);
  static const Color accent = Color(0xFF2D7BFF);
  static const Color accentHi = Color(0xFF5A9BFF);
  static const Color accentPress = Color(0xFF12306B);
  static const Color text = Color(0xFFD5DEEF);
  static const Color textHi = Color(0xFFCFE0FF);
  static const Color textMuted = Color(0xFF9AA6BD);
  static const Color danger = Color(0xFFF87171);
}

ThemeData buildPadTheme() {
  return ThemeData(
    brightness: Brightness.dark,
    scaffoldBackgroundColor: PadColors.bg,
    colorScheme: const ColorScheme.dark(
      primary: PadColors.accent,
      surface: PadColors.surface,
      error: PadColors.danger,
    ),
    useMaterial3: true,
  );
}
