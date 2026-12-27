import { useCallback, useEffect, useRef, useState } from 'react';

import { api } from '@/lib/api';
import type { ChatSummary } from '@/lib/types';

const REFRESH_MS = 4000;

/** All chats, newest first; kept fresh while one is busy and when the tab gets focus again. */
export function useChats() {
  const [chats, setChats] = useState<ChatSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const request = ++latest.current;
    try {
      const next = await api.chats();
      if (request !== latest.current) return; // a newer request or a local change won
      setChats(next);
      setError(null);
    } catch (e) {
      if (request === latest.current) setError((e as Error).message);
    }
  }, []);

  /** Applies a change the server has already confirmed. */
  const update = useCallback((change: (chats: ChatSummary[]) => ChatSummary[]) => {
    latest.current++;
    setChats((current) => (current ? change(current) : current));
  }, []);

  useEffect(() => {
    void reload();
    const onFocus = () => void reload();
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, [reload]);

  const busy = chats?.some((c) => c.busy) ?? false;
  useEffect(() => {
    if (!busy) return;
    const timer = setInterval(() => void reload(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [busy, reload]);

  return { chats, error, reload, update };
}
