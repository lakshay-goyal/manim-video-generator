import { Loader2Icon } from 'lucide-react';
import { type ComponentProps, type FormEvent, type ReactNode, useEffect, useId, useState } from 'react';
import { Link, Navigate, useSearchParams } from 'react-router';

import { Topbar } from '@/components/topbar';
import { Button } from '@/components/ui/button';
import { loginUrl, nextPage, signIn, signUp, useSession } from '@/lib/auth';
import { BRAND } from '@/lib/brand';
import { useConfig } from '@/lib/config';
import type { Provider } from '@/lib/types';

const PROVIDERS: Record<Provider, { name: string; logo: ReactNode }> = {
  google: { name: 'Google', logo: <GoogleLogo /> },
  github: { name: 'GitHub', logo: <GitHubLogo /> },
};

/** Reasons that come back in the address when signing in with Google or GitHub did not work. */
const REASONS: Record<string, string> = {
  account_not_linked:
    'There is already an account with this email address. Sign in the way you did when you created it.',
  access_denied: 'Signing in was cancelled.',
  email_not_found: 'That account has no email address that can be used here.',
};
const OTHER_REASON = 'Signing in did not work. Try again.';
const OFFLINE = 'Could not reach the server. Check that it is running.';

export function LoginPage({ mode }: { mode: 'login' | 'signup' }) {
  const creating = mode === 'signup';
  const { data } = useSession();
  const { config } = useConfig();
  const [params] = useSearchParams();
  const next = nextPage(params);
  const reason = params.get('error');
  const [error, setError] = useState(reason && (REASONS[reason] ?? OTHER_REASON));
  const [sending, setSending] = useState(false);
  const errorId = useId();
  const title = creating ? 'Create your account' : 'Sign in';

  useEffect(() => {
    document.title = `${title} · ${BRAND}`;
  }, [title]);

  if (data) return <Navigate replace to={next} />;

  async function run(request: () => Promise<{ error: { message?: string; status: number } | null }>) {
    if (sending) return;
    setSending(true);
    setError(null);
    try {
      const { error } = await request();
      if (error) setError(error.message || OTHER_REASON);
    } catch {
      setError(OFFLINE);
    }
    setSending(false);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const field = (name: string) => String(form.get(name) ?? '');
    const account = { email: field('email').trim(), password: field('password') };
    void run(() =>
      creating ? signUp.email({ ...account, name: field('name').trim() }) : signIn.email(account),
    );
  }

  const providers = config?.providers ?? [];
  const other = creating ? loginUrl(next) : loginUrl(next).replace('/login', '/signup');

  return (
    <div className="flex min-h-dvh flex-col">
      <Topbar account={false} />
      <main className="flex flex-1 items-center justify-center px-4 pt-6 pb-24">
        <div className="w-full max-w-sm">
          <h1 className="text-center text-2xl font-semibold tracking-tight">{title}</h1>
          <p className="mt-2 text-center text-sm text-ink-soft">
            {creating ? 'Your lessons are kept in your account.' : 'Welcome back.'}
          </p>

          <div className="mt-8 rounded-panel border border-line bg-panel p-5">
            {error ? (
              <p className="mb-4 text-sm leading-6 text-bad" id={errorId} role="alert">
                {error}
              </p>
            ) : null}

            {providers.length ? (
              <>
                <div className="grid gap-2.5">
                  {providers.map((provider) => (
                    <Button
                      className="h-10 w-full gap-2.5"
                      disabled={sending}
                      key={provider}
                      onClick={() =>
                        void run(() =>
                          signIn.social({
                            provider,
                            callbackURL: next,
                            errorCallbackURL: loginUrl(next),
                          }),
                        )
                      }
                    >
                      {PROVIDERS[provider].logo}
                      Continue with {PROVIDERS[provider].name}
                    </Button>
                  ))}
                </div>
                <div className="my-5 flex items-center gap-3 text-xs text-ink-faint">
                  <span className="h-px flex-1 bg-line" />
                  or
                  <span className="h-px flex-1 bg-line" />
                </div>
              </>
            ) : null}

            <form aria-describedby={error ? errorId : undefined} className="grid gap-4" onSubmit={submit}>
              {creating ? (
                <Field autoComplete="name" label="Name" maxLength={100} name="name" pattern=".*\S.*" />
              ) : null}
              <Field autoComplete="email" label="Email" name="email" type="email" />
              <Field
                autoComplete={creating ? 'new-password' : 'current-password'}
                hint={creating ? 'At least 8 characters.' : undefined}
                label="Password"
                maxLength={128}
                minLength={creating ? 8 : undefined}
                name="password"
                type="password"
              />
              <Button className="mt-1 h-10 w-full" disabled={sending} type="submit" variant="primary">
                {sending ? <Loader2Icon className="animate-spin" aria-hidden /> : null}
                {creating ? 'Create account' : 'Sign in'}
              </Button>
            </form>
          </div>

          <p className="mt-5 text-center text-sm text-ink-soft">
            {creating ? 'Already have an account?' : 'New here?'}{' '}
            <Link className="font-medium text-ink underline underline-offset-4" to={other}>
              {creating ? 'Sign in' : 'Create an account'}
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}

function Field({ label, hint, ...props }: ComponentProps<'input'> & { label: string; hint?: string }) {
  const id = useId();
  return (
    <div className="grid gap-1.5">
      <label className="text-[13px] font-medium" htmlFor={id}>
        {label}
      </label>
      <input
        aria-describedby={hint ? `${id}-hint` : undefined}
        className="h-10 w-full rounded-control border border-line-strong bg-raised px-3 text-base outline-none focus:border-ink-faint sm:text-sm"
        id={id}
        required
        {...props}
      />
      {hint ? (
        <p className="text-xs text-ink-faint" id={`${id}-hint`}>
          {hint}
        </p>
      ) : null}
    </div>
  );
}

function GoogleLogo() {
  return (
    <svg aria-hidden viewBox="0 0 24 24">
      <path fill="#4285F4" d="M23.5 12.27c0-.85-.08-1.66-.22-2.45H12v4.64h6.45a5.52 5.52 0 0 1-2.39 3.62v3h3.87c2.26-2.09 3.57-5.16 3.57-8.81Z" />
      <path fill="#34A853" d="M12 24c3.24 0 5.96-1.07 7.93-2.91l-3.87-3c-1.07.72-2.45 1.15-4.06 1.15-3.13 0-5.78-2.11-6.72-4.95h-4v3.09A12 12 0 0 0 12 24Z" />
      <path fill="#FBBC05" d="M5.28 14.29a7.2 7.2 0 0 1 0-4.58V6.62h-4a12 12 0 0 0 0 10.76l4-3.09Z" />
      <path fill="#EA4335" d="M12 4.77c1.76 0 3.35.61 4.6 1.8l3.43-3.43A11.5 11.5 0 0 0 12 0 12 12 0 0 0 1.28 6.62l4 3.09C6.22 6.88 8.87 4.77 12 4.77Z" />
    </svg>
  );
}

function GitHubLogo() {
  return (
    <svg aria-hidden fill="currentColor" viewBox="0 0 24 24">
      <path d="M12 .3a12 12 0 0 0-3.79 23.39c.6.11.82-.26.82-.58v-2.03c-3.34.73-4.04-1.61-4.04-1.61-.55-1.39-1.34-1.76-1.34-1.76-1.09-.75.08-.73.08-.73 1.2.08 1.84 1.24 1.84 1.24 1.07 1.83 2.8 1.3 3.49 1 .1-.78.42-1.31.76-1.61-2.67-.3-5.47-1.33-5.47-5.93 0-1.31.47-2.38 1.24-3.22-.13-.3-.54-1.52.11-3.18 0 0 1.01-.32 3.3 1.23a11.5 11.5 0 0 1 6.01 0c2.29-1.55 3.3-1.23 3.3-1.23.65 1.66.24 2.88.12 3.18.77.84 1.23 1.91 1.23 3.22 0 4.61-2.81 5.62-5.48 5.92.43.37.81 1.1.81 2.22v3.29c0 .32.22.7.83.58A12 12 0 0 0 12 .3Z" />
    </svg>
  );
}
