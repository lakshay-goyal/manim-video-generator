# AI tutor videos

Chat with a tutor that answers with narrated, animated explainer videos. Ask about any topic, watch the lesson being made, then ask follow-up questions or have the video changed. A model on OpenRouter (GLM 5.3 Flash by default) plans and animates, Manim draws, and a local voice model narrates.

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
cp .env.example .env      # then put your OPENROUTER_API_KEY and R2 keys in it
(cd web && npm install && npm run build)
uv run python -m server   # http://127.0.0.1:8420
```

To work on the interface, keep the server running and use `cd web && npm run dev` (http://localhost:5420), which reloads on changes and passes `/api` on to port 8420.

Or from the terminal: `uv run python cli.py "Why is the sky blue?" --minutes 2`

To improve a finished video, `uv run python cli.py --repair outputs/<folder>` re-checks every scene and has agents redo only the ones with problems (frozen or empty moments, unreadable text).

The voice model (about 120 MB) downloads to `.models/` on first use. The command line keeps its videos, plans and scene code in `outputs/`.

## Changing a video

Say in the chat what should be different, such as "make the Sun red in scene 2" or "use a male voice". The master agent changes the plan, and only the scenes that are affected go back to an agent, with their current code. The others are rendered again from the code they have.

Every change makes a new version. **History**, above the video, lists them with what was asked for, what changed and in which scenes. Any version can be watched or restored; none is overwritten. A change starts from the version on screen.

## Where data is kept

| What | Where |
|---|---|
| Chats, messages, video details and file paths | Postgres |
| Videos, captions, thumbnails, plans, logs, scene code | Cloudflare R2, or a storage container without R2 keys |

With Docker running, `python -m server` starts what it needs from `docker-compose.yml`: Postgres on port 8422 and, without R2, the storage container on port 8421. Both are open to this computer only. Their data is in the Docker volumes `manim-tutor_db` and `manim-tutor_storage`; it survives restarts and `docker compose down`, but `docker compose down -v` deletes it.

### Postgres

To use another server, set `DATABASE_URL` in `.env`. Tables are created at the start; see `server/schema.sql`.

```bash
docker compose exec db psql -U tutor                       # look around
docker compose exec -T db pg_dump -U tutor > backup.sql    # back up
```

### Cloudflare R2

1. In the Cloudflare dashboard, open **R2** and create a bucket. Leave it private.
2. Under **Manage API tokens**, create a token with **Object Read & Write** on that bucket.
3. Put the account ID, both keys and the bucket name in `.env` (`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`).
4. If you made lessons before that, run `uv run python -m server.copy_to_r2`. Until then their videos do not play, because the app looks for them in R2.

```
videos/<video>/final.mp4  captions.vtt  thumbnail.jpg  plan.json  log.txt  scenes/01.py ...
```

The browser plays videos straight from storage through links that expire. While a video is being made its files are in `outputs/`; they are removed once it is saved, and kept if it fails.

To bring in videos made with the command line, run `uv run python -m server.import_outputs` and restart the server; it copies them and leaves `outputs/` as it is.

Run one server per database: chats are held in memory while it runs.

## Where things are

| Path | What |
|---|---|
| `web/` | React app (Vite, Tailwind). Colours and fonts are in `web/src/index.css` |
| `server/` | FastAPI: chats, live updates, video jobs. `schemas.py` is the API contract, mirrored in `web/src/lib/types.ts` |
| `server/tutor_chat.py` | The tutor in the chat; decides between a text answer, a new video and a change |
| `server/database.py`, `server/schema.sql` | Chats, messages and video details in Postgres |
| `server/storage.py` | Video files in R2, or the storage container when R2 is not set up |
| `tutor/planner.py`, `tutor/skills/planner.md` | Master agent and its instructions |
| `tutor/skills/revise.md` | How the master agent changes the plan of a finished video |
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

The server has no login and listens only on this computer. Put it behind authentication before making it reachable by others: anyone who can open it can spend your OpenRouter credit and run generated code.

## Tests

`uv run pytest -n 4` renders every template and runs the whole pipeline against local stand-ins for OpenRouter and R2. No keys are needed. The server tests use throwaway databases in the Postgres container and are skipped without Docker. `cd web && npm run build` type checks the interface.
