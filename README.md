# AI tutor videos

Type a topic, get a narrated, animated explainer video. Claude plans and animates, Manim draws, and a local voice model narrates.

```
topic ─▶ master agent ─▶ plan: scenes, beats, timestamps, one brief per scene
                           │
            ┌──────────────┼──────────────┐      in parallel, one per scene
            ▼              ▼              ▼
        narration      narration      narration    (Kokoro, runs locally)
            ▼              ▼              ▼
       scene agent    scene agent    scene agent   write ▸ render ▸ look at frames ▸ fix
            ▼              ▼              ▼
       final render   final render   final render
            └──────────────┼──────────────┘
                           ▼
          join + place narration + captions ─▶ final.mp4
```

Narration is recorded before a scene is animated, so each agent animates to the real length of every sentence. It is mixed in after all the scenes are joined.

## Setup

macOS: `brew install cairo pkgconf`. Linux: `apt install libcairo2-dev libpango1.0-dev pkg-config`.
LaTeX and a system ffmpeg are not needed.

```bash
uv sync
cp .env.example .env      # then put your ANTHROPIC_API_KEY in it
uv run streamlit run app.py
```

Or from the terminal: `uv run python cli.py "Why is the sky blue?" --minutes 2`

To improve a finished video, `uv run python cli.py --repair outputs/<folder>` re-checks every scene and has agents redo only the ones with problems (frozen or empty moments, unreadable text).

The voice model (about 120 MB) downloads to `.models/` on first use. Videos, plans and scene code are kept in `outputs/`.

## Where things are

| Path | What |
|---|---|
| `tutor/planner.py`, `tutor/skills/planner.md` | Master agent and its instructions |
| `tutor/scene_agent.py`, `tutor/skills/core.md` | Scene sub-agents, their tools and instructions |
| `tutor/skills/*.md` | Guides an agent reads when needed. Add a file with a `description:` header and it is picked up |
| `tutor/templates/*.py` | Working example scenes. For a new one, also add its name to `TemplateName` in `models.py` and to `planner.md` |
| `tutor/kit/tutorkit.py` | Theme, building blocks, narration timing and automatic layout checks |
| `tutor/pipeline.py` | Orchestration |
| `tutor/renderer.py` | Restricted Manim subprocess |

Models, effort and parallelism are set in `.env`; see `.env.example`.

## Safety

Scene agents write Python that runs on your machine. Code is checked against an import allowlist and runs without your API key in its environment, with a timeout. On macOS it also has no network access and can only write to its job folder and the temp folder. On Linux there is no OS sandbox, so run the app in a container, especially if other people can submit topics.

## Tests

`uv run pytest -n 4` renders every template and runs the whole pipeline against a local stand-in for the Claude API. No key is needed.
