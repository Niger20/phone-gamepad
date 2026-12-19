import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phone_gamepad_app/protocol/gamepad_packet.dart';
import 'package:phone_gamepad_app/ui/gamepad_screen.dart';
import 'package:phone_gamepad_app/ui/theme.dart';

void main() {
  group('GamepadState protocol (16 bytes)', () {
    test('encodes exact little-endian layout and round-trips', () {
      const state = GamepadState(
        profile: GamepadProfile.ds4,
        buttons: ButtonMask.btnSouth | ButtonMask.btnRb | ButtonMask.dpadUp,
        lx: -32768,
        ly: 32767,
        rx: 12345,
        ry: -23456,
        lt: 120,
        rt: 255,
        seq: 254,
      );

      final bytes = state.encode();
      expect(bytes.length, 16);
      // 0x4750 ("GP") en little-endian -> [0x50, 0x47]
      expect(bytes[0], 0x50);
      expect(bytes[1], 0x47);
      expect(bytes[2], 1); // DS4
      expect(bytes[13], 120);
      expect(bytes[14], 255);
      expect(bytes[15], 254);

      final decoded = GamepadState.decode(bytes);
      expect(decoded.profile, GamepadProfile.ds4);
      expect(decoded.buttons, state.buttons);
      expect(decoded.lx, -32768);
      expect(decoded.ly, 32767);
      expect(decoded.rx, 12345);
      expect(decoded.ry, -23456);
      expect(decoded.lt, 120);
      expect(decoded.rt, 255);
      expect(decoded.seq, 254);
    });

    test('rejects invalid length or magic', () {
      expect(() => GamepadState.decode(Uint8List(15)), throwsFormatException);
      expect(() => GamepadState.decode(Uint8List(16)), throwsFormatException);
    });

    test('parses multi-slot QR URLs', () {
      final parsed = ConnectionTarget.fromQrString(
        'http://192.0.2.10:8080/?slot=3&udp=5557&profile=ds4',
      );
      expect(parsed, isNotNull);
      expect(parsed!.host, '192.0.2.10');
      expect(parsed.slotId, 3);
      expect(parsed.udpPort, 5557);
      expect(parsed.profile, GamepadProfile.ds4);
    });
  });

  group('GamepadScreen UI', () {
    testWidgets('renders Xbox horizontal layout without overflow',
        (tester) async {
      tester.view.physicalSize = const Size(844, 390);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        MaterialApp(
          theme: buildPadTheme(),
          home: const GamepadScreen(
            target: ConnectionTarget(
              host: '127.0.0.1',
              udpPort: 5555,
              slotId: 1,
              profile: GamepadProfile.xbox360,
            ),
            autoConnect: false,
          ),
        ),
      );
      await tester.pump();
      expect(find.text('LT'), findsOneWidget);
      expect(find.text('RT'), findsOneWidget);
      expect(find.text('A'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('renders PlayStation horizontal layout without overflow',
        (tester) async {
      tester.view.physicalSize = const Size(844, 390);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        MaterialApp(
          theme: buildPadTheme(),
          home: const GamepadScreen(
            target: ConnectionTarget(
              host: '127.0.0.1',
              udpPort: 5556,
              slotId: 2,
              profile: GamepadProfile.ds4,
            ),
            autoConnect: false,
          ),
        ),
      );
      await tester.pump();
      expect(find.text('L2'), findsOneWidget);
      expect(find.text('Crear'), findsOneWidget);
      expect(find.text('Opciones'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });
}
