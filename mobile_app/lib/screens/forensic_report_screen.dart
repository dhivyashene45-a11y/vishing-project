import 'dart:io';
import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:flutter/material.dart';
import '../models/call_report.dart';
import '../services/call_log_service.dart';
import '../utils/call_report_pdf.dart';
import 'package:path_provider/path_provider.dart';
import 'package:open_file/open_file.dart';
import '../services/api_error.dart';
import '../widgets/next_steps.dart';

class ForensicReportScreen extends StatelessWidget {
  final String? blockedNumber;

  const ForensicReportScreen({super.key, this.blockedNumber});

  Future<void> _generateAndOpenPdf(
      BuildContext context, CallReport report) async {
    try {
      final pdf = buildCallReportPdf(report, DateTime.now());

      // Save PDF to device storage
      Directory? directory;
      if (Platform.isAndroid) {
        directory = await getExternalStorageDirectory() ??
            await getApplicationDocumentsDirectory();
      } else {
        directory = await getApplicationDocumentsDirectory();
      }

      final digits = report.caller.replaceAll(RegExp(r'[^0-9]'), '');
      final file = File(
          '${directory.path}/Call_Report_${digits.isEmpty ? "Unknown" : digits}.pdf');
      await file.writeAsBytes(await pdf.save());

      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: const Text('PDF report saved.'),
            backgroundColor: Colors.green.shade700,
          ),
        );
      }

      await OpenFile.open(file.path);
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Failed to generate PDF: $e'),
            backgroundColor: Colors.red.shade700,
          ),
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF0F172A),
      appBar: AppBar(
        title: const Text('Flagged Call Reports'),
        backgroundColor: const Color(0xFF1E293B),
        elevation: 0,
      ),
      body: StreamBuilder<QuerySnapshot<Map<String, dynamic>>>(
        stream: CallLogService.ownLogs(),
        builder: (context, snapshot) {
          if (snapshot.connectionState == ConnectionState.waiting) {
            return const Center(child: CircularProgressIndicator());
          }
          if (snapshot.hasError) {
            return Center(
              child: Text(
                firestoreErrorMessage(
                    snapshot.error, 'Call logs could not be loaded.'),
                style: const TextStyle(fontSize: 16, color: Colors.white54),
              ),
            );
          }

          if (!snapshot.hasData || snapshot.data!.docs.isEmpty) {
            return const Center(
              child: Text(
                'No suspected call incidents logged yet.',
                style: TextStyle(fontSize: 16, color: Colors.white54),
              ),
            );
          }

          // High-risk calls, AI-likely voices and MEDIUM/HIGH number risk (optionally one number)
          final suspectedDocs =
              CallLogService.newestFirst(snapshot.data!).where((doc) {
            final data = doc.data();
            if (!needsNextSteps(data)) return false;

            if (blockedNumber != null && blockedNumber!.isNotEmpty) {
              final docNumber =
                  (data['phone_number'] ?? data['phoneNumber'] ?? '')
                      .toString();
              return docNumber == blockedNumber;
            }
            return true;
          }).toList();

          if (suspectedDocs.isEmpty) {
            return const Center(
              child: Text(
                'No suspected or high-risk call reports found.',
                style: TextStyle(fontSize: 16, color: Colors.white54),
              ),
            );
          }

          return ListView.builder(
            padding: const EdgeInsets.all(16),
            itemCount: suspectedDocs.length,
            itemBuilder: (context, index) {
              final data = suspectedDocs[index].data();
              final report = CallReport.fromLog(data);

              return Card(
                color: const Color(0xFF1E293B),
                margin: const EdgeInsets.only(bottom: 16),
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(16)),
                elevation: 4,
                child: ExpansionTile(
                  initiallyExpanded: blockedNumber != null,
                  collapsedIconColor: Colors.white70,
                  iconColor: Colors.redAccent,
                  leading: const CircleAvatar(
                    backgroundColor: Colors.redAccent,
                    child: Icon(Icons.security, color: Colors.white),
                  ),
                  title: Text(
                    report.caller,
                    style: const TextStyle(
                      fontWeight: FontWeight.bold,
                      fontSize: 16,
                      color: Colors.white,
                    ),
                  ),
                  subtitle: Text(
                    '${report.verdict} - AI-voice risk: ${report.riskText}',
                    style: const TextStyle(
                        color: Colors.redAccent, fontWeight: FontWeight.w600),
                  ),
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Divider(color: Colors.white24),
                          const SizedBox(height: 8),
                          const Text(
                            'WHY THIS CALL WAS FLAGGED',
                            style: TextStyle(
                              fontSize: 11,
                              letterSpacing: 1.2,
                              fontWeight: FontWeight.bold,
                              color: Colors.grey,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Text(
                            report.reason,
                            style: const TextStyle(
                                color: Colors.white70, height: 1.4),
                          ),
                          const SizedBox(height: 16),
                          Row(
                            mainAxisAlignment: MainAxisAlignment.spaceBetween,
                            children: [
                              Expanded(
                                child: Text(
                                  'Logged: ${report.time}',
                                  style: const TextStyle(
                                      fontSize: 11, color: Colors.white38),
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                              Chip(
                                label: Text(report.action,
                                    style: const TextStyle(
                                        color: Colors.white,
                                        fontSize: 10,
                                        fontWeight: FontWeight.bold)),
                                backgroundColor: Colors.red.shade700,
                              ),
                            ],
                          ),
                          const SizedBox(height: 16),
                          NextStepsChecklist(
                              number: (data['phone_number'] ??
                                      data['phoneNumber'] ??
                                      '')
                                  .toString()),
                          const SizedBox(height: 16),
                          SizedBox(
                            width: double.infinity,
                            child: ElevatedButton.icon(
                              onPressed: () =>
                                  _generateAndOpenPdf(context, report),
                              icon: const Icon(Icons.picture_as_pdf,
                                  size: 18, color: Colors.white),
                              label: const Text('Download PDF Report',
                                  style: TextStyle(color: Colors.white)),
                              style: ElevatedButton.styleFrom(
                                backgroundColor: const Color(0xFF334155),
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(10),
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              );
            },
          );
        },
      ),
    );
  }
}
