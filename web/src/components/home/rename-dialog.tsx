import { Dialog } from 'radix-ui';
import { type FormEvent, useState } from 'react';

import { Button } from '@/components/ui/button';
import { dialogClass, overlayClass } from '@/components/ui/dialog';

/** Mount it only while open, so that it starts from the current title. */
export function RenameDialog({
  title,
  onClose,
  onRename,
}: {
  title: string;
  onClose: () => void;
  onRename: (title: string) => Promise<void>;
}) {
  const [value, setValue] = useState(title);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const next = value.trim();
    if (!next || saving) return;
    setSaving(true);
    try {
      await onRename(next);
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }

  return (
    <Dialog.Root onOpenChange={(open) => !open && !saving && onClose()} open>
      <Dialog.Portal>
        <Dialog.Overlay className={overlayClass} />
        <Dialog.Content aria-describedby={undefined} className={dialogClass}>
          <Dialog.Title className="text-base font-semibold">Rename lesson</Dialog.Title>
          <form onSubmit={(event) => void submit(event)}>
            <input
              aria-label="Title"
              autoFocus
              className="mt-4 h-10 w-full rounded-control border border-line-strong bg-raised px-3 text-base outline-none focus:border-ink-faint sm:text-sm"
              maxLength={120}
              onChange={(event) => setValue(event.target.value)}
              onFocus={(event) => event.target.select()}
              value={value}
            />
            {error ? (
              <p className="mt-3 text-sm text-bad" role="alert">
                {error}
              </p>
            ) : null}
            <div className="mt-5 flex justify-end gap-2">
              <Button disabled={saving} onClick={onClose}>
                Cancel
              </Button>
              <Button disabled={saving || !value.trim()} type="submit" variant="primary">
                Save
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
