import { Loader2Icon, PencilIcon, PlayIcon, RotateCcwIcon, XIcon } from 'lucide-react';
import { Dialog } from 'radix-ui';
import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { overlayClass } from '@/components/ui/dialog';
import { thumbnailUrl } from '@/lib/api';
import type { Video } from '@/lib/types';
import { clock, cn, shortDate } from '@/lib/utils';
import type { Version } from '@/lib/versions';

const time = (timestamp: number) =>
  new Date(timestamp * 1000).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });

/** "Scene 2 changed · 3 kept", or null for a version that was made from nothing. */
function sceneChanges(video: Video): string | null {
  const named = (kind: 'changed' | 'new') => {
    const numbers = video.scenes.flatMap((s, i) => (s.change === kind ? [i + 1] : []));
    if (numbers.length === 0) return [];
    return [`${numbers.length === 1 ? 'Scene' : 'Scenes'} ${numbers.join(', ')} ${kind}`];
  };
  const kept = video.scenes.filter((s) => s.change === 'kept').length;
  const parts = [...named('changed'), ...named('new'), ...(kept > 0 ? [`${kept} kept`] : [])];
  return parts.length > 0 ? parts.join(' · ') : null;
}

function Entry({
  version: { video, number, asked },
  current,
  shown,
  onShow,
  onRestore,
}: {
  version: Version;
  current: boolean;
  shown: boolean;
  onShow: () => void;
  onRestore: () => Promise<void>;
}) {
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scenes = sceneChanges(video);

  const restore = async () => {
    setWorking(true);
    setError(null);
    try {
      await onRestore();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setWorking(false);
    }
  };

  return (
    <li className={cn('grid gap-3 rounded-panel border p-3', shown ? 'border-line-strong bg-raised/60' : 'border-line')}>
      <div className="flex gap-3">
        <img
          alt=""
          className="aspect-video w-28 shrink-0 self-start rounded-control bg-raised object-cover"
          loading="lazy"
          src={thumbnailUrl(video.id)}
        />
        <div className="min-w-0 flex-1">
          <h3 className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] leading-5 font-medium">
            Version {number}
            {current ? (
              <span className="rounded-full border border-line-strong px-2 text-[11px] leading-[18px] text-ink">Current</span>
            ) : null}
          </h3>
          <p className="text-xs leading-5 text-ink-faint">
            {shortDate(video.finished_at ?? video.created_at)}, {time(video.finished_at ?? video.created_at)}
            {video.duration ? ` · ${clock(video.duration)}` : ''}
          </p>
        </div>
      </div>
      <div className="grid gap-1 text-[13px] leading-5">
        <p className="wrap-anywhere">
          {video.summary ?? (video.change ? 'Made again from the beginning' : 'First version')}
        </p>
        {scenes ? <p className="text-ink-soft">{scenes}</p> : null}
        {asked ? (
          <p className="line-clamp-3 text-ink-faint wrap-anywhere" title={asked}>
            You asked: {asked}
          </p>
        ) : null}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button aria-label={`Watch version ${number}`} disabled={shown} onClick={onShow} size="sm">
          <PlayIcon aria-hidden />
          {shown ? 'Showing' : 'Watch'}
        </Button>
        {current ? null : (
          <Button
            aria-label={`Restore version ${number}`}
            disabled={working}
            onClick={() => void restore()}
            size="sm"
            variant="ghost"
          >
            {working ? <Loader2Icon className="animate-spin" aria-hidden /> : <RotateCcwIcon aria-hidden />}
            Restore
          </Button>
        )}
      </div>
      {error ? (
        <p className="text-xs text-bad" role="alert">
          {error}
        </p>
      ) : null}
    </li>
  );
}

/** Every version of one lesson, newest first. */
export function HistoryPanel({
  open,
  onOpenChange,
  versions,
  currentId,
  shownId,
  onShow,
  onRestore,
  onChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  versions: Version[];
  currentId: string | null;
  shownId: string;
  onShow: (videoId: string) => void;
  onRestore: (videoId: string) => Promise<void>;
  /** Starts describing a change in the chat. */
  onChange: () => void;
}) {
  return (
    <Dialog.Root onOpenChange={onOpenChange} open={open}>
      <Dialog.Portal>
        <Dialog.Overlay className={overlayClass} />
        <Dialog.Content
          className="fixed inset-y-0 right-0 z-50 flex w-full max-w-[400px] flex-col border-l border-line-strong bg-panel outline-none"
          onCloseAutoFocus={(e) => e.preventDefault()}
        >
          <div className="flex items-start justify-between gap-3 border-b border-line p-4">
            <div>
              <Dialog.Title className="text-base font-semibold">History</Dialog.Title>
              <Dialog.Description className="mt-1 text-[13px] leading-5 text-ink-soft">
                Every change makes a new version. Older ones are kept, and you can go back to any of them.
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <Button aria-label="Close history" size="icon-sm" variant="ghost">
                <XIcon aria-hidden />
              </Button>
            </Dialog.Close>
          </div>
          <ol className="grid min-h-0 flex-1 content-start gap-3 overflow-y-auto overscroll-contain p-4">
            {versions.toReversed().map((v) => (
              <Entry
                current={v.video.id === currentId}
                key={v.video.id}
                onRestore={() => onRestore(v.video.id)}
                onShow={() => onShow(v.video.id)}
                shown={v.video.id === shownId}
                version={v}
              />
            ))}
          </ol>
          <div className="grid gap-2 border-t border-line p-4">
            <Button onClick={onChange} variant="primary">
              <PencilIcon aria-hidden />
              Change this video
            </Button>
            <p className="text-center text-xs leading-5 text-ink-faint">
              Say in the chat what should be different, such as “make the Sun red in scene 2”.
            </p>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
