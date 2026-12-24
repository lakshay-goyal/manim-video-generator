# AI tutor videos

Type a topic, get a narrated, animated explainer video. A model on OpenRouter (GLM 5.3 Flash by default) plans and animates, Manim draws, and a local voice model narrates.

```
topic ─▶ master agent ─▶ plan: scenes, beats, timestamps, one brief per scene
              ▲            │
              └── critic ──┤     checks facts, order of steps and geometry
                           │
            ┌──────────────┼──────────────┐      in parallel, one per scene
            ▼              ▼              ▼
        narration      narration      narration    (Kokoro, runs locally)
            ▼              ▼              ▼
       scene agents   scene agents   scene agents  three versions each: write ▸ render ▸ look ▸ fix
            ▼              ▼              ▼
           judge          judge          judge    the best version is kept
            ▼              ▼              ▼
       final render   final render   final render
            └──────────────┼──────────────┘
                           ▼
          join + place narration + captions ─▶ final.mp4
```

Narration is recorded before a scene is animated, so each agent animates to the real length of every sentence. It is mixed in after all the scenes are joined.

Independent critics that did not make the work check the plan and every scene. Making three versions of each scene costs about three times as much as one; set `SCENE_VARIANTS=1` in `.env` for cheap drafts.

## Setup

macOS: `brew install cairo pkgconf`. Linux: `apt install libcairo2-dev libpango1.0-dev pkg-config`.
LaTeX and a system ffmpeg are not needed.

```bash
uv sync
cp .env.example .env      # then put your OPENROUTER_API_KEY in it
uv run streamlit run app.py
```

Or from the terminal: `uv run python cli.py "Why is the sky blue?" --minutes 2`

To improve a finished video, `uv run python cli.py --repair outputs/<folder>` re-checks every scene and has agents redo only the ones with problems (frozen or empty moments, unreadable text).

The voice model (about 120 MB) downloads to `.models/` on first use. Videos, plans and scene code are kept in `outputs/`.

## Where things are

| Path | What |
|---|---|
| `tutor/planner.py`, `tutor/skills/planner.md` | Master agent and its instructions |
| `tutor/skills/plan_critic.md` | What the plan critic looks for |
| `tutor/critic.py`, `tutor/skills/critic.md` | Scene critic; the version with the fewest defects is kept |
| `tutor/scene_agent.py`, `tutor/skills/core.md` | Scene sub-agents, their tools and instructions |
| `tutor/skills/*.md` | Guides an agent reads when needed. Add a file with a `description:` header and it is picked up |
| `tutor/examples/` | Finished work of high quality that the agents are shown as a standard to match |
| `tutor/lint.py` | Checks scene code for common mistakes before rendering |
| `tutor/templates/*.py` | Working example scenes. For a new one, also add its name to `TemplateName` in `models.py` and to `planner.md` |
| `tutor/kit/tutorkit.py` | Theme, building blocks, ready-made drawings, narration timing and automatic layout checks |
| `tutor/kit/icons.json` | 884 line icons for `icon(name)`, from [Tabler Icons](https://tabler.io/icons) 3.52.0 (MIT, see `ICONS_LICENSE`) |
| `tutor/director.py` | One short request per scene that adds drawings where only a label would show the idea |
| `tutor/parts.py` | Tells an agent which ready-made drawings fit its scene. Add an entry for every new one |
| `tutor/pipeline.py` | Orchestration |
| `tutor/renderer.py` | Restricted Manim subprocess |

Models, effort and parallelism are set in `.env`; see `.env.example`. A model must support tools, structured output and image input, because scene agents look at their own frames. Requests go to OpenRouter's Anthropic-compatible endpoint through the Anthropic SDK; no Anthropic key is used.

## Safety

Scene agents write Python that runs on your machine. Code is checked against an import allowlist and runs without your API key in its environment, with a timeout. On macOS it also has no network access and can only write to its job folder and the temp folder. On Linux there is no OS sandbox, so run the app in a container, especially if other people can submit topics.

## Tests

`uv run pytest -n 4` renders every template and runs the whole pipeline against a local stand-in for OpenRouter. No key is needed.
