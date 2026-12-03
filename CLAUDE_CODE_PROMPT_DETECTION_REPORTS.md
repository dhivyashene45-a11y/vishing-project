# Task: Better human-vs-AI detection, correct alert direction, two-level reports, 75–80 % target

Context: read `CLAUDE_CODE_PROMPT.md` and `CLAUDE_CODE_PROMPT_VOIP.md` if present. Same working rules: explore first and send me a plan, wait for approval, small verified steps, Windows/PowerShell commands one per line with the folder, ask before anything destructive, never touch secrets, never invent results. Do NOT change the existing wav2vec2 model weights; add new components alongside.

## A. Alert direction (bug from testing)
In a SIM call A → B, BOTH phones raised AI alerts (A was analysing its own user's voice + B's voice through speakerphone).
1. SIM path: analyse **incoming calls only** by default (setting "Also analyse outgoing calls", default OFF). Outgoing calls still get logged, without voice analysis.
2. VoIP path: each phone analyses **only the remote participant's decoded audio** (never the local mic). The alert is shown on the phone whose remote speaker sounds AI. Log `analysedParty` (uid) in `call_logs`.
3. Fix the display bug: `status == "No speech"` must show a neutral grey state ("No speech – not analysed"), never "High Risk / AI Vishing Detected", in the app AND the dashboard. Only `status == "High"` may show "AI voice detected".
4. SIM speaker mode safety: skip windows with rms < 0.008; alert wording "Possible AI voice – speakerphone mode, lower accuracy. Verify the caller another way." No "99.9 % risk" wording.

## B. Interpretable acoustic feature detector (new, backend)
Implement `backend/features/` with a per-window (4 s, 16 kHz) feature extractor and a second classifier:
- Spectral: LFCC (20 + Δ + ΔΔ, mean/std over frames), CQCC or a documented approximation if unavailable, MFCC (20, mean/std), spectral flatness, roll-off (85 %), centroid, flux.
- Voice source (via `praat-parselmouth`): jitter (local, RAP), shimmer (local, APQ3/APQ5), HNR.
- Prosody: F0 (pYIN or Praat) mean, std, range, slope variability; voiced ratio; pause count/mean length; speaking-rate proxy (syllable/energy peaks per second).
- Phase: modified group delay statistics (mean/std of a few bands).
- Human-trait proxies: breath/noise events, energy-envelope irregularity.
Classifier: **LightGBM** (fallback: logistic regression) trained on the SAME splits as wav2vec2 (`data/splits_v3`: ASVspoof + FoR + device), with balanced classes. Save features to disk (parquet/npz) so retraining is fast. Report per-source AUC/EER.

## C. Fusion + call-level decision + uncertainty
1. Fusion: logistic regression on [wav2vec2 log-odds, feature-model log-odds], fitted on the dev set **per channel** (`voip`, `speaker`, `file`). Store as `fusion_<channel>.json` next to the calibration profiles. Expose all three scores in API responses.
2. Call-level decision for live calls: after ≥ 20 s of analysed speech, decide from the mean fused log-odds AND majority of windows; update every 2 s; final verdict at call end. Replace "3 consecutive windows" for the final verdict (keep an early-warning rule only if both conditions hold strongly).
3. Three-way output: `AI_LIKELY` / `HUMAN_LIKELY` / `UNCERTAIN` (uncertain band tuned on dev so that decided calls reach the target accuracy; report coverage). App shows "Not sure – verify the caller" for UNCERTAIN.

## D. Evaluation (for Chapter 4) – call level
Script `backend/evaluate_system.py` producing a table for each channel (`file`/dataset, `voip`, `speaker`) and each method (wav2vec2 only, feature model only, fusion, fusion + uncertainty): accuracy, balanced accuracy, false-alarm rate on real voices, missed-AI rate, AUC, EER, coverage (non-uncertain share), mean time-to-alert. Inputs: dataset test splits; VoIP evaluation calls (≥ 20 real + ≥ 20 AI, from the VoIP evaluation procedure); device speaker recordings. Save CSV + a Markdown table + ROC plot PNGs. **Target: ≥ 80 % accuracy on VoIP and ≥ 75 % on decided speaker calls; report honestly if not reached** and suggest what data would close the gap.

## E. Two-level reports
1. **Mobile app (non-technical, simple English, short):** title with clear verdict (⚠ "This voice may be computer-generated (AI)" / ✅ "This voice sounds like a real person" / ❓ "We are not sure"); 2–3 plain reasons generated from the top SHAP features (e.g. "pitch was unusually steady", "no normal breathing sounds", "voice texture sounded processed"); "What you should do" bullets (don't share OTP/bank details, hang up and call back on a trusted number, report to the bank/NSRC 997 – verify the number is current before using it in the app); confidence in words ("quite sure / not sure") with a one-line explanation of what it means; no jargon (no AUC, logits, SHAP, wav2vec2). Readability target: plain English, short sentences. Optional "Share with investigator" button (only if sharing consent is ON).
2. **Investigator dashboard (detailed) + PDF (ReportLab):** call metadata (UTC stored, MYT displayed with label), channel, analysed party, model versions, calibration/fusion profiles, wav2vec2 / feature / fused scores, verdict + uncertainty band, per-window risk timeline chart, top SHAP feature contributions with values vs typical human range, LIME/occlusion time-segment importance, acoustic measurements table (F0 stats, jitter, shimmer, HNR, LFCC summary), caller-ID flags, SHA-256 evidence hash + hash-chain verification, custody events, limitations note per channel. Downloadable PDF.
3. Both reports come from the same stored evidence record (no recomputation differences).

## F. Deliverables
- Code + tests (`pytest` for feature extraction shapes/NaN handling, fusion, decision logic, report generation), `flutter analyze` clean.
- `docs/DETECTION_METHOD.md` for my thesis: feature definitions with references to the ASVspoof baselines (LFCC/CQCC-GMM) and voice-source/prosody literature (use real, citable references only – if unsure, list them as "to verify"), fusion and decision logic, uncertainty band, evaluation protocol, results table.
- Before training anything, show me the plan, expected run time on my RTX 3050 / CPU, and disk usage.

Start by exploring and sending me the plan. Do not edit yet.
