import { createAuthClient } from 'better-auth/react';

// It talks to /api/auth on the address the app was opened at.
const client = createAuthClient();

export const { signIn, signUp, signOut, useSession } = client;

/** Looks up who is signed in again, on every page that shows it. */
export const refreshSession = () => client.$store.notify('$sessionSignal');

export type User = { id: string; name: string; email: string; image?: string | null };

/** The page to return to after signing in. Only pages of this app count. */
export function nextPage(params: URLSearchParams): string {
  const next = params.get('next') ?? '/';
  return /^\/(?![/\\])/.test(next) ? next : '/';
}

export const loginUrl = (next: string) =>
  next === '/' ? '/login' : `/login?next=${encodeURIComponent(next)}`;

const DRAFT_KEY = 'tutor.draft';

/** Keeps a question that was asked before signing in. */
export const keepDraft = (text: string) => sessionStorage.setItem(DRAFT_KEY, text);

export function takeDraft(): string | null {
  const text = sessionStorage.getItem(DRAFT_KEY);
  sessionStorage.removeItem(DRAFT_KEY);
  return text;
}
