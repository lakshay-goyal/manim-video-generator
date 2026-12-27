import { useEffect, useState } from 'react';

import type { Video } from '@/lib/types';

/** Seconds spent on a video so far, counting up while it is being made. */
export function useElapsed(video: Video): number {
  const running = video.status === 'running' || video.status === 'queued';
  const [now, setNow] = useState(() => Date.now() / 1000);

  useEffect(() => {
    if (!running) return;
    const tick = () => setNow(Date.now() / 1000);
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [running]);

  if (!video.started_at) return 0;
  return Math.max(0, (video.finished_at ?? now) - video.started_at);
}
