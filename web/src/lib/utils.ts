import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

import type { Chat, Message } from './types';

export const cn = (...inputs: ClassValue[]) => twMerge(clsx(inputs));

/** 75 -> "1:15" */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

export function shortDate(timestamp: number): string {
  const date = new Date(timestamp * 1000);
  const sameYear = date.getFullYear() === new Date().getFullYear();
  return date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: sameYear ? undefined : 'numeric',
  });
}

export const isBusy = (message: Message) =>
  message.status === 'streaming' ||
  message.video?.status === 'queued' ||
  message.video?.status === 'running';

export const isChatBusy = (chat: Chat) => chat.messages.some(isBusy);
