import 'package:flutter/material.dart';
import '../theme/app_theme.dart';

class RiskBadge extends StatelessWidget {
  final double score;
  final String label;
  final String source;

  const RiskBadge({
    super.key,
    required this.score,
    required this.label,
    required this.source,
  });

  @override
  Widget build(BuildContext context) {
    final Color color = _getRiskColor();

    return Container(
      width: 170,
      height: 170,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: LinearGradient(
          colors: [
            color.withValues(alpha: 0.25),
            color.withValues(alpha: 0.05),
          ],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        border: Border.all(
          color: color,
          width: 3,
        ),
        boxShadow: [
          BoxShadow(
            color: color.withValues(alpha: 0.2),
            blurRadius: 25,
            spreadRadius: 4,
          ),
        ],
      ),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Text(
            _getRiskIcon(),
            style: const TextStyle(fontSize: 26),
          ),
          const SizedBox(height: 2),
          Text(
            '${score.toInt()}%',
            style: TextStyle(
              color: color,
              fontSize: 34,
              fontWeight: FontWeight.bold,
            ),
          ),
          Text(
            label.toUpperCase(),
            style: TextStyle(
              color: color,
              fontSize: 13,
              fontWeight: FontWeight.bold,
              letterSpacing: 0.8,
            ),
          ),
          if (source.isNotEmpty) ...[
            const SizedBox(height: 4),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: Text(
                source,
                textAlign: TextAlign.center,
                style: const TextStyle(
                  color: AppTheme.textLight,
                  fontSize: 10,
                ),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ]
        ],
      ),
    );
  }

  Color _getRiskColor() {
    if (score >= 70) return AppTheme.highRisk;
    if (score >= 40) return AppTheme.mediumRisk;
    return AppTheme.lowRisk;
  }

  String _getRiskIcon() {
    if (score >= 70) return '🛑';
    if (score >= 40) return '⚠️';
    return '✅';
  }
}
