import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { Plus, X } from 'lucide-react';
import { useUser } from '../../contexts/UserContext';
import { listTasksFor, onTasksChanged, type ScopedTasks, type TaskScope } from '../../services/tasksService';
import { isAtLeast } from '../../utils/roleUtils';
import { TasksIcon } from '../icons';
import TaskForm, { type TargetOption } from './TaskForm';
import TaskRow from './TaskRow';
import { splitByPage, type TaskContext, tasksReturnUrl } from './taskHelpers';
import { useTaskActions } from './useTaskActions';

interface Props {
  scope: TaskScope;
  /** Töölaual avatud leht. Lehe vahetus ei lae loendit uuesti: see on kogu teose kohta. */
  page?: { stem: string; number: number };
}

/** Teose või isiku ülesannete ikoon arvuga; klõps avab väikese akna (#957). */
const TasksButton: React.FC<Props> = ({ scope, page }) => {
  const { user, authToken } = useUser();
  if (!user || !authToken) return null;
  const id = 'person_id' in scope ? scope.person_id : scope.work_id;
  // `key`: teise teose või konto peale minnes algab kõik puhtalt.
  return <Inner key={`${authToken}|${id}`} scope={scope} page={page} token={authToken}
    username={user.username} canShare={isAtLeast(user.role, 'editor')} />;
};

const Inner: React.FC<Props & { token: string; username: string; canShare: boolean }> = ({
  scope, page, token, username, canShare,
}) => {
  const { t } = useTranslation('tasks');
  const [data, setData] = useState<ScopedTasks | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const personId = 'person_id' in scope ? scope.person_id : null;
  const workId = 'work_id' in scope ? scope.work_id : null;

  const requestRef = useRef(0);
  const load = useCallback(async () => {
    const request = ++requestRef.current;
    try {
      const result = await listTasksFor(token, personId ? { person_id: personId } : { work_id: workId! });
      if (request !== requestRef.current) return;
      setData(result);
      setFailed(false);
    } catch {
      if (request === requestRef.current) setFailed(true);
    }
  }, [token, personId, workId]);

  useEffect(() => {
    const requests = requestRef;
    void load();
    const off = onTasksChanged(() => void load());
    return () => { off(); requests.current++; };
  }, [load]);

  const { create, act } = useTaskActions(token, load);

  // Klõps kõrvale ja Esc sulgevad, aga pooleli teksti ei viska need ära.
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      const root = rootRef.current;
      if (!root || root.querySelector('textarea')) return;
      if (e instanceof KeyboardEvent) {
        if (e.key !== 'Escape' || document.querySelector('[data-feedback-layer="confirm"]')) return;
      } else if (root.contains(e.target as Node) || (e.target as Element).closest?.('[data-feedback-layer]')) return;
      setOpen(false);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', close);
    };
  }, [open]);

  const tasks = data?.tasks ?? [];
  // Ainult lingiga nähtav teos: lisada ei saa ja näidata pole midagi (ADR 0095 p 5).
  if (!data && !failed) return null;
  if (data && !data.can_add && tasks.length === 0) return null;

  const context: TaskContext = personId ? { person_id: personId } : { work_id: workId!, stem: page?.stem };
  const targets: TargetOption[] = personId
    ? [{ label: '', value: { kind: 'person', person_id: personId } }]
    : [
      ...(page ? [{ label: t('popover.thisPage', { page: page.number }), value: { kind: 'page' as const, work_id: workId!, stem: page.stem } }] : []),
      { label: t('popover.wholeWork'), value: { kind: 'work' as const, work_id: workId! } },
    ];
  const { here, elsewhere } = splitByPage(tasks, workId ? page?.stem : undefined);
  const groups = [
    { key: 'here', title: t('popover.here'), tasks: here },
    { key: 'elsewhere', title: workId ? t('popover.elsewhere') : null, tasks: elsewhere },
  ].filter(g => g.tasks.length > 0);

  const toggle = () => {
    if (!open) void load(); // vahepeal võis keegi teine midagi muuta
    setAdding(false);
    setOpen(!open);
  };

  return (
    <div ref={rootRef} className="relative font-sans">
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        aria-label={t('popover.open', { count: tasks.length })}
        title={t('title')}
        className={`flex min-w-8 items-center justify-center gap-1 rounded px-2 py-1 text-xs font-semibold hover:bg-primary-50 hover:text-primary-700 ${
          open ? 'bg-primary-50' : ''} ${tasks.length > 0 ? 'text-primary-700' : 'text-gray-400'}`}
      >
        <TasksIcon size={16} />
        {tasks.length > 0 && tasks.length}
      </button>
      {open && (
        <div
          role="dialog"
          aria-label={t('title')}
          className="fixed inset-x-3 top-16 z-[1100] max-h-[75vh] overflow-y-auto rounded-lg border border-gray-200 bg-white px-4 py-2 text-left shadow-xl sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:mt-1 sm:w-[26rem]"
        >
          <div className="flex items-center gap-2">
            <h2 className="mr-auto text-sm font-semibold text-gray-900">{t('title')}</h2>
            {data?.can_add && !adding && (
              <button type="button" onClick={() => setAdding(true)} className="inline-flex items-center gap-1 rounded px-2 py-1.5 text-sm font-medium text-primary-700 hover:bg-primary-50">
                <Plus size={15} />{t('add')}
              </button>
            )}
            <button type="button" onClick={() => setOpen(false)} aria-label={t('popover.close')} className="rounded p-1.5 text-gray-500 hover:bg-gray-100">
              <X size={16} />
            </button>
          </div>
          {adding && (
            <TaskForm
              targets={targets}
              canShare={canShare}
              onCancel={() => setAdding(false)}
              onSubmit={async task => {
                const ok = await create(task);
                if (ok) setAdding(false);
                return ok;
              }}
            />
          )}
          {failed && (
            <p className="py-3 text-sm text-red-700">
              {t('errors.load')}{' '}
              <button type="button" onClick={() => void load()} className="font-medium underline">{t('retry')}</button>
            </p>
          )}
          {data && tasks.length === 0 && !adding && <p className="py-3 text-sm text-gray-500">{t('popover.empty')}</p>}
          {groups.map(group => (
            <div key={group.key}>
              {group.title && <h3 className="pb-1 pt-2 text-xs font-semibold text-gray-600">{group.title}</h3>}
              <ul>{group.tasks.map(task => (
                <TaskRow key={task.id} task={task} username={username} onAction={act} context={context} />
              ))}</ul>
            </div>
          ))}
          <div className="border-t border-gray-100 py-1.5">
            <Link to={tasksReturnUrl()} className="text-sm text-primary-700 hover:underline">{t('popover.all')}</Link>
          </div>
        </div>
      )}
    </div>
  );
};

export default TasksButton;
