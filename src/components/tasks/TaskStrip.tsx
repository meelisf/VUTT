import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useSearchParams } from 'react-router-dom';
import { Check, X } from 'lucide-react';
import { useUser } from '../../contexts/UserContext';
import { getTask, onTasksChanged, type Task } from '../../services/tasksService';
import { TasksIcon } from '../icons';
import { tasksReturnUrl } from './taskHelpers';
import { useTaskActions } from './useTaskActions';

/**
 * Ülesanne, mille lingilt siia tuldi (`?task=`). Lehe pööramine asendab URL-i ilma
 * parameetrita, seepärast jääb ülesanne olekusse, kuni objekt (`scope`) on sama.
 */
export function useActiveTask(scope: string | undefined): { id: string | null; dismiss: () => void } {
  const [params] = useSearchParams();
  const fromUrl = params.get('task');
  const [active, setActive] = useState<{ id: string; scope?: string } | null>(null);
  const [dismissed, setDismissed] = useState<string | null>(null);

  useEffect(() => {
    if (fromUrl) setActive({ id: fromUrl, scope });
  }, [fromUrl, scope]);

  const id = fromUrl ?? (active && active.scope === scope ? active.id : null);
  return { id: id === dismissed ? null : id, dismiss: useCallback(() => setDismissed(id), [id]) };
}

/** Riba lehe ülaservas nimekirjast tulijale: tehtuks märkimine ja tagasitee (#957). */
const TaskStrip: React.FC<{ id: string | null; onClose: () => void }> = ({ id, onClose }) => {
  const { user, authToken } = useUser();
  if (!id || !user || !authToken) return null;
  return <Strip key={`${authToken}|${id}`} id={id} token={authToken} onClose={onClose} />;
};

const Strip: React.FC<{ id: string; token: string; onClose: () => void }> = ({ id, token, onClose }) => {
  const { t } = useTranslation('tasks');
  const [task, setTask] = useState<Task | null>(null);
  const [busy, setBusy] = useState(false);
  const requestRef = useRef(0);

  const load = useCallback(async () => {
    const request = ++requestRef.current;
    // Kustutatud või võõras ülesanne: riba lihtsalt ei ole, leht ise töötab edasi.
    const result = await getTask(token, id).catch(() => null);
    if (request === requestRef.current) setTask(result);
  }, [token, id]);

  useEffect(() => {
    const requests = requestRef;
    void load();
    const off = onTasksChanged(() => void load());
    return () => { off(); requests.current++; };
  }, [load]);

  const { act } = useTaskActions(token, load);
  if (!task) return null;

  const open = task.status === 'open';
  const run = async (type: 'done' | 'reopen') => {
    setBusy(true);
    await act(task, { type, quiet: true });
    setBusy(false);
  };
  const button = 'shrink-0 rounded px-2 py-1 hover:bg-primary-100 disabled:opacity-50';

  return (
    <div role="region" aria-label={t('strip.label')} className="shrink-0 border-b border-primary-200 bg-primary-50 text-sm text-primary-900">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-2 gap-y-0.5 px-3 py-1 sm:flex-nowrap">
        {open ? <TasksIcon size={16} className="shrink-0" /> : <Check size={16} className="shrink-0" />}
        <span className="min-w-0 flex-1 basis-3/4 truncate sm:basis-0" title={task.text}>
          {!open && <b>{t('strip.done')} </b>}{task.text}
        </span>
        <button type="button" disabled={busy} onClick={() => run(open ? 'done' : 'reopen')} className={`${button} ${open ? 'font-semibold' : ''}`}>
          {t(open ? 'strip.markDone' : 'strip.undo')}
        </button>
        <Link to={tasksReturnUrl()} className={button}>{t('strip.back')}</Link>
        <button type="button" onClick={onClose} aria-label={t('strip.close')} className="ml-auto shrink-0 rounded p-1.5 hover:bg-primary-100 sm:ml-0">
          <X size={15} />
        </button>
      </div>
    </div>
  );
};

/** Isikukaardi variant, kus riba hoiab oma olekut ise. */
export const ScopedTaskStrip: React.FC<{ scope?: string }> = ({ scope }) => {
  const { id, dismiss } = useActiveTask(scope);
  return <TaskStrip id={id} onClose={dismiss} />;
};

export default TaskStrip;
