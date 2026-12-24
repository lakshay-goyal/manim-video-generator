import type { ButtonHTMLAttributes } from 'react';

import { cn } from '@/lib/utils';

const variants = {
  primary: 'bg-ink text-canvas hover:bg-white/85 disabled:bg-hover disabled:text-ink-faint',
  secondary: 'border border-line bg-panel text-ink hover:border-line-strong hover:bg-raised disabled:text-ink-faint',
  ghost: 'text-ink-soft hover:bg-hover hover:text-ink disabled:text-ink-faint',
};
const sizes = {
  md: 'h-9 px-3.5 text-sm',
  sm: 'h-8 px-2.5 text-[13px]',
  icon: 'size-9',
  'icon-sm': 'size-8',
};

export function buttonClass(
  variant: keyof typeof variants = 'secondary',
  size: keyof typeof sizes = 'md',
  className?: string,
) {
  return cn(
    'inline-flex shrink-0 items-center justify-center gap-1.5 rounded-control font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed [&_svg]:size-4 [&_svg]:shrink-0',
    variants[variant],
    sizes[size],
    className,
  );
}

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: keyof typeof variants;
  size?: keyof typeof sizes;
};

/** For a link that looks like a button, put `buttonClass()` on the link. */
export function Button({ variant, size, className, type = 'button', ...props }: Props) {
  return <button className={buttonClass(variant, size, className)} type={type} {...props} />;
}
