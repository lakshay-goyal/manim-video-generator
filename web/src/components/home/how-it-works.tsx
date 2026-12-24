const STEPS = [
  {
    title: 'Plan',
    text: 'A planning agent splits your topic into scenes and writes the narration. A separate critic checks the facts and the order.',
  },
  {
    title: 'Animate',
    text: 'One agent per scene writes Manim code, renders it, looks at the frames and fixes what is wrong. Scenes are made in parallel.',
  },
  {
    title: 'Narrate',
    text: 'The animation is timed to a spoken narration. The scenes are joined into one video with captions, ready to watch or download.',
  },
];

export function HowItWorks() {
  return (
    <section
      aria-labelledby="how-title"
      className="scroll-mt-20 border-t border-line py-16 sm:py-20"
      id="how-it-works"
    >
      <h2 className="text-2xl font-semibold tracking-tight" id="how-title">
        How it works
      </h2>
      <ol className="mt-8 grid gap-8 md:grid-cols-3 md:gap-6">
        {STEPS.map((step, i) => (
          <li className="border-t border-line-strong pt-5" key={step.title}>
            <h3 className="flex items-baseline gap-3 font-medium">
              <span className="font-mono text-sm text-ink-faint" aria-hidden>
                {i + 1}
              </span>
              {step.title}
            </h3>
            <p className="mt-2 text-sm leading-6 text-ink-soft">{step.text}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}
