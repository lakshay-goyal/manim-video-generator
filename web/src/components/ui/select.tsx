import { CheckIcon, ChevronDownIcon } from 'lucide-react';
import { Select as Radix } from 'radix-ui';
import type { ReactNode } from 'react';

import type { Choice } from '@/lib/types';
import { cn } from '@/lib/utils';

export function Select({
  label,
  value,
  choices,
  onChange,
  icon,
  disabled,
  className,
}: {
  /** Read by screen readers and shown above the list. */
  label: string;
  value: string;
  choices: Choice[];
  onChange: (value: string) => void;
  icon?: ReactNode;
  disabled?: boolean;
  className?: string;
}) {
  return (
    <Radix.Root disabled={disabled} onValueChange={onChange} value={value}>
      <Radix.Trigger
        aria-label={label}
        className={cn(
          'inline-flex h-9 min-w-0 items-center gap-2 rounded-control border border-line bg-raised px-2.5 text-sm font-medium text-ink transition-colors hover:border-line-strong hover:bg-hover disabled:cursor-not-allowed disabled:text-ink-faint data-[state=open]:border-line-strong [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-ink-faint',
          className,
        )}
      >
        {icon}
        <span className="min-w-0 truncate">
          <Radix.Value placeholder={label} />
        </span>
        <Radix.Icon asChild>
          <ChevronDownIcon className="ml-auto" />
        </Radix.Icon>
      </Radix.Trigger>
      <Radix.Portal>
        <Radix.Content
          className="z-50 max-h-(--radix-select-content-available-height) min-w-[max(var(--radix-select-trigger-width),11rem)] overflow-hidden rounded-panel border border-line-strong bg-raised p-1 shadow-xl shadow-black/60"
          collisionPadding={12}
          position="popper"
          sideOffset={6}
        >
          <Radix.Viewport>
            <Radix.Group>
              <Radix.Label className="px-2.5 pt-1.5 pb-1 text-xs text-ink-faint">{label}</Radix.Label>
              {choices.map((choice) => (
                <Radix.Item
                  className="relative flex h-9 cursor-pointer items-center rounded-control pr-9 pl-2.5 text-sm text-ink-soft outline-none select-none data-[highlighted]:bg-hover data-[highlighted]:text-ink data-[state=checked]:text-ink"
                  key={choice.value}
                  value={choice.value}
                >
                  <Radix.ItemText>{choice.label}</Radix.ItemText>
                  <Radix.ItemIndicator className="absolute right-2.5">
                    <CheckIcon className="size-4" aria-hidden />
                  </Radix.ItemIndicator>
                </Radix.Item>
              ))}
            </Radix.Group>
          </Radix.Viewport>
        </Radix.Content>
      </Radix.Portal>
    </Radix.Root>
  );
}
