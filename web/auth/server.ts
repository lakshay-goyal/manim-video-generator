/**
 * Accounts and sessions, with better-auth. The Python server starts this program, passes requests
 * to /api/auth on to it and asks it who is signed in; see server/auth.py. Node runs this file as it
 * is, without a build.
 */

import { createServer, type ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';

import { betterAuth, type BetterAuthOptions } from 'better-auth';
import { getMigrations } from 'better-auth/db/migration';
import { toNodeHandler } from 'better-auth/node';
import pg from 'pg';

// Standard output is for the port only: nobody reads it after that.
console.log = console.info = console.debug = console.error;

const env = process.env;
const port = env.APP_PORT ?? '8420';
const publicUrl = env.BETTER_AUTH_URL;

function provider(name: 'GOOGLE' | 'GITHUB') {
  const clientId = env[`${name}_CLIENT_ID`];
  const clientSecret = env[`${name}_CLIENT_SECRET`];
  return clientId && clientSecret ? { clientId, clientSecret } : undefined;
}
const google = provider('GOOGLE');
const github = provider('GITHUB');

// Its address is in PG* variables. Every request asks who is signed in, so after a quiet moment there
// is still a connection to do that with.
const database = new pg.Pool({ min: 2, keepAlive: true, connectionTimeoutMillis: 10_000 });
// Without a listener, a connection lost while idle would end this program.
database.on('error', (e) => console.error(`Sign-in lost a connection to Postgres: ${e.message}`));

const options = {
  appName: 'Manim Tutor',
  database,
  secret: env.BETTER_AUTH_SECRET,
  // On this computer the app is opened under several addresses, and signing in has to return to the
  // one it started from. 5420 is the development server of the interface.
  baseURL: publicUrl ?? {
    allowedHosts: [port, '5420'].flatMap((p) => [`localhost:${p}`, `127.0.0.1:${p}`]),
    protocol: 'http',
    fallback: `http://localhost:${port}`,
  },
  emailAndPassword: { enabled: true },
  socialProviders: { ...(google && { google }), ...(github && { github }) },
  // The Python server sets x-forwarded-for to one address, whatever the visitor sent.
  rateLimit: { enabled: true },
  onAPIError: { errorURL: '/login' },
  telemetry: { enabled: false },
} satisfies BetterAuthOptions;

const auth = betterAuth(options);
const handle = toNodeHandler(auth);

/** Who the cookies belong to. The Python server never passes a visitor's request on to this. */
async function whoIs(cookie: string) {
  const session = await auth.api.getSession({
    headers: new Headers({ cookie }),
    // Extending a session also needs a new cookie, which would not reach the browser from here.
    query: { disableRefresh: true },
  });
  return { user_id: session?.user.id ?? null };
}

function answer(response: ServerResponse, status: number, body: object) {
  if (response.headersSent) return void response.end();
  response.writeHead(status, { 'Content-Type': 'application/json' }).end(JSON.stringify(body));
}

const server = createServer((request, response) => {
  const work =
    request.url === '/session'
      ? whoIs(request.headers.cookie ?? '').then((who) => answer(response, 200, who))
      : handle(request, response);
  work.catch((e: unknown) => {
    console.error('Sign-in failed:', e);
    answer(response, 500, { message: 'Something went wrong while signing in. Try again.' });
  });
});

// The other end of standard input is held by the Python server. It closes when that ends, however
// it ends.
process.stdin.on('end', () => process.exit()).on('error', () => process.exit()).resume();

try {
  await (await getMigrations(options)).runMigrations();
} catch (e) {
  console.error(`The tables for accounts could not be created: ${(e as Error).message}`);
  process.exit(1);
}
server.listen(0, '127.0.0.1', () => {
  process.stdout.write(`${(server.address() as AddressInfo).port}\n`);
});
