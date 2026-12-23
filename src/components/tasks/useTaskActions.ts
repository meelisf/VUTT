import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { useConfirm, useNotify } from '../../contexts/FeedbackContext';
import { ApiError } from '../../services/apiClient';
import {
  claimTask, closeTask, createTask, deleteTask, releaseTask, reopenTask, updateTask,
  type NewTask, type Task,
} from '../../services/tasksService';
import type { TaskAction } from './TaskRow';

/** Serveri vea kood → tõlkevõti. Loend on suletud, et tundmatu kood ei jõuaks kasutajani. */
const ERROR_KEYS: Record<string, string> = {
  task_not_found: 'errors.gone',
  not_claimable: 'errors.taken',
  not_claimed: 'errors.changed',
  task_closed: 'errors.changed',
  task_open: 'errors.changed',
  target_not_found: 'errors.target',
};

/** Ülesande toimingud koos kinnituse ja veateatega; `reload` värskendab kutsuja loendi. */
export function useTaskActions(token: string | null, reload: () => Promise<void>) {
  const { t } = useTranslation(['tasks', 'common']);
  const askConfirm = useConfirm();
  const notify = useNotify();

  const attempt = useCallback(async (fn: () => Promise<unknown>, success?: string) => {
    try {
      await fn();
    } catch (e) {
      const known = e instanceof ApiError ? ERROR_KEYS[e.message] : undefined;
      notify(t(known ?? 'errors.action'));
      // Kellegi teise muudatus: näita tegelikku seisu.
      if (known) await reload();
      return false;
    }
    if (success) notify(success, 'success');
    await reload();
    return true;
  }, [notify, reload, t]);

  const create = useCallback((data: NewTask) => attempt(() => createTask(token, data)), [attempt, token]);

  const act = useCallback(async (task: Task, action: TaskAction): Promise<boolean> => {
    switch (action.type) {
      case 'claim': return attempt(() => claimTask(token, task.id));
      case 'release': return attempt(() => releaseTask(token, task.id));
      case 'reopen': return attempt(() => reopenTask(token, task.id));
      case 'done': return attempt(() => closeTask(token, task.id, 'done'), action.quiet ? undefined : t('doneNotice'));
      case 'keep': return attempt(() => closeTask(token, task.id, 'kept', action.reason), t('doneNotice'));
      case 'edit': return attempt(() => updateTask(token, task.id, { text: action.text }));
      case 'publish':
        if (!await askConfirm({ message: t('publishConfirm'), confirmText: t('publish') })) return false;
        return attempt(() => updateTask(token, task.id, { private: false }));
      case 'delete':
        if (!await askConfirm({ message: t('deleteConfirm'), confirmText: t('common:buttons.delete'), variant: 'danger' })) return false;
        return attempt(() => deleteTask(token, task.id));
    }
  }, [askConfirm, attempt, t, token]);

  return { create, act };
}
