import 'package:pdf/pdf.dart';
import 'package:pdf/widgets.dart' as pw;
import '../models/call_report.dart';
import 'myt_time.dart';

/// A PDF of saved values only. It certifies nothing and makes no hash of its own.
pw.Document buildCallReportPdf(CallReport report, DateTime madeAt,
    {bool compress = true}) {
  final pdf = pw.Document(compress: compress);
  pdf.addPage(
    pw.MultiPage(
      pageFormat: PdfPageFormat.a4,
      margin: const pw.EdgeInsets.all(36),
      footer: (context) => pw.Center(
        child: pw.Text('Page ${context.pageNumber} of ${context.pagesCount}',
            style: const pw.TextStyle(fontSize: 9)),
      ),
      build: (context) => [
        pw.Text('Vishing Shield call report',
            style: const pw.TextStyle(fontSize: 18, fontWeight: pw.FontWeight.bold)),
        pw.SizedBox(height: 4),
        pw.Text('Made on the phone: ${formatMyt(madeAt)}',
            style: const pw.TextStyle(fontSize: 10)),
        pw.SizedBox(height: 16),
        pw.Table(
          border: pw.TableBorder.all(color: PdfColors.grey400),
          columnWidths: const {
            0: pw.FixedColumnWidth(140),
            1: pw.FlexColumnWidth(),
          },
          children: [
            for (final (label, value) in report.rows)
              pw.TableRow(children: [
                pw.Padding(
                  padding: const pw.EdgeInsets.all(7),
                  child: pw.Text(label,
                      style: const pw.TextStyle(
                          fontSize: 10, fontWeight: pw.FontWeight.bold)),
                ),
                pw.Padding(
                  padding: const pw.EdgeInsets.all(7),
                  child:
                      pw.Text(value, style: const pw.TextStyle(fontSize: 10)),
                ),
              ]),
          ],
        ),
        pw.SizedBox(height: 16),
        pw.Text(
          'The risk is a model score, not proof. 50% is the point where the '
          'model starts to call a voice AI-generated. This file copies the '
          'saved call log. It has not been checked by an examiner.',
          style: const pw.TextStyle(fontSize: 9),
        ),
      ],
    ),
  );
  return pdf;
}
