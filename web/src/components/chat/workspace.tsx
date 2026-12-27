import { CheckIcon, ChevronDownIcon, ClapperboardIcon, CodeIcon, DownloadIcon, HistoryIcon, ListVideoIcon, PlayIcon } from 'lucide-react';
import { Tabs } from 'radix-ui';
import { useRef, useState, type ReactNode } from 'react';

import { Button, buttonClass } from '@/components/ui/button';
import { Menu } from '@/components/ui/menu';
import { downloadUrl } from '@/lib/api';
import type { AppConfig, Video } from '@/lib/types';
import { useRender } from '@/lib/use-render';
import { clock } from '@/lib/utils';
import type { Version } from '@/lib/versions';

import { CodeTab } from './code-tab';
import { isMaking } from './scene-list';
import { StoryboardTab } from './storyboard-tab';
import { VideoTab } from './video-tab';

const panelClass =
  'flex h-full min-w-0 flex-col overflow-hidden rounded-panel border border-line bg-panel';
const triggerClass =
  'flex h-full items-center gap-1.5 rounded-md px-1.5 text-[13px] min-[380px]:px-2.5 -outline-offset-2 font-medium text-ink-soft transition-colors hover:text-ink data-[state=active]:bg-hover data-[state=active]:text-ink sm:px-3 [&_svg]:size-4 max-sm:[&_svg]:hidden';

const shorten = (text: string) => (text.length > 40 ? `${text.slice(0, 39).trimEnd()}…` : text);

function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-full items-center justify-center p-6">
      <p className="max-w-xs text-center text-sm leading-6 text-ink-faint">{children}</p>
    </div>
  );
}

export function EmptyWorkspace() {
  return (
    <section aria-label="Lesson" className={panelClass}>
      <Empty>No video in this chat yet. Name a topic to learn and the video appears here.</Empty>
    </section>
  );
}

/** One video of the chat. Give it `key={video.id}`.
 *
 * `lessons` has the video to show for each lesson of the chat, `versions` those of this one. */
export function Workspace({
  video,
  lessons,
  versions,
  currentId,
  config,
  onSelectVideo,
  onOpenHistory,
  onRetry,
}: {
  video: Video;
  lessons: Video[];
  versions: Version[];
  currentId: string | null;
  config: AppConfig | null;
  onSelectVideo: (id: string) => void;
  onOpenHistory: () => void;
  onRetry?: () => Promise<void>;
}) {
  const [tab, setTab] = useState('video');
  const lesson = lessons.findIndex((v) => v.id === video.id || versions.some((x) => x.video.id === v.id));
  const version = versions.find((v) => v.video.id === video.id);
  const older = version && currentId && video.id !== currentId && versions.some((v) => v.video.id === currentId);
  const player = useRef<HTMLVideoElement>(null);
  const position = useRef(0); // kept here, because the player goes away when the video is rendered again
  const done = video.status === 'done';
  const { render, renderAgain } = useRender(video);
  const voice = config?.voices.find((v) => v.value === video.voice)?.label ?? video.voice;

  const seek = (seconds: number) => {
    setTab('video');
    const el = player.current;
    if (!el) {
      position.current = seconds; // where it starts once it is rendered
      return;
    }
    el.currentTime = seconds;
    void el.play().catch(() => {});
  };

  return (
    <Tabs.Root asChild onValueChange={setTab} value={tab}>
      <section aria-label="Lesson" className={panelClass}>
        <div className="flex h-14 shrink-0 items-center justify-between gap-2 border-b border-line px-3">
          <Tabs.List
            aria-label="Views of the lesson"
            className="flex h-9 shrink-0 rounded-control border border-line bg-canvas p-[3px]"
          >
            <Tabs.Trigger className={triggerClass} value="video">
              <PlayIcon aria-hidden />
              Video
            </Tabs.Trigger>
            <Tabs.Trigger className={triggerClass} value="storyboard">
              <ClapperboardIcon aria-hidden />
              Storyboard
            </Tabs.Trigger>
            <Tabs.Trigger className={triggerClass} value="code">
              <CodeIcon aria-hidden />
              Code
            </Tabs.Trigger>
          </Tabs.List>
          <div className="flex min-w-0 items-center gap-1.5 sm:gap-2">
            {lessons.length > 1 ? (
              <Menu
                items={lessons.map((v, i) => ({
                  label: `${i + 1}. ${shorten(v.title ?? v.topic)}`,
                  icon: i === lesson ? <CheckIcon /> : <PlayIcon />,
                  onSelect: () => onSelectVideo(v.id),
                }))}
                trigger={
                  <Button
                    className="max-sm:px-1.5"
                    aria-label={`Lesson ${lesson + 1} of ${lessons.length}, choose another`}
                    size="sm"
                    variant="ghost"
                  >
                    <ListVideoIcon aria-hidden />
                    <span className="tabular-nums">
                      {lesson + 1}
                      <span className="hidden sm:inline"> of {lessons.length}</span>
                    </span>
                    <ChevronDownIcon className="max-sm:hidden" aria-hidden />
                  </Button>
                }
              />
            ) : null}
            {versions.length > 0 ? (
              <Button
                aria-label={`History, ${versions.length} ${versions.length === 1 ? 'version' : 'versions'}`}
                className="max-sm:w-8 max-sm:px-0"
                onClick={onOpenHistory}
                size="sm"
              >
                <HistoryIcon aria-hidden />
                <span className="hidden sm:inline">History</span>
                {versions.length > 1 ? (
                  <span className="text-ink-faint tabular-nums max-sm:hidden">{versions.length}</span>
                ) : null}
              </Button>
            ) : null}
            {render?.status === 'ready' ? (
              <a
                aria-label="Download video"
                className={buttonClass('secondary', 'sm', 'max-sm:w-8 max-sm:px-0')}
                download
                href={downloadUrl(video.id)}
              >
                <DownloadIcon aria-hidden />
                <span className="hidden sm:inline">Download</span>
              </a>
            ) : null}
          </div>
        </div>

        {older ? (
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-line bg-raised px-4 py-1.5 text-[13px] text-ink-soft">
            <span>
              Version {version.number} of {versions.length}. This is an older version; a change you ask for
              starts from here.
            </span>
            <Button onClick={() => onSelectVideo(currentId)} size="sm" variant="ghost">
              Show the current one
            </Button>
          </div>
        ) : null}

        {/* Stays mounted, so that looking at another tab does not stop the video. */}
        <Tabs.Content
          className="min-h-0 flex-1 overflow-y-auto -outline-offset-2 data-[state=inactive]:hidden"
          forceMount
          value="video"
        >
          <VideoTab
            onRenderAgain={renderAgain}
            onRetry={onRetry}
            playerRef={player}
            position={position}
            render={render}
            video={video}
          />
        </Tabs.Content>
        <Tabs.Content className="min-h-0 flex-1 overflow-y-auto -outline-offset-2" value="storyboard">
          {video.scenes.length > 0 ? (
            <StoryboardTab onSeek={done ? seek : undefined} video={video} />
          ) : (
            <Empty>
              {isMaking(video)
                ? 'The storyboard appears once the lesson is planned.'
                : 'This lesson was not planned, so there is no storyboard.'}
            </Empty>
          )}
        </Tabs.Content>
        <Tabs.Content className="min-h-0 flex-1 -outline-offset-2" value="code">
          {done ? (
            <CodeTab video={video} />
          ) : (
            <Empty>
              {isMaking(video)
                ? 'The Manim code of every scene appears once the video is finished.'
                : 'There is no code, because the video was not finished.'}
            </Empty>
          )}
        </Tabs.Content>

        <div className="flex h-9 shrink-0 items-center justify-between gap-3 border-t border-line px-4 text-xs text-ink-faint">
          <span className="truncate">
            {video.quality} · {voice}
          </span>
          {done && video.started_at && video.finished_at ? (
            <span className="shrink-0 tabular-nums">
              Made in {clock(video.finished_at - video.started_at)}
            </span>
          ) : null}
        </div>
      </section>
    </Tabs.Root>
  );
}
