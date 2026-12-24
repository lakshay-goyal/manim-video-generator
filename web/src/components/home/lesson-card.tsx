import {
  EllipsisIcon,
  Loader2Icon,
  MessageSquareTextIcon,
  PencilIcon,
  Trash2Icon,
} from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';

import { Button } from '@/components/ui/button';
import { Menu } from '@/components/ui/menu';
import { thumbnailUrl } from '@/lib/api';
import type { ChatSummary } from '@/lib/types';
import { clock, shortDate } from '@/lib/utils';

export function LessonCard({
  chat,
  onRename,
  onDelete,
}: {
  chat: ChatSummary;
  onRename: () => void;
  onDelete: () => void;
}) {
  return (
    <li className="group relative min-w-0 rounded-panel border border-line bg-panel transition-colors hover:border-line-strong">
      <Link className="block rounded-panel" to={`/c/${chat.id}`}>
        <div className="relative aspect-video overflow-hidden rounded-t-[11px] border-b border-line bg-canvas">
          <Thumbnail key={chat.video_id} videoId={chat.video_id} />
          {chat.busy ? (
            <span className="absolute bottom-2 left-2 inline-flex h-6 items-center gap-1.5 rounded-md bg-black/80 px-2 text-xs font-medium">
              <Loader2Icon className="size-3 animate-spin" aria-hidden />
              Working
            </span>
          ) : null}
          {chat.duration ? (
            <span className="absolute right-2 bottom-2 rounded-md bg-black/80 px-1.5 py-0.5 font-mono text-xs">
              <span className="sr-only">Length </span>
              {clock(chat.duration)}
            </span>
          ) : null}
        </div>
        <div className="p-4 pr-13">
          <h3 className="line-clamp-2 min-h-10 text-sm leading-5 font-medium [overflow-wrap:anywhere]">
            {chat.title}
          </h3>
          <p className="mt-1.5 text-xs text-ink-faint">
            {shortDate(chat.updated_at)}
            {chat.video_count > 1 ? ` · ${chat.video_count} videos` : null}
          </p>
        </div>
      </Link>
      <div className="absolute right-2.5 bottom-9">
        <Menu
          items={[
            { label: 'Rename', icon: <PencilIcon aria-hidden />, onSelect: onRename },
            { label: 'Delete', icon: <Trash2Icon aria-hidden />, onSelect: onDelete, danger: true },
          ]}
          trigger={
            <Button aria-label={`Options for ${chat.title}`} size="icon-sm" variant="ghost">
              <EllipsisIcon aria-hidden />
            </Button>
          }
        />
      </div>
    </li>
  );
}

function Thumbnail({ videoId }: { videoId: string | null }) {
  const [failed, setFailed] = useState(false);
  if (!videoId || failed) {
    return (
      <span className="flex size-full items-center justify-center text-ink-faint">
        <MessageSquareTextIcon className="size-6" strokeWidth={1.5} aria-hidden />
      </span>
    );
  }
  return (
    <img
      alt=""
      className="size-full object-cover"
      decoding="async"
      loading="lazy"
      onError={() => setFailed(true)}
      src={thumbnailUrl(videoId)}
    />
  );
}
