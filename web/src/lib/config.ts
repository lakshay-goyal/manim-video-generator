import { useEffect, useState } from 'react';

import { api } from './api';
import type { AppConfig, Options } from './types';

const OPTIONS_KEY = 'tutor.options';
const SLOW_MS = 2_500; // a server that is on answers sooner; see web/proxy.ts

/**
 * Loads the server's choices and problems, trying again until it answers. `error` is set while the
 * server cannot be reached; `reload` tries at once. `waking` is set while the first answer takes
 * long, as it does when the server has to be switched on.
 */
export function useConfig() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [round, setRound] = useState(0);
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOW_MS);
    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    let stale = false;
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = () =>
      void api.config().then(
        (c) => {
          if (stale) return;
          setConfig(c);
          setError(null);
        },
        (e: Error) => {
          if (stale) return;
          setError(e.message);
          timer = setTimeout(load, Math.min(1000 * 2 ** attempts++, 10_000));
        },
      );
    load();
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [round]);

  return { config, error, waking: slow && !config && !error, reload: () => setRound((n) => n + 1) };
}

/** The options last used in this browser, limited to choices the server still offers. */
export function loadOptions(config: AppConfig): Options {
  try {
    const saved = JSON.parse(localStorage.getItem(OPTIONS_KEY) ?? '{}') as Partial<Options>;
    return validOptions(config, { ...config.defaults, ...saved });
  } catch {
    return config.defaults;
  }
}

export function validOptions(config: AppConfig, o: Options): Options {
  const has = (choices: { value: string }[], value: string) => choices.some((c) => c.value === value);
  return {
    level: has(config.levels, o.level) ? o.level : config.defaults.level,
    minutes: o.minutes,
    quality: has(config.qualities, o.quality) ? o.quality : config.defaults.quality,
    voice: has(config.voices, o.voice) ? o.voice : config.defaults.voice,
  };
}

export function saveOptions(options: Options) {
  localStorage.setItem(OPTIONS_KEY, JSON.stringify(options));
}
