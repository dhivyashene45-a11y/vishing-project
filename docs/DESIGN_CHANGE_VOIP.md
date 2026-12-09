# Design change: protected in-app (VoIP) calls

Status: implemented; one real two-phone call made (section 6). Model v4 for the VoIP channel in preparation. Results below are from offline tests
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

The reason is a platform rule: Android gives the audio of a cellular call only to system apps (the
`CAPTURE_AUDIO_OUTPUT` permission is not granted to apps from outside the system image). A normal app can only
hear what the loudspeaker plays into its own microphone, which is the weak path above.

To analyse calls held to the ear, the app now offers its own calls (VoIP). In an in-app call the app receives
the other person's decoded voice digitally, so no loudspeaker or microphone is in the analysis path.

**Decision (9 Dec 2026): Module 2 runs on in-app calls only.** The speakerphone voice check for SIM calls was
removed: SIM calls stay in earpiece mode and are never switched to the loudspeaker. For a SIM call the app
gives the pre-call caller risk (Module 1, `VishingCallScreeningService`, while it rings) and logs the answered
call with that risk. Its notification shows the risk, the reasons and "Voice check runs on Vishing Shield
calls". In-app calls keep the full Module 2 live check.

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

### Investigator blocklist

An investigator can block a number from a call or case page, or on the Blocklist page (number, reason,
optional case ID and review date). Every block and unblock is written to the audit trail and, with a case,
to that case's chain of custody. Phones download the active numbers (number and case ID only, not the reason)
on app open and daily, and keep them locally. A listed number scores HIGH ("Flagged by investigator"):

- SIM call: `VishingCallScreeningService` rejects it before it rings and logs "Blocked: flagged by investigator (case)".
- In-app call: the app declines it without ringing and logs the same text.
- The user can tap "Allow this number" (call history or the blocked-call notification). Calls from it then
  ring on that phone only, still with a HIGH warning, and are never silenced.

Fixes after the first phone test (2026-12-10). One phone had synced before the number was blocked and
the app only synced once a day, so a SIM call rang as LOW and an in-app call was not declined. Now:

- The list syncs every time the app opens or comes back to the front, daily in the background, and on
  "Sync now" in Settings, which also shows "Last synced" and how many numbers are on the phone. Every sync
  and every lookup is logged (`[VS] investigator blocklist synced (...)`, `[VS] blocklist check: ...`,
  and `VS: blocklist: N numbers ...` in the call-screening service).
- One rule turns every number into E.164 (`+60...`): `normalizePhone` (Dart), `PreCallRisk.toE164`
  (Kotlin) and `phone_numbers.normalize` (backend). All three are tested on the same table of formats,
  `mobile_app/test/phone_formats.txt` (`+60 11-1239 7026`, `011-1239 7026`, `601112397026`,
  `0060...`, brackets, dots, no-break spaces, foreign numbers, invalid input). The sync stores, the SIM
  screening compares, the in-app decline compares, and the backend looks up `scam_numbers` in E.164.
- If the server's pre-call check says "flagged" but the phone's copy of the list does not have the number
  yet, the in-app call is refused anyway (unless the user allowed it) and the list is synced at once.
- The pre-call risk of an in-app call is worked out once, while it rings, and does not change on Accept.
  The backend keeps that check on the call (`voip_calls/{id}.precheck`), and the call log saves what the
  phone showed. The phone can add its contacts reason but can never lower the server's level.

### Real-time dashboard

The backend keeps one Firestore listener (`on_snapshot`) per collection the dashboard shows: `call_logs`,
`access_grants`, `investigator_decisions`, `phone_index`, `cases`, `scam_numbers`, and the new entries of
`audit_log` and `custody`. They start when the first dashboard connects and are shared by all dashboards.
A change clears the backend's dashboard cache and is pushed as a Server-Sent Event
(`GET /api/v1/investigator/events`, proxied by `web-interface/events.php` so the token stays in the PHP
session). The event names only the collection and the number of changes, no call data. `live.js` then
fetches the same page again (with the normal access checks) and swaps the main area and the sidebar in
place; it waits while the investigator is typing in a form. A green "Live" mark shows the stream is up.
If the stream drops, the page refreshes itself every 60 s until it is back. While the listeners run,
the cache may live 5 minutes instead of 30 s, because every change clears it.

### Dashboard speed

Each page now shows its time at the bottom: whole page, PHP, backend, Firestore and Firebase Auth (with
round trips), from the backend's `Server-Timing` header. The biggest cost was the list of sharing users:
for each user one Firebase Auth lookup and one decision read, one after another, then two call-log
queries per accepted user, also one after another; and the same per-user lookups on every access check.
Now accounts come in one Auth call (`get_users`), decisions in one Firestore call (`get_all`), and the
call logs of all users are read in parallel. Access checks still read Firestore every time. Measured
before and after in `docs/dashboard_timing.md`.

## 4. Firestore changes

| Collection | Written by | Read by | Content |
|---|---|---|---|
| `voip_calls/{id}` | the two participants (rules check every step) | the two participants | callerUid, callerNumber, callerNumberVerified, calleeUid, calleeNumber, status, simulated, timestamps |
| `phone_index/{E.164}` | backend only | nobody (rules use it internally) | uid, verified |
| `number_reports/{E.164}/by/{uid}` | backend only | nobody | reason, time |
| `call_logs/{id}` (VoIP) | backend only | owner; investigator through backend if shared and accepted | `channel: voip`, callId, peerUid, analysedParty, phone_number, peerNumberVerified, analysesCount, confidenceScore, alertTimeSeconds, riskTimeline, modelVersion, calibrationProfile, simulated, status |
| `access_grants/{uid}` | the user | the user | sharing with the investigator on/off |
| `scam_numbers/{E.164}` | backend only (investigator dashboard) | nobody directly; phones download number + case ID from `GET /api/v1/numbers/flagged` | number, reason, caseId, investigator, blockedAt, reviewDate, active (unblock sets active=false; history in the audit trail and the case's custody log) |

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

### Real two-phone call, both sides human (5 Dec 2026)

`analyze_voip_wav.py` on the audio phone B received (59 s), against 10 clean real dataset clips:

| Measure | Received call | Clean real speech |
|---|---|---|
| Speech level (median of speech frames) | -45 dBFS | -18 dBFS |
| Speech-to-noise-floor range | 26 dB | 48 dB |
| Energy 0.3-1 kHz / 2-6 kHz (louder frames) | 31% / 32% | 51% / 4% |
| Per-second level spread | 5.5 dB | 2.7 dB |
| Exact digital silence | 0.2% of frames | 7% |

The current model gave +3 to +8 log-odds (AI) on windows of muffled speech (energy mostly below 1 kHz)
and -5 to -7 on windows that were mostly 2-6 kHz noise between words; correlation between the
2-6 kHz share and the score: -0.80. So the model reacts to the channel (level, bandwidth, noise floor),
not to real vs AI. A codec-only test (Opus, section above) moved real voices less than this.
There are no signs of hard noise gating (almost no digital silence); the level spread does not look like
strong gain control either. Remote audio is read per user before mixing, and the app never changes any
playback volume (Agora default 100; the phone's volume keys act after the app), so the low level comes
from the sending phone (microphone path and Agora 3A).

**Agora settings** (same for live and simulated calls since 6 Dec 2026): default audio profile
(Android: 32 kHz voice, up to 18 kbps), default scenario, AI noise suppression off, standard echo
cancellation / noise suppression / gain control on. The simulated caller now sends its audio through a
custom audio track with `enableAudioProcessing: true`, so test audio passes the same 3A as a microphone
(before, `startAudioMixing` added the file after that processing).

### Changes after the call (6 Dec 2026)

- **Network vs microphone:** both phones log Agora's remote audio stats every 2 s (frame loss %, frozen
  rate, MOS, jitter buffer and network delay, quality). The phone sends them to the backend with the audio;
  call logs keep a summary, and batch clips keep the loss and MOS seen while each clip was received.
- **Own microphone:** the caller's screen shows their microphone level. If their voice stays quiet
  (median Agora level below 40 of 255 over about 3 s of speech - a first guess, checked in the logs), it shows
  "Your voice is very quiet - hold the phone closer" and raises the recording gain once to 200 (about +6 dB;
  Agora limits clipping).
- **Poor audio is not evidence:** besides quiet audio (RMS < 0.002), an update is skipped when the 6 s buffer
  has less than 12 dB between loud and quiet frames (speech hardly above the noise) or Agora reports more
  than 5% frame loss. The 5 Dec call stays at 24-38 dB, so this gate would not have removed it: its
  problem was quiet, muffled speech, which only a model trained on this channel can handle.
- **Alert rule:** the median of the whole call so far, after at least 20 s of good speech, instead of two
  smoothed 6 s updates in a row (that rule alerted on 43% of clean real clips).
- **Batch clips** skip the phone microphone, so training also applies the quiet/muffled augmentation to them
  (`--aug-low-agora`). Live human calls stay the final test.

**Open:** VoIP threshold and model v4, from labelled audio received through Agora (section 8).

## 7. Limitations

- Both people need the app and an internet connection; the voice goes through a third-party service (Agora).
- The other person's voice is sent to the backend for checking. Users are told this before the first call
  (PDPA 2010 notice in the app).
- Incoming calls ring only while the app is open (no background push yet).
- Phone verification by SMS needs the Firebase Blaze plan.
- A number report is a signal, not proof; reports can be misused, so one user counts once per number.
- SIM calls get no voice check at all (Module 2 runs on in-app calls only); they get the pre-call risk.
- The investigator blocklist works on the phone only after a sync (on app open, then daily while the app or
  the protection service runs). A number blocked a minute ago can still ring on a phone that has not synced.
  Each user can allow a blocked number on their own phone.

## 8. Data collection and evaluation procedure

### 8.1 Automated collection (Simulated caller, batch mode)

`voip_batch_pool.py` builds 835 labelled clips of about 40 s, one speaker or one AI tool each, scaled to the
same level (-23 dBFS):

| Group | Real | AI | Sources | Call time |
|---|---|---|---|---|
| train | 304 | 317 | ASVspoof 2021 LA v3-train speakers (54 / 51), FoR training (250 / 250), gTTS (16) | 7.4 h |
| dev | 52 | 64 | ASVspoof v3-dev speakers (12 / 12), FoR validation (40 / 40), Windows SAPI + unknown TTS (12) | 1.4 h |
| test | 37 | 61 | ASVspoof v3-test speakers (15 / 15), FoR testing (22 / 22), edge-tts (24, test only) | 1.2 h |

No ASVspoof speaker and no TTS tool is in two groups (checked when the pool is built). FoR does not name
its speakers, so its folders may share speakers. About a third of the clean ASVspoof eval files fail to
decode on this machine; they are left out.

Phone A (Call → Simulated caller - batch → send) calls phone B again and again. In each call it plays up to
40 clips with 2 s silence between them and sends "clip i starts / ends" markers on an Agora data stream that
is synchronised with the audio. Phone B (same screen → receive) answers by itself, cuts its received audio at
the markers, drops the first second, and uploads each clip. The server knows which clip had which index,
so the label never comes from a phone. Saved in `backend/data/voip_batch/received/` and `received.csv`
(label, source, speaker/tool, group, call, received length and level, SHA-256).

### 8.2 Live human calls (final evaluation only)

Recording checklist: phone A chooses real or AI, dev or test, the speaker ID and, for real calls, the speaker
on phone B. With both consents, both directions are saved (`direction` = caller_voice / callee_voice).
These calls are not used for training.

### 8.3 Model v4 and threshold

1. `make_v4_splits.py`: v3 train + Agora train clips (train); Agora dev and test clips in 4 s windows.
2. Fine-tune from v3 with Opus and low-level augmentation on dataset audio (`--aug-opus`, `--aug-low`);
   audio received through Agora gets no simulated codec, but gets the quiet/muffled augmentation
   (`--aug-low-agora`) because it skipped the phone microphone. v3 is kept unchanged.
3. `evaluate_voip.py`: call score = median window log-odds; threshold from dev calls only; test: false
   alarms on real calls, AI detected, AUC, EER (95% CIs), live alert rule, per source and tool.
   The same script on v3 gives the comparison.
