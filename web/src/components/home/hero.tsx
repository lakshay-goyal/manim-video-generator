import { ArrowRightIcon, TriangleAlertIcon } from 'lucide-react';
import { type ReactNode, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router';

import { Composer, type ComposerHandle } from '@/components/composer';
import { Button } from '@/components/ui/button';
import { api, ApiError } from '@/lib/api';
import { keepDraft, loginUrl, takeDraft } from '@/lib/auth';
import { useConfig } from '@/lib/config';
import type { Options } from '@/lib/types';

const EXAMPLES = [
  'Why is the sky blue?',
  'How does a hash map work?',
  'What is a derivative?',
  'How do vaccines work?',
];

export function Hero() {
  const { config, error, waking, reload } = useConfig();
  const composer = useRef<ComposerHandle>(null);
  const navigate = useNavigate();

  useEffect(() => {
    const draft = takeDraft();
    if (draft) composer.current?.setText(draft);
  }, []);

  async function ask(text: string, options: Options) {
    try {
      const chat = await api.createChat(text, options);
      await navigate(`/c/${chat.id}`);
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 401) throw e;
      keepDraft(text); // it is in the box again after signing in
      await navigate(loginUrl('/'));
    }
  }

  return (
    <section aria-labelledby="hero-title" className="relative isolate border-b border-line">
      <Grid />
      <div className="mx-auto flex max-w-3xl flex-col items-center px-4 pt-20 pb-20 text-center sm:pt-28 sm:pb-28">
        <a
          className="group inline-flex h-8 items-center gap-2 rounded-full border border-line-strong bg-canvas pr-2.5 pl-3.5 text-[13px] font-medium text-ink-soft transition-colors hover:text-ink"
          href="#how-it-works"
        >
          Animated with Manim, narrated by AI
          <ArrowRightIcon className="size-3.5" aria-hidden />
        </a>
        <h1
          className="mt-6 text-[40px] leading-[1.05] font-semibold tracking-[-0.035em] text-balance sm:text-6xl"
          id="hero-title"
        >
          Ask a question, get a video that explains it
        </h1>
        <p className="mt-5 max-w-xl text-base leading-7 text-pretty text-ink-soft sm:text-lg">
          The tutor plans a lesson on your topic, draws the animation and narrates it. Then keep
          asking in the same chat.
        </p>

        <div className="mt-10 w-full">
          {error ? (
            <Notice
              action={
                <Button onClick={reload} size="sm">
                  Try again
                </Button>
              }
              title="The tutor is not available."
            >
              {error}
            </Notice>
          ) : null}
          {config?.problem ? (
            <Notice title="Videos cannot be made right now.">{config.problem}</Notice>
          ) : null}
          <Composer
            config={config}
            onSubmit={ask}
            placeholder="What do you want to understand?"
            ref={composer}
            variant="hero"
          />
          <p className="mt-3 min-h-5 text-sm text-ink-soft" role="status">
            {waking ? 'Waking up the tutor. This takes about half a minute.' : null}
          </p>
        </div>

        <ul aria-label="Example questions" className="mt-2 flex flex-wrap justify-center gap-2">
          {EXAMPLES.map((example) => (
            <li key={example}>
              <button
                className="h-8 rounded-full border border-line bg-canvas px-3 text-[13px] text-ink-soft transition-colors hover:border-line-strong hover:text-ink"
                onClick={() => composer.current?.setText(example)}
                type="button"
              >
                {example}
              </button>
            </li>
          ))}
        </ul>

      </div>
    </section>
  );
}

function Notice({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div
      className="mb-3 flex items-start gap-3 rounded-panel border border-warn/40 bg-panel p-3.5 text-left text-sm leading-6"
      role="alert"
    >
      <TriangleAlertIcon className="mt-1 size-4 shrink-0 text-warn" aria-hidden />
      <p className="min-w-0 flex-1 [overflow-wrap:anywhere]">
        <span className="font-medium">{title}</span>{' '}
        <span className="text-ink-soft">{children}</span>
      </p>
      {action}
    </div>
  );
}

/** Thin construction lines behind the hero, faded towards the text and the edges. */
function Grid() {
  return (
    <div
      aria-hidden
      className="absolute inset-0 -z-10 bg-[linear-gradient(to_right,var(--color-line)_1px,transparent_1px),linear-gradient(to_bottom,var(--color-line)_1px,transparent_1px)] mask-[radial-gradient(ellipse_75%_90%_at_50%_45%,transparent_45%,rgb(0_0_0/0.75)_75%,transparent)] bg-size-[88px_88px] bg-position-[center_top]"
    />
  );
}
