/** @vitest-environment jsdom */
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (k: string, o?: unknown) => (o && typeof o === 'object' ? `${k}:${JSON.stringify(o)}` : k),
    i18n: { language: 'et' },
  }),
}));

import ObservationCard from '../ObservationCard';
import type { Observation } from '../../../services/exemplarObservationsService';

afterEach(cleanup);

const wm: Observation = {
  id: 'k3m9xq', kind: 'watermark', locus: 'a2, a3',
  iph: [{ code: 'A', label: 'Inimene; mees' }, { code: 'W', label: 'Üksikud tähed' }],
  description: 'kaks seisvat figuuri', text: '?', placement: 'keskel',
  paper: { type: 'veržee', quality: 'hea', laid_lines: '10-11' }, comment: 'võib olla VM7/4 ülemine osa',
  source: { kind: 'paber', ref: '7/1', db_id: 83, url: 'https://paber.ut.ee/ET/vesimargid/eksemplar/7' },
};

describe('ObservationCard (#696)', () => {
  it('vesimärk: number, IPH, kirjeldus, tekst, kommentaar, allikalink', () => {
    render(<ObservationCard observation={wm} index={0} />);
    expect(screen.getByText('7/1')).toBeTruthy();
    expect(screen.getByText('A Inimene; mees')).toBeTruthy();
    expect(screen.getByText('kaks seisvat figuuri')).toBeTruthy();
    expect(screen.getByTestId('obs-text').textContent).toContain('?');
    expect(screen.getByText('võib olla VM7/4 ülemine osa')).toBeTruthy();
    const link = screen.getByText(/exemplarPaper\.source/).closest('a')!;
    expect(link.getAttribute('href')).toBe(wm.source!.url);
    expect(link.getAttribute('rel')).toContain('noopener');
  });

  it('paberirida on kokku, klõps avab väljad siltidega', () => {
    render(<ObservationCard observation={wm} index={0} />);
    expect(screen.queryByText('exemplarPaper.paperField.quality')).toBeNull();
    fireEvent.click(screen.getByTestId('obs-paper-toggle'));
    expect(screen.getByText('exemplarPaper.paperField.quality')).toBeTruthy();
  });

  it('vesimärgita paber: IPH-d ega kirjeldust pole, järjekorranumber indeksist', () => {
    render(<ObservationCard observation={{ id: 'x', kind: 'unmarked', locus: 'eesleht', paper: { quality: 'halb' } }} index={2} />);
    const card = screen.getByTestId('observation-card');
    expect(card.getAttribute('data-kind')).toBe('unmarked');
    expect(screen.getByText('3')).toBeTruthy();
    expect(screen.getByText('exemplarPaper.kind.unmarked')).toBeTruthy();
  });
});
