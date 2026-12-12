import 'package:cloud_firestore/cloud_firestore.dart';
import '../utils/myt_time.dart';

/// What a report may say about one call: saved values only.
/// The verdict rules match backend/app/services/call_logs.py.
class CallReport {
  static const notRecorded = 'Not recorded';

  final String verdict;

  /// Peak AI-voice risk in percent, or null when the voice was not scored.
  final double? risk;
  final String caller;
  final String reason;
  final String time;
  final String timeUtc;
  final String action;
  final String checks;
  final String model;
  final String hash;

  /// In-app calls only: true / false; null for SIM calls.
  final bool? numberVerified;

  const CallReport._({
    required this.verdict,
    required this.risk,
    required this.caller,
    required this.reason,
    required this.time,
    required this.timeUtc,
    required this.action,
    required this.checks,
    required this.model,
    required this.hash,
    required this.numberVerified,
  });

  factory CallReport.fromLog(Map<String, dynamic> log) {
    String text(dynamic value) {
      final s = (value ?? '').toString().trim();
      return s.isEmpty ? notRecorded : s;
    }

    final reason = text(log['terminationReason']);
    final score = log['confidenceScore'];
    final analyses = log['analysesCount'];
    final blocked = reason.toLowerCase().contains('blacklist') ||
        reason.toLowerCase().startsWith('blocked:');

    String verdict;
    var scored = true;
    if (log.containsKey('audioAnalysis')) {
      verdict = 'SIMULATED'; // old test code wrote a fixed score
      scored = false;
    } else if (blocked) {
      verdict = 'BLOCKED'; // by number; the voice was not analysed
      scored = false;
    } else if (log['status'] == 'No speech') {
      verdict = 'NO SPEECH';
      scored = false;
    } else if (log['status'] == 'Not analysed') {
      verdict = 'NOT ANALYSED';
      scored = false;
    } else if (log['status'] == 'Uncertain') {
      verdict = 'UNCERTAIN';
      scored = false;
    } else if (log['isSpoofed'] == true || log['status'] == 'High') {
      verdict = 'SPOOF';
    } else if (analyses is! num || analyses == 0) {
      verdict = 'NOT ANALYSED';
      scored = false;
    } else {
      verdict = 'AUTHENTIC';
    }

    final number = text(log['phone_number'] ?? log['incomingNumber']);
    final name = (log['contact_name'] ?? '').toString().trim();
    final saved = log['timestamp'];
    final date = saved is Timestamp ? saved.toDate() : null;

    return CallReport._(
      verdict: verdict,
      risk: scored && score is num ? score.toDouble() * 100 : null,
      caller:
          name.isEmpty || name == 'Unknown Caller' ? number : '$name ($number)',
      reason: reason,
      time: date == null ? notRecorded : formatMyt(date),
      timeUtc: date == null ? notRecorded : date.toUtc().toIso8601String(),
      action: reason.startsWith(autoRejectPrefix)
          ? 'Rejected automatically (high risk)'
          : blocked
              ? 'Blocked by number'
              : log['autoDropped'] == true
                  ? 'Call ended by the app'
                  : log['autoDropped'] == false
                      ? 'Call not ended by the app'
                      : notRecorded,
      checks: text(analyses),
      model: text(log['modelVersion']),
      hash: text(log['audio_hash'] ?? log['sha256_hash']) == notRecorded
          ? 'No hash'
          : text(log['audio_hash'] ?? log['sha256_hash']),
      numberVerified:
          log['channel'] == 'voip' ? log['peerNumberVerified'] == true : null,
    );
  }

  /// "Auto-reject high-risk calls" rejected it (VishingCallScreeningService).
  bool get autoRejected => reason.startsWith(autoRejectPrefix);
  static const autoRejectPrefix = 'Blocked: auto-rejected';

  /// Short text for lists. Only SPOOF may say that an AI voice was detected.
  String get label => switch (verdict) {
        'BLOCKED' when autoRejected => 'Rejected: high risk',
        'SPOOF' => 'AI voice detected',
        'AUTHENTIC' => 'No AI voice alert',
        'NO SPEECH' => 'No speech - not analysed',
        'UNCERTAIN' => 'Uncertain - verify the caller',
        'BLOCKED' => 'Blocked by number',
        'SIMULATED' => 'Old test record',
        _ => 'Not analysed',
      };

  String get riskText =>
      risk == null ? notRecorded : '${risk!.toStringAsFixed(1)}%';

  /// The rows of the PDF, in order.
  List<(String, String)> get rows => [
        ('Verdict', verdict),
        ('Caller', caller),
        if (numberVerified != null)
          ('Number', numberVerified! ? 'Verified number' : 'Not verified'),
        ('Time', time),
        ('Stored time (UTC)', timeUtc),
        ('Peak AI-voice risk', riskText),
        ('Voice checks made', checks),
        ('Action', action),
        ('Reason', reason),
        ('Model', model),
        ('SHA-256', hash),
      ];
}
