/** @vitest-environment jsdom */
import { useState } from 'react';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect } from 'vitest';
import './testI18n';
import RelationsNetwork from '../RelationsNetwork';
import RelationPopover, { usePopover } from '../RelationPopover';
import { applyFilters, DEFAULT_FILTER, type VisibleNetwork } from '../../../utils/network';
import type { PersonNetwork } from '../../../services/networkService';

const F = 'vutt:Pf';
const p = (id: string, label: string) => ({ id, label, birth_year: null, death_year: null, origin: null });
const e = (from: string, work_id: string) => ({ kind: 'cotext' as const, from, to: F, directed: false, year: 1617, place: null,
  roles: { [F]: ['gratulator'], [from]: ['gratulator'] }, evidence: { work_id, pages: [] } });
const w = (work_id: string, restricted = false) => ({ work_id, title: `Teos ${work_id}`, year: 1617, place: null, genres: [], restricted });
// 16 ühe ühise teosega isikut: vanas ringis jäid kõik nimeta (Dunte, 2027-01-02)
const NET: PersonNetwork = {
  focus: { ...p(F, 'Ludwig Dunte'), birth_year: 1597, death_year: 1639 },
  persons: [...Array.from({ length: 15 }, (_, i) => p(`p${i}`, `Isik ${i}`)), p('r', 'Korduv')],
  works: [w('a'), w('b', true)],
  edges: [...Array.from({ length: 15 }, (_, i) => e(`p${i}`, 'a')), e('r', 'a'), e('r', 'b')],
};
const V = applyFilters(NET, DEFAULT_FILTER);

const View = ({ v = V }: { v?: VisibleNetwork }) => {
  const pop = usePopover();
  const [hl, setHl] = useState<string | null>(null);
  return (
    <MemoryRouter>
      <RelationsNetwork net={v} popover={pop} highlight={hl} onHighlight={setHl} />
      <RelationPopover state={pop.state} net={v} onClose={pop.close} />
    </MemoryRouter>
  );
};
const group = (c: HTMLElement, id: string) => c.querySelector<HTMLElement>(`[data-group="${id}"]`)!;

describe('RelationsNetwork', () => {
  it('pikk rühm on volditud, korduv isik on ees; lüliti toob kõik nimed', () => {
    const { container } = render(<View />);
    const a = within(group(container, 'a'));
    expect(a.getAllByRole('listitem')).toHaveLength(10);
    expect(a.getAllByRole('listitem')[0].textContent).toContain('Korduv');
    fireEvent.click(a.getByRole('button', { name: 'veel 6' }));
    expect(a.getAllByRole('listitem')).toHaveLength(16);
    fireEvent.click(a.getByRole('button', { name: 'näita vähem' }));
    expect(a.getAllByRole('listitem')).toHaveLength(10);
  });
  it('korduvate all on ainult korduv isik koos seose sisuga', () => {
    render(<View />);
    const c = within(screen.getByTestId('repeated-box'));
    expect(c.getAllByRole('listitem')).toHaveLength(1);
    expect(c.getByText('×2')).toBeTruthy();
    expect(c.getByText('kaasautor')).toBeTruthy();
  });
  it('kaitstud teose pealkiri ei ole link', () => {
    render(<View />);
    expect(screen.getByRole('link', { name: 'Teos a' }).getAttribute('href')).toBe('/work/a/1');
    expect(screen.queryByRole('link', { name: 'Teos b' })).toBeNull();
  });
  it('hõljutus süütab isiku kõigis kohtades, klõps kinnitab kaardi ja valik püsib', () => {
    const { container } = render(<View />);
    const lit = () => container.querySelectorAll('[data-person="r"][data-lit="true"]').length;
    const btn = group(container, 'b').querySelector('[data-person="r"]')!;
    fireEvent.mouseEnter(btn);
    expect(lit()).toBe(3);                       // teos a, teos b, korduvad seosed
    fireEvent.click(btn);
    fireEvent.mouseLeave(btn);
    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(lit()).toBe(3);
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(lit()).toBe(0);
  });
  it('palju teoseid: rühmad rollide kaupa koos aastatulpadega', () => {
    const many = applyFilters({
      focus: NET.focus, persons: [p('r', 'Respondent')],
      works: Array.from({ length: 9 }, (_, i) => ({ ...w(`w${i}`), year: 1640 + i })),
      edges: Array.from({ length: 9 }, (_, i) => ({ ...e('r', `w${i}`), kind: 'academic' as const, roles: { [F]: ['praeses'], r: ['respondens'] } })),
    }, DEFAULT_FILTER);
    const { container } = render(<View v={many} />);
    const g = within(group(container, 'respondents'));
    expect(g.getByText('Respondendid tema eesistumisel')).toBeTruthy();
    expect(g.getByText('1 isik · 9 teost')).toBeTruthy();
    expect(g.getByText('×9')).toBeTruthy();
    expect(g.getByTestId('year-bars')).toBeTruthy();
  });
  it('suguluse liik ainult siis, kui kirje kirjeldab SEDA isikut; teosteta isikud on perekonna kastis', () => {
    const fam = (other: string, rec: { source_id: string; target_id: string; type: string }) =>
      ({ kind: 'family' as const, from: other, to: F, directed: false, year: null, place: null, evidence: null, records: [rec] });
    render(<View v={applyFilters({
      focus: NET.focus, persons: [p('tytar', 'Tütar'), p('naine', 'Naine')], works: [],
      edges: [fam('tytar', { source_id: 'tytar', target_id: F, type: 'isa' }),      // fookus on tütre isa
        fam('naine', { source_id: F, target_id: 'naine', type: 'abikaasa' })],
    }, DEFAULT_FILTER)} />);
    const c = within(screen.getByTestId('family-box'));
    expect(c.getByText('abikaasa')).toBeTruthy();
    expect(c.getByText('Tütar')).toBeTruthy();
    expect(c.queryByText('isa')).toBeNull();
  });
});
