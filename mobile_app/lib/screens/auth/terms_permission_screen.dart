import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:permission_handler/permission_handler.dart';
import '../../screens/home_screen.dart';
import '../../theme/app_theme.dart';

class TermsPermissionScreen extends StatefulWidget {
  const TermsPermissionScreen({super.key});

  @override
  State<TermsPermissionScreen> createState() => _TermsPermissionScreenState();
}

class _TermsPermissionScreenState extends State<TermsPermissionScreen> {
  static const MethodChannel _roleChannel =
      MethodChannel('com.example.vishing_shield/role');

  static const String _defaultInvestigatorEmail =
      'investigator@vishingforensics.org';

  bool _isTermsAccepted = false;
  bool _isInvestigatorConsentGiven = false;
  bool _isSaving = false;
  String? _errorMessage;

  Future<bool> _requestSystemPermissions() async {
    Map<Permission, PermissionStatus> statuses = await [
      Permission.phone,
      Permission.microphone,
      Permission.notification,
    ].request();

    try {
      await _roleChannel.invokeMethod('requestRole');
    } catch (e) {
      debugPrint('Role request error: $e');
    }

    return (statuses[Permission.phone]?.isGranted ?? false) &&
        (statuses[Permission.microphone]?.isGranted ?? false);
  }

  Future<void> _handleConsentAndProceed() async {
    if (!_isTermsAccepted) {
      setState(() {
        _errorMessage =
            'You must accept the Terms of Service to use Vishing Shield.';
      });
      return;
    }

    setState(() {
      _isSaving = true;
      _errorMessage = null;
    });

    try {
      bool sysPermissionsGranted = await _requestSystemPermissions();

      if (!sysPermissionsGranted) {
        setState(() {
          _errorMessage =
              'System permissions were denied. Please allow Phone & Microphone access.';
        });
        return;
      }

      final user = FirebaseAuth.instance.currentUser;
      if (user != null) {
        final batch = FirebaseFirestore.instance.batch();

        // 1. Update user profile document in 'users' collection
        final userRef =
            FirebaseFirestore.instance.collection('users').doc(user.uid);
        batch.set(
            userRef,
            {
              'uid': user.uid,
              'email': user.email,
              'termsAccepted': true,
              'investigatorConsentGranted': _isInvestigatorConsentGiven,
              'investigatorEmail': _isInvestigatorConsentGiven
                  ? _defaultInvestigatorEmail
                  : null,
              'investigatorSharingPermission': _isInvestigatorConsentGiven,
              'investigator_access_granted': _isInvestigatorConsentGiven,
              'investigator_status':
                  _isInvestigatorConsentGiven ? 'pending' : 'none',
              'onboardingCompleted': true,
              'updatedAt': FieldValue.serverTimestamp(),
            },
            SetOptions(merge: true));

        // 2. Synchronize request into 'investigator_requests' collection
        final requestRef = FirebaseFirestore.instance
            .collection('investigator_requests')
            .doc(user.uid);

        if (_isInvestigatorConsentGiven) {
          batch.set(
              requestRef,
              {
                'userId': user.uid,
                'userUid': user.uid,
                'userEmail': user.email,
                'investigatorEmail': _defaultInvestigatorEmail,
                'status': 'pending', // Matches PHP query filter
                'requestedAt': FieldValue.serverTimestamp(),
              },
              SetOptions(merge: true));
        } else {
          batch.delete(requestRef);
        }

        await batch.commit();
      }

      if (mounted) {
        Navigator.of(context).pushReplacement(
          MaterialPageRoute(
            builder: (context) => const HomeScreen(),
          ),
        );
      }
    } catch (e) {
      setState(() => _errorMessage = 'Failed to save configuration: $e');
    } finally {
      if (mounted) setState(() => _isSaving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.background,
      appBar: AppBar(
        title: const Text('Permissions & Terms'),
        backgroundColor: AppTheme.surface,
        elevation: 0,
        automaticallyImplyLeading: false,
        actions: [
          IconButton(
            icon: const Icon(Icons.logout),
            tooltip: 'Sign Out',
            onPressed: () async {
              await FirebaseAuth.instance.signOut();
            },
          ),
        ],
      ),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(24.0),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                child: SingleChildScrollView(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Center(
                        child: Icon(
                          Icons.security_outlined,
                          size: 60,
                          color: AppTheme.accent,
                        ),
                      ),
                      const SizedBox(height: 16),
                      const Center(
                        child: Text(
                          'App Setup & Legal Consent',
                          textAlign: TextAlign.center,
                          style: TextStyle(
                            fontSize: 22,
                            fontWeight: FontWeight.bold,
                            color: AppTheme.textPrimary,
                          ),
                        ),
                      ),
                      const SizedBox(height: 24),

                      // Section 1: Terms of Service
                      Container(
                        padding: const EdgeInsets.all(16),
                        decoration: BoxDecoration(
                          color: AppTheme.surface,
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(color: Colors.white10),
                        ),
                        child: const Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Terms of Service',
                              style: TextStyle(
                                fontWeight: FontWeight.bold,
                                fontSize: 15,
                                color: AppTheme.textPrimary,
                              ),
                            ),
                            SizedBox(height: 8),
                            Text(
                              'Vishing Shield analyzes incoming calls locally on your phone to protect against synthetic voice cloning and AI scam calls.',
                              style: TextStyle(
                                fontSize: 13,
                                color: AppTheme.textLight,
                                height: 1.4,
                              ),
                            ),
                          ],
                        ),
                      ),

                      const SizedBox(height: 12),

                      CheckboxListTile(
                        value: _isTermsAccepted,
                        activeColor: AppTheme.accent,
                        contentPadding: EdgeInsets.zero,
                        title: const Text(
                          'I accept the Terms of Service (Required)',
                          style: TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w600,
                            color: AppTheme.textPrimary,
                          ),
                        ),
                        onChanged: (val) {
                          setState(() => _isTermsAccepted = val ?? false);
                        },
                      ),

                      const Divider(color: Colors.white10, height: 28),

                      // Section 2: Investigator Forensic Data Sharing (Optional)
                      Container(
                        padding: const EdgeInsets.all(16),
                        decoration: BoxDecoration(
                          color: AppTheme.surface,
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(
                            color: _isInvestigatorConsentGiven
                                ? AppTheme.accent
                                : Colors.white10,
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Row(
                              children: [
                                Icon(Icons.assignment_ind_outlined,
                                    size: 20, color: AppTheme.accent),
                                SizedBox(width: 8),
                                Text(
                                  'Forensic Investigation Access (Optional)',
                                  style: TextStyle(
                                    fontWeight: FontWeight.bold,
                                    fontSize: 15,
                                    color: AppTheme.textPrimary,
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 8),
                            const Text(
                              'If enabled, detected vishing threat logs and audio features will be forwarded to the designated cybercrime investigator.',
                              style: TextStyle(
                                fontSize: 13,
                                color: AppTheme.textLight,
                                height: 1.4,
                              ),
                            ),
                            if (_isInvestigatorConsentGiven) ...[
                              const SizedBox(height: 12),
                              Container(
                                padding: const EdgeInsets.all(10),
                                decoration: BoxDecoration(
                                  color: AppTheme.accent.withValues(alpha: 0.1),
                                  borderRadius: BorderRadius.circular(8),
                                ),
                                child: const Row(
                                  children: [
                                    Icon(Icons.mark_email_read_outlined,
                                        size: 18, color: AppTheme.accent),
                                    SizedBox(width: 8),
                                    Expanded(
                                      child: Text(
                                        'Recipient: $_defaultInvestigatorEmail',
                                        style: TextStyle(
                                          fontSize: 12,
                                          fontWeight: FontWeight.bold,
                                          color: AppTheme.accent,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),

                      const SizedBox(height: 12),

                      CheckboxListTile(
                        value: _isInvestigatorConsentGiven,
                        activeColor: AppTheme.accent,
                        contentPadding: EdgeInsets.zero,
                        title: const Text(
                          'Authorize sharing forensic logs with investigator',
                          style: TextStyle(
                            fontSize: 14,
                            color: AppTheme.textPrimary,
                          ),
                        ),
                        onChanged: (val) {
                          setState(
                            () => _isInvestigatorConsentGiven = val ?? false,
                          );
                        },
                      ),

                      if (_errorMessage != null) ...[
                        const SizedBox(height: 16),
                        Container(
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            color: AppTheme.danger.withValues(alpha: 0.1),
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Text(
                            _errorMessage!,
                            style: const TextStyle(
                              color: AppTheme.danger,
                              fontSize: 13,
                            ),
                            textAlign: TextAlign.center,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
              ElevatedButton(
                onPressed: _isSaving ? null : _handleConsentAndProceed,
                style: ElevatedButton.styleFrom(
                  backgroundColor: AppTheme.accent,
                  padding: const EdgeInsets.symmetric(vertical: 16),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12),
                  ),
                ),
                child: _isSaving
                    ? const SizedBox(
                        height: 22,
                        width: 22,
                        child: CircularProgressIndicator(
                          color: Colors.white,
                          strokeWidth: 2,
                        ),
                      )
                    : const Text(
                        'Continue to Dashboard',
                        style: TextStyle(
                          color: Colors.white,
                          fontSize: 16,
                          fontWeight: FontWeight.bold,
                        ),
                      ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
