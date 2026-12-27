import {
  CheckIcon,
  ChevronDownIcon,
  CircleSlashIcon,
  Loader2Icon,
  PlayIcon,
  RotateCcwIcon,
  TriangleAlertIcon,
} from 'lucide-react';
import { memo, useId, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

import { Button } from '@/components/ui/button';
import { thumbnailUrl } from '@/lib/api';
import type { Message, Video } from '@/lib/types';
import { clock, cn } from '@/lib/utils';

import { isMaking, isReady, SceneList } from './scene-list';
import { useElapsed } from './use-elapsed';

export function UserMessage({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[88%] rounded-panel rounded-br-sm bg-raised px-3.5 py-2 text-sm leading-6 break-words whitespace-pre-wrap">
        <span className="sr-only">You: </span>
        {text}
      </p>
    </div>
  );
}

const Markdown = memo(function Markdown({ text }: { text: string }) {
  return (
    <div className="prose-chat text-sm leading-6 break-words">
      <ReactMarkdown
        components={{
          a: ({ node: _, ...props }) => <a {...props} rel="noreferrer noopener" target="_blank" />,
          // A picture from anywhere on the web would tell its host that the chat was opened.
          img: ({ alt }) => <span>{alt}</span>,
        }}
        remarkPlugins={[remarkGfm]}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
});

function RetryButton({
  onRetry,
  variant = 'secondary',
}: {
  onRetry: () => Promise<void>;
  variant?: 'secondary' | 'ghost';
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const retry = async () => {
    setBusy(true);
    setError(null);
    try {
      await onRetry();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div>
      <Button disabled={busy} onClick={() => void retry()} size="sm" variant={variant}>
        <RotateCcwIcon aria-hidden />
        Try again
      </Button>
      {error ? (
        <p className="mt-2 text-xs text-bad" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export function Problem({
  title,
  text,
  onRetry,
  framed = true,
}: {
  title: string;
  text?: string | null;
  onRetry?: () => Promise<void>;
  /** False inside something that already has a border; the content is then centred. */
  framed?: boolean;
}) {
  const stopped = !text;
  const Icon = stopped ? CircleSlashIcon : TriangleAlertIcon;
  const icon = (
    <Icon className={cn('size-4 shrink-0', stopped ? 'text-ink-faint' : 'text-bad')} aria-hidden />
  );
  if (!framed) {
    return (
      <div className="grid justify-items-center gap-3 text-center">
        {icon}
        <div className="max-w-md min-w-0">
          <p className="text-[15px] font-medium">{title}</p>
          {text ? (
            <p className="mt-1 text-[13px] leading-5 break-words text-ink-soft">{text}</p>
          ) : null}
        </div>
        {onRetry ? <RetryButton onRetry={onRetry} /> : null}
      </div>
    );
  }
  return (
    <div
      className={cn(
        'rounded-panel border border-line bg-raised/50 p-3',
        stopped ? 'flex flex-wrap items-center justify-between gap-2' : 'grid gap-3',
      )}
    >
      <div className="flex gap-2.5">
        <span className="flex h-5 items-center">{icon}</span>
        <div className="min-w-0 text-[13px] leading-5">
          <p className="font-medium">{title}</p>
          {text ? <p className="mt-0.5 break-words text-ink-soft">{text}</p> : null}
        </div>
      </div>
      {onRetry ? <RetryButton onRetry={onRetry} /> : null}
    </div>
  );
}

function VideoActivity({ video }: { video: Video }) {
  const making = isMaking(video);
  const elapsed = useElapsed(video);
  // Null until the user toggles it: open while the video is being made, folded away after.
  const [userOpen, setUserOpen] = useState<boolean | null>(null);
  const open = (userOpen ?? making) && video.scenes.length > 0;
  const listId = useId();
  const ready = video.scenes.filter(isReady).length;

  const label = making
    ? video.stage
    : video.status === 'done'
      ? (video.summary ?? `Made ${video.scenes.length} ${video.scenes.length === 1 ? 'scene' : 'scenes'}`)
      : `${ready} of ${video.scenes.length} scenes finished`;

  return (
    <div className="overflow-hidden rounded-panel border border-line">
      <button
        aria-controls={listId}
        aria-expanded={open}
        className="flex w-full items-center gap-2.5 px-3 py-2.5 text-left text-[13px] transition-colors enabled:hover:bg-raised"
        disabled={video.scenes.length === 0}
        onClick={() => setUserOpen(!open)}
        type="button"
      >
        {making ? (
          <Loader2Icon className="size-3.5 shrink-0 animate-spin" aria-hidden />
        ) : video.status === 'done' ? (
          <CheckIcon className="size-3.5 shrink-0 text-ok" aria-hidden />
        ) : (
          <CircleSlashIcon className="size-3.5 shrink-0 text-ink-faint" aria-hidden />
        )}
        <span className="line-clamp-2 min-w-0 flex-1 font-medium">{label}</span>
        {video.started_at ? (
          <span className="shrink-0 font-mono text-xs text-ink-faint tabular-nums">{clock(elapsed)}</span>
        ) : null}
        {video.scenes.length > 0 ? (
          <ChevronDownIcon
            className={cn('size-3.5 shrink-0 text-ink-faint transition-transform', open && 'rotate-180')}
            aria-hidden
          />
        ) : null}
      </button>
      <div hidden={!open} id={listId}>
        <SceneList className="border-t border-line py-1" video={video} />
      </div>
    </div>
  );
}

function VideoResult({
  video,
  version,
  selected,
  onSelect,
}: {
  video: Video;
  version?: number;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      aria-pressed={selected}
      className={cn(
        'group flex w-full items-center gap-3 rounded-panel border p-2 text-left transition-colors hover:bg-raised',
        selected ? 'border-line-strong bg-raised/60' : 'border-line',
      )}
      onClick={onSelect}
      type="button"
    >
      <span className="relative aspect-video w-28 shrink-0 overflow-hidden rounded-control bg-raised">
        <img
          alt=""
          className="size-full object-cover"
          loading="lazy"
          onError={(e) => (e.currentTarget.hidden = true)}
          src={thumbnailUrl(video.id)}
        />
        <span className="absolute inset-0 flex items-center justify-center bg-black/30 transition-colors group-hover:bg-black/10">
          <span className="flex size-7 items-center justify-center rounded-full bg-ink text-canvas">
            <PlayIcon className="size-3.5 translate-x-px fill-current" aria-hidden />
          </span>
        </span>
      </span>
      <span className="min-w-0 flex-1">
        <span className="line-clamp-2 text-[13px] leading-5 font-medium">{video.title ?? video.topic}</span>
        <span className="mt-0.5 block text-xs text-ink-faint">
          {version ? `Version ${version} · ` : ''}
          {video.duration ? clock(video.duration) : 'Video'}
          {selected ? ' · Showing' : ''}
        </span>
      </span>
    </button>
  );
}

export const AssistantMessage = memo(function AssistantMessage({
  message,
  selected,
  version,
  onSelect,
  onRetry,
}: {
  message: Message;
  /** Given when the lesson has more than one version. */
  version?: number;
  selected: boolean;
  onSelect: (videoId: string) => void;
  /** Given when the server can answer again: for the last message, without a finished video. */
  onRetry?: () => Promise<void>;
}) {
  const { video } = message;
  return (
    <div className="grid gap-3">
      <span className="sr-only">Tutor:</span>
      {message.text.trim() ? <Markdown text={message.text} /> : null}
      {message.status === 'streaming' && !message.text.trim() ? (
        <p className="flex items-center gap-2 text-sm text-ink-soft">
          <Loader2Icon className="size-3.5 animate-spin" aria-hidden />
          Thinking
        </p>
      ) : null}
      {message.status === 'failed' ? (
        <Problem
          onRetry={onRetry}
          text={message.error ?? 'The tutor could not answer.'}
          title="No answer"
        />
      ) : null}
      {video ? (
        <>
          {isMaking(video) || video.scenes.length > 0 ? <VideoActivity video={video} /> : null}
          {video.status === 'done' ? (
            <VideoResult
              onSelect={() => onSelect(video.id)}
              selected={selected}
              version={version}
              video={video}
            />
          ) : null}
          {video.status === 'failed' ? (
            <Problem
              onRetry={onRetry}
              text={video.error ?? 'Something went wrong.'}
              title={video.based_on ? 'The change could not be made' : 'The video could not be made'}
            />
          ) : null}
          {video.status === 'cancelled' ? <Problem onRetry={onRetry} title="Stopped" /> : null}
        </>
      ) : null}
      {message.status === 'done' && message.error ? (
        <p className="flex gap-2 text-[13px] leading-5 text-ink-soft" role="status">
          <span className="flex h-5 items-center">
            <TriangleAlertIcon className="size-3.5 shrink-0 text-warn" aria-hidden />
          </span>
          <span className="min-w-0 wrap-anywhere">{message.error}</span>
        </p>
      ) : null}
      {/* A stopped answer looks like a finished one here, so both can be asked for again. */}
      {message.status === 'done' && !message.error && !video && onRetry ? (
        <div className="-mt-1 -ml-2.5">
          <RetryButton onRetry={onRetry} variant="ghost" />
        </div>
      ) : null}
    </div>
  );
});
