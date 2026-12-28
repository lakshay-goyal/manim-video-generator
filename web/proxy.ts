/**
 * Runs on Vercel, in front of /api. The Python server renders videos for many minutes and keeps
 * chats in memory, which a Vercel Function cannot do. So it runs in a Vercel Sandbox, a small
 * machine of its own. This starts that machine when somebody visits, keeps it on while it is
 * needed, and has Vercel pass the requests on to it. See "Deployment" in README.md.
 */

import { ipAddress, rewrite } from '@vercel/functions';
import { APIError, Sandbox } from '@vercel/sandbox';

const IMAGE = 'tutor:latest'; // pushed by deploy/push-image.sh
const NAME = 'tutor-';
const PORT = 8420;
const MINUTE = 60_000;
const SESSION = 45 * MINUTE; // the longest that a sandbox can run on the Hobby plan
const IDLE = 10 * MINUTE; // how long it stays on after the last request
const FOR_A_VIDEO = 33 * MINUTE; // what has to be left of a session to begin new work in it
const TRUST = 10_000; // how long a server that answered is taken to be there
const START = 100_000; // how long a visitor waits for the server at most
const STUCK = 3 * MINUTE; // a server that has not answered by then never will

// What the server gets to see of the project's environment.
const PASSED_ON =
  /^(OPENROUTER_API_KEY|DATABASE_URL|PROXY_SECRET|BETTER_AUTH_(SECRET|URL)|(GOOGLE|GITHUB)_CLIENT_(ID|SECRET)|(PLANNER|SCENE|CHAT)_(MODEL|EFFORT)|SCENE_(MAX_TURNS|VARIANTS|REVIEWS)|MAX_PARALLEL_(AGENTS|RENDERS|VIDEOS)|RENDER_TIMEOUT|KEEP_RENDERED)$/;

const NEW_WORK = /^\/api\/chats(\/[0-9a-f]{32}\/(messages|retry))?$/;

type Status = { signed_in: boolean; busy: boolean };
type Server = { sandbox: Sandbox; url: string; started: number; checked: number };

let known: Server | null = null;
let finding: Promise<Server> | null = null;

const secret = () => process.env.PROXY_SECRET ?? '';
const sleep = (ms: number) => new Promise((done) => setTimeout(done, ms));

/** What the server says about itself, or null while it does not answer. */
async function ask(url: string, cookie = ''): Promise<Status | null> {
  try {
    const response = await fetch(`${url}/api/status`, {
      headers: { 'x-proxy-secret': secret(), cookie },
      signal: AbortSignal.timeout(5_000),
    });
    return response.ok ? ((await response.json()) as Status) : null;
  } catch {
    return null;
  }
}

/** Creates the sandbox with this number. Of several visitors who try at once, one succeeds. */
async function create(number: number): Promise<void> {
  const sandbox = await Sandbox.create({
    name: NAME + number,
    image: IMAGE,
    region: 'bom1', // next to the database
    resources: { vcpus: 4 },
    ports: [PORT],
    timeout: IDLE,
    persistent: false, // everything worth keeping is in the database
  });
  const env = Object.fromEntries(
    Object.entries(process.env).filter((e): e is [string, string] => PASSED_ON.test(e[0]) && !!e[1]),
  );
  await sandbox.runCommand({
    cmd: 'python',
    args: ['-m', 'server'],
    cwd: '/app',
    detached: true,
    env: {
      ...env,
      HOST: '0.0.0.0',
      PORT: String(PORT),
      ALLOWED_HOSTS: new URL(sandbox.domain(PORT)).hostname,
    },
  });
}

/** The newest sandbox, once the server in it answers. Starts one if there is none. */
async function find(): Promise<Server> {
  const end = Date.now() + START;
  while (Date.now() < end) {
    const [newest] = (await Sandbox.list({ sortBy: 'createdAt', sortOrder: 'desc', limit: 1 })).sandboxes;
    if (!newest || !['pending', 'running'].includes(newest.status)) {
      const number = newest ? Number(newest.name.slice(NAME.length)) || 0 : 0;
      try {
        await create(number + 1);
      } catch (e) {
        // Another visitor was faster, and this one waits for the same server.
        if (!(e instanceof APIError && [400, 409].includes(e.response.status))) throw e;
        console.warn(`Sandbox ${number + 1} was not created: ${e.message} ${e.text ?? ''}`);
        await sleep(1_000);
      }
      continue;
    }
    if (newest.status === 'running') {
      const sandbox = await Sandbox.get({ name: newest.name });
      const url = sandbox.domain(PORT);
      const started = sandbox.currentSession().createdAt.getTime();
      if (await ask(url)) return { sandbox, url, started, checked: Date.now() };
      if (Date.now() - started > STUCK) await sandbox.stop();
    }
    await sleep(700);
  }
  throw new Error('The server did not start in time.');
}

/** The server that visitors use, looked up again every few seconds. */
async function server(fresh: boolean): Promise<Server> {
  if (known && !fresh && Date.now() - known.checked < TRUST) return known;
  // Requests that arrive together share one search.
  finding ??= find().finally(() => (finding = null));
  return (known = await finding);
}

/** Keeps the sandbox on until `until`, or as long as it can be. */
async function keep({ sandbox, started }: Server, until: number): Promise<void> {
  const expires = sandbox.expiresAt?.getTime() ?? 0;
  const more = Math.min(until, started + SESSION - 5_000) - expires;
  if (more < MINUTE) return;
  try {
    await sandbox.currentSession().extendTimeout(more);
  } catch (e) {
    console.warn(`The sandbox was not kept on: ${(e as Error).message}`);
  }
}

/** A server with enough time left to make a video, if this visitor may ask for one. */
async function forNewWork(cookie: string): Promise<Server> {
  let found = await server(true);
  const status = await ask(found.url, cookie);
  if (!status?.signed_in) return found;
  if (!status.busy && found.started + SESSION - Date.now() < FOR_A_VIDEO) {
    await found.sandbox.stop();
    found = await server(true);
  }
  await keep(found, Infinity);
  return found;
}

function unavailable(e: unknown): Response {
  console.error(`No server: ${(e as Error).message} ${e instanceof APIError ? e.text : ''}`);
  const used = e instanceof APIError && e.response.status === 402;
  const detail = used
    ? 'The free computing time of this month is used up. Lessons are back when it renews.'
    : 'The tutor could not be started. Try again in a moment.';
  // `message` is what better-auth calls it.
  return Response.json({ detail, message: detail }, { status: 503 });
}

export default async function proxy(request: Request): Promise<Response> {
  const { pathname, search } = new URL(request.url);
  let found: Server;
  try {
    if (request.method === 'POST' && NEW_WORK.test(pathname)) {
      found = await forNewWork(request.headers.get('cookie') ?? '');
    } else {
      found = await server(false);
      await keep(found, Date.now() + IDLE);
    }
  } catch (e) {
    return unavailable(e);
  }
  const headers = new Headers(request.headers);
  headers.set('x-proxy-secret', secret());
  headers.set('x-visitor', ipAddress(request) ?? '');
  return rewrite(found.url + pathname + search, { request: { headers } });
}
