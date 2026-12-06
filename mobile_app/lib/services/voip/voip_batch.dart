import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter/foundation.dart';
import '../../utils/wav_pcm.dart';
import 'clip_pusher.dart';
import 'voip_api.dart';

/// Simulated caller, batch mode, phone A: plays pool clips back to back into one call.
/// The server chooses the clips and keeps their labels; the phone only plays them.
class BatchSender {
  static const gap = Duration(seconds: 2);
  final String group;
  final int count;
  final void Function(Map<String, dynamic> marker) sendMarker;
  final VoidCallback onChange;

  String status = 'Waiting for the other phone...';
  int played = 0;
  int total = 0;
  bool finished = false;
  String? receiverProblem;

  BatchSender(
      {required this.group,
      required this.count,
      required this.sendMarker,
      required this.onChange});

  Future<void> run(String callId, ClipPusher pusher) async {
    final batch = await VoipApi.batchStart(callId, group, count);
    final id = batch['batchId'] as String;
    final clips = (batch['clips'] as List).cast<Map<String, dynamic>>();
    total = clips.length;
    final started = [for (final _ in clips) Completer<void>()];
    final ended = [for (final _ in clips) Completer<void>()];
    pusher.onStart = (tag) {
      final i = tag as int;
      sendMarker({'b': id, 'i': i, 'e': 's'});
      status = 'Playing ${i + 1} of $total (${clips[i]['label']}, $group)';
      onChange();
      started[i].complete();
    };
    pusher.onEnd = (tag) {
      final i = tag as int;
      sendMarker({'b': id, 'i': i, 'e': 'e'});
      played = i + 1;
      onChange();
      ended[i].complete();
    };
    Future<Uint8List> fetch(int i) async =>
        wavToPcm16Mono(await VoipApi.batchClip(id, i));

    // Safety check: once the first clips are done, phone B must have uploaded something.
    final checkAfter = clips.length < 3 ? clips.length - 1 : 2;
    ended[checkAfter].future.then((_) async {
      await Future.delayed(const Duration(seconds: 10));
      try {
        final st = await VoipApi.batchStatus(id);
        debugPrint('[VS] batch check after clip ${checkAfter + 1}: phone B uploaded '
            '${st['uploaded']} (${st['valid']} counted)');
        if (st['uploaded'] == 0) {
          receiverProblem = 'Phone B saved no clips. Open Simulated caller - batch on phone B, '
              'choose "Phone B: receive" and switch on "Receive batch calls".';
        }
      } catch (e) {
        debugPrint('[VS] batch check failed: $e');
      }
    });

    var next = fetch(0);
    for (var i = 0; i < clips.length; i++) {
      final pcm = await next;
      if (receiverProblem != null) throw Exception(receiverProblem);
      pusher.add(PcmSegment(pcm, tag: i));
      pusher.addSilence(gap);
      if (i + 1 < clips.length) {
        next = fetch(i + 1); // download the next clip while this one plays
        await started[i].future;
      }
    }
    await ended.last.future;
    await Future.delayed(const Duration(seconds: 1));
    if (receiverProblem != null) throw Exception(receiverProblem);
    await Future.delayed(gap + const Duration(milliseconds: 500));
    finished = true;
    status = 'Batch finished: $total clips played';
    onChange();
  }
}

/// Simulated caller, batch mode, phone B: cuts what it receives at the markers and uploads each clip.
/// Attached to every incoming simulated call; it only does something when clip markers arrive,
/// so it works however the call was answered (auto-answer on the batch screen, or by hand).
class BatchReceiver {
  /// Batch screen, "Receive batch calls": answer simulated calls without a tap.
  static bool armed = false;
  static final ValueNotifier<String> status = ValueNotifier('');
  static int uploaded = 0; // totals since the app started
  static int notCounted = 0;

  /// The first second of each clip is dropped, so no part of the gap is kept.
  static const _dropBytes = 32000;

  final VoidCallback onChange;
  final VoidCallback? onFirstMarker;
  BatchReceiver({required this.onChange, this.onFirstMarker});

  // this call
  int markers = 0;
  int saved = 0;
  int rejected = 0;
  int failed = 0;
  String lastClip = '';
  bool get active => markers > 0;
  String get summary => 'Batch: saved $saved / not counted $rejected'
      '${failed > 0 ? ' / upload failed $failed' : ''} / last clip ${lastClip.isEmpty ? '-' : lastClip}';

  String? _batch;
  int? _index;
  BytesBuilder? _audio;
  final List<num> _loss = [];
  final List<num> _mos = [];
  num _frozenRate = 0;

  /// Agora stats during the clip, saved with it (network dropouts vs microphone problems).
  void onNetwork(Map<String, num> stats) {
    if (_audio == null) return;
    _loss.add(stats['loss'] ?? 0);
    if ((stats['mos'] ?? 0) > 0) _mos.add(stats['mos']!);
    _frozenRate = stats['frozenRate'] ?? 0;
  }

  void onMarker(Uint8List data) {
    final Map<String, dynamic> m;
    try {
      m = jsonDecode(utf8.decode(data)) as Map<String, dynamic>;
    } catch (e) {
      debugPrint('[VS] batch marker not readable: $e');
      return;
    }
    final b = m['b'] as String?, i = m['i'] as int?;
    if (b == null || i == null) return;
    if (markers++ == 0) {
      debugPrint('[VS] batch markers arriving (batch $b): this phone saves the clips');
      onFirstMarker?.call();
    }
    if (m['e'] == 's') {
      if (_audio != null) {
        debugPrint('[VS] batch clip $_index had no end marker: dropped');
      }
      _batch = b;
      _index = i;
      _audio = BytesBuilder(copy: false);
      _loss.clear();
      _mos.clear();
      debugPrint('[VS] batch marker start clip ${i + 1} (index $i)');
      status.value = 'Receiving clip ${i + 1}...';
    } else if (m['e'] == 'e') {
      if (_batch != b || _index != i || _audio == null) {
        debugPrint('[VS] batch marker end index $i without its start: ignored');
        return;
      }
      final bytes = _audio!.takeBytes();
      _audio = null;
      final net = <String, String>{
        if (_loss.isNotEmpty)
          'loss_mean': (_loss.reduce((a, b) => a + b) / _loss.length).toStringAsFixed(1),
        if (_loss.isNotEmpty) 'loss_max': '${_loss.reduce((a, b) => a > b ? a : b)}',
        if (_mos.isNotEmpty) 'mos_min': '${_mos.reduce((a, b) => a < b ? a : b)}',
        'frozen_rate': '$_frozenRate',
      };
      debugPrint('[VS] batch marker end clip ${i + 1}: ${(bytes.length / 32000).toStringAsFixed(1)} s '
          'received, uploading ${((bytes.length - _dropBytes) / 32000).toStringAsFixed(1)} s, net=$net');
      if (bytes.length > _dropBytes) {
        _upload(b, i, Uint8List.sublistView(bytes, _dropBytes), net);
      } else {
        debugPrint('[VS] batch clip ${i + 1}: no audio received, nothing uploaded');
        failed++;
        onChange();
      }
    }
  }

  void addFrame(Uint8List pcm) => _audio?.add(Uint8List.fromList(pcm));

  Future<void> _upload(
      String batch, int index, Uint8List pcm, Map<String, String> net) async {
    for (var attempt = 1; attempt <= 3; attempt++) {
      try {
        final r = await VoipApi.batchUpload(batch, index, pcm, net);
        lastClip = '${r['clipId']}';
        if (r['valid'] == true) {
          saved++;
          uploaded++;
        } else {
          rejected++;
          notCounted++;
        }
        status.value = 'Clip ${index + 1} ($lastClip): ${r['receivedSeconds']} s, speech '
            '${r['speechDbfs']} dBFS${r['valid'] == true ? '' : ' - NOT COUNTED: ${r['problem']}'}';
        debugPrint('[VS] batch upload OK clip ${index + 1} id=${r['clipId']} valid=${r['valid']} '
            'seconds=${r['receivedSeconds']} speech=${r['speechDbfs']} dBFS '
            'loss=${r['lossPctMean']} problem=${r['problem']}');
        onChange();
        return;
      } catch (e) {
        debugPrint('[VS] batch upload FAILED clip ${index + 1} (attempt $attempt of 3): $e');
        if ('$e'.contains('already')) return;
        await Future.delayed(Duration(seconds: 2 * attempt));
      }
    }
    failed++;
    status.value = 'Clip ${index + 1} could not be uploaded';
    onChange();
  }
}
