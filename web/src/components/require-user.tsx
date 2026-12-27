import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router';

import { Topbar } from '@/components/topbar';
import { Button } from '@/components/ui/button';
import { loginUrl, useSession } from '@/lib/auth';

/** Shows a page to people who are signed in and sends everyone else to sign in first. */
export function RequireUser({ children }: { children: ReactNode }) {
  const { data, error, isPending, refetch } = useSession();
  const { pathname } = useLocation();

  if (data) return children;
  if (!isPending && !error) return <Navigate replace to={loginUrl(pathname)} />;
  return (
    <div className="flex h-dvh flex-col">
      <Topbar account={false} />
      {isPending ? null : (
        <main className="flex flex-1 items-center justify-center p-6 pb-24">
          <div className="grid max-w-sm justify-items-center gap-4 text-center">
            <h1 className="text-lg font-semibold">Your account could not be loaded</h1>
            <p className="text-sm leading-6 text-ink-soft">
              Check your connection and that the server is running.
            </p>
            <Button onClick={() => void refetch()} variant="primary">
              Try again
            </Button>
          </div>
        </main>
      )}
    </div>
  );
}
