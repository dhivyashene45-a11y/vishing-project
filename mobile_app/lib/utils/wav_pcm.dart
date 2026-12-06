import 'dart:typed_data';

/// Reads a WAV file and returns 16-bit little-endian PCM, 16 kHz, mono.
/// Stereo is mixed down. Other sample rates or sample formats are refused,
/// so no clip is resampled differently on the phone (the server makes 16 kHz clips).
Uint8List wavToPcm16Mono(Uint8List wav) {
  final b = ByteData.sublistView(wav);
  String tag(int at) => String.fromCharCodes(wav.sublist(at, at + 4));
  if (wav.length < 44 || tag(0) != 'RIFF' || tag(8) != 'WAVE') {
    throw const FormatException('Not a WAV file.');
  }
  int? channels, rate, bits;
  var at = 12;
  while (at + 8 <= wav.length) {
    final id = tag(at);
    final size = b.getUint32(at + 4, Endian.little);
    final body = at + 8;
    if (id == 'fmt ') {
      final format = b.getUint16(body, Endian.little);
      channels = b.getUint16(body + 2, Endian.little);
      rate = b.getUint32(body + 4, Endian.little);
      bits = b.getUint16(body + 14, Endian.little);
      if (format != 1 && format != 0xFFFE) {
        throw const FormatException('Only PCM WAV files can be played.');
      }
    } else if (id == 'data') {
      if (channels == null || rate != 16000 || bits != 16) {
        throw FormatException(
            'The clip must be 16 kHz 16-bit WAV (this one: $rate Hz, $bits bit).');
      }
      final end = (body + size).clamp(body, wav.length);
      final data = Uint8List.sublistView(wav, body, end - (end - body) % (2 * channels));
      if (channels == 1) return Uint8List.fromList(data);
      final input = ByteData.sublistView(data);
      final frames = data.length ~/ (2 * channels);
      final out = ByteData(frames * 2);
      for (var i = 0; i < frames; i++) {
        var sum = 0;
        for (var c = 0; c < channels; c++) {
          sum += input.getInt16((i * channels + c) * 2, Endian.little);
        }
        out.setInt16(i * 2, sum ~/ channels, Endian.little);
      }
      return out.buffer.asUint8List();
    }
    at = body + size + (size & 1);
  }
  throw const FormatException('The WAV file has no audio data.');
}

/// A WAV header for 16 kHz mono 16-bit PCM.
Uint8List wavHeader16k(int dataBytes) {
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
  h.setUint16(20, 1, Endian.little);
  h.setUint16(22, 1, Endian.little);
  h.setUint32(24, 16000, Endian.little);
  h.setUint32(28, 32000, Endian.little);
  h.setUint16(32, 2, Endian.little);
  h.setUint16(34, 16, Endian.little);
  text(36, 'data');
  h.setUint32(40, dataBytes, Endian.little);
  return h.buffer.asUint8List();
}
