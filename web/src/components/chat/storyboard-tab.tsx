import { Caret } from '@/components/ui/caret';
import { Thoughts } from '@/components/ui/thoughts';
import type { Scene, Video } from '@/lib/types';
import { useTyped } from '@/lib/use-typed';
import { clock, cn } from '@/lib/utils';

import { isMaking } from './scene-list';

const shimmerClass =
  'animate-shimmer rounded bg-[linear-gradient(90deg,var(--color-raised)_30%,var(--color-line-strong)_50%,var(--color-raised)_70%)] bg-[length:200%_100%]';

function Typed({ text, caret }: { text: string; caret: boolean }) {
  const shown = useTyped(text);
  return (
    <>
      {shown}
      {caret ? <Caret /> : null}
    </>
  );
}

/** Stands in for a scene until there is something of it to read. */
export function StoryboardSkeleton({ text, thought }: { text: string; thought: string }) {
  return (
    <div className="px-4 py-6 sm:px-6">
      <p className="text-sm text-ink-soft" role="status">
        {text}
      </p>
      <Thoughts className="mt-2 max-w-[68ch]" text={thought} />
      <div aria-hidden className="mt-5 grid max-w-[68ch] gap-3 sm:ml-[4.75rem]">
        {['w-2/5 h-4', 'w-3/5 h-3', 'w-full h-3 mt-2', 'w-11/12 h-3', 'w-4/5 h-3'].map((size) => (
          <div className={cn(shimmerClass, size)} key={size} />
        ))}
      </div>
    </div>
  );
}

function SceneText({ scene, writing }: { scene: Scene; writing: boolean }) {
  const last = scene.beats.length - 1;
  return (
    <div className="max-w-[68ch] min-w-0">
      <h3 className="text-[15px] leading-6 font-semibold">
        <Typed caret={writing && !scene.goal} text={scene.title} />
      </h3>
      <p className="mt-0.5 text-sm leading-6 text-ink-faint">
        <Typed caret={false} text={scene.goal} />
      </p>
      <div className="mt-3 grid gap-3 text-sm leading-6 text-ink-soft">
        {scene.beats.map((beat, j) => (
          <p key={j}>
            <Typed caret={writing && j === last} text={beat.narration} />
          </p>
        ))}
        {/* The picture is described before the narration, and only the animator needs to read that. */}
        {writing && scene.goal && last < 0 ? (
          <div className="grid gap-2" role="status">
            <span className="text-[13px] text-ink-faint">Designing the picture</span>
            <div aria-hidden className={cn(shimmerClass, 'h-3 w-4/5')} />
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function StoryboardTab({
  video,
  thought = '',
  onSeek,
}: {
  video: Video;
  /** What the model is thinking about the plan. */
  thought?: string;
  /** Given once there is a video to seek in. */
  onSeek?: (seconds: number) => void;
}) {
  const making = isMaking(video);
  return (
    <>
      {thought ? (
        <div className="sticky top-0 z-10 animate-arrive border-b border-line bg-panel px-4 py-3 sm:px-6">
          <p className="text-[13px] font-medium text-ink-soft">{video.stage}</p>
          <Thoughts className="mt-1 max-w-[80ch]" text={thought} />
        </div>
      ) : null}
      <ol className="grid px-4 sm:px-6">
        {video.scenes.map((scene, i) => {
          const at = clock(Math.floor(scene.start));
          return (
            <li
              className={cn(
                'grid gap-x-5 gap-y-2 border-line py-6 not-last:border-b sm:grid-cols-[3.5rem_minmax(0,1fr)]',
                making && 'animate-arrive',
              )}
              key={i}
            >
              <div className="font-mono text-xs leading-6 text-ink-faint tabular-nums">
                {onSeek ? (
                  <button
                    aria-label={`Play from ${at}, ${scene.title}`}
                    className="rounded-control underline decoration-line-strong underline-offset-4 hover:text-ink hover:decoration-current"
                    onClick={() => onSeek(scene.start)}
                    type="button"
                  >
                    {at}
                  </button>
                ) : (
                  <span title="Estimated start">~{at}</span>
                )}
              </div>
              <SceneText scene={scene} writing={making && scene.state === 'draft' && scene.writing} />
            </li>
          );
        })}
      </ol>
    </>
  );
}
