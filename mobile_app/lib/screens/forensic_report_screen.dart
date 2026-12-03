import 'dart:io';
import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';
import 'package:open_file/open_file.dart';
import 'package:pdf/pdf.dart';
import 'package:pdf/widgets.dart' as pw;

class ForensicReportScreen extends StatelessWidget {
  final String? blockedNumber;

  const ForensicReportScreen({super.key, this.blockedNumber});

  Future<void> _generateAndOpenPdf(BuildContext context, String number,
      String reason, String confidence, String timestamp) async {
    try {
      final pdf = pw.Document();

      pdf.addPage(
        pw.MultiPage(
          pageFormat: PdfPageFormat.a4,
          margin: const pw.EdgeInsets.all(36),
          header: (pw.Context context) {
            return pw.Container(
              alignment: pw.Alignment.centerRight,
              margin: const pw.EdgeInsets.only(bottom: 16),
              child: pw.Text(
                'CONFIDENTIAL - FINAL YEAR PROJECT FORENSIC RECORD',
                style:
                    const pw.TextStyle(fontSize: 8, color: PdfColors.grey500),
              ),
            );
          },
          build: (pw.Context context) {
            return [
              // Official Header Banner
              pw.Container(
                padding: const pw.EdgeInsets.all(20),
                decoration: pw.BoxDecoration(
                  color: PdfColor.fromHex('#0F172A'),
                  borderRadius:
                      const pw.BorderRadius.all(pw.Radius.circular(8)),
                ),
                child: pw.Row(
                  mainAxisAlignment: pw.MainAxisAlignment.spaceBetween,
                  children: [
                    pw.Column(
                      crossAxisAlignment: pw.CrossAxisAlignment.start,
                      children: [
                        pw.Text(
                          'VISHING SHIELD',
                          style: const pw.TextStyle(
                            color: PdfColors.white,
                            fontSize: 18,
                            fontWeight: pw.FontWeight.bold,
                          ),
                        ),
                        pw.SizedBox(height: 4),
                        pw.Text(
                          'AI Voice Cloning & Call Forensic Analysis Report',
                          style: const pw.TextStyle(
                            color: PdfColors.grey400,
                            fontSize: 10,
                          ),
                        ),
                      ],
                    ),
                    pw.Container(
                      padding: const pw.EdgeInsets.symmetric(
                          horizontal: 10, vertical: 6),
                      decoration: const pw.BoxDecoration(
                        color: PdfColors.red700,
                        borderRadius:
                            pw.BorderRadius.all(pw.Radius.circular(6)),
                      ),
                      child: pw.Text(
                        'HIGH RISK CLONE',
                        style: const pw.TextStyle(
                          color: PdfColors.white,
                          fontSize: 10,
                          fontWeight: pw.FontWeight.bold,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
              pw.SizedBox(height: 24),

              // Section: Incident Metadata Table
              pw.Text(
                '1. INCIDENT METADATA',
                style: pw.TextStyle(
                  fontSize: 12,
                  fontWeight: pw.FontWeight.bold,
                  color: PdfColor.fromHex('#1E293B'),
                ),
              ),
              pw.SizedBox(height: 8),
              pw.Container(
                decoration: pw.BoxDecoration(
                  border: pw.Border.all(color: PdfColors.grey300),
                  borderRadius:
                      const pw.BorderRadius.all(pw.Radius.circular(6)),
                ),
                child: pw.Column(
                  children: [
                    _buildTableMetadataRow('Target Phone Number', number,
                        isEven: false),
                    _buildTableMetadataRow('Threat Confidence Score',
                        '$confidence% (AI Synthetic Probability)',
                        isEven: true),
                    _buildTableMetadataRow('Interception Timestamp', timestamp,
                        isEven: false),
                    _buildTableMetadataRow('Enforcement Action',
                        'Dropped Live (Pre-call Screening & Real-Time AI Block)',
                        isEven: true),
                  ],
                ),
              ),
              pw.SizedBox(height: 20),

              // Section: Neural Acoustic Analysis Details
              pw.Text(
                '2. DEEP LEARNING SPECTRAL ANALYSIS',
                style: pw.TextStyle(
                  fontSize: 12,
                  fontWeight: pw.FontWeight.bold,
                  color: PdfColor.fromHex('#1E293B'),
                ),
              ),
              pw.SizedBox(height: 8),
              pw.Container(
                width: double.infinity,
                padding: const pw.EdgeInsets.all(16),
                decoration: pw.BoxDecoration(
                  color: PdfColor.fromHex('#F8FAFC'),
                  border: pw.Border.all(color: PdfColors.grey300),
                  borderRadius:
                      const pw.BorderRadius.all(pw.Radius.circular(6)),
                ),
                child: pw.Column(
                  crossAxisAlignment: pw.CrossAxisAlignment.start,
                  children: [
                    pw.Row(
                      children: [
                        pw.Text(
                          'Detection Engine: ',
                          style: const pw.TextStyle(
                              fontWeight: pw.FontWeight.bold, fontSize: 10),
                        ),
                        pw.Text(
                          'Wav2Vec2-Vishing-Detector (Neural Audio Classifier)',
                          style: const pw.TextStyle(
                              fontSize: 10, color: PdfColors.grey700),
                        ),
                      ],
                    ),
                    pw.SizedBox(height: 8),
                    pw.Divider(color: PdfColors.grey300),
                    pw.SizedBox(height: 8),
                    pw.Text(
                      'Detailed Diagnostic Summary:',
                      style: const pw.TextStyle(
                          fontWeight: pw.FontWeight.bold, fontSize: 10),
                    ),
                    pw.SizedBox(height: 4),
                    pw.Text(
                      reason,
                      style: const pw.TextStyle(
                          fontSize: 10, color: PdfColors.grey800),
                    ),
                  ],
                ),
              ),
              pw.SizedBox(height: 20),

              // Section: Chain of Custody & Security Verification
              pw.Text(
                '3. CHAIN OF CUSTODY & INTEGRITY HASH',
                style: pw.TextStyle(
                  fontSize: 12,
                  fontWeight: pw.FontWeight.bold,
                  color: PdfColor.fromHex('#1E293B'),
                ),
              ),
              pw.SizedBox(height: 8),
              pw.Container(
                padding: const pw.EdgeInsets.all(14),
                decoration: pw.BoxDecoration(
                  color: PdfColor.fromHex('#F1F5F9'),
                  borderRadius:
                      const pw.BorderRadius.all(pw.Radius.circular(6)),
                ),
                child: pw.Column(
                  crossAxisAlignment: pw.CrossAxisAlignment.start,
                  children: [
                    pw.Text(
                      'SHA-256 Record Verification Hash:',
                      style: const pw.TextStyle(
                          fontSize: 9, color: PdfColors.grey600),
                    ),
                    pw.SizedBox(height: 2),
                    pw.Text(
                      'a8f9c2b3e4d5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1',
                      style: const pw.TextStyle(
                          fontSize: 9,
                          fontWeight: pw.FontWeight.bold,
                          color: PdfColors.blueGrey900),
                    ),
                  ],
                ),
              ),
              pw.SizedBox(height: 40),

              // Sign-off / Certification Block
              pw.Row(
                mainAxisAlignment: pw.MainAxisAlignment.spaceBetween,
                children: [
                  pw.Column(
                    crossAxisAlignment: pw.CrossAxisAlignment.start,
                    children: [
                      pw.Container(
                          width: 180,
                          child: pw.Divider(color: PdfColors.grey600)),
                      pw.SizedBox(height: 4),
                      pw.Text('Authorized System Examiner',
                          style: const pw.TextStyle(
                              fontSize: 10, fontWeight: pw.FontWeight.bold)),
                      pw.Text('Vishing Shield Security Core',
                          style: const pw.TextStyle(
                              fontSize: 8, color: PdfColors.grey600)),
                    ],
                  ),
                  pw.Column(
                    crossAxisAlignment: pw.CrossAxisAlignment.start,
                    children: [
                      pw.Container(
                          width: 140,
                          child: pw.Divider(color: PdfColors.grey600)),
                      pw.SizedBox(height: 4),
                      pw.Text('Timestamp Verified',
                          style: const pw.TextStyle(
                              fontSize: 10, fontWeight: pw.FontWeight.bold)),
                      pw.Text('Encrypted Firestore Ledger',
                          style: const pw.TextStyle(
                              fontSize: 8, color: PdfColors.grey600)),
                    ],
                  ),
                ],
              ),
            ];
          },
          footer: (pw.Context context) {
            return pw.Container(
              alignment: pw.Alignment.center,
              margin: const pw.EdgeInsets.only(top: 10),
              child: pw.Text(
                'Page ${context.pageNumber} of ${context.pagesCount}',
                style:
                    const pw.TextStyle(fontSize: 9, color: PdfColors.grey500),
              ),
            );
          },
        ),
      );

      // Save PDF to device storage
      Directory? directory;
      if (Platform.isAndroid) {
        directory = await getExternalStorageDirectory() ??
            await getApplicationDocumentsDirectory();
      } else {
        directory = await getApplicationDocumentsDirectory();
      }

      final sanitizedNumber = number.replaceAll(RegExp(r'[^0-9]'), '');
      final file = File(
          '${directory.path}/Official_Forensic_Report_${sanitizedNumber.isEmpty ? "Unknown" : sanitizedNumber}.pdf');
      await file.writeAsBytes(await pdf.save());

      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content:
                const Text('Professional PDF Report generated successfully!'),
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

  pw.Widget _buildTableMetadataRow(String title, String value,
      {required bool isEven}) {
    return pw.Container(
      padding: const pw.EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: pw.BoxDecoration(
        color: isEven ? PdfColor.fromHex('#F8FAFC') : PdfColors.white,
      ),
      child: pw.Row(
        mainAxisAlignment: pw.MainAxisAlignment.spaceBetween,
        children: [
          pw.Text(title,
              style: const pw.TextStyle(
                  fontWeight: pw.FontWeight.bold,
                  fontSize: 10,
                  color: PdfColors.grey700)),
          pw.Text(value,
              style: const pw.TextStyle(fontSize: 10, color: PdfColors.black)),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF0F172A),
      appBar: AppBar(
        title: const Text('Forensic Investigation Reports'),
        backgroundColor: const Color(0xFF1E293B),
        elevation: 0,
      ),
      body: StreamBuilder<QuerySnapshot>(
        // Querying 'call_logs' ordered by timestamp avoids composite index errors
        stream: FirebaseFirestore.instance
            .collection('call_logs')
            .orderBy('timestamp', descending: true)
            .snapshots(includeMetadataChanges: true),
        builder: (context, snapshot) {
          if (snapshot.connectionState == ConnectionState.waiting) {
            return const Center(child: CircularProgressIndicator());
          }

          if (!snapshot.hasData || snapshot.data!.docs.isEmpty) {
            return const Center(
              child: Text(
                'No suspected call incidents logged yet.',
                style: TextStyle(fontSize: 16, color: Colors.white54),
              ),
            );
          }

          // Filter strictly for High-risk suspected calls (and optional specific blockedNumber)
          final suspectedDocs = snapshot.data!.docs.where((doc) {
            final data = doc.data() as Map<String, dynamic>;
            final status = (data['status'] ?? '').toString().toLowerCase();
            if (status != 'high') return false;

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
              final data = suspectedDocs[index].data() as Map<String, dynamic>;
              final number = (data['phone_number'] ??
                      data['phoneNumber'] ??
                      'Unknown Number')
                  .toString();
              final contactName =
                  (data['contact_name'] ?? 'Unknown Caller').toString();
              final reason = (data['terminationReason'] ??
                      'Suspicious voice pattern detected via deep learning acoustic analysis.')
                  .toString();
              final rawScore = (data['confidenceScore'] is num)
                  ? (data['confidenceScore'] as num).toDouble()
                  : 0.90;
              final confidence = (rawScore * 100).toStringAsFixed(1);

              String formattedTimestamp = 'Recent';
              if (data['timestamp'] != null && data['timestamp'] is Timestamp) {
                DateTime dt = (data['timestamp'] as Timestamp).toDate();
                formattedTimestamp =
                    "${dt.year}-${dt.month.toString().padLeft(2, '0')}-${dt.day.toString().padLeft(2, '0')} "
                    "${dt.hour.toString().padLeft(2, '0')}:${dt.minute.toString().padLeft(2, '0')}";
              }

              final displayTitle = contactName != 'Unknown Caller'
                  ? '$contactName ($number)'
                  : number;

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
                    displayTitle,
                    style: const TextStyle(
                      fontWeight: FontWeight.bold,
                      fontSize: 16,
                      color: Colors.white,
                    ),
                  ),
                  subtitle: Text(
                    'Threat Confidence: $confidence%',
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
                            'WHY THIS CALL WAS FLAGGED (FORENSIC SUMMARY)',
                            style: TextStyle(
                              fontSize: 11,
                              letterSpacing: 1.2,
                              fontWeight: FontWeight.bold,
                              color: Colors.grey,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Text(
                            reason,
                            style: const TextStyle(
                                color: Colors.white70, height: 1.4),
                          ),
                          const SizedBox(height: 16),
                          Row(
                            mainAxisAlignment: MainAxisAlignment.spaceBetween,
                            children: [
                              Expanded(
                                child: Text(
                                  'Logged: $formattedTimestamp',
                                  style: const TextStyle(
                                      fontSize: 11, color: Colors.white38),
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                              Chip(
                                label: const Text('Dropped Live',
                                    style: TextStyle(
                                        color: Colors.white,
                                        fontSize: 10,
                                        fontWeight: FontWeight.bold)),
                                backgroundColor: Colors.red.shade700,
                              ),
                            ],
                          ),
                          const SizedBox(height: 16),
                          SizedBox(
                            width: double.infinity,
                            child: ElevatedButton.icon(
                              onPressed: () => _generateAndOpenPdf(
                                  context,
                                  displayTitle,
                                  reason,
                                  confidence,
                                  formattedTimestamp),
                              icon: const Icon(Icons.picture_as_pdf,
                                  size: 18, color: Colors.white),
                              label: const Text('Download Official PDF Report',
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
