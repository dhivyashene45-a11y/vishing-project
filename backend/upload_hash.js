// upload_hash.js
const admin = require('firebase-admin');
const { initializeApp, cert } = require('firebase-admin/app');
const { getFirestore, FieldValue } = require('firebase-admin/firestore');
const crypto = require('crypto');
const fs = require('fs');

// 1. Initialize Firebase Admin SDK using your service account key
const serviceAccount = require('./vishing-project-fyp-firebase-adminsdk-fbsvc-6271e97e01.json');

const app = initializeApp({
  credential: cert(serviceAccount)
});

const db = getFirestore(app);

// 2. Function to compute SHA-256 and update Firestore
async function uploadSHA256(filePath, docId) {
    if (!fs.existsSync(filePath)) {
        console.error(`File not found: ${filePath}`);
        return;
    }

    // Read file & compute SHA-256
    const fileBuffer = fs.readFileSync(filePath);
    const sha256Hash = crypto.createHash('sha256').update(fileBuffer).digest('hex');

    // Push to Firestore
    await db.collection('call_logs').doc(docId).set({
        sha256_hash: sha256Hash,
        hash_algorithm: 'SHA-256',
        updated_at: getFirestore.FieldValue.serverTimestamp()
    }, { merge: true });

    console.log(`Success! File ${filePath} hash (${sha256Hash}) saved to Firestore doc '${docId}'.`);
}

// Example Usage: uploadSHA256('path/to/audio.wav', 'CALL-2026-001');
uploadSHA256('./sample_call.wav', 'CALL-2026-001');