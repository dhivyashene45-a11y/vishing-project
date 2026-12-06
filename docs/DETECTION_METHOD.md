# Detection method and results

## Method (short)

- **Model.** wav2vec2-base, fine-tuned to tell real speech from synthetic (AI) speech. It runs as an fp32 ONNX model in the backend.
- **Windows.** The remote party's audio is scored in 4 s windows with a 2 s hop.
- **Per-channel models.** The backend loads one model per channel:

| Channel | Model | Threshold P(AI) | Verdict shown |
|---|---|---|---|
| In-app VoIP (Agora) | v4 `models/spoof_w2v2_v4/onnx/model_fp32.onnx` | 0.0986 (log-odds −2.21), chosen on 116 dev calls | AI likely / Human likely / Uncertain |
| SIM call on speakerphone | v3 `models/spoof_w2v2/onnx` (same file as v3) | 0.731 | none (risk only) |

- **Live rule (VoIP).**
  - The call score is the median log-odds of the windows that pass the speech gate.
  - The speech gate drops quiet windows (RMS < 0.002) and poor audio (speech-to-noise < 12 dB, packet loss > 5 %).
  - A verdict needs at least 20 s of good speech. Before that the screen says "Uncertain".
  - Once raised, "AI likely" stays for the rest of the call.
- **No int8 model.** v4 is not quantised to int8: the largest score difference between the torch and int8 versions was 0.74, too large for a threshold this low.
- **Config.** `backend/calibration/calibration_voip.json` holds the VoIP settings. The v3 VoIP settings are kept in `calibration_voip.v3.json`.

All ranges below are 95 % intervals: Wilson for rates, bootstrap for AUC and EER. EER uses the best threshold on the same clips, so it is optimistic. Nothing in the test sets was used for training or for choosing a threshold.

## Results

### 1. VoIP calls through Agora (the channel that gives verdicts)

Real and AI clips were played as a simulated caller in Agora calls and scored on the receiving phone. Each model's threshold was chosen on the dev calls only. For v3 this is 0.778, not the 0.0097 the old v3 VoIP profile used live (see `calibration_voip.v3.json`). This gives v3 a fairer comparison than its live setting did.

| Test calls (37 real, 61 AI) | v3 (thr 0.778) | v4 (thr 0.0986) |
|---|---|---|
| Real calls judged AI (call score) | 2/37 = 5 % (1–18 %) | **0/37 = 0 % (0–9 %)** |
| AI calls detected (call score) | 61/61 = 100 % (94–100 %) | 61/61 = 100 % (94–100 %) |
| Live rule: real calls with an alert | 8/37 = 22 % (11–37 %) | **0/37 = 0 % (0–9 %)** |
| Live rule: AI calls with an alert | 61/61 = 100 % (94–100 %) | 61/61 = 100 % (94–100 %) |
| Median time to alert (seconds of audio) | 20 s | 20 s |
| Dev, live rule: real calls with an alert (optimistic) | 3/52 | 0/52 |

The live-rule false-alarm rate drops from 22 % with v3 to 0 % with v4. The upper bound of 9 % is wide, because there are only 37 real test calls.

**Agora test windows** (905 single windows: 344 real, 561 AI; window-level threshold 0.108 for v4):

| | v3 | v4 |
|---|---|---|
| AUC | 0.987 (0.981–0.992) | **0.998 (0.996–0.999)** |
| EER | 5.8 % (4.1–7.2 %) | **2.0 % (1.1–3.0 %)** |
| Real windows judged AI | 141/344 = 41 % (36–46 %) | 4/344 = 1 % (0–3 %) |
| AI windows detected | 561/561 = 100 % (99–100 %) | 537/561 = 96 % (94–97 %) |

Single windows miss more AI than whole calls do. The weakest attack is A10, with 15/19 windows detected. Taking the median over the call removes these misses: v4 detected 61/61 AI calls.

### 2. Per tool (VoIP test calls)

| Source / tool | Label | Calls | Judged AI v3 | Judged AI v4 |
|---|---|---|---|---|
| ASVspoof 2021 LA, attacks A08–A13, A16, A18, A19 | AI | 15 | 15/15 | 15/15 |
| FoR fake | AI | 22 | 22/22 = 100 % (85–100 %) | 22/22 = 100 % (85–100 %) |
| Own TTS: edge-tts (Microsoft neural) | AI | 24 | 24/24 = 100 % (86–100 %) | 24/24 = 100 % (86–100 %) |
| ASVspoof 2021 LA bonafide | real | 15 | 0/15 = 0 % (0–20 %) | 0/15 = 0 % (0–20 %) |
| FoR bonafide | real | 22 | 2/22 = 9 % (3–28 %) | **0/22 = 0 % (0–15 %)** |

Every ASVspoof attack was detected on every call, by both models. There are only 1–3 calls per attack, so per-attack rates are not meaningful on their own. The difference between the two models is in the FoR real calls.

### 3. Non-VoIP audio (dataset test set, 2,203 clips) — why SIM calls stay on v3

| Test audio | Real / AI | AUC v3 | AUC v4 | EER v3 | EER v4 |
|---|---|---|---|---|---|
| All | 1033 / 1170 | **0.966 (0.958–0.974)** | 0.929 (0.917–0.939) | **6.3 % (5.4–7.5 %)** | 13.9 % (12.5–15.4 %) |
| FoR | 544 / 544 | **0.988 (0.979–0.995)** | 0.926 (0.908–0.944) | **2.4 % (1.4–3.5 %)** | 11.8 % (9.7–14.1 %) |
| ASVspoof 2021 LA (telephone codecs) | 475 / 607 | 0.946 (0.930–0.960) | 0.959 (0.946–0.970) | 9.5 % (8.0–11.6 %) | 10.1 % (8.2–11.9 %) |
| Device (SIM speakerphone recordings) | 14 / 19 | 0.778 (0.605–0.925) | 0.695 (0.511–0.861) | 36.3 % (12.4–51.3 %) | 36.3 % (21.2–54.9 %) |

**Device recordings at the live thresholds:**

| Model | Real judged AI | AI detected |
|---|---|---|
| v3 @ 0.731 (live speaker profile) | 3/14 = 21 % (8–48 %) | 11/19 = 58 % (36–77 %) |
| v4 @ 0.108 | 0/14 = 0 % (0–22 %) | 3/19 = 16 % (6–38 %) |

On the telephone codecs (A-law, µ-law, G.722, GSM) v4 is about the same as v3 or slightly better. On FoR, and on SIM/speakerphone audio, v4 is clearly worse; on the device recordings it misses most AI calls. For that reason the speaker channel keeps v3, and SIM calls show a risk level but no AI verdict.

Full tables:
- `backend/data/voip_batch/eval_v3.md` and `eval_v4.md`
- `backend/data/compare/compare_v3_v4_test.md` (Agora windows)
- `backend/data/compare/compare_v3_v4_test_dataset.md` (dataset)

## Limitations

1. **Batch clips skip the phone microphone.** The test clips were injected into Agora calls as audio data. They were not spoken into a phone, so the results include the Agora codec and network but not the microphone, the room, echo cancellation or noise suppression. Live calls with real people are the final test, and no such results are reported here.
2. **Small test set.** With 37 real test calls, a 0 % false-alarm rate is consistent with a true rate of up to about 9 %.
3. **Few speakers and tools.** The real calls come from ASVspoof and FoR speakers, and the AI calls from ASVspoof attacks, FoR and one TTS service (edge-tts). Newer voice-cloning tools were not tested.
4. **v4 does not generalise to non-VoIP audio** (FoR EER 11.8 % vs 2.4 % for v3; see section 3). It must only be used on the VoIP channel.
5. **The SIM/speakerphone channel is weak** with either model (AUC 0.78 with v3, on only 33 recordings). It gives no verdict.
6. **No quiet/muffled Agora augmentation in v4.** The v4 training config has `aug_low_agora = 0.0`, so v4 was not trained on quiet or muffled Agora audio. Calls with such audio are kept out by the speech gate rather than handled by the model.
7. **A verdict is a risk indication**, not proof that a voice is synthetic or that a call was a scam.
