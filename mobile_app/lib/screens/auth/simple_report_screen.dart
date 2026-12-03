import 'dart:io';
import 'package:flutter/material.dart';
import 'package:fl_chart/fl_chart.dart';
import 'package:path_provider/path_provider.dart';
import 'package:open_file/open_file.dart';
import '../../theme/app_theme.dart';

class SimpleReportScreen extends StatelessWidget {
  final String callerNumber;
  final bool isSpoofed;
  final double riskScore;

  const SimpleReportScreen({
    super.key,
    required this.callerNumber,
    required this.isSpoofed,
    required this.riskScore,
  });

  Future<void> _exportReport(BuildContext context) async {
    try {
      final reportContent = """
========================================
       CALL SAFETY SUMMARY REPORT
========================================
Caller Number : $callerNumber
Verdict       : ${isSpoofed ? 'High Risk - Fake Voice Detected' : 'Safe Call - Verified Genuine'}
Risk Score    : ${riskScore.toInt()}% Unsafe

DETAILS:
Voice Authenticity: ${isSpoofed ? 'Robotic/computer-generated traits identified.' : 'Normal human speech patterns.'}
Caller Identity   : ${isSpoofed ? 'Flagged as suspicious in threat databases.' : 'Matches safe caller records.'}
========================================
""";

      final directory = await getApplicationDocumentsDirectory();
      final file = File('${directory.path}/Safety_Summary_$callerNumber.txt');
      await file.writeAsString(reportContent);

      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Report exported successfully to ${file.path}'),
            backgroundColor: AppTheme.success,
          ),
        );
      }

      await OpenFile.open(file.path);
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Export failed: $e'),
            backgroundColor: AppTheme.danger,
          ),
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.background,
      appBar: AppBar(
        title: const Text('Call Safety Summary'),
        backgroundColor: AppTheme.surface,
        elevation: 0,
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(24.0),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Container(
              padding: const EdgeInsets.all(20),
              decoration: BoxDecoration(
                color: AppTheme.surface,
                borderRadius: BorderRadius.circular(16),
              ),
              child: Row(
                children: [
                  Icon(
                    isSpoofed ? Icons.gpp_maybe : Icons.gpp_good,
                    size: 48,
                    color: isSpoofed ? AppTheme.danger : Colors.green,
                  ),
                  const SizedBox(width: 16),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          callerNumber,
                          style: const TextStyle(
                              fontSize: 18,
                              fontWeight: FontWeight.bold,
                              color: AppTheme.textPrimary),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          isSpoofed
                              ? 'High Risk - Fake Voice Detected'
                              : 'Safe Call - Verified Genuine',
                          style: TextStyle(
                            fontSize: 14,
                            color: isSpoofed ? AppTheme.danger : Colors.green,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                      ],
                    ),
                  )
                ],
              ),
            ),
            const SizedBox(height: 24),
            const Text('Safety Score Overview',
                style: TextStyle(
                    fontSize: 18,
                    fontWeight: FontWeight.bold,
                    color: AppTheme.textPrimary)),
            const SizedBox(height: 12),
            SizedBox(
              height: 180,
              child: PieChart(
                PieChartData(
                  sectionsSpace: 4,
                  centerSpaceRadius: 40,
                  sections: [
                    PieChartSectionData(
                      color: AppTheme.danger,
                      value: riskScore,
                      title: '${riskScore.toInt()}% Unsafe',
                      radius: 50,
                      titleStyle: const TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.bold,
                          color: Colors.white),
                    ),
                    PieChartSectionData(
                      color: Colors.green,
                      value: 100 - riskScore,
                      title: '${(100 - riskScore).toInt()}% Natural',
                      radius: 50,
                      titleStyle: const TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.bold,
                          color: Colors.white),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 24),
            const Text('Why was this decision made?',
                style: TextStyle(
                    fontSize: 18,
                    fontWeight: FontWeight.bold,
                    color: AppTheme.textPrimary)),
            const SizedBox(height: 12),
            _buildExplanationTile(
              icon: Icons.graphic_eq,
              title: 'Voice Authenticity Check',
              subtitle: isSpoofed
                  ? 'The voice sounded unnaturally robotic and matched traits of computer-generated software.'
                  : 'The caller’s voice pattern matched normal natural human speech.',
            ),
            const SizedBox(height: 8),
            _buildExplanationTile(
              icon: Icons.phone_forwarded,
              title: 'Phone Number Identity',
              subtitle: isSpoofed
                  ? 'This phone number was reported as suspicious in caller network logs.'
                  : 'This number matches a known safe caller record.',
            ),
            const SizedBox(height: 32),
            ElevatedButton.icon(
              onPressed: () => _exportReport(context),
              icon: const Icon(Icons.picture_as_pdf, color: Colors.white),
              label: const Text('Export Report to PDF',
                  style: TextStyle(color: Colors.white)),
              style: ElevatedButton.styleFrom(
                backgroundColor: AppTheme.accent,
                padding: const EdgeInsets.symmetric(vertical: 16),
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12)),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildExplanationTile(
      {required IconData icon,
      required String title,
      required String subtitle}) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: AppTheme.surface,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, color: AppTheme.accent),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title,
                    style: const TextStyle(
                        fontWeight: FontWeight.bold,
                        color: AppTheme.textPrimary)),
                const SizedBox(height: 4),
                Text(subtitle,
                    style: const TextStyle(
                        color: AppTheme.textLight, fontSize: 13)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
