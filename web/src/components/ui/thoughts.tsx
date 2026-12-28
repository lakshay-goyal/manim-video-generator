import { useTyped } from '@/lib/use-typed';
import { cn } from '@/lib/utils';

/** The last lines of what the model is thinking. Older ones fade out at the top. */
export function Thoughts({ text, className }: { text: string; className?: string }) {
  const shown = useTyped(text);
  if (!text) return null;
  return (
    <div
      aria-hidden
      className={cn(
        'flex h-[3.75rem] flex-col justify-end overflow-hidden [mask-image:linear-gradient(transparent,black_70%)]',
        className,
      )}
    >
      <p className="text-xs leading-5 whitespace-pre-wrap text-ink-faint wrap-anywhere">{shown}</p>
    </div>
  );
}
