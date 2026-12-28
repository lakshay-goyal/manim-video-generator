import { useEffect, useState } from 'react';

const SMOOTH = 150; // ms in which most of a small burst appears
const LONGEST = 4000; // ms for most of a large one, such as a whole file
const SLOWEST = 0.6; // characters in a ms, for the end of a large one

const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/**
 * Text that grows evenly although it arrives in bursts. Some hosts of the model send a whole file at
 * once, and this writes it out. `from` is what is there at first; without it, everything is. A change
 * anywhere but at the end shows at once.
 */
export function useTyped(target: string, from = target): string {
  const [shown, setShown] = useState(from);
  const typing = shown !== target && target.startsWith(shown) && !calm();

  useEffect(() => {
    if (!typing) return;
    let last = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const passed = Math.min(100, Math.max(0, now - last)); // a hidden page has no frames
      last = now;
      setShown((s) => {
        if (!target.startsWith(s)) return target;
        const missing = target.length - s.length;
        const pace = Math.min(missing / SMOOTH, Math.max(SLOWEST, (2 * missing) / LONGEST));
        return target.slice(0, s.length + Math.max(1, Math.ceil(pace * passed)));
      });
      frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [target, typing]);

  useEffect(() => {
    if (!typing) setShown(target);
  }, [target, typing]);

  return typing ? shown : target;
}
