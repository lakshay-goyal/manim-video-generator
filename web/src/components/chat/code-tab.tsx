import { CheckIcon, CopyIcon, FileCodeIcon } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';

import { Button } from '@/components/ui/button';
import { api } from '@/lib/api';
import type { Video } from '@/lib/types';
import { cn } from '@/lib/utils';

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

export function CodeTab({ video }: { video: Video }) {
  const [scene, setScene] = useState(0);
  const [sources, setSources] = useState<Record<number, string>>({});
  const [failed, setFailed] = useState<{ scene: number; message: string } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const source = sources[scene];
  const loaded = source !== undefined;

  useEffect(() => {
    if (loaded) return;
    let stale = false;
    setFailed(null);
    api.sceneCode(video.id, scene + 1).then(
      (code) => !stale && setSources((s) => ({ ...s, [scene]: code })),
      (e: Error) => !stale && setFailed({ scene, message: e.message }),
    );
    return () => {
      stale = true;
    };
  }, [video.id, scene, loaded, attempt]);

  const lines = useMemo(() => (source === undefined ? [] : highlight(source.trimEnd())), [source]);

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
            onClick={() => setScene(i)}
            title={s.title}
            type="button"
          >
            <FileCodeIcon className="size-3.5 shrink-0 text-ink-faint" aria-hidden />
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
          {source !== undefined ? <CopyButton key={scene} text={source} /> : null}
        </div>
        {source !== undefined ? (
          <div
            aria-label={`Source of scene ${scene + 1}`}
            className="min-h-0 flex-1 overflow-auto bg-canvas py-3 -outline-offset-2"
            key={scene}
            role="region"
            tabIndex={0}
          >
            <pre className="w-max min-w-full font-mono text-[12.5px] leading-5">
              {lines.map((line, i) => (
                <div className="flex" key={i}>
                  <span
                    aria-hidden
                    className="sticky left-0 w-12 shrink-0 bg-canvas pr-4 text-right text-ink-faint/70 select-none"
                  >
                    {i + 1}
                  </span>
                  <code className="pr-6 text-ink/90">
                    {line.length === 0
                      ? '\n'
                      : line.map((piece, j) => (
                          <span className={piece.className} key={j}>
                            {piece.text}
                          </span>
                        ))}
                  </code>
                </div>
              ))}
            </pre>
          </div>
        ) : failed?.scene === scene ? (
          <div className="grid justify-items-start gap-3 p-4 text-sm text-ink-soft" role="alert">
            {failed.message}
            <Button onClick={() => setAttempt((n) => n + 1)} size="sm">
              Load again
            </Button>
          </div>
        ) : (
          <p className="p-4 text-sm text-ink-faint">Loading</p>
        )}
      </div>
    </div>
  );
}
