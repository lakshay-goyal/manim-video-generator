import { LogOutIcon } from 'lucide-react';
import { Link, useLocation, useNavigate } from 'react-router';

import { Button, buttonClass } from '@/components/ui/button';
import { Menu } from '@/components/ui/menu';
import { loginUrl, signOut, useSession } from '@/lib/auth';

/** Who is signed in, with a menu, or a link to sign in. */
export function Account() {
  const { data, isPending } = useSession();
  const { pathname } = useLocation();
  const navigate = useNavigate();

  if (!data) {
    if (isPending) return null;
    return (
      <Link className={buttonClass('secondary', 'md')} to={loginUrl(pathname)}>
        Sign in
      </Link>
    );
  }
  const { name, email, image } = data.user;
  return (
    <Menu
      header={
        <>
          <p className="truncate text-sm font-medium">{name}</p>
          <p className="truncate text-xs text-ink-soft">{email}</p>
        </>
      }
      items={[
        {
          label: 'Sign out',
          icon: <LogOutIcon />,
          onSelect: () =>
            // Leave first: a page that needs an account would ask to sign in and return to it.
            void Promise.resolve(navigate('/')).then(() => signOut()),
        },
      ]}
      trigger={
        <Button aria-label={`Account of ${name}`} size="icon" variant="ghost">
          <span className="flex size-7 items-center justify-center overflow-hidden rounded-full border border-line-strong bg-raised text-xs font-semibold text-ink uppercase">
            {image ? (
              <img alt="" className="size-full object-cover" referrerPolicy="no-referrer" src={image} />
            ) : (
              (name.trim() || email).charAt(0)
            )}
          </span>
        </Button>
      }
    />
  );
}
