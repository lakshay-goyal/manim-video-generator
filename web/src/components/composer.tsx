import {
  ArrowUpIcon,
  ClockIcon,
  GraduationCapIcon,
  Loader2Icon,
  Settings2Icon,
  SquareIcon,
} from 'lucide-react';
import {
  type FormEvent,
  type KeyboardEvent,
  type Ref,
  useId,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';

import { Button } from '@/components/ui/button';
import { Popover } from '@/components/ui/popover';
import { Select } from '@/components/ui/select';
import { loadOptions, saveOptions, validOptions } from '@/lib/config';
import type { AppConfig, Choice, Level, Options } from '@/lib/types';
import { cn } from '@/lib/utils';

// Stop appears where Send was, so the second click of a double click would land on it.
const DOUBLE_CLICK_MS = 500;
const MAX_LENGTH = 4000; // the server's limit
const LENGTHS: Choice[] = [
  { value: 'auto', label: 'Auto' },
  ...[1, 2, 3, 5, 10, 15].map((n) => ({ value: String(n), label: `${n} min` })),
];

export type ComposerHandle = {
  /** Replaces the text and moves the cursor to its end. */
  setText: (text: string) => void;
  focus: () => void;
};

type Props = {
  ref?: Ref<ComposerHandle>;
  variant: 'hero' | 'chat';
  config: AppConfig | null;
  initialOptions?: Options;
  placeholder: string;
  busy?: boolean;
  onStop?: () => void;
  /** The text is kept, and the error shown, when this rejects. */
  onSubmit: (text: string, options: Options) => Promise<void>;
};

export function Composer({
  ref,
  variant,
  config,
  initialOptions,
  placeholder,
  busy = false,
  onStop,
  onSubmit,
}: Props) {
  const [text, setText] = useState('');
  const [picked, setPicked] = useState<Options | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const sentAt = useRef(0);
  const errorId = useId();
  const hero = variant === 'hero';

  const defaults = useMemo(() => {
    if (!config) return null;
    return initialOptions ? validOptions(config, initialOptions) : loadOptions(config);
  }, [config, initialOptions]);
  const options = picked ?? defaults;

  useImperativeHandle(ref, () => ({
    setText(next) {
      setText(next);
      setError(null);
      requestAnimationFrame(() => {
        input.current?.focus();
        input.current?.setSelectionRange(next.length, next.length);
      });
    },
    focus: () => input.current?.focus(),
  }));

  // Grow with the text; the CSS max height takes over with a scrollbar.
  useLayoutEffect(() => {
    const element = input.current;
    if (!element) return;
    element.style.height = 'auto';
    element.style.height = `${element.scrollHeight}px`;
  }, [text]);

  function change(patch: Partial<Options>) {
    if (!options) return;
    const next = { ...options, ...patch };
    setPicked(next);
    saveOptions(next);
  }

  const canSend = Boolean(text.trim()) && options !== null && !busy && !sending;

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!canSend || !options) return;
    sentAt.current = Date.now();
    setSending(true);
    setError(null);
    try {
      await onSubmit(text.trim(), options);
      setText('');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSending(false);
    }
  }

  function keyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // While an input method is composing, Enter picks a candidate.
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    void submit();
  }

  const level = (className?: string) => (
    <Select
      choices={config?.levels ?? []}
      className={className}
      disabled={!options}
      icon={<GraduationCapIcon aria-hidden />}
      label="Level"
      onChange={(value) => change({ level: value as Level })}
      value={options?.level ?? ''}
    />
  );
  const length = (className?: string) => (
    <Select
      choices={LENGTHS}
      className={className}
      disabled={!options}
      icon={<ClockIcon aria-hidden />}
      label="Length"
      onChange={(value) => change({ minutes: value === 'auto' ? null : Number(value) })}
      value={options?.minutes ? String(options.minutes) : 'auto'}
    />
  );

  const settings = (
    <Popover
      label="Video settings"
      trigger={
        <Button
          aria-label="Video settings"
          disabled={!options}
          size={hero ? 'icon' : 'icon-sm'}
          title="Video settings"
          variant="ghost"
        >
          <Settings2Icon aria-hidden />
        </Button>
      }
    >
      <p className="text-sm font-semibold">Video settings</p>
      <div className="mt-3 grid gap-3">
        {hero ? null : (
          <>
            <Field label="Level">{level('w-full')}</Field>
            <Field label="Length">{length('w-full')}</Field>
          </>
        )}
        <Field label="Quality">
          <Select
            choices={config?.qualities ?? []}
            className="w-full"
            label="Quality"
            onChange={(quality) => change({ quality })}
            value={options?.quality ?? ''}
          />
        </Field>
        <Field label="Voice">
          <Select
            choices={config?.voices ?? []}
            className="w-full"
            label="Voice"
            onChange={(voice) => change({ voice })}
            value={options?.voice ?? ''}
          />
        </Field>
      </div>
    </Popover>
  );

  const action =
    busy && onStop ? (
      <Button
        aria-label="Stop"
        onClick={() => {
          if (Date.now() - sentAt.current > DOUBLE_CLICK_MS) onStop();
        }}
        size={hero ? 'icon' : 'icon-sm'}
        title="Stop"
        variant="primary"
      >
        <SquareIcon className="size-3! fill-current" aria-hidden />
      </Button>
    ) : (
      <Button
        aria-label="Send"
        disabled={!canSend}
        size={hero ? 'icon' : 'icon-sm'}
        type="submit"
        variant="primary"
      >
        {sending ? (
          <Loader2Icon className="animate-spin" aria-hidden />
        ) : (
          <ArrowUpIcon aria-hidden />
        )}
      </Button>
    );

  return (
    <form className="w-full text-left" onSubmit={(event) => void submit(event)}>
      <div className="rounded-panel border border-line-strong bg-panel transition-colors focus-within:border-ink-faint">
        <textarea
          aria-describedby={error ? errorId : undefined}
          aria-invalid={error ? true : undefined}
          aria-label={hero ? 'What do you want to understand?' : 'Message'}
          className={cn(
            'block w-full resize-none overflow-y-auto bg-transparent outline-none placeholder:text-ink-faint',
            hero
              ? 'max-h-72 min-h-24 px-4 pt-4 pb-2 text-base leading-7 sm:min-h-28 sm:px-5'
              : 'max-h-40 min-h-11 px-3.5 pt-3 pb-1 text-base leading-6 sm:text-sm',
          )}
          maxLength={MAX_LENGTH}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={keyDown}
          placeholder={placeholder}
          ref={input}
          rows={1}
          value={text}
        />
        <div className={cn('flex items-center gap-2', hero ? 'p-2.5 sm:p-3' : 'p-2 pt-1')}>
          {hero ? (
            <>
              {level('max-sm:[&>svg:first-child]:hidden')}
              {length('shrink-0 max-sm:[&>svg:first-child]:hidden')}
            </>
          ) : null}
          {settings}
          {hero || !options ? null : (
            <span className="min-w-0 truncate text-xs text-ink-faint">
              {config?.levels.find((c) => c.value === options.level)?.label} ·{' '}
              {options.minutes ? `${options.minutes} min` : 'Auto length'}
            </span>
          )}
          <div className="ml-auto flex">{action}</div>
        </div>
      </div>
      {error ? (
        <p className="mt-2 px-1 text-sm text-bad" id={errorId} role="alert">
          {error}
        </p>
      ) : null}
    </form>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1.5">
      <span className="text-xs text-ink-soft" aria-hidden>
        {label}
      </span>
      {children}
    </div>
  );
}
