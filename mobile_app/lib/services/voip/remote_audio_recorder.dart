import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:path_provider/path_provider.dart';
import '../../utils/myt_time.dart';

/// Debug builds only: saves the other person's decoded voice as a 16 kHz mono WAV,
/// exactly as the AI-voice check receives it.
/// Folder: Android/data/com.example.vishing_shield/files/vs_voip
class RemoteAudioRecorder {
  static const maxSeconds = 600;
  RandomAccessFile? _file;
  String? path;
  int _bytes = 0;
  bool _busy = false;
  final List<Uint8List> _pending = [];

  Future<void> start(String callId) async {
    if (!kDebugMode) return;
    try {
      final dir = await getExternalStorageDirectory();
      if (dir == null) return;
      final folder = Directory('${dir.path}/vs_voip');
      await folder.create(recursive: true);
      path = '${folder.path}/${utcFileStamp(DateTime.now())}_$callId.wav';
      _file = await File(path!).open(mode: FileMode.write);
      await _file!.writeFrom(_header(0));
      debugPrint('[VS] saving remote audio to $path');
    } catch (e) {
      debugPrint('[VS] remote audio not saved: $e');
      _file = null;
    }
  }

  /// Called about 10 times per second; writes in order without blocking the audio callback.
  void add(Uint8List pcm) {
    if (_file == null || _bytes >= maxSeconds * 32000) return;
    _pending.add(Uint8List.fromList(pcm));
    _drain();
  }

  Future<void> _drain() async {
    if (_busy) return;
    _busy = true;
    while (_pending.isNotEmpty && _file != null) {
      final chunk = _pending.removeAt(0);
      await _file!.writeFrom(chunk);
      _bytes += chunk.length;
    }
    _busy = false;
  }

  Future<void> stop() async {
    final f = _file;
    if (f == null) return;
    while (_busy || _pending.isNotEmpty) {
      await Future.delayed(const Duration(milliseconds: 20));
      if (!_busy) await _drain();
    }
    _file = null;
    await f.setPosition(0);
    await f.writeFrom(_header(_bytes));
    await f.close();
    debugPrint('[VS] remote audio saved: $path (${_bytes ~/ 32000} s)');
  }

  static Uint8List _header(int dataBytes) {
    final h = ByteData(44);
    void text(int at, String s) {
      for (var i = 0; i < s.length; i++) {
        h.setUint8(at + i, s.codeUnitAt(i));
      }
    }

    text(0, 'RIFF');
    h.setUint32(4, 36 + dataBytes, Endian.little);
    text(8, 'WAVE');
    text(12, 'fmt ');
    h.setUint32(16, 16, Endian.little);
    h.setUint16(20, 1, Endian.little); // PCM
    h.setUint16(22, 1, Endian.little); // mono
    h.setUint32(24, 16000, Endian.little);
    h.setUint32(28, 32000, Endian.little);
    h.setUint16(32, 2, Endian.little);
    h.setUint16(34, 16, Endian.little);
    text(36, 'data');
    h.setUint32(40, dataBytes, Endian.little);
    return h.buffer.asUint8List();
  }
}
