import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useSearchParams } from 'react-router-dom';
import { Loader2, Plus } from 'lucide-react';
import Header from '../components/Header';
import { ErrorBanner } from '../components/ErrorBanner';
import { TasksIcon } from '../components/icons';
import TaskForm from '../components/tasks/TaskForm';
import TaskRow from '../components/tasks/TaskRow';
import { filterTasks, groupTasks, rememberTasksUrl, type TargetFilter, type TaskTab } from '../components/tasks/taskHelpers';
import { useTaskActions } from '../components/tasks/useTaskActions';
import { useUser } from '../contexts/UserContext';
import { listTasks, type Task } from '../services/tasksService';
import { isAtLeast } from '../utils/roleUtils';

const KINDS: TargetFilter[] = ['', 'person', 'work', 'page'];

/** Ülesannete leht (#957, ADR 0095). Sakk, otsing ja filter on URL-is, et tagasi tulles avaneks sama vaade. */
const Tasks: React.FC = () => {
  const { t } = useTranslation(['tasks', 'common']);
  const { user, authToken, isLoading } = useUser();
  const [params, setParams] = useSearchParams();
  const [open, setOpen] = useState<Task[] | null>(null);
  const [closed, setClosed] = useState<Task[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [adding, setAdding] = useState(false);

  const canShare = isAtLeast(user?.role, 'editor');
  const tabs: TaskTab[] = canShare ? ['mine', 'shared', 'closed'] : ['mine', 'closed'];
  const wanted = params.get('tab') as TaskTab;
  const tab = tabs.includes(wanted) ? wanted : 'mine';
  const query = params.get('q') ?? '';
  const kind = KINDS.find(k => k === params.get('kind')) ?? '';

  const setParam = (key: 'tab' | 'q' | 'kind', value: string) => setParams(prev => {
    const next = new URLSearchParams(prev);
    if (value) next.set(key, value); else next.delete(key);
    return next;
  }, { replace: true });

  // Tagasitee ülesannete akna lingilt (`TasksButton`).
  const search = params.toString();
  useEffect(() => rememberTasksUrl(search ? `?${search}` : ''), [search]);

  // Ainult viimane päring kirjutab oleku: kiire topelttoiming ei too vana seisu tagasi.
  const requestRef = useRef(0);
  const load = useCallback(async () => {
    const request = ++requestRef.current;
    try {
      const [a, b] = await Promise.all([listTasks(authToken), listTasks(authToken, true)]);
      if (request !== requestRef.current) return;
      setOpen(a);
      setClosed(b);
      setFailed(false);
    } catch {
      if (request === requestRef.current) setFailed(true);
    }
  }, [authToken]);

  useEffect(() => {
    const requests = requestRef;
    if (authToken) void load();
    // Lahkumisel või konto vahetusel pooleli vastus enam olekut ei kirjuta.
    return () => { requests.current++; };
  }, [authToken, load]);

  const { create, act } = useTaskActions(authToken, load);

  const username = user?.username ?? '';
  const groups = useMemo(
    () => groupTasks(filterTasks((tab === 'closed' ? closed : open) ?? [], query, kind), tab, username),
    [tab, open, closed, query, kind, username],
  );

  if (isLoading) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <Loader2 className="w-8 h-8 animate-spin text-primary-600" />
      </div>
    );
  }
  if (!user) return <Navigate to="/" replace />;

  const count = (x: TaskTab) => {
    const source = x === 'closed' ? closed : open;
    return source ? groupTasks(source, x, username).reduce((n, g) => n + g.tasks.length, 0) : null;
  };
  const filtering = !!query.trim() || !!kind;

  return (
    <div className="min-h-screen bg-gray-50">
      <Header pageTitle={t('title')} pageTitleIcon={<TasksIcon size={20} className="text-primary-700" />} />
      <main className="mx-auto max-w-4xl px-4 py-8">
        <section className="rounded-lg border border-gray-200 bg-white px-4 pb-3 sm:px-6">
          <div className="flex flex-wrap items-center border-b border-gray-200">
            <div role="tablist" aria-label={t('title')} className="flex">
              {tabs.map(x => (
                <button
                  key={x}
                  type="button"
                  role="tab"
                  aria-selected={tab === x}
                  onClick={() => setParam('tab', x === 'mine' ? '' : x)}
                  className={`-mb-px border-b-2 px-3 py-3 text-sm font-medium ${tab === x
                    ? 'border-primary-600 text-primary-700' : 'border-transparent text-gray-500 hover:text-gray-800'}`}
                >
                  {t(`tabs.${x}`)}{count(x) !== null && <span className="ml-1.5 font-normal">{count(x)}</span>}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => setAdding(true)}
              className="ml-auto inline-flex items-center gap-1 rounded px-2 py-1.5 text-sm font-medium text-primary-700 hover:bg-primary-50"
            >
              <Plus size={16} />{t('add')}
            </button>
          </div>

          {adding && (
            <TaskForm
              canShare={canShare}
              onCancel={() => setAdding(false)}
              onSubmit={async data => {
                const ok = await create(data);
                if (ok) {
                  setAdding(false);
                  // Uus ülesanne peab kohe näha olema.
                  setParams(data.private ? {} : { tab: 'shared' }, { replace: true });
                }
                return ok;
              }}
            />
          )}

          <div className="flex flex-wrap gap-2 py-3">
            <input
              type="search"
              value={query}
              onChange={e => setParam('q', e.target.value)}
              aria-label={t('search')}
              placeholder={t('search')}
              className="min-w-48 flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
            />
            <select
              value={kind}
              onChange={e => setParam('kind', e.target.value)}
              aria-label={t('filter.label')}
              className="rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
            >
              {KINDS.map(k => <option key={k} value={k}>{t(`filter.${k || 'all'}`)}</option>)}
            </select>
          </div>

          {failed && (
            <div className="mb-3">
              <ErrorBanner message={t('errors.load')} />
              <button type="button" onClick={() => void load()} className="mt-2 text-sm font-medium text-primary-700 hover:underline">
                {t('retry')}
              </button>
            </div>
          )}
          {!open && !failed && (
            <div className="flex justify-center py-10"><Loader2 className="h-7 w-7 animate-spin text-primary-600" /></div>
          )}
          {open && groups.length === 0 && (
            <p className="py-8 text-center text-sm text-gray-500">{t(filtering ? 'empty.filtered' : `empty.${tab}`)}</p>
          )}
          {groups.map(group => (
            <div key={group.key} className="pb-3">
              {group.key !== 'closed' && <h2 className="py-1.5 text-sm font-semibold text-gray-600">{t(`groups.${group.key}`)}</h2>}
              <ul>{group.tasks.map(task => <TaskRow key={task.id} task={task} username={username} onAction={act} />)}</ul>
            </div>
          ))}
        </section>
      </main>
    </div>
  );
};

export default Tasks;
