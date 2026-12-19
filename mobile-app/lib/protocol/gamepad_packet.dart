/// Protocolo binario de `phone-gamepad` sincronizado con `protocol/spec.md`.
///
/// Paquete Teléfono -> PC: 16 bytes, Little-Endian, struct `<HBHhhhhBBB`:
///   0..1  uint16  magic    = 0x4750 ("GP")
///   2     uint8   profile  = 0 (Xbox 360) | 1 (DualShock 4)
///   3..4  uint16  buttons  = máscara de 16 bits
///   5..6  int16   lx       (-32768..32767)
///   7..8  int16   ly       (-32768..32767, +Y arriba)
///   9..10 int16   rx       (-32768..32767)
///   11..12 int16  ry       (-32768..32767, +Y arriba)
///   13    uint8   lt       (0..255)
///   14    uint8   rt       (0..255)
///   15    uint8   seq      (0..255 cíclico)
library;

import 'dart:typed_data';

const int kPacketSize = 16;
const int kPacketMagic = 0x4750;
const int kRumbleSize = 4;
const int kRumbleMagic = 0x524D;

enum GamepadProfile {
  xbox360(0, 'xbox', 'Xbox 360'),
  ds4(1, 'ds4', 'DualShock 4');

  const GamepadProfile(this.id, this.slug, this.label);

  final int id;
  final String slug;
  final String label;

  static GamepadProfile fromId(int id) {
    return id == 1 ? GamepadProfile.ds4 : GamepadProfile.xbox360;
  }

  static GamepadProfile fromSlug(String? slug) {
    final normalized = (slug ?? '').trim().toLowerCase();
    if (normalized == 'ds4' ||
        normalized == 'ps' ||
        normalized == 'ps4' ||
        normalized == 'playstation' ||
        normalized == '1') {
      return GamepadProfile.ds4;
    }
    return GamepadProfile.xbox360;
  }
}

/// Máscara canónica de 16 bits idéntica a `protocol/spec.md`.
abstract final class ButtonMask {
  static const int btnSouth = 0x0001; // Xbox A / DS4 Cross
  static const int btnEast = 0x0002; // Xbox B / DS4 Circle
  static const int btnWest = 0x0004; // Xbox X / DS4 Square
  static const int btnNorth = 0x0008; // Xbox Y / DS4 Triangle
  static const int btnLb = 0x0010; // LB / L1
  static const int btnRb = 0x0020; // RB / R1
  static const int btnBack = 0x0040; // View / Share / Crear
  static const int btnStart = 0x0080; // Menú / Opciones
  static const int btnL3 = 0x0100; // L3
  static const int btnR3 = 0x0200; // R3
  static const int btnGuide = 0x0400; // Guide / PS
  static const int dpadUp = 0x0800;
  static const int dpadDown = 0x1000;
  static const int dpadLeft = 0x2000;
  static const int dpadRight = 0x4000;
  static const int btnExtra = 0x8000; // Compartir Xbox / Touchpad DS4

  static const int dpadAll = dpadUp | dpadDown | dpadLeft | dpadRight;
}

int clampInt(int value, int min, int max) {
  if (value < min) return min;
  if (value > max) return max;
  return value;
}

int axisNormToInt16(double norm) {
  final clamped = norm.clamp(-1.0, 1.0);
  if (clamped >= 0) {
    return (clamped * 32767.0).round();
  }
  return (clamped * 32768.0).round();
}

class GamepadState {
  const GamepadState({
    this.profile = GamepadProfile.xbox360,
    this.buttons = 0,
    this.lx = 0,
    this.ly = 0,
    this.rx = 0,
    this.ry = 0,
    this.lt = 0,
    this.rt = 0,
    this.seq = 0,
  });

  final GamepadProfile profile;
  final int buttons;
  final int lx;
  final int ly;
  final int rx;
  final int ry;
  final int lt;
  final int rt;
  final int seq;

  Uint8List encode() {
    final data = ByteData(kPacketSize);
    data.setUint16(0, kPacketMagic, Endian.little);
    data.setUint8(2, profile.id);
    data.setUint16(3, buttons & 0xFFFF, Endian.little);
    data.setInt16(5, clampInt(lx, -32768, 32767), Endian.little);
    data.setInt16(7, clampInt(ly, -32768, 32767), Endian.little);
    data.setInt16(9, clampInt(rx, -32768, 32767), Endian.little);
    data.setInt16(11, clampInt(ry, -32768, 32767), Endian.little);
    data.setUint8(13, clampInt(lt, 0, 255));
    data.setUint8(14, clampInt(rt, 0, 255));
    data.setUint8(15, seq & 0xFF);
    return data.buffer.asUint8List();
  }

  static GamepadState decode(Uint8List bytes) {
    if (bytes.length != kPacketSize) {
      throw FormatException(
        'Se esperaban $kPacketSize bytes, se recibieron ${bytes.length}.',
      );
    }
    final data = ByteData.sublistView(bytes);
    final magic = data.getUint16(0, Endian.little);
    if (magic != kPacketMagic) {
      throw FormatException(
        'Magic inválido: 0x${magic.toRadixString(16).toUpperCase()}.',
      );
    }
    final profileRaw = data.getUint8(2);
    if (profileRaw != 0 && profileRaw != 1) {
      throw FormatException('Perfil inválido: $profileRaw.');
    }
    return GamepadState(
      profile: GamepadProfile.fromId(profileRaw),
      buttons: data.getUint16(3, Endian.little),
      lx: data.getInt16(5, Endian.little),
      ly: data.getInt16(7, Endian.little),
      rx: data.getInt16(9, Endian.little),
      ry: data.getInt16(11, Endian.little),
      lt: data.getUint8(13),
      rt: data.getUint8(14),
      seq: data.getUint8(15),
    );
  }
}

/// Datos de conexión extraídos de un código QR del Panel Host o entrada manual.
class ConnectionTarget {
  const ConnectionTarget({
    required this.host,
    required this.udpPort,
    this.slotId = 1,
    this.profile = GamepadProfile.xbox360,
  });

  final String host;
  final int udpPort;
  final int slotId;
  final GamepadProfile profile;

  /// Parsea una URL QR como `http://HOST:8080/?slot=2&udp=5556&profile=ds4`
  /// o una cadena simple `HOST:PORT` / `HOST`.
  static ConnectionTarget? fromQrString(String raw) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty) return null;

    if (trimmed.startsWith('http://') ||
        trimmed.startsWith('https://') ||
        trimmed.startsWith('gamepad://')) {
      final uri = Uri.tryParse(trimmed);
      if (uri == null || uri.host.isEmpty) return null;
      final slot = int.tryParse(uri.queryParameters['slot'] ?? '1') ?? 1;
      final defaultUdp = 5555 + (slot > 0 ? slot - 1 : 0);
      final udp = int.tryParse(uri.queryParameters['udp'] ?? '') ?? defaultUdp;
      final profile = GamepadProfile.fromSlug(uri.queryParameters['profile']);
      return ConnectionTarget(
        host: uri.host,
        udpPort: udp,
        slotId: slot,
        profile: profile,
      );
    }

    final parts = trimmed.split(':');
    final host = parts[0].trim();
    if (host.isEmpty) return null;
    final port = parts.length > 1 ? (int.tryParse(parts[1]) ?? 5555) : 5555;
    final slot = port >= 5555 && port <= 5564 ? port - 5554 : 1;
    return ConnectionTarget(host: host, udpPort: port, slotId: slot);
  }
}
