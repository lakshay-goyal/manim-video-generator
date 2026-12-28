import { EllipsisIcon, MessageSquareIcon, MonitorPlayIcon, PencilIcon, PlusIcon, Trash2Icon } from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Group, Panel, Separator } from 'react-resizable-panels';
import { Link, useNavigate, useParams } from 'react-router';

import { ChatPanel } from '@/components/chat/chat-panel';
import { HistoryPanel } from '@/components/chat/history-panel';
import { RenameDialog } from '@/components/chat/rename-dialog';
import { EmptyWorkspace, Workspace } from '@/components/chat/workspace';
import type { ComposerHandle } from '@/components/composer';
import { Topbar } from '@/components/topbar';
import { Button, buttonClass } from '@/components/ui/button';
import { Confirm } from '@/components/ui/confirm';
import { Menu } from '@/components/ui/menu';
import { StatusPill } from '@/components/ui/status-pill';
import { api } from '@/lib/api';
import { BRAND } from '@/lib/brand';
import { useConfig } from '@/lib/config';
import type { Chat } from '@/lib/types';
import { useChat } from '@/lib/use-chat';
import { cn, isBusy } from '@/lib/utils';
import { defaultVideo, lessonsOf } from '@/lib/versions';

export function ChatPage() {
  const { chatId = '' } = useParams();
  return <ChatView id={chatId} key={chatId} />;
}

type Status = { tone: 'ok' | 'bad' | 'neutral'; label: string; busy?: boolean };

function chatStatus(chat: Chat): Status {
  const last = chat.messages.at(-1);
  if (!last || last.role === 'user') return { tone: 'neutral', label: 'Waiting' };
  if (last.status === 'streaming') return { tone: 'neutral', label: 'Answering', busy: true };
  if (last.status === 'failed') return { tone: 'bad', label: 'Failed' };
  switch (last.video?.status) {
    case 'queued':
      return { tone: 'neutral', label: 'In queue', busy: true };
    case 'running':
      return { tone: 'neutral', label: 'Making video', busy: true };
    case 'failed':
      return { tone: 'bad', label: 'Failed' };
    case 'cancelled':
      return { tone: 'neutral', label: 'Stopped' };
    case 'done':
      return { tone: 'ok', label: 'Video ready' };
    default:
      return { tone: 'ok', label: 'Answered' };
  }
}

function useWide() {
  const query = '(min-width: 768px)';
  const [wide, setWide] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const update = () => setWide(media.matches);
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  return wide;
}

const newLesson = (
  <Link aria-label="New lesson" className={buttonClass('secondary', 'md', 'max-sm:w-9 max-sm:px-0')} to="/">
    <PlusIcon aria-hidden />
    <span className="hidden sm:inline">New lesson</span>
  </Link>
);

function Notice({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex h-dvh flex-col">
      <Topbar actions={newLesson} />
      <main className="flex flex-1 items-center justify-center p-6 pb-24">
        <div className="grid max-w-sm justify-items-center gap-4 text-center">
          <h1 className="text-lg font-semibold">{title}</h1>
          {children}
        </div>
      </main>
    </div>
  );
}

function ChatView({ id }: { id: string }) {
  const navigate = useNavigate();
  const { config } = useConfig();
  const { chat, live, missing, error, reconnect, send, choose, retry, cancel, rename } = useChat(id);
  const wide = useWide();
  const [pane, setPane] = useState<'chat' | 'lesson'>('chat');
  const [renaming, setRenaming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const composer = useRef<ComposerHandle>(null);
  const lessons = useMemo(() => lessonsOf(chat?.messages ?? []), [chat?.messages]);
  const versionNumbers = useMemo(
    () => new Map(lessons.filter((l) => l.length > 1).flatMap((l) => l.map((v) => [v.video.id, v.number] as const))),
    [lessons],
  );
  // A choice holds until a newer video appears, which is then shown instead.
  const [choice, setChoice] = useState<{ id: string; newest: string } | null>(null);

  const title = missing ? 'Chat not found' : chat?.title;
  useEffect(() => {
    document.title = title ? `${title} · ${BRAND}` : BRAND;
    return () => {
      document.title = BRAND;
    };
  }, [title]);

  if (missing) {
    return (
      <Notice title="Chat not found">
        <p className="text-sm leading-6 text-ink-soft">
          It may have been deleted, or the link is incomplete.
        </p>
        <Link className={buttonClass('primary')} to="/">
          Go to your lessons
        </Link>
      </Notice>
    );
  }
  if (!chat) {
    return error ? (
      <Notice title="This chat could not be loaded">
        <p className="text-sm leading-6 text-ink-soft">{error}</p>
        <Button onClick={reconnect} variant="primary">
          Try again
        </Button>
      </Notice>
    ) : (
      <Loading wide={wide} />
    );
  }

  const videos = chat.messages.flatMap((m) => m.video ?? []);
  const newest = videos.at(-1);
  const video =
    (choice && choice.newest === newest?.id && videos.find((v) => v.id === choice.id)) ||
    defaultVideo(chat);
  const isDone = video?.status === 'done';
  // While a change is being made, its history is that of the version it starts from.
  const inHistory = isDone ? video.id : video?.based_on;
  const versions = lessons.find((l) => l.some((v) => v.video.id === inHistory)) ?? [];
  const inLesson = (id: string | null) => versions.some((v) => v.video.id === id);
  // Of a lesson that is not the chat's current one, the newest version counts.
  const currentId = inLesson(chat.current_video) ? chat.current_video : (versions.at(-1)?.video.id ?? null);
  const last = chat.messages.at(-1);
  const status = chatStatus(chat);

  const select = (videoId: string) => {
    setChoice({ id: videoId, newest: newest!.id });
    setPane('lesson');
  };

  const chatPanel = (
    <ChatPanel
      chat={chat}
      config={config}
      onRetry={retry}
      onSelectVideo={select}
      composerRef={composer}
      onSend={(text, options) => send(text, options, isDone ? video.id : null)}
      onStop={() => void cancel().catch(() => {})}
      selectedVideo={video?.id ?? null}
      versionNumbers={versionNumbers}
    />
  );
  const workspace = video ? (
    <Workspace
      config={config}
      key={video.id}
      live={live[video.id]}
      onRetry={last?.video?.id === video.id && !isBusy(last) ? retry : undefined}
      currentId={currentId}
      lessons={lessons.map(
        (l) => l.find((v) => v.video.id === chat.current_video)?.video ?? l.at(-1)!.video,
      )}
      onOpenHistory={() => setHistoryOpen(true)}
      onSelectVideo={select}
      versions={versions}
      video={video}
    />
  ) : (
    <EmptyWorkspace />
  );

  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      <Topbar
        actions={
          <>
            {newLesson}
            <Menu
              items={[
                { label: 'Rename', icon: <PencilIcon />, onSelect: () => setRenaming(true) },
                { label: 'Delete', icon: <Trash2Icon />, onSelect: () => setDeleting(true), danger: true },
              ]}
              trigger={
                <Button aria-label="Chat actions" size="icon" variant="ghost">
                  <EllipsisIcon aria-hidden />
                </Button>
              }
            />
          </>
        }
        status={<StatusPill busy={status.busy} label={status.label} tone={status.tone} />}
        title={<h1 className="truncate">{chat.title}</h1>}
      />
      <p className="sr-only" role="status">
        {status.label}
      </p>

      {error ? (
        <div
          className="mx-3 mb-3 flex shrink-0 items-center justify-between gap-3 rounded-control border border-line bg-raised px-3 py-1.5 text-[13px] text-ink-soft sm:mx-4"
          role="alert"
        >
          <span>{error} Trying to reconnect.</span>
          <Button onClick={reconnect} size="sm" variant="ghost">
            Reconnect now
          </Button>
        </div>
      ) : null}

      <main className="flex min-h-0 flex-1 flex-col gap-3 px-3 pb-3 sm:px-4 sm:pb-4">
        <div
          aria-label="Choose what to show"
          className="flex h-10 shrink-0 rounded-control border border-line bg-panel p-[3px] md:hidden"
          role="group"
        >
          {(
            [
              ['chat', 'Chat', MessageSquareIcon],
              ['lesson', 'Lesson', MonitorPlayIcon],
            ] as const
          ).map(([value, label, Icon]) => (
            <button
              aria-pressed={pane === value}
              className={cn(
                'flex flex-1 items-center justify-center gap-1.5 rounded-md text-sm font-medium transition-colors',
                pane === value ? 'bg-hover text-ink' : 'text-ink-soft',
              )}
              key={value}
              onClick={() => setPane(value)}
              type="button"
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </button>
          ))}
        </div>
        {/* The same elements at every width: on a narrow screen one panel is hidden, not removed,
            so that turning a phone or resizing does not stop the video or lose a draft. */}
        <Group
          className={cn(
            'min-h-0 flex-1 max-md:[&>[data-panel]]:grow!',
            pane === 'chat' ? 'max-md:[&>#lesson]:hidden!' : 'max-md:[&>#chat]:hidden!',
          )}
          disabled={!wide}
          orientation="horizontal"
        >
          <Panel defaultSize="32%" id="chat" minSize={wide ? '300px' : 0}>
            {chatPanel}
          </Panel>
          <Separator
            aria-label="Resize the chat"
            className="group flex w-3 items-center justify-center rounded-full max-md:hidden!"
          >
            <span className="h-10 w-1 rounded-full bg-line transition-colors group-hover:bg-ink-faint group-data-[separator=active]:bg-ink" />
          </Separator>
          <Panel defaultSize="68%" id="lesson" minSize={wide ? '380px' : 0}>
            {workspace}
          </Panel>
        </Group>
      </main>

      {video ? (
        <HistoryPanel
          currentId={currentId}
          onChange={() => {
            setHistoryOpen(false);
            setPane('chat');
            // After the panel has given the focus back and, on a phone, the chat is visible.
            setTimeout(() => composer.current?.focus(), 50);
          }}
          onOpenChange={setHistoryOpen}
          onRestore={async (videoId) => {
            await choose(videoId);
            select(videoId);
          }}
          onShow={(videoId) => {
            select(videoId);
            setHistoryOpen(false);
          }}
          open={historyOpen}
          shownId={video.id}
          versions={versions}
        />
      ) : null}
      <RenameDialog onOpenChange={setRenaming} onRename={rename} open={renaming} title={chat.title} />
      <Confirm
        confirmLabel="Delete"
        description="The conversation and its videos are deleted for good."
        onConfirm={async () => {
          await api.remove(id);
          await navigate('/');
        }}
        onOpenChange={setDeleting}
        open={deleting}
        title="Delete this chat?"
      />
    </div>
  );
}

function Loading({ wide }: { wide: boolean }) {
  return (
    <div className="flex h-dvh flex-col">
      <Topbar />
      <main aria-busy className="flex min-h-0 flex-1 gap-3 px-3 pb-3 sm:px-4 sm:pb-4">
        <p className="sr-only" role="status">
          Loading the chat
        </p>
        <div className={cn('rounded-panel border border-line bg-panel', wide ? 'w-[32%]' : 'flex-1')} />
        {wide ? <div className="flex-1 rounded-panel border border-line bg-panel" /> : null}
      </main>
    </div>
  );
}
