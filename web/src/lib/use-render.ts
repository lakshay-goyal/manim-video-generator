import { useCallback, useEffect, useState } from 'react';

import { api, ApiError } from './api';
import type { RenderState, Video } from './types';

const ASK_MS = 1_000;
const OFFLINE_MS = 3_000;

/**
 * Has a finished video rendered on the server, and follows it until it can be watched. `render` is
 * null while the video is not finished and until the server answers.
 */
export function useRender(video: Video): { render: RenderState | null; renderAgain: () => void } {
  const [render, setRender] = useState<RenderState | null>(null);
  const [attempt, setAttempt] = useState(0);
  const done = video.status === 'done';

  useEffect(() => {
    if (!done) return;
    let stale = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const ask = async () => {
      let pause = ASK_MS;
      try {
        const state = await api.render(video.id);
        if (stale) return;
        setRender(state);
        if (state.status === 'ready' || state.status === 'failed') return;
      } catch (e) {
        if (stale) return;
        const { message, status } = e as ApiError;
        if (status > 0 && status < 500) {
          setRender({ status: 'failed', scenes_ready: 0, error: message });
          return;
        }
        pause = OFFLINE_MS; // the page tells that there is no connection
      }
      timer = setTimeout(() => void ask(), pause);
    };
    void ask();
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [video.id, done, attempt]);

  const renderAgain = useCallback(() => {
    setRender(null);
    setAttempt((n) => n + 1);
  }, []);
  return { render, renderAgain };
}
