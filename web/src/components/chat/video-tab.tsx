import { ChevronRightIcon } from 'lucide-react';
import { useRef, useState, type Ref } from 'react';

import { captionsUrl, thumbnailUrl, videoUrl } from '@/lib/api';
import type { Video } from '@/lib/types';
import { clock, cn } from '@/lib/utils';

import { Problem } from './message';
import { isMaking, isReady, SceneList, SIMPLIFIED_NOTE } from './scene-list';
import { useElapsed } from './use-elapsed';

/** The picture area. Its size is the same before and after the video exists. */
const frameClass =
  'relative mx-auto flex aspect-video w-full max-w-[calc((100svh-19rem)*16/9)] min-w-[min(100%,20rem)] items-center justify-center overflow-hidden rounded-panel border border-line bg-canvas';

function Heading({ video }: { video: Video }) {
  return (
    <div>
      {video.title ? (
        <h2 className="text-lg font-semibold tracking-tight text-balance wrap-anywhere">{video.title}</h2>
      ) : (
        <p className="max-w-prose text-sm leading-6 text-ink-soft wrap-anywhere">
          {video.change ?? video.topic}
        </p>
      )}
      {video.objectives.length > 0 ? (
        <>
          <h3 className="mt-3 text-[13px] font-medium text-ink-soft">What you will learn</h3>
          <ul className="mt-1.5 grid max-w-[70ch] list-disc gap-1 pl-4 text-sm leading-6 text-ink-soft marker:text-ink-faint">
            {video.objectives.map((o) => (
              <li key={o}>{o}</li>
            ))}
          </ul>
        </>
      ) : null}
    </div>
  );
}

function Making({ video }: { video: Video }) {
  const elapsed = useElapsed(video);
  const total = video.scenes.length;
  const ready = video.scenes.filter(isReady).length;
  return (
    <div className="grid w-full max-w-sm gap-4 px-5 text-center">
      <div>
        <p className="text-[15px] font-medium">{video.stage}</p>
        <p className="mt-1 text-[13px] text-ink-faint tabular-nums">
          {total > 0 ? `${ready} of ${total} scenes ready · ` : ''}
          {video.started_at ? clock(elapsed) : 'Starts when the video before it is finished'}
        </p>
      </div>
      <div
        aria-label="Scenes ready"
        aria-valuemax={total || undefined}
        aria-valuemin={0}
        aria-valuenow={total > 0 ? ready : undefined}
        className="h-1 overflow-hidden rounded-full bg-hover"
        role="progressbar"
      >
        {total > 0 && ready > 0 ? (
          <div
            className="h-full rounded-full bg-ink transition-[width] duration-500"
            style={{ width: `${(ready / total) * 100}%` }}
          />
        ) : (
          <div className="h-full animate-shimmer bg-[linear-gradient(90deg,transparent_30%,var(--color-ink-faint)_50%,transparent_70%)] bg-[length:200%_100%]" />
        )}
      </div>
      <p className="hidden text-xs leading-5 text-ink-faint sm:block">
        This takes several minutes. You can leave this page; the video will be here when you return.
      </p>
    </div>
  );
}

function ActivityLog({ lines }: { lines: string[] }) {
  if (lines.length === 0) return null;
  return (
    <details className="group">
      <summary className="flex w-fit cursor-pointer list-none items-center gap-1.5 rounded-control text-[13px] font-medium text-ink-soft hover:text-ink [&::-webkit-details-marker]:hidden">
        <ChevronRightIcon className="size-3.5 transition-transform group-open:rotate-90" aria-hidden />
        Activity log
      </summary>
      <pre className="mt-2 max-h-64 overflow-auto rounded-panel border border-line bg-canvas p-3 font-mono text-xs leading-5 whitespace-pre-wrap text-ink-soft">
        {lines.join('\n')}
      </pre>
    </details>
  );
}

function Player({
  video,
  playerRef,
}: {
  video: Video;
  playerRef: Ref<HTMLVideoElement>;
}) {
  const own = useRef<HTMLVideoElement | null>(null);
  const [scene, setScene] = useState(0);
  const [error, setError] = useState(false);
  const position = useRef(0);

  // The address the player was sent to is only valid for some time. Loading asks for a new one.
  const loadAgain = () => {
    const el = own.current;
    if (!el) return;
    const at = position.current;
    const playing = !el.paused;
    setError(false);
    el.addEventListener(
      'loadedmetadata',
      () => {
        el.currentTime = at;
        if (playing) void el.play().catch(() => {});
      },
      { once: true },
    );
    el.load();
  };

  // Attributes stay the same between updates, so the video goes on playing.
  return (
    <>
      <div className={frameClass}>
        <video
          aria-label={video.title ?? video.topic}
          className="size-full"
          controls
          onError={() => setError(true)}
          onSeeking={(e) => (position.current = e.currentTarget.currentTime)}
          onTimeUpdate={(e) => {
            position.current = e.currentTarget.currentTime;
            const t = position.current + 0.05;
            setScene(Math.max(0, video.scenes.findLastIndex((s) => s.start <= t)));
          }}
          playsInline
          poster={thumbnailUrl(video.id)}
          preload="metadata"
          ref={(el) => {
            own.current = el;
            if (typeof playerRef === 'function') playerRef(el);
            else if (playerRef) playerRef.current = el;
          }}
          src={videoUrl(video.id)}
        >
          <track default kind="captions" label="English" src={captionsUrl(video.id)} srcLang="en" />
        </video>
        {error ? (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-canvas px-5 text-center">
            <p className="text-sm text-ink-soft">The video could not be loaded.</p>
            <button
              className="h-8 rounded-control border border-line px-3 text-[13px] font-medium hover:bg-raised"
              onClick={loadAgain}
              type="button"
            >
              Load again
            </button>
          </div>
        ) : null}
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,18rem)]">
        <Heading video={video} />
        <nav aria-label="Scenes">
          <h3 className="px-2.5 text-[13px] font-medium text-ink-soft">Scenes</h3>
          <ol className="mt-1.5 grid gap-0.5">
            {video.scenes.map((s, i) => (
              <li key={i}>
                <button
                  aria-current={i === scene ? 'true' : undefined}
                  className={cn(
                    'flex w-full items-baseline gap-3 rounded-control px-2.5 py-1.5 text-left text-[13px] leading-5 transition-colors hover:bg-raised hover:text-ink',
                    i === scene ? 'bg-raised text-ink' : 'text-ink-soft',
                  )}
                  onClick={() => {
                    const el = own.current;
                    if (!el) return;
                    el.currentTime = s.start;
                    void el.play().catch(() => {});
                  }}
                  type="button"
                >
                  <span className="w-8 shrink-0 font-mono text-xs text-ink-faint tabular-nums">
                    {clock(Math.floor(s.start))}
                  </span>
                  <span className="min-w-0">
                    {s.title}
                    {s.state === 'simplified' ? (
                      <span className="block text-xs text-ink-faint">{SIMPLIFIED_NOTE}</span>
                    ) : null}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </nav>
      </div>
    </>
  );
}

export function VideoTab({
  video,
  playerRef,
  onRetry,
}: {
  video: Video;
  playerRef: Ref<HTMLVideoElement>;
  onRetry?: () => Promise<void>;
}) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5 p-3 sm:p-5">
      {video.status === 'done' ? (
        <Player playerRef={playerRef} video={video} />
      ) : (
        <>
          <div className={frameClass}>
            {isMaking(video) ? (
              <Making video={video} />
            ) : (
              <div className="w-full max-w-md px-4">
                <Problem
                  framed={false}
                  onRetry={onRetry}
                  text={video.status === 'failed' ? (video.error ?? 'Something went wrong.') : null}
                  title={video.status === 'failed' ? 'The video could not be made' : 'Stopped'}
                />
              </div>
            )}
          </div>
          <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,18rem)]">
            <Heading video={video} />
            {video.scenes.length > 0 ? (
              <div>
                <h3 className="px-3 text-[13px] font-medium text-ink-soft">Scenes</h3>
                <SceneList className="mt-1" video={video} />
              </div>
            ) : null}
          </div>
        </>
      )}
      <ActivityLog lines={video.log} />
    </div>
  );
}
