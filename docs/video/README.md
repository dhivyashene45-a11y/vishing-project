# Explainer video

`vishing_shield_explainer.mp4`: a 3-minute narrated walkthrough of how Vishing Shield works (1080p, 30 fps).

| File | What it is |
|---|---|
| `scenes.json` | The narration, one entry per scene. Edit the text here. |
| `index.html` | The animated scenes. Every frame is drawn by `render(t)`. Open it in a browser for a silent live preview. |
| `render.py` | Makes the narration with the offline Windows voice, then records every frame in headless Chrome and joins them with ffmpeg. |
| `assets/report_page.png` | A page from `docs/figures/sample_report_ai_call.pdf`, shown in the investigator scene. |

Scene timing follows the narration, so after a text change the animations stay in step.

To render again (from `docs/video`, with Google Chrome installed):

```
pip install playwright imageio-ffmpeg
python render.py
python render.py --stills auto     # check frames only (two per scene)
```

The numbers in the results scene come from `docs/DETECTION_METHOD.md` (VoIP test calls, model v4).
