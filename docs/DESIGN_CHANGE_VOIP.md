# Design change: protected in-app (VoIP) calls

Status: implemented, not yet verified on two phones with real speakers. Results below are from offline tests
and one real two-phone call; numbers that still need real call recordings are marked as open.

## 1. Why the design changed

The original design analysed cellular (SIM) calls live on the phone. Testing on a Samsung phone with Android 14
showed that a normal app cannot get the audio of a cellular call in earpiece mode:

| Audio source tried | Result during a SIM call |
|---|---|
| `voiceDownlink`, `voiceCall` | silence |
| default microphone, `voiceCommunication` | silenced by Android |
| built-in call recording | not available |
| `voiceRecognition` + accessibility service + speakerphone | works, but only through the loudspeaker and microphone |

Detection through the loudspeaker path was weak. On 33 phone-speaker test segments the model reached AUC 0.78,
against 0.97 on the dataset test set. In a later check, real and AI voices overlapped completely on this path
(real −2.5 to +3.9 log-odds, AI +0.7 to +3.5). Speaker mode therefore shows "Uncertain" and never raises an AI alert.

To analyse calls held to the ear, the app now offers its own calls (VoIP). In an in-app call the app receives
the other person's decoded voice digitally, so no loudspeaker or microphone is in the analysis path.
SIM calls keep the pre-call number check (Module 1) and the speaker-mode analysis (no verdict).

## 2. Architecture

```mermaid
flowchart LR
  subgraph PhoneA[Phone A - caller]
    A1[Call screen] --> A2[Agora RTC engine]
  end
  subgraph PhoneB[Phone B - person called]
    B2[Agora RTC engine] -->|decoded remote voice, 16 kHz mono| B3[Voice check]
    B4[Incoming call screen\nnumber risk, badge]
  end
  A2 <-->|Opus voice| AG[(Agora network)]
  AG <--> B2
  A1 -->|create call| FS[(Firestore\nvoip_calls)]
  FS -->|ringing| B4
  B3 -->|2 s chunks, WebSocket| BE[FastAPI backend\nwav2vec2 model]
  A1 & B4 -->|lookup by number, token,\npre-call check, finish| BE
  BE -->|call_logs, phone_index| FS
  BE --> DB[Investigator dashboard\nvia backend only]
```

Each phone checks only the other person's voice (Agora "playback audio frame before mixing", one stream per
remote user). The local microphone is never analysed. The log field `analysedParty` names whose voice was checked.

### Live check (sequence)

```mermaid
sequenceDiagram
  participant A as Phone A
  participant F as Firestore
  participant B as Phone B
  participant S as Backend
  A->>S: lookup(+60...)  (returns uid and name only)
  A->>F: voip_calls/{id} status=ringing, callerNumber
  F-->>B: incoming call
  B->>S: precheck(id)  (verified? reported?)
  B->>B: in my contacts?
  B->>F: status=accepted
  A->>S: token(id) / B->>S: token(id)
  A-->>B: voice through Agora
  loop every 2 s
    B->>S: newest 2 s of A's voice (WebSocket, Firebase ID token)
    S-->>B: score, raw log-odds, quiet or not
  end
  B->>F: status=ended
  B->>S: finish(id)  -> call_logs (scores from the server's own session)
```

## 3. Phone numbers

Users are called by phone number in E.164 format (+60...), not by email.

- A user verifies their number with Firebase Phone Auth (SMS code). The verified number is linked to the account.
  Firebase allows a number on one account only.
- The backend keeps `phone_index/{number} = {uid, verified}`. Only the backend writes it. The app finds a user
  by exact number through `POST /api/v1/voip/lookup` (returns uid and display name only). No client can list users.
- Development only (`ALLOW_UNVERIFIED_NUMBERS=true` on the server and developer mode in the app): a number can
  be saved without SMS. It is shown everywhere as "Not verified". A verified owner takes the number back from an
  unverified claim.
- Firestore rules check the caller's number when a call is created: a verified number must equal the
  `phone_number` claim in the caller's ID token; an unverified number must belong to the caller in `phone_index`.

### Pre-call risk for in-app calls (Module 1)

Before the person called answers, the incoming screen shows LOW / MEDIUM / HIGH with the reasons:

| Signal | Source | Effect |
|---|---|---|
| Number not verified | backend (`phone_index`) | at least MEDIUM |
| Reported by other users (one report per user) | backend (`number_reports`) | 1 report: MEDIUM, 3 or more: HIGH; reported and not verified: HIGH |
| Not in the user's contacts | on the phone, only if contacts permission was already given | LOW becomes MEDIUM |

After an answered call the user can report the number.

## 4. Firestore changes

| Collection | Written by | Read by | Content |
|---|---|---|---|
| `voip_calls/{id}` | the two participants (rules check every step) | the two participants | callerUid, callerNumber, callerNumberVerified, calleeUid, calleeNumber, status, simulated, timestamps |
| `phone_index/{E.164}` | backend only | nobody (rules use it internally) | uid, verified |
| `number_reports/{E.164}/by/{uid}` | backend only | nobody | reason, time |
| `call_logs/{id}` (VoIP) | backend only | owner; investigator through backend if shared and accepted | `channel: voip`, callId, peerUid, analysedParty, phone_number, peerNumberVerified, analysesCount, confidenceScore, alertTimeSeconds, riskTimeline, modelVersion, calibrationProfile, simulated, status |
| `access_grants/{uid}` | the user | the user | sharing with the investigator on/off |

All times are stored in UTC and shown in Malaysia time with the label "MYT (UTC+08:00)".

## 5. UML items to update

- **Use case:** "Make a protected in-app call", "Receive a protected in-app call" (includes "Check caller's number"
  and "Check voice for AI"), "Register and verify phone number", "Report a number". Actors: User, Investigator,
  Agora (external system), Firebase (external system).
- **Sequence:** the live check in section 2.
- **Deployment:** phones (Flutter app + Agora SDK), Agora network, FastAPI backend (model, tokens, evidence),
  Firebase (Auth incl. Phone Auth, Firestore), PHP dashboard (talks to the backend only).

## 6. Results so far

Clean audio, 40 s clips, current model (wav2vec2 v3, FP32), from `backend/data/ai_clips/`:

| Test | Result |
|---|---|
| 52 TTS clips (gTTS, Windows SAPI, edge-tts, 4 others) | all scored as AI |
| 53 real clips (ASVspoof speakers not used in training, FoR) at threshold 0.0097 | 47% flagged as AI |
| Same at the EER threshold 0.9949 (chosen on the same clips, so optimistic) | 0% of clips, 9% raised a live alert |
| Opus at about 28 / 21 / 15 kbps | real voices move towards AI; at 15 kbps 8% flagged at 0.9949 |
| One real two-phone call | about +7 log-odds (0.999) on every window, including near-silence |

The threshold 0.0097 is too low, and the VoIP channel shifts real voices further than the codec alone does.
Because of this, VoIP currently shows **"Uncertain / not calibrated"** and raises no AI alert; scores are logged.
Windows quieter than RMS 0.002 are no longer scored, because the model scales every window to the same loudness
and turns near-silence into noise that looks like AI.

**Open:** the VoIP threshold is set only after labelled in-app calls are recorded (Recording checklist:
20 real + 20 AI for dev, a different 20 + 20 for test, people and TTS tools not shared between the groups).

## 7. Limitations

- Both people need the app and an internet connection; the voice goes through a third-party service (Agora).
- The other person's voice is sent to the backend for checking. Users are told this before the first call
  (PDPA 2010 notice in the app).
- Incoming calls ring only while the app is open (no background push yet).
- Phone verification by SMS needs the Firebase Blaze plan.
- A number report is a signal, not proof; reports can be misused, so one user counts once per number.
- Speaker mode (SIM calls) gives no AI verdict.

## 8. Evaluation procedure

1. Install the debug build (or turn on Developer mode) on both phones.
2. On phone A open Call → Recording checklist. For each call choose real or AI, dev or test, the speaker ID
   or the TTS clip, tick consent, and call phone B by number. Talk or play for at least 40 s.
3. The backend saves the caller's voice as phone B received it, with the label, in `backend/data/voip_eval/`
   (`manifest.csv` has label, tool, voice, scenario, language, group, alert time, peak risk).
4. Choose the VoIP threshold on the dev calls only; report accuracy, false alarms on real voices, missed AI
   voices and time to alert on the test calls only, per TTS tool.
