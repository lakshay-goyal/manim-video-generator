import { Loader2Icon } from 'lucide-react';

import { cn } from '@/lib/utils';

const dots = { ok: 'bg-ok', warn: 'bg-warn', bad: 'bg-bad', neutral: 'bg-ink-faint' };

export function StatusPill({
  tone,
  label,
  busy = false,
  className,
}: {
  tone: keyof typeof dots;
  label: string;
  busy?: boolean;
  className?: string;
}) {
  return (
    <span
      className={cn(
        'inline-flex h-7 shrink-0 items-center gap-2 rounded-full border border-line bg-panel px-2.5 text-xs font-medium whitespace-nowrap text-ink-soft',
        className,
      )}
    >
      {busy ? (
        <Loader2Icon className="size-3.5 animate-spin text-ink" aria-hidden />
      ) : (
        <span className={cn('size-1.5 rounded-full', dots[tone])} aria-hidden />
      )}
      {label}
    </span>
  );
}
