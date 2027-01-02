// src/prosopography/components/relations/RelationsNetwork.tsx
/**
 * Isiku võrgustik rühmade kaupa (ADR 0097): keskel fookus, all perekond ja
 * korduvad seosed, kahel pool rühmad.
 * Kuni 8 ühist teost → rühm on teos, rohkem → rühm on roll (koos aastatulpadega).
 * Sama isik süttib kõigis rühmades korraga; klõps kinnitab ühise hüpikkaardi. Tulbad
 * algavad ülalt, et loendi avamine teisi kaste ei nihutaks. Kitsal ekraanil virnas,
 * ühendusjooned peidus.
 */
import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { kinLabel, type VisibleNetwork, type VisiblePerson } from '../../utils/network';
import {
  familyPersons, foldedCount, networkGroups, personTies, repeatedPersons, splitColumns, yearBars, yearRange,
  type GroupRow, type NetworkGroup, type RoleGroup, type WorkGroup,
} from '../../utils/networkGroups';
import { distinguishingText } from '../../utils/distinguishing';
import { KIND_COLOR, KindMark } from './kindStyle';
import type { usePopover } from './RelationPopover';

interface Props {
  net: VisibleNetwork;
  popover: ReturnType<typeof usePopover>;
  highlight: string | null;
  onHighlight: (id: string | null) => void;
}

/** Väiksemal rühmal aastatulbad midagi juurde ei ütle. */
const BARS_MIN_WORKS = 6;

const YearBars: React.FC<{ net: VisibleNetwork; group: RoleGroup; range: [number, number] }> = ({ net, group, range }) => {
  const { t } = useTranslation(['prosopography']);
  const { bars, undated } = yearBars(net, group, range);
  const max = Math.max(1, ...bars.map(b => b.count));
  return (
    <div className="mt-1.5" data-testid="year-bars">
      <div className="flex h-6 items-end gap-px" aria-hidden="true">
        {bars.map(b => (
          <span key={b.from} className="flex h-full flex-1 items-end" title={`${b.from === b.to ? b.from : `${b.from}–${b.to}`}: ${b.count}`}>
            <span className="w-full" style={{ height: `${(100 * b.count) / max}%`, backgroundColor: KIND_COLOR[group.kind] }} />
          </span>
        ))}
      </div>
      <div className="flex justify-between text-[10px] tabular-nums text-gray-500">
        <span>{range[0]}</span>
        {undated > 0 && <span>{t('network.undated')}: {undated}</span>}
        <span>{range[1]}</span>
      </div>
    </div>
  );
};

const RelationsNetwork: React.FC<Props> = ({ net, popover, highlight, onHighlight }) => {
  const { t, i18n } = useTranslation(['prosopography', 'workspace']);
  const lang = i18n.language?.slice(0, 2) ?? 'et';
  const groups = useMemo(() => networkGroups(net), [net]);
  const family = useMemo(() => familyPersons(net), [net]);
  const repeated = useMemo(() => repeatedPersons(net), [net]);
  const [left, right] = useMemo(() => splitColumns(groups), [groups]);
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const range = useMemo(() => yearRange(net, groups.filter((g): g is RoleGroup => g.type === 'role')), [net, groups]);
  const single = groups.length <= 1;
  const byRole = groups[0]?.type === 'role';
  const active = popover.state?.pinned ? popover.state.personId : highlight;

  // Ühendusjooned mõõdetakse paigutusest; olek muutub ainult siis, kui joon päriselt nihkus
  const gridRef = useRef<HTMLDivElement>(null);
  const focusRef = useRef<HTMLDivElement>(null);
  const [lines, setLines] = useState('');
  const measure = () => {
    const grid = gridRef.current?.getBoundingClientRect();
    const f = focusRef.current?.getBoundingClientRect();
    if (!grid || !f) return;
    const d = [...gridRef.current!.querySelectorAll('[data-group]')].map(el => {
      const r = el.getBoundingClientRect();
      const onLeft = r.left < f.left;
      const x1 = Math.round((onLeft ? f.left : f.right) - grid.left);
      const x2 = Math.round((onLeft ? r.right : r.left) - grid.left);
      const y1 = Math.round(f.top + f.height / 2 - grid.top);
      const y2 = Math.round(r.top + 18 - grid.top);
      const mx = (x1 + x2) / 2;
      return `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;
    }).join(' ');
    setLines(prev => (prev === d ? prev : d));
  };
  useLayoutEffect(measure);
  useEffect(() => {
    if (typeof ResizeObserver === 'undefined' || !gridRef.current) return;
    const ro = new ResizeObserver(measure);
    ro.observe(gridRef.current);
    return () => ro.disconnect();
  }, []);

  const nameProps = (id: string) => ({
    type: 'button' as const,
    'data-person': id,
    'data-lit': String(active === id),
    onMouseEnter: (e: React.MouseEvent) => { onHighlight(id); popover.hover(id, e); },
    onMouseLeave: () => { onHighlight(null); popover.leave(); },
    onFocus: () => onHighlight(id),
    onBlur: () => onHighlight(null),
    onClick: (e: React.MouseEvent) => popover.pin(id, e),
  });
  const lit = (id: string) => (active === id ? 'bg-amber-200' : 'hover:bg-gray-100');

  const toggle = (id: string) => setOpen(prev => {
    const next = new Set(prev);
    if (!next.delete(id)) next.add(id);
    return next;
  });

  const more = (key: string, total: number) => {
    const hidden = total - foldedCount(total);
    return hidden > 0 && (
      <button type="button" onClick={() => toggle(key)} aria-expanded={open.has(key)}
        className="mt-0.5 px-1 text-[11px] text-primary-700 hover:underline">
        {open.has(key) ? t('network.showLess') : t('network.showMore', { count: hidden })}
      </button>
    );
  };
  function visibleRows<T>(key: string, rows: T[]): T[] {
    return open.has(key) ? rows : rows.slice(0, foldedCount(rows.length));
  }

  const workHead = (g: WorkGroup) => {
    const title = g.work?.title ?? g.key;
    const roles = g.focusRoles.map(r => t(`workspace:metadata.roles.${r}`, { defaultValue: r })).join(', ');
    const meta = [g.work?.place?.label, roles && t('network.focusRole', { roles })].filter(Boolean).join(' · ');
    return (
      <>
        <h5 className="line-clamp-2 text-xs font-semibold leading-snug text-gray-900" title={title}>
          <span className="mr-1 tabular-nums text-primary-700">{g.year ?? '?'}</span>
          {g.work && !g.work.restricted
            ? <Link to={`/work/${g.key}/1`} className="hover:underline">{title}</Link>
            : title}
        </h5>
        {(meta || g.work?.restricted) && (
          <div className="text-[11px] text-gray-500">
            {meta}{g.work?.restricted && ` (${t('network.restricted')})`}
          </div>
        )}
      </>
    );
  };

  const roleHead = (g: RoleGroup) => (
    <>
      <h5 className="flex items-start gap-1.5 text-xs font-semibold leading-snug text-gray-900">
        <svg width={12} height={12} className="mt-0.5 shrink-0" role="img" aria-label={t(`network.kinds.${g.kind}`)}>
          <KindMark kind={g.kind} r={4.5} x={6} y={6} />
        </svg>
        {t(`network.groups.${g.key}`)}
      </h5>
      <div className="text-[11px] text-gray-500">
        {t('network.groupPersons', { count: g.rows.length })} · {t('network.groupWorks', { count: g.works.length })}
      </div>
      {range && range[0] < range[1] && g.works.length >= BARS_MIN_WORKS && <YearBars net={net} group={g} range={range} />}
    </>
  );

  const row = ({ person, kind, count }: GroupRow, g: NetworkGroup) => (
    <li key={person.id} className="break-inside-avoid">
      <button {...nameProps(person.id)}
        className={`flex w-full items-center gap-1.5 rounded px-1 text-left text-xs leading-[18px] text-gray-800 ${lit(person.id)}`}>
        {g.type === 'work' && (
          <svg width={12} height={12} className="shrink-0" role="img" aria-label={t(`network.kinds.${kind}`)}>
            <KindMark kind={kind} r={4.5} x={6} y={6} />
          </svg>
        )}
        <span className={g.type === 'work' && count > 1 ? 'font-semibold' : ''}>{person.label}</span>
        {count > 1 && (
          <span className="text-[10px] text-gray-500"
            title={t(g.type === 'work' ? 'network.sharedWorks' : 'network.groupWorks', { count })}>
            ×{count}
          </span>
        )}
      </button>
    </li>
  );

  const card = (g: NetworkGroup) => {
    const rows = visibleRows(g.key, g.rows);
    return (
      <section key={g.key} data-group={g.key} className="relative rounded-md border border-gray-200 bg-white px-2.5 py-2">
        {g.type === 'work' ? workHead(g) : roleHead(g)}
        <ul className={`mt-1 ${single && rows.length > 6 ? 'gap-x-4 sm:columns-2' : ''}`}>{rows.map(x => row(x, g))}</ul>
        {more(g.key, g.rows.length)}
      </section>
    );
  };

  const sideBox = (id: 'family' | 'repeated', title: string, people: VisiblePerson[]) => people.length > 0 && (
    <div data-testid={`${id}-box`} className="mt-2.5 rounded-md border border-gray-300 bg-gray-50 p-2">
      <h5 className="text-[10px] font-semibold uppercase tracking-wider text-gray-500">{title}</h5>
      <ul className="mt-1 space-y-1">
        {visibleRows(`#${id}`, people).map(p => (
          <li key={p.id}>
            <button {...nameProps(p.id)} className={`w-full rounded px-1 text-left text-xs font-semibold text-gray-900 ${lit(p.id)}`}>
              {p.label}
              {p.workCount > 1 && (
                <span className="ml-1.5 text-[10px] font-normal text-gray-500" title={t('network.sharedWorks', { count: p.workCount })}>
                  ×{p.workCount}
                </span>
              )}
              <span className="block text-[11px] font-normal leading-snug text-gray-500">
                {/* Täpse liigita sugulasel silti ei korrata: see on juba kasti pealkiri */}
                {[kinLabel(p, net, lang, ''), ...personTies(p, net.focus.id).map(k => t(`network.ties.${k}`))].filter(Boolean).join(', ')}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {more(`#${id}`, people.length)}
    </div>
  );

  const years = distinguishingText(net.focus);
  return (
    <div className="space-y-3">
      <div ref={gridRef}
        className={`relative grid grid-cols-1 gap-4 md:gap-7 ${single ? 'md:grid-cols-[11rem_1fr]' : 'md:grid-cols-[1fr_11rem_1fr]'}`}>
        <svg className="pointer-events-none absolute inset-0 hidden h-full w-full md:block" aria-hidden="true">
          <path d={lines} fill="none" stroke="#9aa3ad" strokeWidth={1.5} />
        </svg>
        <div className={`relative self-start ${single ? '' : 'md:order-2'}`}>
          <div ref={focusRef} className="rounded-md bg-gray-900 px-2 py-2.5 text-center text-sm font-semibold text-white">
            {net.focus.label}
            {years && <div className="text-[11px] font-normal text-gray-300">{years}</div>}
          </div>
          {sideBox('family', t('network.kinds.family'), family)}
          {sideBox('repeated', t('network.repeated'), repeated)}
        </div>
        <div className={`flex flex-col gap-3 ${single ? '' : 'md:order-1'}`}>{left.map(card)}</div>
        {!single && <div className="flex flex-col gap-3 md:order-3">{right.map(card)}</div>}
      </div>
      <p className="text-xs text-gray-500">{t(byRole ? 'network.byRoleHint' : 'network.byWorkHint')}</p>
    </div>
  );
};

export default RelationsNetwork;
