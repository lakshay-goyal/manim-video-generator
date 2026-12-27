import { ArrowDownIcon } from 'lucide-react';
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type Ref } from 'react';

import { Composer, type ComposerHandle } from '@/components/composer';
import type { AppConfig, Chat, Options } from '@/lib/types';
import { cn, isBusy, isChatBusy } from '@/lib/utils';

import { AssistantMessage, UserMessage } from './message';

const NEAR = 80; // px from the end that still count as reading along

function useStickToEnd(messageCount: number) {
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const sticking = useRef(true);
  const [atEnd, setAtEnd] = useState(true);

  const toEnd = useCallback((behavior: ScrollBehavior = 'auto') => {
    const el = scroller.current;
    sticking.current = true;
    el?.scrollTo({ top: el.scrollHeight, behavior });
  }, []);

  const onScroll = () => {
    const el = scroller.current!;
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR;
    sticking.current = near;
    setAtEnd(near);
  };

  // A message was sent, or the chat was opened.
  useLayoutEffect(() => toEnd(), [messageCount, toEnd]);

  // Anything else that changes the height: text, scenes, pictures, the panel itself.
  useEffect(() => {
    const observer = new ResizeObserver(() => sticking.current && toEnd());
    observer.observe(content.current!);
    observer.observe(scroller.current!);
    return () => observer.disconnect();
  }, [toEnd]);

  return { scroller, content, atEnd, onScroll, toEnd };
}

export function ChatPanel({
  chat,
  config,
  selectedVideo,
  onSelectVideo,
  onSend,
  onRetry,
  onStop,
  composerRef,
  versionNumbers,
}: {
  chat: Chat;
  config: AppConfig | null;
  selectedVideo: string | null;
  onSelectVideo: (id: string) => void;
  onSend: (text: string, options: Options) => Promise<void>;
  onRetry: () => Promise<void>;
  onStop: () => void;
  composerRef: Ref<ComposerHandle>;
  /** By video, for lessons that have more than one version. */
  versionNumbers: Map<string, number>;
}) {
  const { scroller, content, atEnd, onScroll, toEnd } = useStickToEnd(chat.messages.length);
  const busy = isChatBusy(chat);
  const last = chat.messages.at(-1);
  const canRetry = last && !isBusy(last) && last.video?.status !== 'done';

  return (
    <section
      aria-label="Chat"
      className="flex h-full min-w-0 flex-col overflow-hidden rounded-panel border border-line bg-panel"
    >
      <div className="relative min-h-0 flex-1">
        <div className="h-full overflow-y-auto overscroll-contain" onScroll={onScroll} ref={scroller}>
          <div className="grid grid-cols-[minmax(0,1fr)] gap-5 p-4" ref={content}>
            {chat.messages.map((message) =>
              message.role === 'user' ? (
                <UserMessage key={message.id} text={message.text} />
              ) : (
                <AssistantMessage
                  key={message.id}
                  message={message}
                  onRetry={message === last && canRetry ? onRetry : undefined}
                  onSelect={onSelectVideo}
                  selected={message.video?.id === selectedVideo}
                  version={message.video ? versionNumbers.get(message.video.id) : undefined}
                />
              ),
            )}
          </div>
        </div>
        <button
          aria-label="Jump to the latest message"
          className={cn(
            'absolute bottom-3 left-1/2 flex size-8 -translate-x-1/2 items-center justify-center rounded-full border border-line-strong bg-raised transition-opacity hover:bg-hover',
            atEnd && 'invisible opacity-0',
          )}
          onClick={() => toEnd('smooth')}
          type="button"
        >
          <ArrowDownIcon className="size-4" aria-hidden />
        </button>
      </div>
      <div className="shrink-0 border-t border-line p-3">
        <Composer
          busy={busy}
          config={config}
          initialOptions={chat.options}
          onStop={onStop}
          onSubmit={onSend}
          placeholder={
            busy
              ? 'The tutor is working'
              : selectedVideo
                ? 'Ask a question or describe a change'
                : 'Ask a follow-up or name a new topic'
          }
          ref={composerRef}
          variant="chat"
        />
      </div>
    </section>
  );
}
