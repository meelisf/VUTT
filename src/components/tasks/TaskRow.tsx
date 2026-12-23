import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { BookOpen, FileText, Lock, MoreHorizontal, User } from 'lucide-react';
import type { Task, TaskTarget } from '../../services/tasksService';
import { targetInContext, targetPath, type TaskContext } from './taskHelpers';
import { TASK_TEXT_MAX } from './TaskForm';

export type TaskAction =
  | { type: 'claim' | 'release' | 'reopen' | 'publish' | 'delete' | 'done' }
  | { type: 'keep'; reason: string }
  | { type: 'edit'; text: string };

interface Props {
  task: Task;
  username: string;
  /** `true` = õnnestus; muidu jääb reasisene vorm avatuks. */
  onAction: (task: Task, action: TaskAction) => Promise<boolean>;
  /** Teose või isiku enda aknas: tema nime ei korrata ja toimingud on teksti all. */
  context?: TaskContext;
}

const TARGET_ICON = { person: User, work: BookOpen, page: FileText };
const REASON_MAX = 1000;

/**
 * Värv = kelle käes (vaba ülesanne on värvita). Kollane, roheline ja punane on VUTT-is
 * hõivatud (salvestamata/Töös, Valmis, kustutamine). Olek on alati ka sõnadega kirjas.
 */
const HOLDER_STYLE = {
  private: { bar: 'bg-violet-500', badge: 'bg-violet-50 text-violet-800' },
  mine: { bar: 'bg-primary-600', badge: 'bg-primary-50 text-primary-800' },
  other: { bar: 'bg-gray-300', badge: 'bg-gray-100 text-gray-700' },
};

const Target: React.FC<{ target: TaskTarget; context?: TaskContext }> = ({ target, context }) => {
  const { t } = useTranslation('tasks');
  const Icon = TARGET_ICON[target.kind];
  const show = targetInContext(target, context);
  if (show === 'none') return null;
  if (target.hidden) {
    return <span className="inline-flex items-center gap-1"><Icon size={13} />{t('target.hidden')}</span>;
  }
  // Leheküljenumber jääb lõikamisest välja: pika pealkirja korral on just see oluline.
  const page = target.kind === 'page' && target.page ? t('target.page', { page: target.page }) : null;
  const path = targetPath(target);
  return (
    <span className="inline-flex min-w-0 max-w-full items-center gap-1 sm:max-w-md">
      <Icon size={13} className="shrink-0" />
      {path
        ? (
          <Link to={path} title={target.label} className="flex min-w-0 text-primary-700 hover:underline">
            {show === 'full' && <span className="truncate">{target.label}</span>}
            {page && <span className="shrink-0 whitespace-pre">{show === 'full' && ', '}{page}</span>}
          </Link>
        ) : show === 'full' && <span className="truncate" title={target.label}>{target.label}</span>}
      {target.missing && <span className="shrink-0">({t(`target.missing.${target.kind}`)})</span>}
    </span>
  );
};

const TaskRow: React.FC<Props> = ({ task, username, onAction, context }) => {
  const { t, i18n } = useTranslation(['tasks', 'common']);
  const [menuOpen, setMenuOpen] = useState(false);
  const [draft, setDraft] = useState<{ mode: 'edit' | 'keep'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !menuRef.current?.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', close);
    };
  }, [menuOpen]);

  const run = async (action: TaskAction) => {
    if (busy) return;
    setMenuOpen(false);
    setBusy(true);
    const ok = await onAction(task, action);
    setBusy(false);
    if (ok) setDraft(null);
  };

  const date = (seconds: number) =>
    new Date(seconds * 1000).toLocaleDateString(i18n.language === 'en' ? 'en-GB' : 'et-EE');
  const open = task.status === 'open';
  const mine = task.assignee?.username === username;
  const holder = !open ? null : task.private ? 'private' : mine ? 'mine' : task.assignee ? 'other' : null;
  const link = 'rounded px-2 py-1 text-sm text-primary-700 hover:bg-primary-50 disabled:opacity-50';
  const item = context ? 'rounded px-2 py-1 text-sm hover:bg-gray-100' : 'block w-full px-3 py-2 text-left text-sm hover:bg-gray-100';
  const reason = task.reason === 'merged' ? t('reasonMerged') : task.reason;

  return (
    <li className={`relative flex items-start gap-x-3 border-t border-gray-100 py-3 pl-3 ${context ? 'flex-wrap' : ''} ${busy ? 'opacity-60' : ''}`}>
      {holder && <span aria-hidden="true" className={`absolute inset-y-2.5 left-0 w-1 rounded-full ${HOLDER_STYLE[holder].bar}`} />}
      <input
        type="checkbox"
        checked={!open}
        disabled={busy}
        onChange={() => run({ type: open ? 'done' : 'reopen' })}
        aria-label={t(open ? 'markDone' : 'reopenLabel', { text: task.text })}
        className="mt-1 h-4 w-4 shrink-0 cursor-pointer rounded border-gray-400 text-primary-600 focus:ring-primary-500"
      />
      <div className="min-w-0 flex-1">
        {draft ? (
          <form onSubmit={e => {
            e.preventDefault();
            const text = draft.text.trim();
            if (text) run(draft.mode === 'edit' ? { type: 'edit', text } : { type: 'keep', reason: text });
          }}>
            {draft.mode === 'keep' && <p className="text-sm text-gray-900 whitespace-pre-wrap break-words">{task.text}</p>}
            <textarea
              autoFocus
              rows={2}
              aria-label={t(draft.mode === 'edit' ? 'form.text' : 'keepReason')}
              placeholder={draft.mode === 'keep' ? t('keepReason') : undefined}
              maxLength={draft.mode === 'edit' ? TASK_TEXT_MAX : REASON_MAX}
              value={draft.text}
              onChange={e => setDraft({ ...draft, text: e.target.value })}
              className="mt-1 w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
            />
            <div className="flex gap-1">
              <button type="submit" disabled={busy || !draft.text.trim()} className={`${link} font-medium`}>
                {draft.mode === 'edit' ? t('common:buttons.save') : t('keepConfirm')}
              </button>
              <button type="button" onClick={() => setDraft(null)} className="rounded px-2 py-1 text-sm text-gray-600 hover:bg-gray-100">
                {t('common:buttons.cancel')}
              </button>
            </div>
          </form>
        ) : (
          <p className={`text-sm whitespace-pre-wrap break-words ${open ? 'text-gray-900' : 'text-gray-600'}`}>{task.text}</p>
        )}
        {!open && reason && (
          <p className="mt-0.5 text-sm text-gray-700 whitespace-pre-wrap break-words">
            {task.status === 'kept' && <span className="font-medium">{t('keptPrefix')} </span>}{reason}
          </p>
        )}
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-500">
          {holder && (
            <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-medium ${HOLDER_STYLE[holder].badge}`}>
              {holder === 'private' && <Lock size={12} />}
              {holder === 'private' ? t('onlyMe') : holder === 'mine' ? t('yours') : t('takenBy', { name: task.assignee?.name })}
            </span>
          )}
          {task.targets.map((target, i) => <Target key={i} target={target} context={context} />)}
          {open || !task.closed_at
            ? <span>{t('addedBy', { name: task.created_by.name, date: date(task.created_at) })}</span>
            : <span>{task.closed_by
              ? t('closedBy', { name: task.closed_by.name, date: date(task.closed_at) })
              : t('closedAuto', { date: date(task.closed_at) })}</span>}
          {!open && task.private && <span className="inline-flex items-center gap-1"><Lock size={12} />{t('onlyMe')}</span>}
        </div>
      </div>
      {!draft && (
        <div className={!context ? 'flex shrink-0 items-center gap-1'
          // Aknas on „Võtan endale" oma real; ainult menüünupp mahub teksti kõrvale.
          : task.can.claim ? 'ml-5 flex w-full flex-wrap items-center gap-1 pt-1' : 'contents'}>
          {task.can.claim && (
            <button type="button" disabled={busy} onClick={() => run({ type: 'claim' })} className={link}>{t('claim')}</button>
          )}
          {(open || task.can.delete) && (
            <div className={context ? 'contents' : 'relative'} ref={menuRef}>
              <button
                type="button"
                disabled={busy}
                aria-label={t('more', { text: task.text })}
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen(v => !v)}
                className="rounded p-1.5 text-gray-500 hover:bg-gray-100"
              >
                <MoreHorizontal size={16} />
              </button>
              {menuOpen && (
                // Aknas on menüü reas, sest akna keritav ala lõikaks hüpiku ära.
                <div className={context ? `flex w-full flex-wrap gap-1 text-gray-700 ${task.can.claim ? '' : 'pl-5'}`
                  : 'absolute right-0 top-full z-[110] mt-1 min-w-40 rounded-lg border border-gray-200 bg-white py-1 text-gray-700 shadow-lg'}>
                  {task.can.release && <button type="button" onClick={() => run({ type: 'release' })} className={item}>{t('release')}</button>}
                  {open && task.can.edit && <button type="button" onClick={() => { setMenuOpen(false); setDraft({ mode: 'edit', text: task.text }); }} className={item}>{t('edit')}</button>}
                  {task.can.publish && <button type="button" onClick={() => run({ type: 'publish' })} className={item}>{t('publish')}</button>}
                  {open && <button type="button" onClick={() => { setMenuOpen(false); setDraft({ mode: 'keep', text: '' }); }} className={item}>{t('keep')}</button>}
                  {task.can.delete && <button type="button" onClick={() => run({ type: 'delete' })} className={`${item} text-red-600`}>{t('common:buttons.delete')}</button>}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </li>
  );
};

export default TaskRow;
