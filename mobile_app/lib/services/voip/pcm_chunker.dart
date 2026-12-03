import 'dart:math' as math;
import 'dart:typed_data';

/// Collects small 16-bit mono PCM frames into chunks of a fixed size.
class PcmChunker {
  final int chunkBytes;
  final BytesBuilder _buffer = BytesBuilder();

  PcmChunker({this.chunkBytes = 2 * 16000 * 2}); // 2 s at 16 kHz

  /// Returns the chunks that are now full (usually none).
  List<Uint8List> add(Uint8List frame) {
    _buffer.add(frame);
    if (_buffer.length < chunkBytes) {
      return const [];
    }
    final all = _buffer.takeBytes();
    final chunks = <Uint8List>[];
    var start = 0;
    while (all.length - start >= chunkBytes) {
      chunks.add(Uint8List.fromList(all.sublist(start, start + chunkBytes)));
      start += chunkBytes;
    }
    _buffer.add(all.sublist(start));
    return chunks;
  }

  /// Loudness of 16-bit little-endian PCM, from 0 to 1.
  static double rms(Uint8List pcm) {
    final n = pcm.length ~/ 2;
    if (n == 0) {
      return 0;
    }
    final data = ByteData.sublistView(pcm);
    var sum = 0.0;
    for (var i = 0; i < n; i++) {
      final v = data.getInt16(i * 2, Endian.little) / 32768.0;
      sum += v * v;
    }
    return math.sqrt(sum / n);
  }
}
