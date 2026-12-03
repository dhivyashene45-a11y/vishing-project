# Task: In-app VoIP calls with LIVE AI-voice (deepfake) detection – earpiece mode

Read `CLAUDE_CODE_PROMPT.md` (project context) first if it exists in the repo root. This task adds a new feature on top of the existing system; do **not** break existing features.

## 0. How to work (important)
1. **Explore first, change nothing.** Read `mobile_app/` (Flutter), `backend/` (FastAPI), the investigator dashboard (web), Firebase usage and Firestore collections. Then give me: (a) a short map of what exists, (b) your design for this feature (components, data flow, Firestore schema, files to add/change), (c) any decision I must make (e.g. VoIP provider, cost/free-tier limits, accounts I must create). **Wait for my approval.**
2. Implement in small steps; after each step run checks (`flutter analyze`, `python -m pytest backend/tests -q`, a manual test procedure) and give me a 3–5 line summary + exact test steps.
3. Windows 11 + PowerShell: give commands one per line and say which folder to run them from. Python venv: `D:\BACHELOR\vishing-project\venv` (activate with `..\venv\Scripts\Activate.ps1` from `backend`).
4. Ask before anything destructive (deleting files/data/Firestore docs, changing the ML model or calibration, rotating keys). Never commit or print secrets (Agora App Certificate, Firebase admin JSON, `.env`).
5. If something cannot work on Android, say so plainly – do not fake results.

## 1. Why this feature exists (keep for the thesis)
Testing proved that on this Samsung (Android 14+) a normal app **cannot access cellular call audio** in earpiece mode: `voiceDownlink` and `voiceCall` sources return silence, default/`voiceCommunication` mic is silenced during calls, built-in call recording is unavailable; only `voiceRecognition` + an enabled accessibility service + **speakerphone** works, and accuracy on that acoustic path is limited (v3 on device audio: AUC ≈ 0.78; on dataset audio: AUC ≈ 0.97). Therefore live earpiece detection is implemented for **calls made inside the app (VoIP)**, where the app owns the decoded audio stream digitally. Cellular (SIM) calls keep: Module 1 pre-call risk alert + live detection in speakerphone mode (existing code).

## 2. What to build

### 2.1 In-app VoIP calling (Flutter)
- Use a VoIP SDK that gives **raw decoded PCM of the remote speaker** in Flutter. Preferred: **Agora** (`agora_rtc_engine`), using its audio-frame observer for remote playback audio (e.g. "playback audio frame before mixing" per remote uid) configured to **16 kHz mono 16-bit**. Verify the exact API in the current package docs before coding; if Agora does not fit, propose an alternative (e.g. LiveKit / flutter_webrtc) and explain how raw remote PCM is obtained.
- Users are the app's existing Firebase-authenticated users. Add a **Contacts/Call** screen: list registered users (or search by email/phone), tap to call.
- **Signalling via Firestore** (collection e.g. `voip_calls`): caller creates a call doc (`callerUid, calleeUid, channelId, status: ringing|accepted|declined|ended, createdAt, endedAt`), callee listens for incoming calls (in-app incoming-call screen with ring + Accept/Decline; background incoming via FCM high-priority notification is a stretch goal – tell me the effort).
- **RTC tokens**: add a backend endpoint (e.g. `POST /api/v1/voip/token`, requires Firebase ID token) that issues short-lived Agora RTC tokens using the App Certificate stored in `backend/.env`. No tokens/certificates hard-coded in the app.
- In-call screen: earpiece by default (speaker toggle available), mute, end call, call timer, **live risk indicator** (green/amber/red), and a **red banner + vibration** when an AI voice is detected ("⚠ Possible AI-generated voice – do not share OTP/banking details"). Show "Analysing…" until the first result.

### 2.2 Live detection pipeline
- Take the **remote** speaker's PCM frames (not the local user's mic) → rolling buffer → every 2 s send the last 6 s to the backend. Reuse the existing backend **WebSocket** `/ws/detect/{session_id}?sample_rate=16000&dtype=int16` (server side `StreamingSession` already buffers 4–6 s, smooths with EMA and raises `alert` after 2 consecutive flagged updates) – or REST `/api/v1/calls/analyze` if you justify it. Run network I/O off the UI thread; never block audio callbacks.
- Reuse `mobile_app/lib/services/websocket_service.dart` (already fixed to `jsonDecode` and `dtype=int16`) and the existing `CallRiskTracker` logic (warn after consecutive flags; auto-hang-up OFF by default).
- **Channel-specific calibration (important):** `backend/models/spoof_w2v2/onnx/calibration.json` is currently recalibrated on *speakerphone* device audio (threshold ≈ 0.73). VoIP audio is digital (Opus), much closer to the dataset audio, so it needs its own threshold. Implement **calibration profiles**: e.g. `calibration_speaker.json` (current) and `calibration_voip.json` (start from the dataset-calibrated v3 threshold found in `models/spoof_w2v2_v3/onnx/calibration.backup.json`), selectable via a query/form parameter `channel=voip|speaker` on the WebSocket and REST endpoints (default keeps current behaviour). Expose which profile was used in responses and logs. Do not change the model weights.
- Log each VoIP call to Firestore `call_logs` using the existing schema plus `channel: "voip"`, `callId`, `peerUid`, `analysesCount`, `peakVoiceRisk` (as `confidenceScore`), `status` (`High` | `Normal` | `No speech`), `alertTimeSeconds` (seconds from call start to first alert), `modelVersion`, `calibrationProfile`, `riskTimeline` (list of {t, risk}).

### 2.3 Demo / evaluation mode ("Simulated AI caller")
- On the **caller** side add a developer toggle: instead of the microphone, publish an audio file into the call (Agora audio mixing / custom audio source with mic muted). Ship 2 sample files selectable from storage/assets (real speech, AI/TTS speech). This lets me demo "AI caller" live and run repeatable tests.
- Add a small **evaluation script** (backend or a documented manual procedure) to run N calls with real vs fake files and produce: accuracy, false-alarm rate on real voices, missed-AI rate, mean time-to-alert. I will report these in Chapter 4.

### 2.4 Forensics + investigator dashboard integration (Module 3)
- Users can grant call-log access to the **default investigator email** (existing flow – find it: collections like `access_requests`, `investigator_requests`, `forensic_records`). Make sure **VoIP call logs** are included in what the investigator sees once access is granted, and **only** after the user grants access (enforce in Firestore rules, not just UI).
- For flagged (`High`) VoIP calls, create/extend a forensic record: verdict, peak risk, risk timeline, per-window scores, model version, calibration profile, timestamps, caller/callee IDs, and a **SHA-256 hash chain** entry (hash of the evidence JSON + previous entry hash) so tampering is detectable. If the user consents in settings, optionally store the analysed audio window(s) (e.g. Firebase Storage) and include their SHA-256 hash; default = do not store audio.
- Update the investigator dashboard to display VoIP evidence (channel badge, risk timeline chart, hash-chain verification status). Keep it working for old documents that lack the new fields.

### 2.5 Privacy, consent, security
- First-use consent screen explaining live voice analysis of in-app calls (what is processed, sent to the backend, stored, who can access; PDPA 2010 Malaysia mention in the in-app text is fine). Detection can be switched off.
- Backend endpoints used by this feature must verify Firebase ID tokens (keep `/health` public). Firestore rules: users read/write only their own `voip_calls` participation and `call_logs`; investigators read only users who granted access.
- Secrets in `backend/.env` (git-ignored); app config (backend base URL, Agora App ID) in ONE config file in `mobile_app/lib/config/`.

### 2.6 Keep existing features working
- SIM call path stays: `VishingCallScreeningService.kt` (Module 1), `call_stream_processor.dart` live analysis (speakerphone mode). Set `collectionMode = false` and `saveRecordings = false` in `call_stream_processor.dart` for normal use (ask me first).
- Optional improvement if cheap: the SIM path cannot turn on speakerphone automatically because MethodChannel handlers are only registered on `MainActivity`'s engine (`MissingPluginException` in the foreground-task engine). Fix by registering the native handler on every engine, or show an in-call prompt "Put this call on speaker for AI-voice protection".

## 3. Acceptance criteria (show me evidence for each)
1. Two physical Android phones logged in as different users can place/accept an in-app call; audio works in **earpiece** mode both ways.
2. During the call, the callee's app receives the caller's decoded audio and gets risk updates every ~2 s; `[VS]`-style logs show remote-audio RMS > 0.01 while the caller speaks.
3. Real human speech for 60 s → no alert (status `Normal`). Caller in "Simulated AI caller" mode with an AI/TTS file → red alert within ~15 s (status `High`, `alertTimeSeconds` logged).
4. `call_logs` and forensic records contain the new fields; hash chain verifies in the dashboard; investigator sees VoIP logs only after access is granted.
5. Backend tests pass (add tests for calibration profiles and the token endpoint auth); `flutter analyze` clean.
6. A `docs/DESIGN_CHANGE_VOIP.md` for my thesis: why the change was needed (evidence above), new architecture (Mermaid component + sequence diagrams), Firestore schema changes, UML items to update (use case: "Make/receive protected in-app call"; sequence: live VoIP detection; deployment: VoIP provider + backend), limitations (needs both parties on the app; third-party VoIP provider; internet dependency), and the evaluation procedure.

Start with step 0.1: explore and report your plan. Do not edit anything yet.
