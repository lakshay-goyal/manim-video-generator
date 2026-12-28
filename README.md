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
LaTeX and a system ffmpeg are not needed. Node.js 22.18 or newer builds the interface and runs sign-in.

```bash
uv sync
cp .env.example .env      # then put your OPENROUTER_API_KEY and a BETTER_AUTH_SECRET in it
(cd web && npm install && npm run build)
uv run python -m server   # http://127.0.0.1:8420
```

To work on the interface, keep the server running and use `cd web && npm run dev` (http://localhost:5420), which reloads on changes and passes `/api` on to port 8420.

Or from the terminal: `uv run python cli.py "Why is the sky blue?" --minutes 2`

To improve a finished video, `uv run python cli.py --repair outputs/<folder>` re-checks every scene and has agents redo only the ones with problems (frozen or empty moments, unreadable text).

The voice model (about 120 MB) downloads to `.models/` on first use. The command line keeps its videos, plans and scene code in `outputs/`.

## Accounts

Anyone can sign up with an email address and a password, or with Google or GitHub. Lessons belong to the account that made them, and only that account can open them. The front page is open to everybody; a question typed there is kept while you sign in.

[better-auth](https://www.better-auth.com) keeps the accounts. It is a library for Node, so `python -m server` starts it as a program of its own (`web/auth/server.ts`), passes `/api/auth` on to it and asks it who sent a request. Its tables (`user`, `session`, `account`, `verification`) are in the same Postgres database and are created at the start.

Google and GitHub are offered once their values are in `.env`. Restart the server after a change.

| | Create it at | Callback address |
|---|---|---|
| Google | [Google Cloud console](https://console.cloud.google.com/apis/credentials) ▸ OAuth client ID ▸ Web application | `http://localhost:8420/api/auth/callback/google` |
| GitHub | [Developer settings](https://github.com/settings/developers) ▸ OAuth Apps | `http://localhost:8420/api/auth/callback/github` |

The callback address must match the one the app is opened at, so with these open http://localhost:8420, not 127.0.0.1. For `npm run dev`, use port 5420 instead: Google accepts several addresses, GitHub needs a second app.

Email addresses are not checked and a forgotten password cannot be reset, because the app does not send email. To add both, give `emailVerification` and `emailAndPassword.sendResetPassword` in `web/auth/server.ts` a way to send it. For the same reason, someone who signed up with a password cannot later use Google or GitHub with that address: whoever made the account may not own it.

Chats from before there were accounts, and imported videos, belong to nobody and are not shown. To give them all to an account, sign up, stop the server and run `uv run python -m server.claim you@example.com`.

## Changing a video

Say in the chat what should be different, such as "make the Sun red in scene 2" or "use a male voice". The master agent changes the plan, and only the scenes that are affected go back to an agent, with their current code. The others are rendered again from the code they have.

Every change makes a new version. **History**, above the video, lists them with what was asked for, what changed and in which scenes. Any version can be watched or restored; none is overwritten. A change starts from the version on screen.

## Where data is kept

Everything is in Postgres. Videos are not stored: a video is rendered again from its code when someone opens it.

| Table | What |
|---|---|
| `user`, `session`, `account`, `verification` | Accounts, managed by better-auth |
| `chats`, `messages` | The conversations |
| `videos` | Title, settings, status and scenes of each video |
| `video_sources` | What a finished video is rendered from: the plan (storyboard) and the Manim code of every scene. Also its log and a small thumbnail |

Opening a video, or an older version in **History**, reads its plan and code from Postgres, records the narration again with the local voice model, renders the scenes and joins them. This uses no model on OpenRouter and costs nothing but time. The storyboard and the code can be read meanwhile. Videos are rendered one after the other.

A browser asks for a video in pieces and again whenever it seeks, so the 20 videos watched last (`KEEP_RENDERED`) stay in a temporary folder until the server stops. A video that was just made is among them.

Old code is drawn with the current `tutor/kit/tutorkit.py`. When you change the kit, keep what stored scenes use working, or they will look different or fail to render.

While a video is being made its files are in `outputs/`; they are removed once its code is saved, and kept if it fails.

To bring in videos made with the command line, stop the server, run `uv run python -m server.import_outputs` and then `server.claim` (see [Accounts](#accounts)); it copies their plans and code and leaves `outputs/` as it is.

Run one server per database: chats are held in memory while it runs.

### Postgres

With Docker running, `python -m server` starts Postgres from `docker-compose.yml` on port 8422, open to this computer only. Its data is in the Docker volume `manim-tutor_db`; it survives restarts and `docker compose down`, but `docker compose down -v` deletes it.

To use another server, set `DATABASE_URL` in `.env`. Tables are created at the start; see `server/schema.sql`.

```bash
docker compose exec db psql -U tutor                       # look around
docker compose exec -T db pg_dump -U tutor > backup.sql    # back up
```

## Deployment

https://manim.lakshaygoyal.in runs on Vercel, with its database on Supabase.

```
browser ─▶ Vercel ─┬─ pages: web/dist
                   └─ /api ─▶ web/proxy.ts ─▶ Vercel Sandbox: python -m server ─▶ Supabase
```

Making a video takes many minutes of computing and chats are held in memory, which a Vercel Function cannot do. So the server runs in a [Vercel Sandbox](https://vercel.com/docs/sandbox), a small machine of its own. `web/proxy.ts` switches it on when somebody visits and it goes off 10 minutes after the last request. The first visitor after that waits about half a minute.

| Changed | To deploy it |
|---|---|
| `web/` | `npx vercel deploy --prod` |
| `server/`, `tutor/`, `web/auth/`, dependencies | `./deploy/push-image.sh`, which needs Docker. The next sandbox that starts runs it |

Both need `npx vercel login` and `npx vercel link` once. Settings are the environment variables of the Vercel project; `PASSED_ON` in `web/proxy.ts` lists those that the server gets to see. They take effect with the next deployment and the next sandbox.

Limits of the free plans:

- A sandbox runs for 45 minutes at most, and a video that is not finished by then has to be made again. A new video gets a new sandbox unless enough time is left. `SCENE_VARIANTS=1` keeps videos short enough to make.
- There are 5 hours of processor time a month. When they are used up, `/api` answers with an error until they renew, and only the front page works. Other Vercel projects are not affected.
- Supabase pauses a project that is not used for a week. Its dashboard switches it on again.

The tables are in a schema of their own, `tutor`, which the role in `DATABASE_URL` uses. Do not move them to `public`: Supabase offers that schema through its public API.

## Where things are

| Path | What |
|---|---|
| `web/` | React app (Vite, Tailwind). Colours and fonts are in `web/src/index.css` |
| `server/` | FastAPI: chats, live updates, video jobs. `schemas.py` is the API contract, mirrored in `web/src/lib/types.ts` |
| `server/auth.py`, `web/auth/server.ts` | Who is signed in: the link to better-auth, and its settings |
| `web/proxy.ts`, `server/proxied.py`, `Dockerfile` | Running on Vercel; see [Deployment](#deployment) |
| `server/tutor_chat.py` | The tutor in the chat; decides between a text answer, a new video and a change |
| `server/database.py`, `server/schema.sql` | Everything that is kept, in Postgres |
| `server/renders.py` | Renders a video from its stored code when someone opens it |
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

Most of the time that a video takes is spent waiting for the model. So requests go to the host that writes fastest at the moment (`REQUEST` in `tutor/llm.py`), as long as it costs no more than `MAX_PRICE`; for a model that is not listed there, no limit is set. A host that goes silent is given up after 90 seconds, and a reply that does not end is stopped.

While a video is made, `/api/chats/{id}/events` streams it as server-sent events: `message` has the storyboard as far as it is written, `code` the changes to a scene's code, and `thought` what the model is thinking. Some hosts send the code of a scene in one piece; the page then types it out (`web/src/lib/use-typed.ts`).

## Safety

Scene agents write Python that runs on your machine. Code is checked against an import allowlist and runs without your API key in its environment, with a timeout. On macOS it also has no network access and can only write to its job folder and the temp folder. On Linux there is no OS sandbox, so run the app in a container, especially if other people can submit topics.

The server listens only on this computer. Before making it reachable by others, serve it over HTTPS and set `BETTER_AUTH_URL` and `ALLOWED_HOSTS`. Signing in keeps lessons apart, but it does not limit who may use the app: anyone can sign up, and every account can spend your OpenRouter credit and have generated code run.

## Tests

`uv run pytest -n 4` renders every template and runs the whole pipeline against a local stand-in for OpenRouter. No keys are needed. The server tests use throwaway databases in the Postgres container and are skipped without Docker; those of sign-in also need `npm install` in `web/`. `cd web && npm run build` type checks the interface.
