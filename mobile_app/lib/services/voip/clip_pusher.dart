import 'dart:async';
import 'dart:collection';
import 'package:agora_rtc_engine/agora_rtc_engine.dart';
import 'package:flutter/foundation.dart';

/// One piece of audio to send: 16-bit PCM, 16 kHz, mono.
class PcmSegment {
  final Uint8List pcm;
  final Object? tag;
  final bool loop;
  PcmSegment(this.pcm, {this.tag, this.loop = false});
}

/// Simulated caller: sends audio into the call in real time, through a custom audio track that
/// replaces the microphone. Agora's audio processing (echo cancellation, noise suppression, gain
/// control) runs on this track exactly as on a microphone (enableAudioProcessing: true).
/// Between segments it sends silence, so the stream never stops.
class ClipPusher {
  static const _rate = 16000;
  static const _frameSamples = 320; // 20 ms
  static const _frameBytes = _frameSamples * 2;
  static const _leadFrames = 3; // stay about 60 ms ahead of real time

  final RtcEngine engine;
  final int trackId;

  /// Called when the first / last frame of a tagged segment has been pushed.
  void Function(Object tag)? onStart;
  void Function(Object tag)? onEnd;

  final Queue<PcmSegment> _queue = Queue();
  PcmSegment? _current;
  int _offset = 0;
  final Stopwatch _clock = Stopwatch();
  int _pushed = 0;
  Timer? _timer;
  bool _busy = false;
  final Uint8List _silence = Uint8List(_frameBytes);

  ClipPusher(this.engine, this.trackId);

  void start() {
    _clock.start();
    _timer = Timer.periodic(const Duration(milliseconds: 10), (_) => _tick());
  }

  void add(PcmSegment s) => _queue.add(s);

  /// Silence of this length, as a segment (so it is timed with the clips).
  void addSilence(Duration d) =>
      _queue.add(PcmSegment(Uint8List(_rate * 2 * d.inMilliseconds ~/ 1000)));

  bool get idle => _current == null && _queue.isEmpty;

  Future<void> _tick() async {
    if (_busy) return;
    _busy = true;
    try {
      final due = _clock.elapsedMicroseconds * _rate ~/ 1000000 ~/ _frameSamples +
          _leadFrames;
      if (due - _pushed > 50) {
        // The app was paused for more than a second: do not send a burst.
        _pushed = due - _leadFrames;
      }
      while (_pushed < due) {
        await engine.getMediaEngine().pushAudioFrame(
            frame: AudioFrame(
              type: AudioFrameType.frameTypePcm16,
              samplesPerChannel: _frameSamples,
              bytesPerSample: BytesPerSample.twoBytesPerSample,
              channels: 1,
              samplesPerSec: _rate,
              buffer: _nextFrame(),
            ),
            trackId: trackId);
        _pushed++;
      }
    } catch (e) {
      debugPrint('[VS] push audio failed: $e');
    } finally {
      _busy = false;
    }
  }

  Uint8List _nextFrame() {
    if (_current == null && _queue.isNotEmpty) {
      _current = _queue.removeFirst();
      _offset = 0;
      if (_current!.tag != null) onStart?.call(_current!.tag!);
    }
    final s = _current;
    if (s == null) return _silence;
    final frame = Uint8List(_frameBytes);
    var filled = 0;
    while (filled < _frameBytes) {
      final take = (_frameBytes - filled).clamp(0, s.pcm.length - _offset);
      frame.setRange(filled, filled + take, s.pcm, _offset);
      filled += take;
      _offset += take;
      if (_offset >= s.pcm.length) {
        if (s.loop && s.pcm.isNotEmpty) {
          _offset = 0;
        } else {
          break;
        }
      }
    }
    if (_offset >= s.pcm.length && !s.loop) {
      _current = null;
      if (s.tag != null) onEnd?.call(s.tag!);
    }
    return frame;
  }

  void stop() {
    _timer?.cancel();
    _timer = null;
    _queue.clear();
    _current = null;
  }
}
