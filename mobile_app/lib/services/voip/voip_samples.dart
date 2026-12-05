import 'dart:convert';
import 'dart:io';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';

/// One clip for "Simulated AI caller".
class VoipSample {
  final String path; // asset name, or a file on the phone
  final String name;
  final String tool;
  final String voice;
  final String scenario;
  final String language;
  final String group; // dev, test, or '' when not in the playlist
  final double? seconds;

  const VoipSample(this.path, this.name,
      {this.tool = '',
      this.voice = '',
      this.scenario = '',
      this.language = '',
      this.group = '',
      this.seconds});

  /// Short clips loop. Agora plays every clip in a loop, so this is only for the label.
  bool get loops => seconds != null && seconds! < 30;

  String get title => group.isEmpty
      ? name
      : '[$group] $tool - $scenario, $voice'
          '${seconds == null ? '' : ', ${seconds!.round()} s'}${loops ? ' (loops)' : ''}';
}

/// Clips inside the app, plus the clips copied with `python ai_clips.py push`.
/// Those are in Android/data/com.example.vishing_shield/files/vs_samples, with playlist.json.
class VoipSamples {
  static const _folder = 'assets/voip_samples/';

  static Future<List<VoipSample>> list() async {
    final manifest = await AssetManifest.loadFromAssetBundle(rootBundle);
    final samples = [
      for (final a in manifest.listAssets()
          .where((a) => a.startsWith(_folder) && a.endsWith('.wav'))
          .toList()
        ..sort())
        VoipSample(a, a.split('/').last),
    ];
    final dir = await getExternalStorageDirectory();
    if (dir == null) return samples;
    final root = '${dir.path}/vs_samples';
    final playlist = File('$root/playlist.json');
    if (await playlist.exists()) {
      final items = jsonDecode(await playlist.readAsString()) as List;
      for (final item in items.cast<Map<String, dynamic>>()) {
        final file = File('$root/${item['file']}');
        if (!await file.exists()) continue;
        samples.add(VoipSample(file.path, file.path.split('/').last,
            tool: item['tool'] ?? '',
            voice: item['voice'] ?? '',
            scenario: item['scenario'] ?? '',
            language: item['language'] ?? '',
            group: item['group'] ?? '',
            seconds: (item['seconds'] as num?)?.toDouble()));
      }
    } else if (await Directory(root).exists()) {
      // Files copied by hand, without a playlist.
      final files = await Directory(root)
          .list()
          .where((f) =>
              f is File && RegExp(r'\.(wav|mp3|m4a)$').hasMatch(f.path))
          .map((f) => f.path)
          .toList();
      for (final f in files..sort()) {
        samples.add(VoipSample(f, f.split('/').last));
      }
    }
    return samples;
  }

  /// Agora needs a real file, so files inside the app are copied out first.
  static Future<String> toFile(String path) async {
    if (!path.startsWith(_folder)) {
      return path;
    }
    final data = await rootBundle.load(path);
    final dir = await getTemporaryDirectory();
    final file = File('${dir.path}/${path.split('/').last}');
    await file.writeAsBytes(
        data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes));
    return file.path;
  }
}
