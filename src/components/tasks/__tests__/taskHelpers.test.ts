import { describe, expect, it } from 'vitest';
import type { Task } from '../../../services/tasksService';
import { filterTasks, groupTasks, targetPath } from '../taskHelpers';

const me = { username: 'mina', name: 'Mina' };
const other = { username: 'teine', name: 'Jaan Kask' };
const task = (id: string, extra: Partial<Task> = {}): Task => ({
  id, text: id, private: false, check_kind: null, source: 'user', status: 'open', created_by: me,
  created_at: 1, assignee: null, closed_by: null, closed_at: null, reason: null, targets: [],
  can: { edit: true, delete: true, claim: true, release: false, publish: false }, ...extra,
});
const ids = (groups: ReturnType<typeof groupTasks>) => groups.map(g => [g.key, g.tasks.map(x => x.id)]);

describe('groupTasks', () => {
  const all = [task('vaba'), task('minul', { assignee: me }), task('teisel', { assignee: other }), task('isiklik', { private: true })];
  it('„Minu" = võetud + isiklikud', () => {
    expect(ids(groupTasks(all, 'mine', 'mina'))).toEqual([['claimed', ['minul']], ['private', ['isiklik']]]);
  });
  it('„Ühised" ei sisalda isiklikke; tühi rühm jääb välja', () => {
    expect(ids(groupTasks(all, 'shared', 'mina'))).toEqual([['free', ['vaba']], ['taken', ['minul', 'teisel']]]);
    expect(groupTasks([all[3]], 'shared', 'mina')).toEqual([]);
  });
  it('lõpetatud on viimane ees', () => {
    expect(ids(groupTasks([task('a', { closed_at: 1 }), task('b', { closed_at: 2 })], 'closed', 'mina')))
      .toEqual([['closed', ['b', 'a']]]);
  });
});

describe('filterTasks', () => {
  const list = [task('Seo isik', { targets: [{ kind: 'person', person_id: 'p', label: 'Arvid Moller', missing: false }] }),
    task('Peidetud', { targets: [{ kind: 'work', hidden: true }] })];
  it('otsib tekstist, sildist ja inimestest, iga sõna eraldi', () => {
    expect(filterTasks(list, 'moller SEO', '').map(x => x.id)).toEqual(['Seo isik']);
    expect(filterTasks(list, 'puudub', '')).toEqual([]);
  });
  it('filtreerib objekti liigi järgi', () => {
    expect(filterTasks(list, '', 'work').map(x => x.id)).toEqual(['Peidetud']);
  });
});

describe('targetPath', () => {
  it('leht viib õigele lehele; puuduv ja peidetud ei vii kuhugi', () => {
    const page = { kind: 'page', work_id: 'w', stem: 's', label: '' } as const;
    expect(targetPath({ ...page, page: 7, missing: false })).toBe('/work/w/7');
    expect(targetPath({ ...page, page: null, missing: true })).toBeNull();
    expect(targetPath({ kind: 'work', hidden: true })).toBeNull();
    expect(targetPath({ kind: 'person', person_id: 'vutt:P1', label: '', missing: false })).toBe('/persons/vutt:P1');
  });
});
