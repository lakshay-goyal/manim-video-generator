import { ChevronRightIcon } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router';

import { Account } from '@/components/account';
import { BRAND } from '@/lib/brand';
import { cn } from '@/lib/utils';

/** Brand mark, optional breadcrumb title with status, and actions and the account on the right. */
export function Topbar({
  title,
  status,
  actions,
  account = true,
  className,
}: {
  title?: ReactNode;
  status?: ReactNode;
  actions?: ReactNode;
  account?: boolean;
  className?: string;
}) {
  return (
    <header className={cn('flex h-14 w-full shrink-0 items-center gap-3 px-3 sm:px-4', className)}>
      <Link
        aria-label={`${BRAND} home`}
        className="flex shrink-0 items-center gap-2.5 rounded-control text-[15px] font-semibold tracking-tight"
        to="/"
      >
        <img alt="" className="size-7" src="/favicon.svg" />
        <span className={cn(title && 'hidden sm:inline')}>{BRAND}</span>
      </Link>
      <div className="flex min-w-0 flex-1 items-center gap-2">
        {title ? (
          <>
            <ChevronRightIcon className="hidden size-4 shrink-0 text-ink-faint sm:block" aria-hidden />
            <div className="min-w-0 truncate text-sm font-medium">{title}</div>
          </>
        ) : null}
        {status ? <div className="ml-1 hidden shrink-0 md:block">{status}</div> : null}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {actions}
        {account ? <Account /> : null}
      </div>
    </header>
  );
}
