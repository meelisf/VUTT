import type { Task, TaskTarget } from '../../services/tasksService';

export type TaskTab = 'mine' | 'shared' | 'closed';
export type TargetFilter = '' | 'person' | 'work' | 'page';

export interface TaskGroup { key: 'claimed' | 'private' | 'free' | 'taken' | 'closed'; tasks: Task[] }

/** Objekti leht VUTT-is; kustutatud või peidetud objektil linki ei ole. */
export function targetPath(target: TaskTarget): string | null {
  if (target.hidden) return null;
  if (target.kind === 'person') return target.missing ? null : `/persons/${target.person_id}`;
  if (target.kind === 'page' && target.page) return `/work/${target.work_id}/${target.page}`;
  // Kadunud leht: teos ise võib alles olla, aga vale lehe avamine eksitaks.
  return target.missing ? null : `/work/${target.work_id}`;
}

export function filterTasks(tasks: Task[], query: string, kind: TargetFilter): Task[] {
  const words = query.toLocaleLowerCase('et').split(/\s+/).filter(Boolean);
  return tasks.filter(task => {
    if (kind && !task.targets.some(x => x.kind === kind)) return false;
    const haystack = [task.text, task.reason ?? '', task.created_by.name, task.assignee?.name ?? '',
      ...task.targets.map(x => (x.hidden ? '' : x.label))].join(' ').toLocaleLowerCase('et');
    return words.every(w => haystack.includes(w));
  });
}

/** Saki rühmad; tühjad jäävad välja. */
export function groupTasks(tasks: Task[], tab: TaskTab, username: string): TaskGroup[] {
  const shared = tasks.filter(x => !x.private);
  const groups: TaskGroup[] = tab === 'closed'
    ? [{ key: 'closed', tasks: [...tasks].sort((a, b) => (b.closed_at ?? 0) - (a.closed_at ?? 0)) }]
    : tab === 'mine'
      ? [{ key: 'claimed', tasks: shared.filter(x => x.assignee?.username === username) },
        { key: 'private', tasks: tasks.filter(x => x.private) }]
      : [{ key: 'free', tasks: shared.filter(x => !x.assignee) },
        { key: 'taken', tasks: shared.filter(x => x.assignee) }];
  return groups.filter(g => g.tasks.length > 0);
}
