import 'package:flutter/material.dart';
import 'package:cloud_firestore/cloud_firestore.dart';
import '../models/call_report.dart';
import '../services/call_log_service.dart';
import '../services/scam_list.dart';
import '../theme/app_theme.dart';
import '../utils/myt_time.dart';
import 'forensic_report_screen.dart';
import '../services/api_error.dart';

class CallHistoryScreen extends StatefulWidget {
  const CallHistoryScreen({super.key});

  @override
  State<CallHistoryScreen> createState() => _CallHistoryScreenState();
}

class _CallHistoryScreenState extends State<CallHistoryScreen> {
  final _logs = CallLogService.ownLogs();
  String _filter = 'All';
  final List<String> _filters = [
    'All',
    'High',
    'Normal',
    'Uncertain',
    'No speech'
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.background,
      appBar: AppBar(
        title: const Text('Call Security Logs'),
        backgroundColor: AppTheme.surface,
        elevation: 0,
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.all(12),
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(
                children: _filters.map((filter) {
                  final isSelected = _filter == filter;
                  return Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      label: Text(filter),
                      selected: isSelected,
                      onSelected: (selected) {
                        if (selected) setState(() => _filter = filter);
                      },
                      selectedColor: AppTheme.accent,
                      backgroundColor: AppTheme.surface,
                      labelStyle: TextStyle(
                        color:
                            isSelected ? Colors.white : AppTheme.textSecondary,
                        fontWeight:
                            isSelected ? FontWeight.bold : FontWeight.normal,
                      ),
                    ),
                  );
                }).toList(),
              ),
            ),
          ),
          Expanded(
            child: StreamBuilder<QuerySnapshot<Map<String, dynamic>>>(
              stream: _logs,
              builder: (context, snapshot) {
                if (snapshot.connectionState == ConnectionState.waiting) {
                  return const Center(child: CircularProgressIndicator());
                }
                if (snapshot.hasError) {
                  return Center(
                    child: Text(
                      firestoreErrorMessage(
                          snapshot.error, 'Call logs could not be loaded.'),
                      style: const TextStyle(color: AppTheme.textMuted),
                    ),
                  );
                }

                if (!snapshot.hasData || snapshot.data!.docs.isEmpty) {
                  return const Center(
                    child: Text(
                      'No call logs recorded yet.',
                      style: TextStyle(color: AppTheme.textMuted),
                    ),
                  );
                }

                final docs = CallLogService.newestFirst(snapshot.data!);

                final filteredDocs = docs.where((doc) {
                  if (_filter == 'All') return true;
                  final data = doc.data();
                  final status = (data['status'] ?? 'Normal').toString();
                  return status.toLowerCase() == _filter.toLowerCase();
                }).toList();

                if (filteredDocs.isEmpty) {
                  return const Center(
                    child: Text(
                      'No call logs matching filter',
                      style: TextStyle(color: AppTheme.textMuted),
                    ),
                  );
                }

                return ListView.builder(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
                  itemCount: filteredDocs.length,
                  itemBuilder: (context, index) {
                    final data = filteredDocs[index].data();
                    final String status = data['status'] ?? 'Normal';
                    final String number =
                        data['phone_number'] ?? 'Unknown Number';
                    final String contactName =
                        data['contact_name'] ?? 'Unknown Caller';
                    final String contactType = data['contact_type'] ??
                        (contactName == 'Unknown Caller'
                            ? 'Unknown'
                            : 'Saved Contact');
                    final report = CallReport.fromLog(data);
                    final bool isHigh = report.verdict == 'SPOOF' ||
                        report.verdict == 'BLOCKED';
                    final Color color = isHigh
                        ? AppTheme.danger
                        : report.verdict == 'AUTHENTIC'
                            ? Colors.green
                            : Colors.grey;

                    String formattedTime = 'Time not recorded';
                    if (data['timestamp'] != null &&
                        data['timestamp'] is Timestamp) {
                      DateTime dt = (data['timestamp'] as Timestamp).toDate();
                      formattedTime = formatMyt(dt);
                    }

                    return Container(
                      margin: const EdgeInsets.only(bottom: 10),
                      child: Material(
                        color: AppTheme.surface,
                        borderRadius: BorderRadius.circular(16),
                        clipBehavior: Clip.antiAlias,
                        child: InkWell(
                          onTap: () {
                            Navigator.push(
                              context,
                              MaterialPageRoute(
                                builder: (context) => ForensicReportScreen(
                                  blockedNumber: number,
                                ),
                              ),
                            );
                          },
                          child: Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 16,
                              vertical: 12,
                            ),
                            decoration: BoxDecoration(
                              borderRadius: BorderRadius.circular(16),
                              border: Border.all(
                                color: color.withValues(alpha: 0.3),
                              ),
                            ),
                            child: Row(
                              children: [
                                CircleAvatar(
                                  backgroundColor:
                                      color.withValues(alpha: 0.15),
                                  child: Icon(
                                    isHigh
                                        ? Icons.warning_amber_rounded
                                        : report.verdict == 'AUTHENTIC'
                                            ? Icons.check_circle_outline
                                            : Icons.help_outline,
                                    color: color,
                                  ),
                                ),
                                const SizedBox(width: 12),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        contactName.isEmpty ||
                                                contactName == 'Unknown Caller'
                                            ? number
                                            : contactName,
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: const TextStyle(
                                          color: AppTheme.textPrimary,
                                          fontWeight: FontWeight.bold,
                                        ),
                                      ),
                                      const SizedBox(height: 4),
                                      Text(
                                        "${report.label} • ${report.numberVerified == null ? contactType : report.numberVerified! ? 'In-app, verified number' : 'In-app, not verified'}",
                                        style: TextStyle(
                                          color: color,
                                          fontSize: 12,
                                        ),
                                      ),
                                      if ((data['terminationReason'] ?? '')
                                          .toString()
                                          .startsWith(
                                              'Blocked: flagged by investigator')) ...[
                                        const SizedBox(height: 2),
                                        Text(
                                          (data['terminationReason'] as String)
                                              .split(' - ')
                                              .first,
                                          style: const TextStyle(
                                              color: AppTheme.danger,
                                              fontSize: 12),
                                        ),
                                        _AllowNumberButton(number: number),
                                      ],
                                      if (report.autoRejected) ...[
                                        const SizedBox(height: 2),
                                        Text(
                                          report.reason.substring(
                                              9), // without "Blocked: "
                                          style: const TextStyle(
                                              color: AppTheme.danger,
                                              fontSize: 12),
                                        ),
                                      ],
                                      const SizedBox(height: 2),
                                      Text(
                                        formattedTime,
                                        style: const TextStyle(
                                            color: AppTheme.textMuted,
                                            fontSize: 10),
                                      ),
                                    ],
                                  ),
                                ),
                                const SizedBox(width: 8),
                                Container(
                                  padding: const EdgeInsets.symmetric(
                                      horizontal: 8, vertical: 4),
                                  decoration: BoxDecoration(
                                    color: color.withValues(alpha: 0.15),
                                    borderRadius: BorderRadius.circular(8),
                                  ),
                                  child: Text(
                                    status,
                                    style: TextStyle(
                                      color: color,
                                      fontSize: 11,
                                      fontWeight: FontWeight.bold,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                    );
                  },
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

/// "Allow this number": overrides the investigator blocklist on this phone only.
class _AllowNumberButton extends StatefulWidget {
  final String number;
  const _AllowNumberButton({required this.number});

  @override
  State<_AllowNumberButton> createState() => _AllowNumberButtonState();
}

class _AllowNumberButtonState extends State<_AllowNumberButton> {
  bool? _allowed;

  @override
  void initState() {
    super.initState();
    ScamList.isAllowed(widget.number).then((v) {
      if (mounted) setState(() => _allowed = v);
    });
  }

  Future<void> _allow() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Allow this number?'),
        content: Text(
            '${widget.number} was flagged by an investigator. If you allow it, '
            'its calls will ring on this phone again (with a HIGH risk warning).'),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel')),
          TextButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Allow')),
        ],
      ),
    );
    if (ok != true) return;
    await ScamList.allow(widget.number);
    if (mounted) setState(() => _allowed = true);
  }

  @override
  Widget build(BuildContext context) {
    if (_allowed == null) return const SizedBox.shrink();
    if (_allowed!) {
      return const Text('Allowed on this phone',
          style: TextStyle(color: AppTheme.textMuted, fontSize: 11));
    }
    return Align(
      alignment: Alignment.centerLeft,
      child: TextButton(
        style: TextButton.styleFrom(
            padding: EdgeInsets.zero, minimumSize: const Size(0, 28)),
        onPressed: _allow,
        child: const Text('Allow this number', style: TextStyle(fontSize: 12)),
      ),
    );
  }
}
