import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:vishing_app/models/call_report.dart';
import 'package:vishing_app/utils/call_report_pdf.dart';

void main() {
  test('an empty log gives no made-up values', () {
    final r = CallReport.fromLog({'status': 'High'});
    expect(r.risk, isNull);
    expect(r.hash, 'No hash');
    for (final value in [r.riskText, r.time, r.timeUtc, r.action, r.model]) {
      expect(value, CallReport.notRecorded);
    }
  });

  test('saved values are shown', () {
    final r = CallReport.fromLog({
      'status': 'High',
      'isSpoofed': true,
      'confidenceScore': 0.873,
      'analysesCount': 4,
      'phone_number': '+60111111111',
      'autoDropped': false,
      'audio_hash': 'abc',
      'timestamp': Timestamp.fromDate(DateTime.utc(2026, 12, 3, 18, 42, 8)),
    });
    expect(r.verdict, 'SPOOF');
    expect(r.riskText, '87.3%');
    expect(r.action, 'Call not ended by the app');
    expect(r.hash, 'abc');
    expect(r.time, '2026-12-04 02:42:08 MYT (UTC+08:00)');
    expect(r.timeUtc, '2026-12-03T18:42:08.000Z');
  });

  test('calls that were not scored show no risk', () {
    final cases = {
      'BLOCKED': {
        'status': 'High',
        'confidenceScore': 0.95,
        'terminationReason': 'Blocked by user blacklist rule'
      },
      'SIMULATED': {'confidenceScore': 0.91, 'audioAnalysis': {}},
      'NO SPEECH': {'status': 'No speech', 'confidenceScore': 0.0},
      'NOT ANALYSED': {'status': 'Normal', 'confidenceScore': 0.0},
    };
    cases.forEach((verdict, log) {
      final r = CallReport.fromLog(log);
      expect(r.verdict, verdict);
      expect(r.risk, isNull);
    });
  });

  test('only High says that an AI voice was detected', () {
    for (final status in ['No speech', 'Uncertain', 'Not analysed', 'Normal']) {
      final r = CallReport.fromLog(
          {'status': status, 'confidenceScore': 0.999, 'analysesCount': 3});
      expect(r.label, isNot(contains('detected')));
    }
    expect(CallReport.fromLog({'status': 'High'}).label, 'AI voice detected');
    expect(CallReport.fromLog({'status': 'No speech'}).label,
        'No speech - not analysed');
  });

  test('the app ending a call is shown only when saved', () {
    expect(CallReport.fromLog({'autoDropped': true}).action,
        'Call ended by the app');
  });

  test('the PDF is built and has no false claims', () async {
    final pdf = buildCallReportPdf(
        CallReport.fromLog({'status': 'High'}), DateTime.utc(2026),
        compress: false);
    final text = String.fromCharCodes(await pdf.save());
    expect(text.startsWith('%PDF'), isTrue);
    expect(text, contains('SHA-256'));
    for (final claim in [
      'Verified',
      'Ledger',
      'Dropped',
      'a8f9c2b3',
      'CLONE'
    ]) {
      expect(text, isNot(contains(claim)));
    }
  });

  test('auto-rejected call: says rejected and why, never "AI voice"', () {
    final r = CallReport.fromLog({
      'status': 'High',
      'phone_number': '+447700900123',
      'terminationReason':
          'Blocked: auto-rejected, high risk (70/100) - Foreign number (not a Malaysian +60 number).',
    });
    expect(r.verdict, 'BLOCKED');
    expect(r.autoRejected, isTrue);
    expect(r.label, 'Rejected: high risk');
    expect(r.action, 'Rejected automatically (high risk)');
    expect(r.risk, isNull); // the voice was not analysed
    expect(r.reason, contains('70/100'));
  });
}
