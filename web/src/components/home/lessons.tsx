import { SearchIcon } from 'lucide-react';
import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { Confirm } from '@/components/ui/confirm';
import { api } from '@/lib/api';
import type { ChatSummary } from '@/lib/types';

import { LessonCard } from './lesson-card';
import { RenameDialog } from './rename-dialog';
import { useChats } from './use-chats';

const PAGE = 9;
const SEARCH_FROM = 9; // lessons before a search box is worth its space
const GRID = 'grid gap-4 sm:grid-cols-2 lg:grid-cols-3';

export function Lessons() {
  const { chats, error, reload, update } = useChats();
  const [query, setQuery] = useState('');
  const [shown, setShown] = useState(PAGE);
  const [renaming, setRenaming] = useState<ChatSummary | null>(null);
  const [deleting, setDeleting] = useState<ChatSummary | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const needle = query.trim().toLowerCase();
  const matches = chats?.filter((c) => c.title.toLowerCase().includes(needle)) ?? [];

  return (
    <section aria-labelledby="lessons-title" className="scroll-mt-20 py-16 sm:py-20" id="lessons">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight" id="lessons-title">
            Your lessons
          </h2>
          <p className="mt-1.5 text-sm text-ink-soft">
            Open one to watch it again or ask a follow-up question.
          </p>
        </div>
        {chats && chats.length >= SEARCH_FROM ? (
          <label className="relative w-full sm:w-64">
            <span className="sr-only">Search lessons</span>
            <SearchIcon
              className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-faint"
              aria-hidden
            />
            <input
              className="h-9 w-full rounded-control border border-line bg-panel pr-3 pl-9 text-base outline-none placeholder:text-ink-faint focus:border-ink-faint sm:text-sm"
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search lessons"
              type="search"
              value={query}
            />
          </label>
        ) : null}
      </div>

      <div className="mt-8">
        {error ? (
          <div
            className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-panel border border-line bg-panel p-4"
            role="alert"
          >
            <p className="text-sm">
              <span className="font-medium">Your lessons could not be loaded.</span>{' '}
              <span className="text-ink-soft">{error}</span>
            </p>
            <Button onClick={() => void reload()} size="sm">
              Try again
            </Button>
          </div>
        ) : null}

        {!chats && !error ? <Loading /> : null}

        {chats?.length === 0 ? (
          <div className="rounded-panel border border-dashed border-line-strong px-6 py-14 text-center">
            <p className="font-medium">No lessons yet</p>
            <p className="mt-1.5 text-sm text-ink-soft">
              Ask a question above and your first video will show up here.
            </p>
          </div>
        ) : null}

        {chats?.length && !matches.length ? (
          <p className="py-10 text-center text-sm text-ink-soft">
            No lesson title contains “{query.trim()}”.
          </p>
        ) : null}

        {matches.length ? (
          <ul className={GRID}>
            {matches.slice(0, shown).map((chat) => (
              <LessonCard
                chat={chat}
                key={chat.id}
                onDelete={() => {
                  setDeleting(chat);
                  setConfirmOpen(true);
                }}
                onRename={() => setRenaming(chat)}
              />
            ))}
          </ul>
        ) : null}

        {matches.length > shown ? (
          <div className="mt-6 text-center">
            <Button onClick={() => setShown(shown + PAGE)}>
              Show more ({matches.length - shown})
            </Button>
          </div>
        ) : null}
      </div>

      {renaming ? (
        <RenameDialog
          onClose={() => setRenaming(null)}
          onRename={async (title) => {
            const renamed = await api.rename(renaming.id, title);
            update((all) => all.map((c) => (c.id === renamed.id ? renamed : c)));
          }}
          title={renaming.title}
        />
      ) : null}
      <Confirm
        confirmLabel="Delete"
        description={`“${deleting?.title}” and its videos will be deleted. This cannot be undone.`}
        onConfirm={async () => {
          if (!deleting) return;
          await api.remove(deleting.id);
          update((all) => all.filter((c) => c.id !== deleting.id));
        }}
        onOpenChange={setConfirmOpen}
        open={confirmOpen}
        title="Delete this lesson?"
      />
    </section>
  );
}

function Loading() {
  const shimmer =
    'animate-shimmer bg-linear-to-r from-raised via-hover to-raised bg-[length:200%_100%]';
  return (
    <div className={GRID} role="status">
      <span className="sr-only">Loading your lessons</span>
      {[0, 1, 2].map((i) => (
        <div className="overflow-hidden rounded-panel border border-line bg-panel" key={i}>
          <div className={`aspect-video ${shimmer}`} />
          <div className="p-4">
            <div className={`h-4 w-3/4 rounded ${shimmer}`} />
            <div className={`mt-7 h-3 w-20 rounded ${shimmer}`} />
          </div>
        </div>
      ))}
    </div>
  );
}
