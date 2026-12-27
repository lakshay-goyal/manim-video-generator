import { useEffect } from 'react';

import { Hero } from '@/components/home/hero';
import { HowItWorks } from '@/components/home/how-it-works';
import { Lessons } from '@/components/home/lessons';
import { Topbar } from '@/components/topbar';
import { buttonClass } from '@/components/ui/button';
import { useSession } from '@/lib/auth';
import { BRAND } from '@/lib/brand';

export function HomePage() {
  const user = useSession().data?.user;

  useEffect(() => {
    document.title = BRAND;
  }, []);

  return (
    <div className="min-h-full">
      <div className="sticky top-0 z-30 border-b border-line bg-canvas">
        <Topbar
          actions={
            <nav aria-label="Page" className="flex items-center">
              {user ? (
                <a className={buttonClass('ghost', 'sm')} href="#lessons">
                  Your lessons
                </a>
              ) : null}
              <a className={buttonClass('ghost', 'sm', 'max-sm:hidden')} href="#how-it-works">
                How it works
              </a>
            </nav>
          }
          className="mx-auto max-w-6xl"
        />
      </div>
      <main>
        <Hero />
        <div className="mx-auto max-w-6xl px-4">
          {user ? <Lessons key={user.id} /> : null}
          <HowItWorks />
        </div>
      </main>
      <footer className="border-t border-line">
        <p className="mx-auto max-w-6xl px-4 py-6 text-xs leading-5 text-ink-faint">
          {BRAND}. Lessons are made by AI and can contain mistakes. Check important facts.
        </p>
      </footer>
    </div>
  );
}
