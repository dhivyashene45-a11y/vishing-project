# Chapter 4 results

Run on 2026-12-07 and 2026-12-08, on a 13th Gen Intel Core i5-13420H laptop (CPU only, Windows 11). Python 3.14.7, onnxruntime 1.28.0, scikit-learn 1.9.0, librosa 1.0.0.
Nothing below was tuned on test data. No model weights, thresholds or calibration files were changed.

Reproduce (from `backend/`):

```
..\venv\Scripts\python.exe chapter4_baselines.py --workers 6     # part 1, about 1 h (features and v4 scores cached in data/chapter4/)
..\venv\Scripts\python.exe chapter4_latency.py                   # part 2, about 6 min; close other programs first
..\venv\Scripts\python.exe -m pytest tests -v                    # part 3: backend tests
bash tests/e2e/dashboard_e2e.sh data/chapter4/e2e                # part 3: dashboard end-to-end (needs XAMPP PHP)
..\venv\Scripts\python.exe ..\rules_tests\test_rules.py <cloud-firestore-emulator.jar>   # part 3: Firestore rules (needs Java)
cd ..\mobile_app; ..\flutter\bin\flutter test                     # part 3: app unit tests
```

Raw outputs are in `backend/data/chapter4/` (kept out of git; paths below that start with `data/` are relative to `backend/`): `baselines.md` (full tuning table), `baselines_windows.csv`, `baselines_calls.csv`, `per_source.md`, `latency.md`, `latency_raw.csv`, `latency_inference_ms.csv`, `pytest_run.txt`, `rules_run.txt`, `flutter_run.txt`, `e2e_run.txt`, and the `e2e/` folder with the saved pages, PDF and ZIPs.

---

## 1. Handcrafted-feature baselines vs wav2vec2 v4 (same v4 splits)

### Setup

- **Data.** These are the v4 split files, unchanged.
  - Train is `data/splits_v4/train.csv`: 9,901 windows (5,008 real, 4,893 AI). These are dataset clips plus the Agora train clips. Each Agora train clip is listed 6 times, so it gives 6 different 4 s pieces.
  - Dev is `dev.csv`: 1,065 Agora windows.
  - Test is `test.csv`: 905 Agora windows (344 real, 561 AI).
  - Calls are the 116 dev and 98 test Agora calls (37 real, 61 AI) used in `evaluate_voip.py`.
- **Windows.** Every window gets the backend preprocessing: trim at 35 dB, repeat-pad to 4 s, zero mean and unit variance.
  - Train rows use a random 4 s piece, with a fixed seed.
  - Dev and test use the listed 4 s windows.
  - Calls use the same live loop as the app. A 6 s buffer is checked every 2 s, and an update is skipped when the audio is quiet (RMS < 0.002) or poor (speech-to-noise < 12 dB).
  - v4 was scored on exactly the same windows. Its test results reproduce the published v4 numbers: AUC 0.998, 4/344 false alarms, 537/561 detected, call threshold −2.21.
- **Features.** There are 216 per window, from 25 ms frames with a 10 ms hop; most are the mean and standard deviation over frames:
  - 20 MFCC + Δ + ΔΔ
  - 20 LFCC (40 linear filters) + Δ
  - spectral centroid, roll-off (85 %), flatness and flux
  - zero-crossing rate
  - F0 from pYIN (60–400 Hz): mean, std, median, min and max of the voiced frames, plus the voiced fraction
- **Classifiers.** Random Forest, SVM (RBF, with standardised features) and Gradient Boosting. The Gradient Boosting is scikit-learn's HistGradientBoosting, because LightGBM is not installed.
- **Tuning.** It used the dev windows only, picking the best dev window AUC from a grid of 8 RF, 12 SVM and 12 GB settings. The full grid is in `data/chapter4/baselines.md`.
- **Thresholds.**
  - Window threshold: the dev window EER point. For v4 this is its calibrated 0.108, which is also its dev EER point.
  - Call threshold: the dev call EER point on the median window score. This is the procedure used for v4.
- **Metrics.** AI is the positive class. Ranges are 95 % bootstrap intervals for AUC and EER, and Wilson intervals for rates. EER uses the best threshold on the test set itself, so it is optimistic for every model.

### Window level (test, 905 Agora windows)

| Model | Accuracy | Balanced accuracy | Precision | Recall (AI detected) | F1 | False-alarm rate (real windows judged AI) | AUC | EER |
|---|---|---|---|---|---|---|---|---|
| **wav2vec2 v4 (fp32 ONNX)** | **96.9 %** | **97.3 %** | **99.3 %** | **95.7 % (537/561)** | **0.975** | **4/344 = 1 % (0–3 %)** | **0.998 (0.996–0.999)** | **2.0 % (1.1–3.0)** |
| Random Forest | 63.2 % | 58.3 % | 67.4 % | 78.8 % (442/561) | 0.726 | 214/344 = 62 % (57–67 %) | 0.542 (0.502–0.583) | 46.9 % (43.1–50.5) |
| SVM (RBF) | 71.5 % | 68.6 % | 75.2 % | 80.6 % (452/561) | 0.778 | 149/344 = 43 % (38–49 %) | 0.762 (0.730–0.793) | 31.9 % (28.4–35.2) |
| Gradient Boosting | 65.7 % | 61.8 % | 70.0 % | 78.3 % (439/561) | 0.739 | 188/344 = 55 % (49–60 %) | 0.677 (0.642–0.713) | 36.7 % (33.6–40.3) |

### Call level (98 test calls: median of window scores, same live loop as the app)

| Model | Accuracy | Balanced accuracy | Precision | Recall (AI calls) | F1 | False-alarm rate (real calls judged AI) | AUC | EER | Live rule: real calls with alert | Live rule: AI calls with alert | Median time to alert |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **wav2vec2 v4** | **100 %** | **100 %** | **100 %** | **61/61** | **1.000** | **0/37 = 0 % (0–9 %)** | **1.000** | **0.0 %** | **0/37 = 0 % (0–9 %)** | 61/61 = 100 % (94–100 %) | 20 s |
| Random Forest | 73.5 % | 66.5 % | 71.6 % | 58/61 | 0.817 | 23/37 = 62 % (46–76 %) | 0.471 (0.324–0.626) | 57.1 % (39.9–73.4) | 26/37 = 70 % (54–83 %) | 59/61 = 97 % (89–99 %) | 20 s |
| SVM (RBF) | 75.5 % | 68.6 % | 72.8 % | 59/61 | 0.831 | 22/37 = 59 % (43–74 %) | 0.919 (0.864–0.962) | 14.1 % (8.2–23.6) | 23/37 = 62 % (46–76 %) | 60/61 = 98 % (91–100 %) | 20 s |
| Gradient Boosting | 75.5 % | 67.6 % | 71.8 % | 61/61 | 0.836 | 24/37 = 65 % (49–78 %) | 0.729 (0.622–0.828) | 40.8 % (29.6–51.1) | 26/37 = 70 % (54–83 %) | 61/61 = 100 % (94–100 %) | 20 s |

The live rule raises an alert when the median of the call so far reaches the threshold, after at least 20 s of good speech. The median time to alert is 20 s for every model because that is the earliest the rule allows.

**Read F1 and accuracy with care: both are inflated by the class split.**
- The test windows are 561 AI and 344 real (62 % AI), and the test calls are 61 AI and 37 real (62 % AI).
- A model that calls everything "AI" would score:
  - 62 % accuracy;
  - F1 0.765 on windows and 0.767 on calls;
  - 50 % balanced accuracy and a 100 % false-alarm rate.
- So the baselines' F1 values (0.73–0.84) look reasonable, but they are close to that do-nothing level. Random Forest's window F1 (0.726) is below it.
- Balanced accuracy and the false-alarm rate on real audio show the gap better:
  - The baselines reach 58–69 % balanced accuracy and judge 43–62 % of real windows (59–65 % of real calls) as AI.
  - v4 reaches 97.3 % (windows) and 100 % (calls), with a 1 % and 0 % false-alarm rate.

### Chosen settings

| Model | Parameters (best dev window AUC) | Dev window AUC | Window threshold | Call threshold |
|---|---|---|---|---|
| wav2vec2 v4 | (fine-tuned model, not re-tuned) | 0.9997 | −2.107 (P 0.108) | −2.212 (P 0.0986) |
| Random Forest | 500 trees, max_features 0.2, min_samples_leaf 1, no depth limit | 0.9709 | −0.068 | −0.385 |
| SVM (RBF) | C 10, gamma "scale" | 0.9761 | +0.162 | +0.063 |
| Gradient Boosting | learning rate 0.1, 31 leaves, L2 1.0, 500 iterations | 0.9819 | +0.165 | −1.021 |

Scores: log-odds for v4, the logit of P(AI) for RF and GB, and the decision value for the SVM.

### Why the baselines drop from dev to test

On dev, all three baselines reach a window AUC of 0.97–0.98. On test they fall to 0.54–0.76. Test AUC by source:

| Model | ASVspoof 2021 LA (146 real / 144 AI) | FoR, "testing" folder (198 / 198) |
|---|---|---|
| wav2vec2 v4 | 0.997 | 0.998 |
| Random Forest | 0.764 | **0.317** |
| SVM (RBF) | 0.812 | 0.660 |
| Gradient Boosting | 0.806 | 0.420 |

**What the numbers show:**
- The pool builder takes FoR clips from FoR's own folders: "training" for train, "validation" for dev and "testing" for test (`voip_batch_pool.py`). This is by design.
- The handcrafted features separate FoR training/validation audio well. With the SVM, the dev medians are −1.63 for real and +1.42 for AI.
- On the "testing" folder, the FoR real speech scores like AI (test medians +0.21 real and +0.51 AI).
  - Random Forest even ranks it backwards (AUC 0.32).
  - On ASVspoof, dev and test behave alike (SVM 0.85 and 0.81).
- The baselines learned recording-condition cues of the FoR folders that do not carry over to new recordings. v4 does not have this problem (0.998 on the same FoR test windows).

**Differences to state in the thesis:**
- In training, v4 had Opus and low-level augmentation on the dataset rows. The baselines were trained without augmentation.
- v4 starts from a pre-trained wav2vec2. The baselines learn from the 9,901 train windows only.

---

## 2. Latency (VoIP channel, v4 fp32 ONNX, CPU)

**Setup.**
- The PC is an i5-13420H with onnxruntime using 4 intra-op threads, the backend setting.
- Server and client ran on the same PC (localhost), so phone-to-server network time is **not** included.
- The WebSocket test used the real FastAPI app (`main.py`, VoIP channel with the v4 model and the live profile). Only the Firebase sign-in check and the "are you in this call" Firestore check were replaced.
- Eight Agora test calls (4 real, 4 AI) were streamed in real time, as the phone does it: one 2 s int16 chunk every 2 s.

**Final run: 2026-12-08, on the committed code (no window reuse).**
- Other heavy programs were closed (CPU load 22 % before the run; VS Code and Grammarly open), and the backend was not running.
- Per-window inference was timed twice, before and after the calls, to show any drift.
- An earlier run on 2026-12-07, on a similarly quiet PC, gave the same picture: inference p50 199 ms, round trip p50 397 ms.
- Runs with Spotify and Chrome busy were about twice as slow (inference p50 351–421 ms). Load on the PC matters more than run-to-run noise.

### Per-window inference (normalise + ONNX run, one 4 s window)

| Measure | Before the calls | After the calls |
|---|---|---|
| Windows timed | 200 Agora test windows (after 5 warm-up runs) | 200 |
| **p50** | **187 ms** | **213 ms** |
| **p95** | **212 ms** | **242 ms** |
| Mean / max | 189 / 241 ms | 215 / 297 ms |
| Model load (once per server start) | 0.7 s | |
| First inference after load | 197 ms | |

**Real-time factor:** about 0.05 (0.19–0.21 s of compute for 4 s of audio).

### WebSocket round trip (2 s chunk sent → JSON reply received)

| Reply | n | p50 | p95 | max | Model runs per update |
|---|---|---|---|---|---|
| **update** (model ran) | **148** | **399 ms** | **486 ms** | **518 ms** | 1.90 |
| buffering / silence / poor (no model run) | 10 | 8 ms | 10 ms | 10 ms | 0 |

The round trip is about twice one inference. Each update scores the 6 s buffer as two 4 s windows (2 s hop), so it runs ONNX twice. The first scored update of a call has only 4 s of audio and one window, hence 1.90 runs per update rather than 2.

**Window reuse was tested and removed.**
- **What was tested:** reusing the previous update's score for the overlapping window.
- **Why it saved little:** the 35 dB trim shifts the windows. It always drops the buffer's last 80 samples, and more when the start of the buffer is quiet. So only 18–27 % of windows lined up within 10 ms, and the median round trip dropped by only about 7 % (714 → 662 ms in a side-by-side run).
- **Why it was removed:** a reused score is not exactly the score of the window it is logged for. It differed by more than 1 log-odds in 8 % of reused windows. To keep every logged score reproducible from the saved audio, each update again scores both windows. The verdict, alert and call risk were unaffected either way.
- The measurements are kept in `data/chapter4/reuse_test_latency.md`.

### Time to first verdict (first audio sample → first "Human likely" / "AI likely")

| Calls | Audio before the verdict | Wall clock to verdict | Verdicts |
|---|---|---|---|
| 4 real (ASVspoof bonafide) | 20 s each | 20.4–20.5 s | 4 × Human likely |
| 4 AI (ASVspoof A08, A10) | 20 s each | 20.4–20.5 s | 4 × AI likely |

The median is 20.4 s. The live rule needs 20 s of good speech, so almost all of this time is waiting for audio. Processing adds about 0.4 s, which is the round trip of the last chunk.

**A start-up bug found by this measurement.** The first attempt of the final run failed with "server on port 8765 did not start".
- **Cause:** `main.py` prints status lines with emoji. When its output goes to a file or pipe, Windows Python encodes the output as cp1252, which cannot encode them. The first `print` raised `UnicodeEncodeError` and stopped the server during import.
- **Who it affects:** the same would happen to the real backend whenever its output is redirected to a log file.
- **Fix:** `main.py` now replaces characters the output encoding cannot show, instead of failing.
- **Script change:** `chapter4_latency.py` now waits up to 300 s and stops as soon as the server process exits. If startup fails, it prints the server's own output.

**Limitation:** the 8 calls are all ASVspoof clips, chosen as the first test calls of at least 30 s. The per-call lists are in `data/chapter4/latency.md` and `latency_raw.csv` (overwritten by each new run).

---

## 3. Functional test cases

**Automated suites:**
Latest run (2026-12-09), after the SIM pre-call risk, removing the SIM voice check and the investigator blocklist:
- Backend tests (pytest): **164 of 164 passed**. Since the last run: 28 cases from the shared phone-format table and 1 no-break-space case; 9 blocklist tests (lookup in any format, a caller number stored in another format, the call log keeping the pre-call check shown before Accept, and the phone never lowering the server's level); 6 real-time tests (one listener per collection, events without call data, cache cleared, SSE stream needs an investigator).
- Firestore security-rule checks in the emulator: **358 of 358 passed** (no rule changes).
- Dashboard end-to-end, `tests/e2e/dashboard_e2e.sh`: **71 of 71 checks passed** (67 earlier plus 4 for TC22, the real-time dashboard).
- Flutter unit tests: **29 of 29 passed** (26 earlier plus 3: the shared format table, no-break spaces, and a blocklist match in every format).
- Android unit tests (Kotlin JUnit): **5 of 5 passed** (3 earlier plus the shared format table and a blocklist match in every format).
- Dashboard speed before and after: `docs/dashboard_timing.md`.

Before that (2026-12-09, blocklist added): pytest 120/120, rules 358/358, dashboard 67/67, Flutter 26/26, Kotlin 3/3.

Before that (2026-12-08, after the dashboard cache and the 1000 close code): pytest 114/114, rules 336/336, dashboard 60/60, Flutter 21/21.

Before that, after the fixes of 2026-12-08: pytest 113/113, rules 336/336, dashboard 59/59, Flutter 20/20.
First run (2026-12-07), before the fixes: pytest 112/112, rules 336/336, dashboard 57/59 (TC18 failed), Flutter 14/15 (TC20 failed).

**Status values:**
- "Pass" means every automated check listed for that case passed.
- "Manual" means it needs phones, SMS, Agora or a real mailbox.
- Several cases have an automated part that passed and a manual part that is still open.

| ID | Test case | Steps / input | Expected result | How tested | Result | Evidence |
|---|---|---|---|---|---|---|
| TC01 | Investigator login: password + email code | Enter email and password, then the 6-digit code from the mail | Code mailed to INVESTIGATOR_EMAIL; correct code logs in; logout works | Auto: pytest + dashboard e2e | **Pass** | `test_email_code_login`, `test_mode_setting`; e2e TC01 (4 checks) |
| TC02 | Login refused: wrong password / wrong code / limits | Wrong password; wrong code; 5 wrong codes; code older than 5 min; second code within 60 s; altered challenge | No code mailed on a wrong password; wrong code refused; locked after 5 tries; expired code refused; resend wait; tampered challenge refused; all audited | Auto | **Pass** | `test_wrong_password_sends_nothing`, `test_five_tries_then_locked`, `test_expiry_resend_and_replaced_code`, `test_tampered_or_foreign_challenge`, `test_mail_problems`; e2e TC02 (2); audit shows "login failed", "login code sent" |
| TC03 | Login code arrives in the real mailbox | Log in on the dashboard with the real backend | Mail with the code reaches vishingshield.forensics@gmail.com within a minute | **Manual** (real SMTP) | Open | – |
| TC04 | App account: email verification code | Request code, enter it; wrong 5×; expired | Verified; locked after 5 wrong; expired refused; clear message without mail setup | Auto | **Pass** | `test_otp_flow`, `test_otp_locks_after_five_wrong_tries`, `test_otp_expires`, `test_otp_without_mail_setup` |
| TC05 | Phone number registration | Enter number in different formats; verify by SMS; reuse on a 2nd account | Stored as E.164; verified number taken from Firebase; one number per account, no duplicates | Auto (backend + app formatter); SMS **Manual** | **Pass** (auto) / Open (SMS) | `test_normalize` (8 cases), `test_verified_number_comes_from_firebase`, `test_one_number_per_account_and_no_duplicates`, `test_unverified_only_when_allowed`; Flutter `phone_format_test` |
| TC06 | Pre-call risk | Caller verified/unverified × 0/1/3 reports | low / medium / high as specified; reasons listed | Auto; incoming-call screen **Manual** | **Pass** (auto) / Open (screen) | `test_precheck_levels` (5 cases), `test_reports_and_precheck`, `test_caller_id_risk`, `test_lookup_by_number_only` |
| TC06b | Pre-call risk for normal SIM calls (on the phone, no network) | 20 labelled synthetic caller profiles + 8 official hotlines as unknown callers; real SIM calls on a Samsung Galaxy A06 (Android 16) | Each profile at its expected level; no hotline High; real calls scored before ringing | Auto (Kotlin JUnit) + **Manual** (real SIM calls, 2026-12-09) | **Pass** (auto 20/20 + 8/8; phone: unknown number LOW 15, reported number HIGH 60 and silenced) / Open (hidden number: the caller's network did not withhold the number) | `PreCallRiskTest` (3 tests); phone results in section 3b |
| TC07 | VoIP call set-up | Ask for an Agora token as participant / outsider / signed out | Token only for the two participants; sign-in needed; clear message if Agora is not set up | Auto; real call between 2 phones **Manual** | **Pass** (auto) / Open (call) | `test_token_contents`, `test_token_only_for_participants`, `test_token_needs_sign_in`, `test_token_without_agora_setup` |
| TC08 | Live verdict over WebSocket | Stream call audio in 2 s chunks | Sign-in and participation checked; silence not scored; updates every 2 s; "Uncertain" until 20 s, then Human/AI likely; survives reconnect | Auto (tests + real-time latency run with the real model) | **Pass** | `test_voip_websocket_needs_sign_in`, `test_voip_websocket_only_for_people_in_the_call`, `test_voip_websocket_scores_and_survives_reconnect`, `test_voip_does_not_score_silence`, `test_call_verdict` (3); latency run: 8/8 calls gave the right verdict at 20 s |
| TC09 | AI alert | AI call; real call with one AI-like stretch; poor audio | Alert once, after ≥ 20 s good speech and call median ≥ threshold; no alert from one stretch; poor audio not used; no alert on the speaker channel | Auto; on-phone banner/vibration **Manual** | **Pass** (auto) / Open (phone UI) | `test_alert_needs_20_s_of_good_speech_and_the_call_median`, `test_one_ai_like_stretch_does_not_alert`, `test_poor_audio_is_not_evidence`, `test_alerts_only_when_calibrated` (3) |
| TC10 | Call log saved | End a call | Log written by the server with scores, verdict, timeline, UTC time; owner sees only own logs; app report shows saved values only | Auto; history screen **Manual** | **Pass** (auto) / Open (screen) | `test_finish_saves_server_scores`, `test_finish_without_analysis_and_for_outsiders`, `test_call_logs_only_own`, `test_call_logs_return_utc`; Flutter `call_report_test` (6) |
| TC11 | Sharing and consent | User turns sharing on → investigator accepts → user turns it off | Request pending, then accepted; consent history kept; access stops when withdrawn; old investigator address flagged | Auto: pytest + e2e; app Settings switch **Manual** | **Pass** (auto) / Open (switch) | `test_sharing_goes_through_the_backend_with_a_history`, `test_grant_and_acceptance_are_both_needed`, `test_access_stops_when_consent_is_withdrawn`, `test_sharing_with_an_old_investigator_address`; e2e TC11 (4) |
| TC12 | Dashboard pages | Open every page as investigator | All pages load without PHP errors; call list with MYT/UTC; filters work; analysis page shows chart, window scores, timeline, pre-call risk, occlusion, threshold, model, packet loss | Auto (e2e) | **Pass** | e2e TC12 (17 checks); pages saved in `data/chapter4/e2e/` |
| TC13 | "Include test data" switch | Toggle in the sidebar | On: test accounts shown; off: hidden, real data kept; no outside redirect | Auto | **Pass** | `test_include_test_data_filter`; e2e TC13 (3) |
| TC14 | Case management | Open a case from a call; add note, status, SIM evidence; forged form | Case number given; consent record shown; note/status/evidence added; bad CSRF refused | Auto (e2e) | **Pass** | e2e TC14 (9 checks), case VS-2026-0001 in the test store |
| TC15 | Evidence hash verify | Press "Verify" on evidence; change any stored field | MATCH for untouched evidence; any change gives a different SHA-256 | Auto | **Pass** | e2e TC15 "Hash check: MATCH"; `test_case_evidence_verify_and_custody`, `test_hash_changes_when_anything_changes`, `test_hash_uses_utc` |
| TC16 | Chain of custody and audit trail | Actions of TC14–TC15 | Custody log: opened, acquired, verified, status, note, chain intact; audit trail: login, code sent, login failed, request accepted, view call, case opened, verify hash | Auto | **Pass** | e2e TC16 (13 checks); `test_case_evidence_verify_and_custody` |
| TC17 | PDF report and exports | Download case PDF, custody ZIP, call-log ZIP | Valid PDF with X-Report-Sha256 header; both ZIPs valid; hashes in report and export | Auto | **Pass** | e2e TC17 (3); `test_report_and_export_have_hashes`; Flutter "the PDF is built and has no false claims"; files in `data/chapter4/e2e/` |
| TC18 | Quota error message | Firestore daily quota used up (RESOURCE_EXHAUSTED, simulated in the test backend) | Dashboard and app say the database quota is used up and to try later | Auto (pytest + e2e + Flutter) | **Pass** (was Fail on 2026-12-07) | Backend: Firestore RESOURCE_EXHAUSTED → HTTP 503 `{"detail": "Daily database quota reached, try again later"}`; the live-check socket closes with 1013 and the same text (`test_quota_reached_gives_503_and_a_clear_message`). Dashboard shows "Daily database quota reached, try again later" and works again after the quota resets (e2e TC18, 3 checks; `data/chapter4/e2e/quota_evidence.txt`). App: shows the backend's message for every API call, "Voice check stopped: …" during a call, and the same message when its own Firestore reads hit the quota (Flutter `api_error_test`, 4 tests). |
| TC19 | Access control (Firestore rules, API) | Read/write each collection as owner, other user, investigator, signed-out, unverified copy | Only allowed combinations succeed | Auto (emulator + pytest) | **Pass** | `rules_run.txt` 336/336; `test_only_investigators` (3), `test_unverified_email_cannot_claim_old_logs`, `test_unverified_account_cannot_share_someone_elses_logs` |
| TC20 | App start (widget smoke test) | `flutter test` | App builds and shows its login screen | Auto | **Pass** (was Fail on 2026-12-07: outdated test) | `widget_test.dart` rewritten for the current app: it starts on the login screen ("Vishing Shield", Email Address, Password, Login, Sign Up), and Login with empty fields says "Please enter your email and password." without contacting Firebase (2 tests). |
| TC21 | Investigator blocklist | Block a number from a case page (reason, case, review date); list; app download; unblock; flagged number before an in-app call; phone matching and "Allow this number" | Listed with all fields; phones get number + case ID only (no reason); audit trail and case custody log record block and unblock; listed number HIGH ("Flagged by investigator"); allowed number not matched | Auto (pytest + dashboard e2e + Flutter + Kotlin + rules); phone rejection **Manual** | **Pass** (auto) / Open (phones) | `test_blocklist.py` (15 tests); e2e TC21 (7 checks); Flutter `scam_list_test` (5) and `phone_format_test` (4); `PreCallRiskTest` S17-S20 and the shared format table; rules: clients cannot read or write `scam_numbers` (20 checks) |
| TC22 | Real-time dashboard | A Firestore change while a dashboard page is open | The change reaches the page as a Server-Sent Event through events.php; the event has no call data; no login means no stream; the page updates in place; 60 s refresh only while the stream is down | Auto (pytest + dashboard e2e); live page swap **Manual** | **Pass** (auto) / Open (browser) | `test_live.py` (6 tests); e2e TC22 (4 checks) |

### Must be tested by hand (phones, SMS, Agora, real mail)

1. **TC03.** The login code arrives in the real Gmail inbox, and logging in with it works on the live backend.
2. **TC05.** SMS verification of a phone number in the app. Then try the same number on a second account; it should be refused.
3. **TC06.** The pre-call risk banner on an incoming VoIP call, from an unverified number and from a reported number.
4. **TC07.** A real VoIP call between two phones: it rings, is answered, both people hear each other, and hang-up works on both sides.
5. **TC08 and TC09.** During a live call:
   - the verdict shows "Uncertain" and then "Human likely" (real person);
   - playing an AI clip into the call gives "AI likely" with the alert banner or vibration after about 20 s;
   - the result stays "AI likely".
6. **TC10.** After the call, the log appears in the app's history with the verdict, and the PDF call report opens.
7. **TC11.** The sharing switch in the app's Settings: the status text changes from pending to accepted after the investigator accepts, and turning it off removes access on the dashboard.
8. **TC18.** The quota itself was only simulated. On the phone, check that a backend 503 message shows up as text. One way: stop Firestore access for a test account, or point the app at the e2e test backend and call `POST /e2e/quota/1`.

### 3b. Module 1 for normal SIM calls: pre-call risk scenario profiles

`VishingCallScreeningService` (Android 10+, the app must be the "caller ID & spam" app) scores each incoming SIM call on the phone while it rings, with no network. The weights are fixed by hand:

| Factor | Points |
|---|---|
| Hidden or withheld number | +25 |
| Foreign number (not +60) | +10 |
| Unusual length or format for a Malaysian number | +10 |
| Not in your contacts (a hidden number cannot be matched either) | +15 |
| A number you blocked or reported (kept on the phone) | +45 |
| A number on the investigator blocklist (added 2026-12-09; rejected unless the user allowed it) | +60 |

High is 60 or more, Medium 30-59, Low under 30. A high-priority notification shows the level, score and reasons while the phone rings, with Block and Report buttons. The level and reasons are saved as `preCallRisk` in the call log. The setting "Silence high-risk calls" (off by default) silences a High call and logs it; it never rejects. Only numbers the user blocked are rejected.

The numbers below are synthetic placeholders. The UK +44 7700 900xxx and US +1 202 555 01xx ranges are reserved for fiction; the Malaysian ones (+60 12-000 000x, 03-0000 0003) are format placeholders. None is a real scam number. The hotline numbers are the published customer-care numbers as I know them; they were not re-checked on the banks' websites. Generated by `PreCallRiskTest` (`mobile_app/android/app/build/precall_risk_results.md`):

| ID | Profile | Number | Expected | Got (score) | Result | Reasons |
|---|---|---|---|---|---|---|
| S01 | Saved contact, Malaysian mobile | +60 12-000 0001 | low | low (0) | Pass |  |
| S02 | Unknown Malaysian mobile | 012-000 0002 | low | low (15) | Pass | Not in your contacts. |
| S03 | Unknown Malaysian landline (KL) | 03-0000 0003 | low | low (15) | Pass | Not in your contacts. |
| S04 | Unknown foreign mobile (UK) | +44 7700 900123 | low | low (25) | Pass | Foreign number (not a Malaysian +60 number). Not in your contacts. |
| S05 | Hidden / withheld number | (hidden) | medium | medium (40) | Pass | Hidden or withheld number. A hidden number cannot be matched to your contacts. |
| S06 | Unknown, too many digits for Malaysia | +60 12-000 0000 0006 | low | low (25) | Pass | Unusual length or format for a Malaysian number. Not in your contacts. |
| S07 | Unknown, too few digits for Malaysia | 012-0007 | low | low (25) | Pass | Unusual length or format for a Malaysian number. Not in your contacts. |
| S08 | Unknown Malaysian mobile you reported | +60 12-000 0008 | high | high (60) | Pass | Not in your contacts. You reported this number as a scam. |
| S09 | Unknown foreign number you reported (US) | +1 202 555 0109 | high | high (70) | Pass | Foreign number (not a Malaysian +60 number). Not in your contacts. You reported this number as a scam. |
| S10 | Unknown, unusual format, reported | +60 12-000 0000 0010 | high | high (70) | Pass | Unusual length or format for a Malaysian number. Not in your contacts. You reported this number as a scam. |
| S11 | Number you blocked (rejected) | 012-000 0011 | high | high (60) | Pass | Not in your contacts. You blocked this number. |
| S12 | Saved contact that you reported | 012-000 0012 | medium | medium (45) | Pass | You reported this number as a scam. |
| S13 | Contacts not checked, Malaysian mobile | 012-000 0013 | low | low (0) | Pass | Your contacts were not checked (no permission). |
| S14 | Contacts not checked, foreign number | +44 7700 900014 | low | low (10) | Pass | Foreign number (not a Malaysian +60 number). Your contacts were not checked (no permission). |
| S15 | Unknown foreign number via 00 prefix | 0044 7700 900015 | low | low (25) | Pass | Foreign number (not a Malaysian +60 number). Not in your contacts. |
| S16 | Hidden caller ID shown as empty string | (empty) | medium | medium (40) | Pass | Hidden or withheld number. A hidden number cannot be matched to your contacts. |
| S17 | Unknown number on the investigator blocklist (rejected) | 012-000 0017 | high | high (75) | Pass | Not in your contacts. Flagged by investigator. |
| S18 | Blocklisted number the user allowed (rings, warned) | 012-000 0018 | high | high (75) | Pass | Not in your contacts. Flagged by investigator (you allowed this number). |
| S19 | Saved contact on the investigator blocklist | 012-000 0019 | high | high (60) | Pass | Flagged by investigator. |
| S20 | Foreign number on the investigator blocklist | +44 7700 900020 | high | high (85) | Pass | Foreign number (not a Malaysian +60 number). Not in your contacts. Flagged by investigator. |

Scenario profiles: 20 of 20 at the expected level.

| Hotline (as an unknown caller) | Number | Got (score) | Not High | Reasons |
|---|---|---|---|---|
| Maybank customer care | 1300886688 | low (15) | Pass | Not in your contacts. |
| CIMB customer care | +60362047788 | low (15) | Pass | Not in your contacts. |
| Public Bank customer care | 03-2177 3555 | low (15) | Pass | Not in your contacts. |
| RHB customer care | 03-9206 8118 | low (15) | Pass | Not in your contacts. |
| Hong Leong Bank customer care | 03-7626 8899 | low (15) | Pass | Not in your contacts. |
| Bank Negara Malaysia BNMTELELINK | 1-300-88-5465 | low (15) | Pass | Not in your contacts. |
| National Scam Response Centre (NSRC) | 997 | low (15) | Pass | Not in your contacts. |
| Police / ambulance emergency | 999 | low (15) | Pass | Not in your contacts. |

**Real SIM calls (2026-12-09).** Samsung Galaxy A06 (SM-A065F, Android 16), app set as the caller ID & spam app, contacts and notification permissions granted. The caller (a volunteer, not in the phone's contacts) called from a Malaysian mobile number. Results from the phone's log (`adb logcat`, tag `VS`, and Android's Telecom log):

| Time | Call | Phone saw | Pre-call risk | Expected | Result |
|---|---|---|---|---|---|
| 04:08 | Unknown number | +60 mobile, shown | LOW (15): not in your contacts | LOW (15) | Pass |
| 04:13, 04:16, 04:18, 04:19 | Meant as hidden-number calls (#31# / hide caller ID) | Same +60 number, still shown: the network did not withhold it | LOW (15) each | LOW (15) for a shown number | Pass; hidden case **not tested** |
| 04:19 | "Report as scam" tapped on the notification | - | Number added to the phone's reported list | - | Pass |
| 04:20 | Same number, after the report; "Silence high-risk calls" on | +60 mobile, shown | HIGH (60): not in your contacts; you reported this number | HIGH (60), silenced, not rejected | Pass: `shouldSilenceCall=true`, `shouldRejectCall=false`; logged by Android as a missed call |

Each time the app answered Android within about 15-80 ms of being started (Telecom SCREENING_BOUND to SCREENING_COMPLETED). There were no crashes. A withheld number could not be produced with the caller's SIM, so the hidden case (MEDIUM 40) is checked only by the unit tests (S05, S16).

**Limits.**
- These are scenario checks of the scoring rules, not a measured detection rate. There is no labelled set of real scam numbers, so the detection rate and false-alarm rate on real calls are not known.
- An unknown Malaysian or foreign number on its own stays Low (15 or 25). Only a number you blocked or reported reaches High, and a hidden number reaches Medium.
- "Reported" means reported on this phone. Reports from other users (`number_reports`, used for in-app calls) are not downloaded to the phone yet.
- Android does not start the screening service for callers who are in your contacts, so saved contacts get no alert (they would score Low anyway).

---

## 4. Findings and changes

1. **Quota message (TC18): fixed on 2026-12-08** (backend, dashboard and app); see TC18.
2. **Flutter smoke test (TC20): rewritten on 2026-12-08**; see TC20.
3. **Window reuse: tested and removed on 2026-12-08.** It saved only about 7 % of the round trip, because the 35 dB trim shifts the windows. Reused scores are not exactly reproducible from the saved audio, so it was removed; see section 2.
4. **The `cached_windows` JSON bug** found while testing reuse went away with reuse.
5. **The dashboard e2e is not in the pytest suite.** It needs PHP, so it is a separate script, `backend/tests/e2e/dashboard_e2e.sh`.
6. **Latency numbers depend on the PC's load** (187–213 ms per window on a quiet PC vs 351–421 ms with other programs busy). The numbers in section 2 are from the quiet final run.
7. **Backend start-up crash with redirected output: fixed on 2026-12-08** (emoji in `main.py` status prints; see section 2).
