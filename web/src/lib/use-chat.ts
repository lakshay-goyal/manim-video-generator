import { useCallback, useEffect, useRef, useState } from 'react';

import { api, ApiError, subscribe } from './api';
import type { Chat, Message, Options } from './types';
import { isChatBusy } from './utils';

// A proxy can keep the event stream open after the server behind it is gone. These are how long to
// wait for an event before asking the server: while it works, and after it accepted a request.
const SILENCE_MS = 20_000;
const REPLY_MS = 2_000;

const isHidden = () => document.visibilityState === 'hidden';

function withMessage(chat: Chat, message: Message): Chat {
  const known = chat.messages.some((m) => m.id === message.id);
  return {
    ...chat,
    messages: known
      ? chat.messages.map((m) => (m.id === message.id ? message : m))
      : [...chat.messages, message],
  };
}

/**
 * One chat, kept up to date by the server. Use it in a component with `key={id}`, so that a
 * different chat starts from nothing.
 */
export function useChat(id: string) {
  const [chat, setChat] = useState<Chat | null>(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState<string | null>(null); // why there is no connection
  const reconnect = useRef<() => void>(() => {});
  const pause = useRef<() => void>(() => {});
  const paused = useRef(false);
  const lastEvent = useRef(0);

  useEffect(() => {
    let closed = false;
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let unsubscribe = () => {};

    // EventSource gives up for good on an HTTP error, such as a proxy whose server is restarting,
    // so every reconnect goes through here. The first request also tells a missing chat apart.
    async function connect() {
      clearTimeout(timer);
      unsubscribe();
      let loaded: Chat;
      try {
        loaded = await api.chat(id);
        if (closed) return;
        setChat(loaded);
      } catch (e) {
        if (closed) return;
        if (e instanceof ApiError && e.status === 404) setMissing(true);
        else lost((e as Error).message);
        return;
      }
      unsubscribe();
      paused.current = isHidden() && !isChatBusy(loaded);
      if (paused.current) {
        setError(null);
        return;
      }
      unsubscribe = subscribe(id, {
        chat: (c) => {
          lastEvent.current = Date.now();
          if (!closed) setChat(c);
        },
        message: (m) => {
          lastEvent.current = Date.now();
          if (!closed) setChat((c) => c && withMessage(c, m));
        },
        state: (live) => {
          if (closed) return;
          if (live) {
            attempts = 0;
            setError(null);
          } else {
            lost('Lost the connection to the server.');
          }
        },
      });
    }

    function lost(reason: string) {
      unsubscribe();
      setError(reason);
      clearTimeout(timer);
      timer = setTimeout(() => void connect(), Math.min(1000 * 2 ** attempts++, 10_000));
    }

    reconnect.current = () => void connect();
    pause.current = () => {
      paused.current = true;
      clearTimeout(timer);
      unsubscribe();
    };
    void connect();
    return () => {
      closed = true;
      reconnect.current = () => {};
      pause.current = () => {};
      clearTimeout(timer);
      unsubscribe();
    };
  }, [id]);

  const busy = chat !== null && isChatBusy(chat);

  // Browsers allow about six connections to one server, shared by all tabs. A hidden tab with
  // nothing going on gives its stream back, and catches up when it is looked at again.
  const loaded = chat !== null;
  useEffect(() => {
    if (!loaded || busy) return;
    const update = () => {
      if (isHidden()) pause.current();
      else if (paused.current) reconnect.current();
    };
    update();
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, [loaded, busy]);

  useEffect(() => {
    if (!busy || error) return;
    const since = Date.now();
    const timer = setInterval(() => {
      if (Date.now() - Math.max(since, lastEvent.current) < SILENCE_MS) return;
      lastEvent.current = Date.now();
      reconnect.current();
    }, 5_000);
    return () => clearInterval(timer);
  }, [busy, error]);

  // The answers of these requests are not used: the event stream delivers the same change, and an
  // answer that arrives after newer events would undo them.
  const act = useCallback(async (request: Promise<unknown>) => {
    const asked = Date.now();
    try {
      await request;
    } catch (e) {
      if (!(e instanceof ApiError) || e.status === 0 || e.status >= 500) reconnect.current();
      throw e;
    }
    setTimeout(() => lastEvent.current < asked && reconnect.current(), REPLY_MS);
  }, []);
  const send = useCallback(
    (text: string, options: Options, videoId: string | null) =>
      act(api.send(id, text, options, videoId)),
    [act, id],
  );
  const choose = useCallback((videoId: string) => act(api.choose(id, videoId)), [act, id]);
  const retry = useCallback(() => act(api.retry(id)), [act, id]);
  const cancel = useCallback(() => act(api.cancel(id)), [act, id]);
  const rename = useCallback(
    async (title: string) => {
      const saved = await api.rename(id, title);
      setChat((c) => c && { ...c, title: saved.title });
    },
    [id],
  );

  return { chat, missing, error, reconnect: () => reconnect.current(), send, choose, retry, cancel, rename };
}
