import 'dart:typed_data';
import 'package:flutter_test/flutter_test.dart';
import 'package:vishing_app/services/voip/pcm_chunker.dart';

void main() {
  test('gives every byte once, in order, in fixed chunks', () {
    final c = PcmChunker(chunkBytes: 10);
    final input = List.generate(47, (i) => i);
    final out = <int>[];
    for (final size in [3, 7, 1, 24, 12]) {
      final start = out.length;
      expect(start % 10, 0);
      final frame = Uint8List.fromList(input.take(size).toList());
      input.removeRange(0, size);
      for (final chunk in c.add(frame)) {
        expect(chunk.length, 10);
        out.addAll(chunk);
      }
    }
    expect(out, List.generate(40, (i) => i));
  });

  test('rms', () {
    expect(PcmChunker.rms(Uint8List(0)), 0);
    expect(PcmChunker.rms(Uint8List(64)), 0);
    final half = ByteData(4)
      ..setInt16(0, 16384, Endian.little)
      ..setInt16(2, -16384, Endian.little);
    expect(PcmChunker.rms(half.buffer.asUint8List()), closeTo(0.5, 1e-9));
  });

  test('default chunk is 2 s of 16 kHz 16-bit audio', () {
    final c = PcmChunker();
    expect(c.add(Uint8List(63999)), isEmpty);
    expect(c.add(Uint8List(1)).single.length, 64000);
  });
}
