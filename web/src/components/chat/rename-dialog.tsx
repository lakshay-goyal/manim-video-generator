import { Dialog } from 'radix-ui';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { dialogClass, overlayClass } from '@/components/ui/dialog';

export function RenameDialog({
  open,
  onOpenChange,
  title,
  onRename,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  onRename: (title: string) => Promise<void>;
}) {
  return (
    <Dialog.Root onOpenChange={onOpenChange} open={open}>
      <Dialog.Portal>
        <Dialog.Overlay className={overlayClass} />
        <Dialog.Content
          aria-describedby={undefined}
          className={dialogClass}
        >
          <Dialog.Title className="text-[15px] font-semibold">Rename chat</Dialog.Title>
          <RenameForm onClose={() => onOpenChange(false)} onRename={onRename} title={title} />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function RenameForm({
  title,
  onRename,
  onClose,
}: {
  title: string;
  onRename: (title: string) => Promise<void>;
  onClose: () => void;
}) {
  const [value, setValue] = useState(title);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const next = value.trim();
    if (!next || next === title) return onClose();
    setSaving(true);
    try {
      await onRename(next);
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  };

  return (
    <form className="mt-4 grid gap-4" onSubmit={(e) => void submit(e)}>
      <input
        aria-label="Chat title"
        className="h-10 w-full rounded-control border border-line bg-raised px-3 text-sm outline-none focus:border-ink-faint"
        maxLength={120}
        onChange={(e) => setValue(e.target.value)}
        onFocus={(e) => e.target.select()}
        value={value}
      />
      {error ? (
        <p className="text-[13px] text-bad" role="alert">
          {error}
        </p>
      ) : null}
      <div className="flex justify-end gap-2">
        <Button onClick={onClose}>Cancel</Button>
        <Button disabled={saving || !value.trim()} type="submit" variant="primary">
          Save
        </Button>
      </div>
    </form>
  );
}
