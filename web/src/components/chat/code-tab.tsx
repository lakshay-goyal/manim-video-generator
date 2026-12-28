import { ArrowDownIcon, CheckIcon, CopyIcon, FileCodeIcon, Loader2Icon } from 'lucide-react';
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Caret } from '@/components/ui/caret';
import { Thoughts } from '@/components/ui/thoughts';
import { api } from '@/lib/api';
import type { LiveCode, Scene, Video } from '@/lib/types';
import { NOTHING_LIVE, type Live } from '@/lib/use-chat';
import { useTyped } from '@/lib/use-typed';
import { cn } from '@/lib/utils';

import { isMaking } from './scene-list';

const TOKENS =
  /(#[^\n]*)|("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|\b(and|as|assert|async|await|break|class|continue|def|del|elif|else|except|False|finally|for|from|global|if|import|in|is|lambda|None|nonlocal|not|or|pass|raise|return|True|try|while|with|yield)\b/g;

type Piece = { text: string; className?: string };

/** Python split into lines of pieces; just enough highlighting to read it. */
function highlight(source: string): Piece[][] {
  const lines: Piece[][] = [[]];
  const add = (text: string, className?: string) =>
    text.split('\n').forEach((part, i) => {
      if (i > 0) lines.push([]);
      if (part) lines.at(-1)!.push({ text: part, className });
    });
  let end = 0;
  for (const m of source.matchAll(TOKENS)) {
    add(source.slice(end, m.index));
    add(m[0], m[1] ? 'text-ink-faint' : m[2] ? 'text-ink-soft' : 'font-semibold text-white');
    end = m.index + m[0].length;
  }
  add(source.slice(end));
  return lines;
}

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle');
  useEffect(() => {
    if (state === 'idle') return;
    const timer = setTimeout(() => setState('idle'), 2000);
    return () => clearTimeout(timer);
  }, [state]);
  return (
    <Button
      onClick={() =>
        void navigator.clipboard.writeText(text).then(
          () => setState('copied'),
          () => setState('failed'),
        )
      }
      size="sm"
      variant="ghost"
    >
      {state === 'copied' ? <CheckIcon aria-hidden /> : <CopyIcon aria-hidden />}
      <span aria-live="polite">
        {state === 'copied' ? 'Copied' : state === 'failed' ? 'Could not copy' : 'Copy'}
      </span>
    </Button>
  );
}

const same = (a: Piece[], b: Piece[]) =>
  a.length === b.length && a.every((p, i) => p.text === b[i]?.text && p.className === b[i]?.className);

/** Most lines stay as they are while code is written, so they are not drawn again. */
const Line = memo(
  function Line({ number, pieces, live, caret }: { number: number; pieces: Piece[]; live: boolean; caret: boolean }) {
    return (
      <div
        className={cn('flex transition-colors duration-500', live && 'animate-line', caret && 'bg-raised')}
        data-caret={caret || undefined}
      >
        <span
          aria-hidden
          className={cn(
            'sticky left-0 w-12 shrink-0 bg-canvas pr-4 text-right select-none',
            caret ? 'text-ink-soft' : 'text-ink-faint/70',
          )}
        >
          {number}
        </span>
        <code className="pr-6 text-ink/90">
          {pieces.length === 0 && !caret
            ? '\n'
            : pieces.map((piece, j) => (
                <span className={piece.className} key={j}>
                  {piece.text}
                </span>
              ))}
          {caret ? <Caret /> : null}
        </code>
      </div>
    );
  },
  (a, b) => a.number === b.number && a.live === b.live && a.caret === b.caret && same(a.pieces, b.pieces),
);

const FRESH = 2500; // ms for which the place of the last change stays marked

/** Python source. While it is being written, the view follows the place where that happens. */
function Source({ label, code, making }: { label: string; code: LiveCode; making: boolean }) {
  const [live] = useState(making); // lines that come later fade in
  // Code that has only just come is written out, even if all of it came at once.
  const [from] = useState(() => (making && Date.now() - code.since < FRESH ? '' : code.text));
  const shown = useTyped(code.text, from);
  const [settled, setSettled] = useState(from ? code.text : '');
  useEffect(() => {
    const timer = setTimeout(() => setSettled(code.text), FRESH);
    return () => clearTimeout(timer);
  }, [code.text]);
  const writing = making && (shown !== code.text || settled !== code.text);
  const lines = useMemo(() => highlight(shown.trimEnd()), [shown]);
  const [following, setFollowing] = useState(true);
  const area = useRef<HTMLDivElement>(null);
  const caret = writing
    ? Math.min(lines.length, shown.slice(0, Math.min(shown.length, code.cursor)).split('\n').length) - 1
    : -1;

  useLayoutEffect(() => {
    const el = area.current;
    const line = el?.querySelector<HTMLElement>('[data-caret]');
    if (!el || !line || !following) return;
    const y = line.offsetTop - el.offsetTop - el.scrollTop;
    if (y < 40 || y > el.clientHeight * 0.75) el.scrollTop += y - el.clientHeight * 0.6;
  }, [caret, following]);

  const leave = () => writing && setFollowing(false);
  return (
    <div className="relative min-h-0 flex-1">
      <div
        aria-label={label}
        className="h-full overflow-auto bg-canvas py-3 -outline-offset-2"
        onKeyDown={(e) => /^(Arrow|Page|Home|End)/.test(e.key) && leave()}
        onPointerDown={leave}
        onTouchMove={leave}
        onWheel={leave}
        ref={area}
        role="region"
        tabIndex={0}
      >
        <pre className="w-max min-w-full font-mono text-[12.5px] leading-5">
          {lines.map((pieces, i) => (
            <Line caret={i === caret} key={i} live={live} number={i + 1} pieces={pieces} />
          ))}
        </pre>
      </div>
      {writing && !following ? (
        <Button
          className="absolute right-4 bottom-4 animate-arrive"
          onClick={() => setFollowing(true)}
          size="sm"
        >
          <ArrowDownIcon aria-hidden />
          Follow
        </Button>
      ) : null}
    </div>
  );
}

/** What there is to say about a scene that has no code yet. */
function noCodeYet(scene: Scene | undefined): string {
  if (!scene || scene.state === 'draft') return 'The code is written once the lesson is planned.';
  if (scene.state === 'waiting') return 'The code appears here as soon as this scene is begun.';
  return scene.detail ? scene.detail.charAt(0).toUpperCase() + scene.detail.slice(1) : 'Getting ready';
}

/** `live` has the code of each scene as far as it is written, while the video is made. */
export function CodeTab({ video, live = NOTHING_LIVE }: { video: Video; live?: Live }) {
  const making = isMaking(video);
  const { codes } = live;
  // Until one is chosen, the first scene that has code is shown, and then stays. Before there is
  // any, it is the first one that the model thinks about.
  const [picked, setPicked] = useState<number | null>(null);
  const begun = Object.keys(codes).map(Number);
  const first = begun.find((i) => video.scenes[i]?.writing) ?? begun[0] ?? -1;
  const [followed, setFollowed] = useState(0);
  const thinking = video.scenes.findIndex((_, i) => live.thoughts[i]);
  const next = first >= 0 ? first : live.thoughts[followed] === undefined ? thinking : -1;
  if (picked === null && making && next >= 0 && next !== followed && !codes[followed]) setFollowed(next);
  const scene = picked ?? followed;
  const [sources, setSources] = useState<Record<number, string>>({});
  const [failed, setFailed] = useState<{ scene: number; message: string } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const loaded = sources[scene] !== undefined;
  // What was streamed stays on screen until the stored code is there.
  const source = sources[scene] ?? codes[scene]?.text;
  const code: LiveCode | undefined =
    source === undefined ? undefined : loaded ? { text: source, cursor: 0, since: 0 } : codes[scene];
  const thought = making ? (live.thoughts[scene] ?? '') : '';
  const current = video.scenes.at(scene);

  useEffect(() => {
    if (loaded || making) return;
    let stale = false;
    setFailed(null);
    api.sceneCode(video.id, scene + 1).then(
      (code) => !stale && setSources((s) => ({ ...s, [scene]: code })),
      (e: Error) => !stale && setFailed({ scene, message: e.message }),
    );
    return () => {
      stale = true;
    };
  }, [video.id, scene, loaded, making, attempt]);

  return (
    <div className="flex h-full min-h-0 flex-col lg:flex-row">
      <nav
        aria-label="Scene files"
        className="flex shrink-0 gap-0.5 overflow-x-auto border-line p-2 max-lg:border-b lg:w-60 lg:flex-col lg:overflow-y-auto lg:border-r"
      >
        {video.scenes.map((s, i) => (
          <button
            aria-current={i === scene ? 'true' : undefined}
            className={cn(
              'flex min-w-0 shrink-0 items-center gap-2 rounded-control px-2.5 py-1.5 text-left text-[13px] transition-colors hover:bg-raised hover:text-ink max-lg:max-w-56',
              i === scene ? 'bg-raised text-ink' : 'text-ink-soft',
            )}
            key={i}
            onClick={() => setPicked(i)}
            title={s.title}
            type="button"
          >
            {making && s.writing && s.state === 'working' ? (
              <Loader2Icon className="size-3.5 shrink-0 animate-spin text-ink" aria-label="Being written" />
            ) : (
              <FileCodeIcon className="size-3.5 shrink-0 text-ink-faint" aria-hidden />
            )}
            <span className="truncate">
              {i + 1}. {s.title}
            </span>
          </button>
        ))}
      </nav>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="flex h-10 shrink-0 items-center justify-between gap-3 border-b border-line pr-1.5 pl-4">
          <span className="truncate font-mono text-xs text-ink-faint">
            scenes/{String(scene + 1).padStart(2, '0')}/scene.py
          </span>
          {making && current?.state === 'working' && source !== undefined ? (
            <span className="min-w-0 truncate pr-2 text-xs text-ink-soft">{current.detail}</span>
          ) : source !== undefined ? (
            <CopyButton key={scene} text={source} />
          ) : null}
        </div>
        {thought ? (
          <div className="shrink-0 animate-arrive border-b border-line px-4 py-2.5">
            <Thoughts text={thought} />
          </div>
        ) : null}
        {code ? (
          <Source
            code={code}
            key={scene}
            label={`Source of scene ${scene + 1}`}
            making={making}
          />
        ) : failed?.scene === scene ? (
          <div className="grid justify-items-start gap-3 p-4 text-sm text-ink-soft" role="alert">
            {failed.message}
            <Button onClick={() => setAttempt((n) => n + 1)} size="sm">
              Load again
            </Button>
          </div>
        ) : (
          <p className="p-4 text-sm text-ink-faint" role="status">
            {making ? noCodeYet(current) : 'Loading'}
          </p>
        )}
      </div>
    </div>
  );
}
