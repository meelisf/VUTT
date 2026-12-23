import React, { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import type { NewTask, TaskTargetInput } from '../../services/tasksService';

export const TASK_TEXT_MAX = 2000;

export interface TargetOption { label: string; value: TaskTargetInput }

interface Props {
  /** Millega saab siduda; esimene on vaikimisi. Ilma selleta on ülesanne üldine. */
  targets?: TargetOption[];
  /** Kaastööline saab luua ainult isikliku ülesande (ADR 0095 p 5). */
  canShare: boolean;
  /** `true` = õnnestus, vorm tühjeneb; ebaõnnestumisel jääb tekst alles. */
  onSubmit: (data: NewTask) => Promise<boolean>;
  onCancel: () => void;
}

const TaskForm: React.FC<Props> = ({ targets, canShare, onSubmit, onCancel }) => {
  const { t } = useTranslation(['tasks', 'common']);
  const id = useId();
  const [text, setText] = useState('');
  const [isPrivate, setIsPrivate] = useState(!canShare);
  // Külmutatud avamise hetkel: lehe pööramine ei tohi pooleli ülesannet teise lehega siduda.
  const [options] = useState(targets ?? []);
  const [chosen, setChosen] = useState(0);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    const ok = await onSubmit({
      text: text.trim(), private: isPrivate, ...(options.length > 0 && { targets: [options[chosen].value] }),
    });
    setBusy(false);
    if (ok) setText('');
  };

  return (
    <form onSubmit={submit} className="my-3 rounded-lg bg-gray-50 border border-gray-200 p-4">
      <label htmlFor={id} className="block text-sm font-medium text-gray-700 mb-1">{t('form.text')}</label>
      <textarea
        id={id}
        autoFocus
        rows={3}
        maxLength={TASK_TEXT_MAX}
        value={text}
        onChange={e => setText(e.target.value)}
        className="w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
      />
      {options.length > 1 && (
        <label className="mt-2 flex items-center gap-2 text-sm text-gray-700">
          {t('form.target')}
          <select
            value={chosen}
            onChange={e => setChosen(Number(e.target.value))}
            className="rounded-md border border-gray-300 bg-white px-2 py-1 text-sm"
          >
            {options.map((o, i) => <option key={o.label} value={i}>{o.label}</option>)}
          </select>
        </label>
      )}
      <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm text-gray-700">
          <input
            type="checkbox"
            checked={isPrivate}
            disabled={!canShare}
            onChange={e => setIsPrivate(e.target.checked)}
            className="h-4 w-4 rounded border-gray-300 text-primary-600 focus:ring-primary-500"
          />
          {t('onlyMe')}
          <span className="text-gray-500">{t(isPrivate ? 'form.privateHint' : 'form.sharedHint')}</span>
        </label>
        <div className="ml-auto flex gap-2">
          <button type="button" onClick={onCancel} className="rounded-md px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-200">
            {t('common:buttons.cancel')}
          </button>
          <button
            type="submit"
            disabled={busy || !text.trim()}
            className="inline-flex items-center gap-1.5 rounded-md bg-primary-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-primary-700 disabled:opacity-50"
          >
            {busy && <Loader2 size={14} className="animate-spin" />}
            {t('add')}
          </button>
        </div>
      </div>
    </form>
  );
};

export default TaskForm;
