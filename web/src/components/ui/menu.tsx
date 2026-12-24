import { DropdownMenu } from 'radix-ui';
import type { ReactElement, ReactNode } from 'react';

import { cn } from '@/lib/utils';

export type MenuItem = { label: string; icon?: ReactNode; onSelect: () => void; danger?: boolean };

export function Menu({ trigger, items }: { trigger: ReactElement; items: MenuItem[] }) {
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>{trigger}</DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          className="z-50 min-w-44 rounded-panel border border-line-strong bg-raised p-1 shadow-xl shadow-black/60"
          collisionPadding={12}
          sideOffset={6}
        >
          {items.map((item) => (
            <DropdownMenu.Item
              className={cn(
                'flex h-9 cursor-pointer items-center gap-2.5 rounded-control px-2.5 text-sm outline-none select-none data-[highlighted]:bg-hover [&_svg]:size-4 [&_svg]:shrink-0',
                item.danger ? 'text-bad' : 'text-ink-soft data-[highlighted]:text-ink',
              )}
              key={item.label}
              onSelect={item.onSelect}
            >
              {item.icon}
              {item.label}
            </DropdownMenu.Item>
          ))}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
