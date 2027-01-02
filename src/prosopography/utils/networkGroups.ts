// src/prosopography/utils/networkGroups.ts
/**
 * Võrgustiku rühmad (ADR 0097). Puhas loogika, DOM-ita testitav.
 * Kuni `BY_WORK_MAX` ühist teost: rühm = teos kõigi oma isikutega. Rohkem: rühm = roll,
 * milles isik fookusega seotud on. Isikukaardi seosed (perekond / muu) ja
 * korduvad seosed on eraldi; kordumine ei tähenda lähedust.
 */
import { KIND_ORDER, type VisibleNetwork, type VisiblePerson } from './network';
import type { NetworkEdge, NetworkWork, RelationKind } from '../services/networkService';

/** Kuni nii mitu teost mahub pildile eraldi kastidena. */
export const BY_WORK_MAX = 8;
export const REPEAT_MIN_WORKS = 2;
/** Pikast loendist näidatakse esmalt nii palju nimesid… */
export const GROUP_FOLD = 10;
/** …aga kokku ei volditaks ühe-kahe nime pärast. */
const FOLD_SLACK = 2;
/** Aastatulpade arvu piir; pikema ajavahemiku korral hõlmab tulp mitut aastat. */
const MAX_BARS = 50;

export type RoleGroupKey =
  | 'respondents' | 'praesides' | 'prefaced' | 'prefacers' | 'academicOther'
  | 'writtenTo' | 'writtenBy' | 'writtenMutual'
  | 'coauthors' | 'sharedWork' | 'mentions' | 'printers' | 'printedBy';

/** `count` = nimele lisatav ×n: teose rühmas kõik ühised teosed, rollirühmas selle rolli teosed. */
export interface GroupRow { person: VisiblePerson; kind: RelationKind; count: number; }
export interface WorkGroup { type: 'work'; key: string; work: NetworkWork | undefined; year: number | null; rows: GroupRow[]; focusRoles: string[]; }
export interface RoleGroup { type: 'role'; key: RoleGroupKey; kind: RelationKind; rows: GroupRow[]; works: string[]; }
export type NetworkGroup = WorkGroup | RoleGroup;

const rank = (k: RelationKind) => KIND_ORDER.indexOf(k);
const yearOf = (v: VisibleNetwork, workId: string, e?: NetworkEdge) => v.works.get(workId)?.year ?? e?.year ?? null;

/** Ühised teosed aasta järjekorras (aastata lõpus). Isik on igas oma teoses, tugevaima
 *  liigiga SELLES teoses; korduvad isikud eespool, et voltimine neid ei peidaks. */
export function workGroups(v: VisibleNetwork): WorkGroup[] {
  const groups = new Map<string, { rows: Map<string, GroupRow>; roles: Set<string>; year: number | null }>();
  for (const person of v.persons) {
    for (const e of person.edges) {
      const id = e.evidence?.work_id;
      if (!id) continue;
      if (!groups.has(id)) groups.set(id, { rows: new Map(), roles: new Set(), year: yearOf(v, id, e) });
      const g = groups.get(id)!;
      const row = g.rows.get(person.id);
      if (!row || rank(e.kind) < rank(row.kind)) g.rows.set(person.id, { person, kind: e.kind, count: person.workCount });
      for (const r of e.roles?.[v.focus.id] ?? []) g.roles.add(r);
    }
  }
  const repeated = (r: GroupRow) => (r.count >= REPEAT_MIN_WORKS ? 0 : 1);
  return [...groups].map(([key, g]): WorkGroup => ({
    type: 'work',
    key,
    work: v.works.get(key),
    year: g.year,
    focusRoles: [...g.roles].sort(),
    rows: [...g.rows.values()].sort((a, b) =>
      repeated(a) - repeated(b) || rank(a.kind) - rank(b.kind) || a.person.label.localeCompare(b.person.label)),
  })).sort((a, b) => (a.year ?? Infinity) - (b.year ?? Infinity) || a.key.localeCompare(b.key));
}

// Loojarollid nagu `network_rules.CREATOR`; siin ainult pealkirja valikuks, mitte liigi otsuseks
const CREATOR = new Set(['praeses', 'respondens', 'auctor', 'gratulator', 'dedicator', 'editor', 'aui', 'creator']);

/**
 * Serva rollirühm. LIIGI otsustab server (ADR 0056); siin valitakse liigi sees ainult
 * sõnastus fookuse vaatest. Pühenduse suund tuleb servast (from = kirjutaja).
 * Teoseta servad (pere) ei kuulu rühma — need isikud on perekonna kastis.
 */
export function roleGroupKey(e: NetworkEdge, focusId: string): RoleGroupKey | null {
  const other = e.from === focusId ? e.to : e.from;
  const mine = new Set(e.roles?.[focusId] ?? []);
  const their = new Set(e.roles?.[other] ?? []);
  switch (e.kind) {
    case 'academic':
      if (mine.has('praeses') && their.has('respondens')) return 'respondents';
      if (mine.has('respondens') && their.has('praeses')) return 'praesides';
      if (mine.has('aui') && their.has('auctor')) return 'prefaced';
      if (mine.has('auctor') && their.has('aui')) return 'prefacers';
      return 'academicOther';
    case 'dedicated':
      if (!e.directed) return 'writtenMutual';
      return e.from === focusId ? 'writtenTo' : 'writtenBy';
    case 'cotext':
      return [...mine].some(r => CREATOR.has(r)) && [...their].some(r => CREATOR.has(r)) ? 'coauthors' : 'sharedWork';
    case 'mention': return 'mentions';
    case 'printer': return mine.has('publisher') ? 'printedBy' : 'printers';
    default: return null;
  }
}

/** Rollirühmad isikute arvu järgi; rühma sees sagedasemad kaaslased eespool. */
export function roleGroups(v: VisibleNetwork): RoleGroup[] {
  const groups = new Map<RoleGroupKey, { kind: RelationKind; people: Map<string, { person: VisiblePerson; works: Set<string> }> }>();
  for (const person of v.persons) {
    for (const e of person.edges) {
      const id = e.evidence?.work_id;
      const key = id ? roleGroupKey(e, v.focus.id) : null;
      if (!id || !key) continue;
      if (!groups.has(key)) groups.set(key, { kind: e.kind, people: new Map() });
      const { people } = groups.get(key)!;
      if (!people.has(person.id)) people.set(person.id, { person, works: new Set() });
      people.get(person.id)!.works.add(id);
    }
  }
  return [...groups].map(([key, g]): RoleGroup => ({
    type: 'role',
    key,
    kind: g.kind,
    works: [...new Set([...g.people.values()].flatMap(p => [...p.works]))],
    rows: [...g.people.values()]
      .map(p => ({ person: p.person, kind: g.kind, count: p.works.size }))
      .sort((a, b) => b.count - a.count || a.person.label.localeCompare(b.person.label)),
  })).sort((a, b) => b.rows.length - a.rows.length || rank(a.kind) - rank(b.kind) || a.key.localeCompare(b.key));
}

export function networkGroups(v: VisibleNetwork): NetworkGroup[] {
  const works = new Set(v.edges.map(e => e.evidence?.work_id).filter(Boolean));
  return works.size <= BY_WORK_MAX ? workGroups(v) : roleGroups(v);
}

/** Isikul on nähtav pereserv. */
export function isKin(p: VisiblePerson): boolean {
  return p.edges.some(e => e.kind === 'family');
}

const byWorks = (a: VisiblePerson, b: VisiblePerson) => b.workCount - a.workCount || a.label.localeCompare(b.label);

/** Isikukaardile kantud seosed (perekond / muu): ainult siin on suhe ise kirjas. Siia ka
 *  isik, kelle seosel teost ei ole — muidu kaoks ta pildilt. */
export function familyPersons(v: VisibleNetwork): VisiblePerson[] {
  return v.persons.filter(p => isKin(p) || p.workCount === 0).sort(byWorks);
}

/** Vähemalt kahe ühise teosega isikud, kes ei ole juba perekonna all. See on KORDUMINE,
 *  mitte lähedus: kuningas, kellest kirjutati kaks teost, on samuti siin. */
export function repeatedPersons(v: VisibleNetwork): VisiblePerson[] {
  return v.persons.filter(p => !isKin(p) && p.workCount >= REPEAT_MIN_WORKS).sort(byWorks);
}

/** Milles isiku teoseseos seisneb: tema rollirühmad, rohkemate teostega ees. */
export function personTies(p: VisiblePerson, focusId: string): RoleGroupKey[] {
  const ties = new Map<RoleGroupKey, { works: Set<string>; kind: RelationKind }>();
  for (const e of p.edges) {
    const key = e.evidence ? roleGroupKey(e, focusId) : null;
    if (!key) continue;
    if (!ties.has(key)) ties.set(key, { works: new Set(), kind: e.kind });
    ties.get(key)!.works.add(e.evidence!.work_id);
  }
  return [...ties]
    .sort(([ka, a], [kb, b]) => b.works.size - a.works.size || rank(a.kind) - rank(b.kind) || ka.localeCompare(kb))
    .map(([key]) => key);
}

/** Mitu rida on volditud loendis näha. */
export function foldedCount(total: number): number {
  return total > GROUP_FOLD + FOLD_SLACK ? GROUP_FOLD : total;
}

/** Jagab järjestatud rühmad kahte tulpa: iga järgmine läheb lühemasse (hinnang volditud
 *  kõrgusest), nii et järjekord säilib kummaski tulbas ülalt alla. */
export function splitColumns(groups: NetworkGroup[]): [NetworkGroup[], NetworkGroup[]] {
  const cols: [NetworkGroup[], NetworkGroup[]] = [[], []];
  const height = [0, 0];
  for (const g of groups) {
    const i = height[0] <= height[1] ? 0 : 1;
    cols[i].push(g);
    height[i] += 4 + foldedCount(g.rows.length);
  }
  return cols;
}

export interface YearBar { from: number; to: number; count: number; }

/** Kõigi rühmade ühine ajavahemik, et tulbad oleksid rühmiti võrreldavad. */
export function yearRange(v: VisibleNetwork, groups: RoleGroup[]): [number, number] | null {
  const ys = groups.flatMap(g => g.works).map(w => yearOf(v, w)).filter((y): y is number => y !== null);
  return ys.length ? [Math.min(...ys), Math.max(...ys)] : null;
}

/** Rühma teosed aastate kaupa; aastata teosed eraldi loenduris, mitte vaikselt välja jäetud. */
export function yearBars(v: VisibleNetwork, g: RoleGroup, [min, max]: [number, number]): { bars: YearBar[]; undated: number } {
  const step = Math.ceil((max - min + 1) / MAX_BARS);
  const bars: YearBar[] = [];
  for (let y = min; y <= max; y += step) bars.push({ from: y, to: Math.min(max, y + step - 1), count: 0 });
  let undated = 0;
  for (const w of g.works) {
    const y = yearOf(v, w);
    if (y === null) undated += 1;
    else bars[Math.floor((y - min) / step)].count += 1;
  }
  return { bars, undated };
}
