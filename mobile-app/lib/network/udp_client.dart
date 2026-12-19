/// Cliente UDP de baja latencia (100 Hz), ping RTT y autodescubrimiento LAN.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import '../protocol/gamepad_packet.dart';

const int kDiscoveryPort = 5554;
const String kDiscoveryMagic = 'PHONE_GAMEPAD_DISCOVER';
const String kPingMagic = 'GPPING';
const String kPongMagic = 'GPPONG';

class DiscoveredSlot {
  const DiscoveredSlot({
    required this.slotId,
    required this.udpPort,
    required this.profile,
    required this.connected,
  });

  final int slotId;
  final int udpPort;
  final GamepadProfile profile;
  final bool connected;

  factory DiscoveredSlot.fromJson(Map<String, dynamic> json) {
    return DiscoveredSlot(
      slotId: (json['slot_id'] as num?)?.toInt() ?? 1,
      udpPort: (json['udp_port'] as num?)?.toInt() ?? 5555,
      profile: GamepadProfile.fromSlug(json['profile'] as String?),
      connected: json['connected'] as bool? ?? false,
    );
  }
}

class DiscoveredServer {
  const DiscoveredServer({
    required this.host,
    required this.hostname,
    required this.webPort,
    required this.slots,
  });

  final String host;
  final String hostname;
  final int webPort;
  final List<DiscoveredSlot> slots;
}

class UdpGamepadClient {
  UdpGamepadClient({
    required this.target,
    this.sendHz = 100,
    this.onRttChanged,
  }) : _currentProfile = target.profile;

  final ConnectionTarget target;
  final int sendHz;
  final void Function(int? rttMs)? onRttChanged;

  RawDatagramSocket? _socket;
  InternetAddress? _remoteAddress;
  Timer? _sendTimer;
  Timer? _pingTimer;
  StreamSubscription<RawSocketEvent>? _sub;

  GamepadProfile _currentProfile;
  int _buttons = 0;
  int _lx = 0;
  int _ly = 0;
  int _rx = 0;
  int _ry = 0;
  int _lt = 0;
  int _rt = 0;
  int _seq = 0;
  int? _lastRttMs;
  bool _connected = false;
  bool _disposed = false;

  bool get isConnected => _connected;
  int? get lastRttMs => _lastRttMs;
  GamepadProfile get profile => _currentProfile;

  Future<void> start() async {
    if (_connected || _disposed) return;

    final lookup = await InternetAddress.lookup(
      target.host,
      type: InternetAddressType.IPv4,
    );
    if (lookup.isEmpty) {
      throw SocketException('No se pudo resolver ${target.host}');
    }
    _remoteAddress = lookup.first;

    final socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
    _socket = socket;
    _sub = socket.listen(_handleSocketEvent);
    _connected = true;
    _seq = 0;

    final intervalMs = (1000 / sendHz).round().clamp(5, 50);
    sendNow();
    _sendTimer = Timer.periodic(
      Duration(milliseconds: intervalMs),
      (_) => sendNow(),
    );
    _sendPing();
    _pingTimer = Timer.periodic(
      const Duration(seconds: 1),
      (_) => _sendPing(),
    );
  }

  void _handleSocketEvent(RawSocketEvent event) {
    if (event != RawSocketEvent.read || _socket == null) return;
    final datagram = _socket!.receive();
    if (datagram == null) return;

    final data = datagram.data;
    final pongPrefix = ascii.encode(kPongMagic);
    if (data.length == pongPrefix.length + 8) {
      var matches = true;
      for (var i = 0; i < pongPrefix.length; i++) {
        if (data[i] != pongPrefix[i]) {
          matches = false;
          break;
        }
      }
      if (matches) {
        final bd = ByteData.sublistView(data, pongPrefix.length);
        final sentMicros = bd.getInt64(0, Endian.little);
        final nowMicros = DateTime.now().microsecondsSinceEpoch;
        final rttMs = ((nowMicros - sentMicros) / 1000.0).round().clamp(0, 9999);
        _lastRttMs = rttMs;
        onRttChanged?.call(rttMs);
      }
    }
  }

  void _sendPing() {
    final socket = _socket;
    final remote = _remoteAddress;
    if (socket == null || remote == null) return;

    final prefix = ascii.encode(kPingMagic);
    final payload = Uint8List(prefix.length + 8);
    payload.setRange(0, prefix.length, prefix);
    final bd = ByteData.sublistView(payload, prefix.length);
    bd.setInt64(0, DateTime.now().microsecondsSinceEpoch, Endian.little);
    socket.send(payload, remote, target.udpPort);
  }

  void setProfile(GamepadProfile profile) {
    _currentProfile = profile;
    sendNow();
  }

  void setButton(int mask, bool pressed) {
    final next = pressed ? (_buttons | mask) : (_buttons & ~mask);
    if (next == _buttons) return;
    _buttons = next;
    sendNow();
  }

  void setDpadMask(int mask) {
    final next = (_buttons & ~ButtonMask.dpadAll) | (mask & ButtonMask.dpadAll);
    if (next == _buttons) return;
    _buttons = next;
    sendNow();
  }

  void setTrigger({required bool isLeft, required int value}) {
    final clamped = clampInt(value, 0, 255);
    if (isLeft) {
      if (_lt == clamped) return;
      _lt = clamped;
    } else {
      if (_rt == clamped) return;
      _rt = clamped;
    }
    sendNow();
  }

  void setLeftStick(double normX, double normY) {
    _lx = axisNormToInt16(normX);
    _ly = axisNormToInt16(normY);
  }

  void setRightStick(double normX, double normY) {
    _rx = axisNormToInt16(normX);
    _ry = axisNormToInt16(normY);
  }

  void resetInputs({bool sendPacket = true}) {
    _buttons = 0;
    _lx = 0;
    _ly = 0;
    _rx = 0;
    _ry = 0;
    _lt = 0;
    _rt = 0;
    if (sendPacket) {
      sendNow();
    }
  }

  void sendNow() {
    final socket = _socket;
    final remote = _remoteAddress;
    if (socket == null || remote == null) return;

    _seq = (_seq + 1) & 0xFF;
    final pkt = GamepadState(
      profile: _currentProfile,
      buttons: _buttons,
      lx: _lx,
      ly: _ly,
      rx: _rx,
      ry: _ry,
      lt: _lt,
      rt: _rt,
      seq: _seq,
    ).encode();
    socket.send(pkt, remote, target.udpPort);
  }

  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    _sendTimer?.cancel();
    _pingTimer?.cancel();
    try {
      resetInputs(sendPacket: true);
    } catch (_) {}
    await _sub?.cancel();
    _socket?.close();
    _socket = null;
    _connected = false;
  }

  /// Descubre servidores en la red local por broadcast UDP (sin IPs fijas).
  static Future<List<DiscoveredServer>> discoverServers({
    int port = kDiscoveryPort,
    Duration timeout = const Duration(milliseconds: 1800),
  }) async {
    final found = <String, DiscoveredServer>{};
    final socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
    socket.broadcastEnabled = true;

    final sub = socket.listen((event) {
      if (event != RawSocketEvent.read) return;
      final datagram = socket.receive();
      if (datagram == null) return;
      try {
        final raw = utf8.decode(datagram.data);
        final json = jsonDecode(raw) as Map<String, dynamic>;
        final host = datagram.address.address;
        final rawSlots = (json['slots'] as List<dynamic>?) ?? const [];
        final slots = rawSlots
            .whereType<Map<String, dynamic>>()
            .map(DiscoveredSlot.fromJson)
            .toList(growable: false);
        found[host] = DiscoveredServer(
          host: host,
          hostname: (json['hostname'] as String?) ?? host,
          webPort: (json['web_port'] as num?)?.toInt() ?? 8080,
          slots: slots,
        );
      } catch (_) {
        // Ignorar respuestas UDP ajenas
      }
    });

    try {
      final probe = utf8.encode(kDiscoveryMagic);
      socket.send(probe, InternetAddress('255.255.255.255'), port);
      await Future<void>.delayed(timeout);
    } finally {
      await sub.cancel();
      socket.close();
    }

    return found.values.toList(growable: false);
  }
}
