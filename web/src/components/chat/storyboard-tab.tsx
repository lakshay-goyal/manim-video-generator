import type { Video } from '@/lib/types';
import { clock } from '@/lib/utils';

export function StoryboardTab({
  video,
  onSeek,
}: {
  video: Video;
  /** Given once there is a video to seek in. */
  onSeek?: (seconds: number) => void;
}) {
  return (
    <ol className="grid px-4 sm:px-6">
      {video.scenes.map((scene, i) => {
        const at = clock(Math.floor(scene.start));
        return (
          <li
            className="grid gap-x-5 gap-y-2 border-line py-6 not-last:border-b sm:grid-cols-[3.5rem_minmax(0,1fr)]"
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
            <div className="max-w-[68ch]">
              <h3 className="text-[15px] leading-6 font-semibold">{scene.title}</h3>
              <p className="mt-0.5 text-sm leading-6 text-ink-faint">{scene.goal}</p>
              <div className="mt-3 grid gap-3 text-sm leading-6 text-ink-soft">
                {scene.beats.map((beat, j) => (
                  <p key={j}>{beat.narration}</p>
                ))}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
