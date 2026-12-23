import type { Task, TaskTarget } from '../../services/tasksService';
import type { Page } from '../../types';
import { pageFileFromImageUrl } from '../../services/workImageService';

export type TaskTab = 'mine' | 'shared' | 'closed';
export type TargetFilter = '' | 'person' | 'work' | 'page';

export interface TaskGroup { key: 'claimed' | 'private' | 'free' | 'taken' | 'closed'; tasks: Task[] }

// Nagu töölaua `vutt_return_url`: nimekirja viimane seis (sakk, otsing, filter).
const RETURN_KEY = 'vutt_tasks_return';
export const rememberTasksUrl = (search: string) => sessionStorage.setItem(RETURN_KEY, search);
export const tasksReturnUrl = () => `/tasks${sessionStorage.getItem(RETURN_KEY) ?? ''}`;

/** Mille aknas ülesannet näidatakse; `stem` = praegu avatud leht. */
export type TaskContext = { person_id: string } | { work_id: string; stem?: string };

/** Kas objekti nimetada akna sees: tervikuna, ainult leheküljenumbriga või üldse mitte. */
export function targetInContext(target: TaskTarget, context?: TaskContext): 'full' | 'page' | 'none' {
  if (!context || target.hidden) return 'full';
  if (target.kind === 'person') return 'person_id' in context && target.person_id === context.person_id ? 'none' : 'full';
  if (!('work_id' in context) || target.work_id !== context.work_id) return 'full';
  return target.kind === 'page' && target.stem !== context.stem ? 'page' : 'none';
}

/** Teose akna rühmad: praeguse lehe ülesanded eespool. */
export function splitByPage(tasks: Task[], stem?: string): { here: Task[]; elsewhere: Task[] } {
  const isHere = (task: Task) => !!stem && task.targets.some(x => !x.hidden && x.kind === 'page' && x.stem === stem);
  return { here: tasks.filter(isHere), elsewhere: tasks.filter(x => !isHere(x)) };
}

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

/** Töölaua leht ülesande jaoks: tüvi pildi failinimest, sest number võib nihkuda. */
export function taskPage(page: Pick<Page, 'image_url' | 'page_number'>): { stem: string; number: number } | undefined {
  const file = pageFileFromImageUrl(page.image_url);
  return file ? { stem: file.replace(/\.[^.]+$/, ''), number: page.page_number } : undefined;
}
