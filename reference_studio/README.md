# Reference Studio

Upload a reference video, read exactly what it does shot by shot, and recreate it
as a [ManimGL](https://github.com/3b1b/manim) scene.

This lives beside the engine, not inside it. `manimlib/` is untouched; the studio
is an authoring aid that generates plain `.py` scene files into
`reference_studio/scenes/` for you to run with `manimgl` and then hand-edit.

```
reference_studio/
├── app/
│   ├── main.py            FastAPI app and HTTP API
│   ├── analyze.py         probe, frame sampling, shot detection, motion, palette
│   ├── storyboard.py      contact sheet, shot strip, activity graph
│   ├── brief.py           markdown recreation brief
│   ├── draft_spec.py      a starting spec derived from the analysis
│   ├── spec.py            spec normalisation, shared by preview and generator
│   ├── preview.py         spec -> approximate mp4 (Pillow + ffmpeg)
│   ├── spec_to_manim.py   spec -> runnable manimgl scene
│   ├── ffmpeg_tool.py     ffmpeg discovery and frame encoding
│   ├── templates/         the single-page UI
│   └── static/
├── scenes/                generated .py scenes (gitignored)
├── data/                  uploads and artefacts (gitignored)
├── selftest.py            end-to-end test against the real HTTP API
└── scripts/run.sh
```

## Run it

```sh
reference_studio/scripts/run.sh          # http://localhost:8000
PORT=9000 reference_studio/scripts/run.sh
```

The script creates a virtualenv (default `~/.venv-refstudio`) and installs
`requirements.txt`. Nothing here touches manimgl's own dependencies, so it will
not disturb your manim install.

## The workflow

1. **Upload.** Drop one or more clips on the drop zone. Each gets its own
   directory under `data/uploads/`.
2. **Analyse.** Samples frames, detects shot boundaries from HSV histogram
   discontinuities, estimates the similarity transform between frames with
   Lucas-Kanade tracking + RANSAC, and extracts a palette. Produces a contact
   sheet, a shot strip, an activity graph and a shot table.
3. **Read the brief.** `brief.md` is the notes you (or I) work from: shot
   timecodes, how each shot starts, camera motion, colours, and a beat sheet
   with suggested `run_time` / `self.wait()` values. It also says plainly what
   the analysis *cannot* tell you -- content, layering, type.
4. **Write the spec.** A draft spec is generated automatically so the timing is
   right from the start. Replace the placeholder cues with the real content.
   The spec is the single source of truth: the preview renders it and the manim
   scene is generated from it.
5. **Preview.** An approximation mp4 at 854x480, plus a side-by-side against the
   reference. Check beats and layout before spending a real render.
6. **Generate the scene.** Writes `scenes/<slug>.py`. It is valid manimgl code,
   and it is a scaffold -- see below.
7. **Render for real**, on a machine with a display:

   ```sh
   manimgl reference_studio/scenes/<slug>.py <ClassName> -w
   ```

## The spec

Coordinates are manim units: x in `[-7.11, 7.11]`, y in `[-4, 4]`, background
`#333333` (manimgl's default).

```json
{
  "title": "Recreation of shot-3",
  "fps": 30,
  "duration": 6.0,
  "background": "#333333",
  "cues": [
    {
      "id": "panel",
      "type": "rect",
      "width": 4.0,
      "height": 2.4,
      "color": "#f2c14e",
      "fill_color": "#f2c14e",
      "fill_opacity": 0.85,
      "at": [-4.0, 0.0],
      "enter": {"t": 0.0, "dur": 0.6, "anim": "fade"},
      "exit":  {"t": 2.0, "dur": 0.2, "anim": "appear"},
      "moves": [{"t": 0.2, "dur": 1.6, "to": [4.0, 0.0]}]
    }
  ],
  "camera": {"moves": [{"t": 2.0, "dur": 2.0, "scale": 1.4}]}
}
```

Cue types: `text`, `rect`, `circle`, `ellipse`, `dot`, `line`, `arrow`, `curve`
(`formula` + `x_range`, or explicit `points`), `axes`, `number-plane`, `number`,
`image` (`src` relative to the video directory -- handy for pinning a reference
frame next to your recreation).

Entrance animations: `fade`, `write`, `draw`, `zoom`, `appear`, `count`
(numbers), `slide-left|right|up|down`. Exits: `fade`, `zoom`,
`slide-left|right|up|down`. `moves` entries take `to`, `scale` and/or `rotation`
with a `dur`, and run in spec order.

## What the generated scene is, and is not

`spec_to_manim.py` linearises the spec: one `self.play(...)` per beat, with
`self.wait()` for the gaps, in time order. That is deliberate -- readable code
beats a clever generator. But it means simultaneous beats become sequential
ones. Expect to hand-edit:

- fold concurrent animations into a single `self.play(Write(a), FadeIn(b))`
- swap `Text` for `Tex` where the reference shows real mathematics
- add `rate_func`, `lag_ratio`, staging and `self.camera.frame` moves
- replace placeholder cards with actual mobjects

## The preview is not manim output

ManimGL renders through OpenGL. In a headless container `glfw.init()` returns 0
(`X11: The DISPLAY environment variable is missing`) and `manimpango` has no
wheel, so there is no way to produce a real manim render here. The preview is a
Pillow/ffmpeg approximation of the same spec: right geometry, right timing,
approximate typography and no shader effects. Treat it as a timing check.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/videos` | upload one or more clips (multipart field `files`) |
| GET | `/api/videos` | list clips |
| GET | `/api/videos/{id}` | record + analysis + spec |
| DELETE | `/api/videos/{id}` | delete a clip and its artefacts |
| POST | `/api/videos/{id}/analyze` | run the analysis |
| GET | `/api/videos/{id}/analysis` | analysis JSON |
| GET | `/api/videos/{id}/brief` | recreation brief (markdown) |
| GET/PUT | `/api/videos/{id}/spec` | read/replace the spec |
| POST | `/api/videos/{id}/spec/draft` | regenerate the draft spec |
| POST | `/api/videos/{id}/preview` | render the approximation |
| GET | `/api/videos/{id}/preview.mp4` | the approximation |
| POST | `/api/videos/{id}/scene` | write `scenes/<slug>.py` |
| GET | `/api/videos/{id}/scene.py` | the generated source |
| POST | `/api/videos/{id}/compare` | side-by-side mp4 |
| GET | `/api/videos/{id}/frames` | sampled frame index |
| GET | `/api/scenes` | generated scenes |
| GET | `/media/{id}/{path}` | frames, contact sheets, artefacts |

Interactive docs: `/api/docs`.

## Test

```sh
python reference_studio/selftest.py
```

Synthesises a reference clip with known structure (a slide, a hard cut to a
zoom, a fade to a grid), drives the real HTTP API through the whole pipeline,
and asserts on the outputs -- including decoding the preview back and checking
that the slide cue actually moved and the zoom cue actually grew. Needs `httpx`
for FastAPI's `TestClient`.

## Pages

Three linked studios, top nav on each:

- `/` — the authoring studio: upload references, analyse, spec, preview, generate scenes.
- `/watch` — the screening room: every clip with a rendered recreation, side by side with its reference.
- `/created` — a plain vault for finished videos. Drop in any video (or hit **Publish to Created**
  in the studio to push a clip's preview + compare) and watch it. Nothing here is analysed.
