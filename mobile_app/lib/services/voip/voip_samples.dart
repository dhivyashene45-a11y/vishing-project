import 'dart:io';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';

/// Audio files for "Simulated AI caller": files inside the app, plus any file
/// copied to the phone folder Android/data/com.example.vishing_shield/files/vs_samples.
class VoipSamples {
  static const _folder = 'assets/voip_samples/';

  static Future<List<String>> list() async {
    final manifest = await AssetManifest.loadFromAssetBundle(rootBundle);
    final names = manifest
        .listAssets()
        .where((a) => a.startsWith(_folder) && a.endsWith('.wav'))
        .toList()
      ..sort();
    final dir = await getExternalStorageDirectory();
    if (dir != null) {
      final own = Directory('${dir.path}/vs_samples');
      if (await own.exists()) {
        final files = await own
            .list()
            .where((f) =>
                f is File && RegExp(r'\.(wav|mp3|m4a)$').hasMatch(f.path))
            .map((f) => f.path)
            .toList();
        names.addAll(files..sort());
      }
    }
    return names;
  }

  /// Agora needs a real file, so files inside the app are copied out first.
  static Future<String> toFile(String name) async {
    if (!name.startsWith(_folder)) {
      return name;
    }
    final data = await rootBundle.load(name);
    final dir = await getTemporaryDirectory();
    final file = File('${dir.path}/${name.split('/').last}');
    await file.writeAsBytes(
        data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes));
    return file.path;
  }
}
