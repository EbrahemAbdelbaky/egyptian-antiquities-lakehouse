# viewer

The web interface of the project (Ask, Identify and the information screens). Everything it shows about a photograph is a suggestion from visual similarity, not an identification or an authentication.

```bash
python ../assistant/start_all.py     # language model, then the viewer, then the browser
python Viewer.py --no-ask            # the viewer alone, without the assistant
```

Needs the Gemma fingerprints and the fine-tuned adapter, which are not stored in this repository. The full description of every screen and number is in `notes/viewer_guide.txt`.

| Path | Content |
|---|---|
| `Viewer.py` | the server |
| `static/` | the web pages and assets |
| `tools/` | scripts that build the pages and the atlas |
| `data/` | small data files (atlas, English Louvre titles) |
