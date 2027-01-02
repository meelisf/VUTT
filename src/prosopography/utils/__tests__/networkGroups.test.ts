import { describe, it, expect } from 'vitest';
import type { NetworkEdge, PersonNetwork, RelationKind } from '../../services/networkService';
import { applyFilters, DEFAULT_FILTER } from '../network';
import { BY_WORK_MAX, familyPersons, foldedCount, networkGroups, personTies, repeatedPersons, roleGroupKey, roleGroups, splitColumns, workGroups, yearBars, yearRange } from '../networkGroups';

const F = 'f';
const person = (id: string) => ({ id, label: id.toUpperCase(), birth_year: null, death_year: null, origin: null });
const edge = (from: string, work: string | null, kind: RelationKind = 'cotext'): NetworkEdge => ({
  kind, from, to: F, directed: false, year: null, place: null, roles: { [F]: ['auctor'] },
  evidence: work ? { work_id: work, pages: [] } : null,
});
const build = (years: Record<string, number | null>, edges: NetworkEdge[]) => applyFilters({
  focus: person(F), persons: [...new Set(edges.map(e => e.from))].map(person),
  works: Object.entries(years).map(([work_id, year]) => ({ work_id, title: work_id, year, place: null, genres: [], restricted: false })),
  edges,
} as PersonNetwork, DEFAULT_FILTER);

describe('workGroups', () => {
  it('teosed aasta järjekorras, aastata lõpus; isik igas oma teoses', () => {
    const g = workGroups(build({ w1: null, w2: 1650, w3: 1617 }, [edge('a', 'w1'), edge('a', 'w2'), edge('b', 'w3')]));
    expect(g.map(x => x.key)).toEqual(['w3', 'w2', 'w1']);
    expect(g.map(x => x.rows.map(r => r.person.id))).toEqual([['b'], ['a'], ['a']]);
    expect(g[0].focusRoles).toEqual(['auctor']);
  });
  it('liik on tugevaim SELLES teoses ja isik ei kordu rühmas; korduvad isikud eespool', () => {
    const g = workGroups(build({ w1: 1600, w2: 1601 }, [
      edge('a', 'w1', 'dedicated'), edge('z', 'w1'), edge('z', 'w1', 'mention'), edge('z', 'w2', 'academic'),
    ]));
    expect(g[0].rows.map(r => [r.person.id, r.kind])).toEqual([['z', 'cotext'], ['a', 'dedicated']]);
    expect(g[1].rows.map(r => r.kind)).toEqual(['academic']);
  });
  it('perekond eraldi korduvatest; ühe teosega isik kummaski mitte, teoseta isik ei kao', () => {
    const v = build({ w1: 1600, w2: 1601 }, [edge('a', 'w1'), edge('b', 'w1'), edge('b', 'w2'),
      edge('k', null, 'family'), edge('s', null, 'family'), edge('s', 'w1'), edge('s', 'w2')]);
    expect(familyPersons(v).map(p => p.id)).toEqual(['s', 'k']);
    expect(repeatedPersons(v).map(p => p.id)).toEqual(['b']);
  });
  it('kuni 8 teost rühmad teoste, üle selle rollide kaupa; ainult sugulased → rühmi pole', () => {
    const n = (k: number) => build(Object.fromEntries(Array.from({ length: k }, (_, i) => [`w${i}`, 1600])),
      Array.from({ length: k }, (_, i) => edge('a', `w${i}`)));
    expect(networkGroups(n(BY_WORK_MAX)).map(g => g.type)).toEqual(Array(BY_WORK_MAX).fill('work'));
    expect(networkGroups(n(BY_WORK_MAX + 1)).map(g => g.type)).toEqual(['role']);
    expect(networkGroups(build({}, [edge('k', null, 'family')]))).toEqual([]);
  });
  it('voltimine ei peida ühte-kahte nime', () => {
    expect([10, 12, 13, 28].map(foldedCount)).toEqual([10, 12, 10, 10]);
  });
  it('tulbad: ükski teos ei kao, aastad kasvavad kummaski tulbas', () => {
    const g = workGroups(build({ w1: 1601, w2: 1602, w3: 1603, w4: 1604 }, ['w1', 'w2', 'w3', 'w4'].map(w => edge('a', w))));
    const [l, r] = splitColumns(g);
    expect([...l, ...r].map(x => x.key).sort()).toEqual(['w1', 'w2', 'w3', 'w4']);
    for (const c of [l, r]) expect(c.map(x => (x as { year: number }).year)).toEqual([...c.map(x => (x as { year: number }).year)].sort());
  });
});

describe('rollirühmad', () => {
  const re = (kind: RelationKind, mine: string[], their: string[], over: Partial<NetworkEdge> = {}): NetworkEdge =>
    ({ ...edge('a', 'w1', kind), roles: { [F]: mine, a: their }, ...over });
  it.each([
    [re('academic', ['praeses'], ['respondens']), 'respondents'],
    [re('academic', ['respondens'], ['praeses']), 'praesides'],
    [re('academic', ['aui', 'gratulator'], ['auctor']), 'prefaced'],
    [re('academic', ['auctor'], ['aui']), 'prefacers'],
    [re('academic', ['praeses'], ['participant']), 'academicOther'],
    [re('dedicated', ['subject'], ['auctor'], { directed: true }), 'writtenBy'],
    [re('dedicated', ['auctor'], ['subject'], { directed: true, from: F, to: 'a' }), 'writtenTo'],
    [re('dedicated', ['auctor', 'subject'], ['auctor', 'subject']), 'writtenMutual'],
    [re('cotext', ['aui'], ['gratulator']), 'coauthors'],
    [re('cotext', ['subject'], ['dedicator']), 'sharedWork'],
    [re('mention', ['auctor'], ['mentioned']), 'mentions'],
    [re('printer', ['auctor'], ['publisher']), 'printers'],
    [re('printer', ['publisher'], ['auctor']), 'printedBy'],
    [re('family', [], []), null],
  ])('%#: %s', (e, key) => { expect(roleGroupKey(e, F)).toBe(key); });

  it('sama isik mitmes rühmas; ×n loeb selle rolli teoseid, osad sama teost ei topelda', () => {
    const v = build({ w1: 1640, w2: 1641, w3: 1642 }, [
      re('academic', ['praeses'], ['respondens']), re('academic', ['praeses'], ['respondens']),
      re('cotext', ['gratulator'], ['gratulator'], { evidence: { work_id: 'w2', pages: [] } }),
      re('cotext', ['gratulator'], ['gratulator'], { evidence: { work_id: 'w3', pages: [] } }),
    ]);
    expect(roleGroups(v).map(g => [g.key, g.rows[0].count, g.works.length])).toEqual([['respondents', 1, 1], ['coauthors', 2, 2]]);
  });
  it('seose sisu: rohkemate teostega roll ees, iga roll üks kord', () => {
    const v = build({ w1: 1640, w2: 1641, w3: 1642 }, [
      re('academic', ['praeses'], ['respondens']),
      re('cotext', ['gratulator'], ['gratulator'], { evidence: { work_id: 'w2', pages: [] } }),
      re('cotext', ['gratulator'], ['gratulator'], { evidence: { work_id: 'w3', pages: [] } }),
    ]);
    expect(personTies(v.persons[0], F)).toEqual(['coauthors', 'respondents']);
  });
  it('aastatulbad: ühine vahemik, aastata teosed loendatud, pikk vahemik rühmitatud', () => {
    const v = build({ w1: 1600, w2: 1719, w3: null }, ['w1', 'w2', 'w3'].map(w => edge('a', w)));
    const g = roleGroups(v);
    const range = yearRange(v, g)!;
    expect(range).toEqual([1600, 1719]);
    const { bars, undated } = yearBars(v, g[0], range);
    expect(bars.length).toBeLessThanOrEqual(50);
    expect(bars.reduce((n, b) => n + b.count, 0) + undated).toBe(3);
    expect(undated).toBe(1);
    expect(bars.at(-1)!.to).toBe(1719);
    expect(bars.at(-1)!.count).toBe(1);
  });
});
