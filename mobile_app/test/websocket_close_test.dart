import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:vishing_app/services/websocket_service.dart';

void main() {
  test('ending the call closes the detect socket with code 1000', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final closed = Completer<List<Object?>>();
    final connected = Completer<void>();
    server.transform(WebSocketTransformer()).listen((ws) {
      connected.complete();
      ws.listen((_) {}, onDone: () => closed.complete([ws.closeCode, ws.closeReason]));
    });

    final socket = WebSocketService('call1', channel: 'voip', token: 't');
    socket.connect('127.0.0.1:${server.port}');
    await connected.future.timeout(const Duration(seconds: 5));
    await socket.dispose();

    final result = await closed.future.timeout(const Duration(seconds: 5));
    expect(result, [1000, 'call ended']);
    await server.close(force: true);
  });
}
