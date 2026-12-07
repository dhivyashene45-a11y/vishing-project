import 'dart:async';
import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:web_socket_channel/io.dart';
import 'package:web_socket_channel/status.dart' as ws_status;
import 'package:web_socket_channel/web_socket_channel.dart';

/// Real-time streaming to ws://<server>/ws/detect/<sessionId>?sample_rate=16000&dtype=int16
/// Server messages (JSON): buffering | update | alert | summary | error
class WebSocketService {
  WebSocketChannel? _channel;
  final String sessionId;
  final int sampleRate;

  /// 'speaker' (SIM calls) or 'voip' (in-app calls; needs [token]).
  final String channel;
  final String? token;
  final StreamController<Map<String, dynamic>> _messageController =
      StreamController<Map<String, dynamic>>.broadcast();
  Timer? _reconnectTimer;
  int _reconnectAttempts = 0;
  bool _isConnected = false;
  bool _closedByUser = false;

  WebSocketService(this.sessionId,
      {this.sampleRate = 16000, this.channel = 'speaker', this.token});

  Stream<Map<String, dynamic>> get messages => _messageController.stream;
  bool get isConnected => _isConnected;

  /// serverHost example: '10.247.130.216:8000'
  void connect(String serverHost) {
    _closedByUser = false;
    try {
      // 'host:port', 'http://host:port' and 'https://host' all work.
      final base = serverHost.startsWith('http')
          ? serverHost.replaceFirst('http', 'ws')
          : 'ws://$serverHost';
      _channel = IOWebSocketChannel.connect(
        Uri.parse('$base/ws/detect/$sessionId'
            '?sample_rate=$sampleRate&dtype=int16&channel=$channel'),
        headers: {if (token != null) 'Authorization': 'Bearer $token'},
      );
      _isConnected = true;

      _channel!.stream.listen(
        (message) {
          _reconnectAttempts = 0;
          try {
            final decoded = message is String ? jsonDecode(message) : message;
            if (decoded is Map && !_messageController.isClosed) {
              _messageController.add(Map<String, dynamic>.from(decoded));
            }
          } catch (e) {
            if (kDebugMode) {
              debugPrint('Error parsing WebSocket message: $e');
            }
          }
        },
        onError: (error) {
          debugPrint('[VS] detect socket error: $error');
          _isConnected = false;
          _attemptReconnect(serverHost);
        },
        onDone: () {
          _isConnected = false;
          // 1013 = try again later (the server's database quota is used up): say so, do not retry
          if (!_closedByUser && _channel?.closeCode == 1013) {
            if (!_messageController.isClosed) {
              _messageController.add({
                'type': 'error',
                'message': _channel?.closeReason ?? 'Server busy, try again later',
              });
            }
            return;
          }
          if (!_closedByUser) {
            debugPrint('[VS] detect socket closed by the server or network: '
                'code=${_channel?.closeCode} reason=${_channel?.closeReason}; '
                'reconnect attempt ${_reconnectAttempts + 1}');
            _attemptReconnect(serverHost);
          }
        },
      );
    } catch (e) {
      if (kDebugMode) {
        debugPrint('Failed to connect WebSocket: $e');
      }
      _isConnected = false;
      _attemptReconnect(serverHost);
    }
  }

  /// audioChunk = raw 16-bit little-endian mono PCM at [sampleRate]
  void sendAudio(Uint8List audioChunk) {
    if (_channel != null && _isConnected) {
      _channel!.sink.add(audioChunk);
    }
  }

  /// A JSON control message, e.g. Agora network stats.
  void sendText(String text) {
    if (_channel != null && _isConnected) {
      _channel!.sink.add(text);
    }
  }

  /// Ask the server for a call summary (risk timeline, peak risk) before closing.
  void endCall() {
    if (_channel != null && _isConnected) {
      _channel!.sink.add('end');
    }
  }

  /// Ends the session with a proper close frame: code 1000 (normal closure) and [reason].
  /// Waits up to [timeout] for the server's reply, so the close is sent before the call's
  /// audio engine is released. Without a close frame the server sees code 1006 (abnormal).
  Future<void> disconnect(
      {String reason = 'call ended',
      Duration timeout = const Duration(seconds: 2)}) async {
    _closedByUser = true;
    _reconnectTimer?.cancel();
    _reconnectTimer = null;
    final ch = _channel;
    _channel = null;
    _isConnected = false;
    if (ch == null) return;
    try {
      await ch.sink.close(ws_status.normalClosure, reason).timeout(timeout);
      debugPrint('[VS] detect socket closed by the app: code=${ws_status.normalClosure} '
          'reason=$reason');
    } on TimeoutException {
      debugPrint('[VS] detect socket close sent by the app (code=${ws_status.normalClosure}), '
          'no reply from the server within ${timeout.inSeconds} s');
    } catch (e) {
      debugPrint('[VS] detect socket close failed: $e');
    }
  }

  void _attemptReconnect(String serverHost) {
    if (_closedByUser || _reconnectAttempts > 5) {
      return;
    }
    _reconnectTimer?.cancel();
    final delay = [1, 2, 4, 8, 16, 30][_reconnectAttempts.clamp(0, 5)];
    _reconnectTimer = Timer(Duration(seconds: delay), () {
      _reconnectAttempts++;
      connect(serverHost);
    });
  }

  Future<void> dispose({String reason = 'call ended'}) async {
    await disconnect(reason: reason);
    await _messageController.close();
  }
}
