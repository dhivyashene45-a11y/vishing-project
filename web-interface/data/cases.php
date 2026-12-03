<?php
// data/cases.php - Single Source of Truth for All Forensic Cases
// Every page reads from this file so case IDs stay consistent.

$FORENSIC_CASES = [

    'VF-2026-0041' => [
        'case_id'      => 'VF-2026-0041',
        'call_id'      => 'CALL-2026-0041',
        'phone_number' => '+60123456789',
        'duration'     => '01:42',
        'timestamp'    => '2026-10-01 14:32:05',
        'analysed_at'  => '2026-10-01 14:32:41',
        'verdict'      => 'SPOOF',
        'confidence'   => 96.4,
        'risk_score'   => 96,
        'risk_label'   => 'HIGH',
        'status'       => 'VERIFIED',
        'sealed'       => true,
        'audio_hash'   => '3a9f2c8b4d1e6f9a2c5b8d3e6f9a2c5b8d3e6f9a2c5b8d3e6f9a2c5b8d3e6f',
        'last_accessed_by' => 'INV-001',
        'last_accessed_at' => '2026-10-01 15:00:12',
        'custody_chain' => [
            ['action' => 'CREATED',    'timestamp' => '2026-10-01 14:32:05', 'user' => 'System',   'ip' => '192.168.1.1', 'notes' => 'Recording saved, hash generated'],
            ['action' => 'ANALYSED',   'timestamp' => '2026-10-01 14:32:41', 'user' => 'AI Engine','ip' => '192.168.1.1', 'notes' => 'Wav2Vec2 inference completed'],
            ['action' => 'VIEWED',     'timestamp' => '2026-10-01 15:00:12', 'user' => 'INV-001',  'ip' => '203.106.x.x', 'notes' => 'Report opened in dashboard'],
            ['action' => 'VERIFIED',   'timestamp' => '2026-10-01 15:02:44', 'user' => 'INV-001',  'ip' => '203.106.x.x', 'notes' => 'Hash verification passed'],
            ['action' => 'DOWNLOADED', 'timestamp' => '2026-10-01 15:05:30', 'user' => 'INV-001',  'ip' => '203.106.x.x', 'notes' => 'PDF report exported'],
        ],
        'audio_features' => [
            ['name' => 'Pitch Stability',      'value' => 'Abnormally Stable',  'severity' => 'HIGH'],
            ['name' => 'Formant Transitions',  'value' => 'Overly Clean',       'severity' => 'HIGH'],
            ['name' => 'Spectral Energy',      'value' => 'Concentrated',       'severity' => 'MEDIUM'],
        ],
    ],

    'VF-2026-0042' => [
        'case_id'      => 'VF-2026-0042',
        'call_id'      => 'CALL-2026-0042',
        'phone_number' => '+60119876543',
        'duration'     => '03:10',
        'timestamp'    => '2026-10-01 15:10:00',
        'analysed_at'  => '2026-10-01 15:10:35',
        'verdict'      => 'SUSPICIOUS',
        'confidence'   => 71.2,
        'risk_score'   => 65,
        'risk_label'   => 'MEDIUM',
        'status'       => 'PENDING',
        'sealed'       => false,
        'audio_hash'   => 'b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8',
        'last_accessed_by' => 'INV-001',
        'last_accessed_at' => '2026-10-01 15:11:00',
        'custody_chain' => [
            ['action' => 'CREATED',  'timestamp' => '2026-10-01 15:10:00', 'user' => 'System',    'ip' => '192.168.1.1', 'notes' => 'Recording saved, hash generated'],
            ['action' => 'ANALYSED', 'timestamp' => '2026-10-01 15:10:35', 'user' => 'AI Engine', 'ip' => '192.168.1.1', 'notes' => 'Partial indicators detected'],
        ],
        'audio_features' => [
            ['name' => 'Pitch Stability',      'value' => 'Slightly Regular',  'severity' => 'MEDIUM'],
            ['name' => 'Formant Transitions',  'value' => 'Some Smoothing',    'severity' => 'MEDIUM'],
        ],
    ],

    'VF-2026-0043' => [
        'case_id'      => 'VF-2026-0043',
        'call_id'      => 'CALL-2026-0043',
        'phone_number' => '+60312345678',
        'duration'     => '05:12',
        'timestamp'    => '2026-10-01 16:00:00',
        'analysed_at'  => '2026-10-01 16:00:22',
        'verdict'      => 'AUTHENTIC',
        'confidence'   => 88.7,
        'risk_score'   => 15,
        'risk_label'   => 'LOW',
        'status'       => 'VERIFIED',
        'sealed'       => true,
        'audio_hash'   => 'c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2',
        'last_accessed_by' => 'INV-001',
        'last_accessed_at' => '2026-10-01 16:05:00',
        'custody_chain' => [
            ['action' => 'CREATED',  'timestamp' => '2026-10-01 16:00:00', 'user' => 'System',    'ip' => '192.168.1.1', 'notes' => 'Recording saved, hash generated'],
            ['action' => 'ANALYSED', 'timestamp' => '2026-10-01 16:00:22', 'user' => 'AI Engine', 'ip' => '192.168.1.1', 'notes' => 'Natural voice confirmed'],
            ['action' => 'VERIFIED', 'timestamp' => '2026-10-01 16:05:00', 'user' => 'INV-001',   'ip' => '203.106.x.x', 'notes' => 'Integrity check passed'],
        ],
        'audio_features' => [
            ['name' => 'Pitch Stability',      'value' => 'Natural Variation',  'severity' => 'LOW'],
            ['name' => 'Formant Transitions',  'value' => 'Natural',            'severity' => 'LOW'],
        ],
    ],

];

if (!function_exists('getCase')) {
    // Helper: get case by ID, fallback to first case
    function getCase($id) {
        global $FORENSIC_CASES;
        return $FORENSIC_CASES[$id] ?? reset($FORENSIC_CASES);
    }
}

if (!function_exists('getAllCaseIds')) {
    // Helper: list of all case IDs
    function getAllCaseIds() {
        global $FORENSIC_CASES;
        return array_keys($FORENSIC_CASES);
    }
}