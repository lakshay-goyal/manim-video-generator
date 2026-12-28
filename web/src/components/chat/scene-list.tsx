import { CheckIcon, CircleDashedIcon, CircleIcon, Loader2Icon, TextIcon } from 'lucide-react';

import type { Scene, Video } from '@/lib/types';
import { cn } from '@/lib/utils';

export const isMaking = (video: Video) => video.status === 'queued' || video.status === 'running';
export const isReady = (scene: Scene) => scene.state === 'done' || scene.state === 'simplified';

export const SIMPLIFIED_NOTE = 'Plain text layout, because the animation could not be made';

function SceneIcon({ scene, making }: { scene: Scene; making: boolean }) {
  const className = 'size-3.5 shrink-0';
  if (scene.state === 'done') return <CheckIcon className={cn(className, 'text-ok')} aria-label="Ready" />;
  if (scene.state === 'simplified')
    return <TextIcon className={cn(className, 'text-warn')} aria-label="Ready, simplified" />;
  if (!making)
    return <CircleDashedIcon className={cn(className, 'text-ink-faint')} aria-label="Not finished" />;
  if (scene.state === 'working' || (scene.state === 'draft' && scene.writing))
    return <Loader2Icon className={cn(className, 'animate-spin text-ink')} aria-label="In progress" />;
  return <CircleIcon className={cn(className, 'text-line-strong')} aria-label="Waiting" />;
}

/** Scenes with the state of each, and what its agent is doing now. */
export function SceneList({ video, className }: { video: Video; className?: string }) {
  const making = isMaking(video);
  return (
    <ol className={cn('grid', className)}>
      {video.scenes.map((scene, i) => {
        if (!scene.title) return null; // a draft whose title is not written yet
        const detail =
          scene.state === 'simplified'
            ? SIMPLIFIED_NOTE
            : scene.state === 'working' && making
              ? scene.detail
              : scene.change
                ? { kept: 'Not changed', changed: 'Changed', new: 'New scene' }[scene.change]
                : null;
        return (
          <li className="flex gap-2.5 px-3 py-2" key={i}>
            <span className="flex h-5 items-center">
              <SceneIcon making={making} scene={scene} />
            </span>
            <div className="min-w-0 flex-1">
              <p
                className={cn(
                  'text-[13px] leading-5 break-words',
                  scene.state === 'waiting' || scene.state === 'draft' ? 'text-ink-soft' : 'text-ink',
                )}
              >
                {scene.title}
              </p>
              {detail ? (
                <p className="truncate text-xs leading-5 text-ink-faint" title={detail}>
                  {detail}
                </p>
              ) : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
