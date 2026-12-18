/** @vitest-environment jsdom */
// Teose halduse vahekaart „Metaandmed" (#935, ADR 0094): agendi ettepanekute otsus rea kaupa.
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, configure } from '@testing-library/react';
import type { MetadataProposal } from '../../../../services/metadataProposalsApi';

configure({ asyncUtilTimeout: 3000 });

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (k: string, o?: unknown) => (typeof o === 'string' ? o : k), i18n: { language: 'et' } }),
}));
const notify = vi.fn();
vi.mock('../../../../contexts/FeedbackContext', () => ({ useNotify: () => notify }));
const api = vi.hoisted(() => ({ listMetadataProposals: vi.fn(), decideMetadataProposals: vi.fn() }));
vi.mock('../../../../services/metadataProposalsApi', async (orig) => ({
  ...(await orig<typeof import('../../../../services/metadataProposalsApi')>()),
  listMetadataProposals: api.listMetadataProposals,
  decideMetadataProposals: api.decideMetadataProposals,
}));

import MetadataProposalsTab from '../MetadataProposalsTab';

const PAGE = { kind: 'page' as const, page: 1, quote: 'SVEO GOTHICUM JUS CIVILE' };
// Otsustatud rea `status` = olek; muu (stale, expired) on otsustamata.
const st = (s: string) => (s === 'accepted' || s === 'rejected' ? s : 'pending') as never;
const proposal = (states: string[] = ['pending', 'pending', 'pending', 'pending']): MetadataProposal => ({
  proposal_id: 'p1', username: 'ed', created_at: 1_700_000_000, expires_at: 1_800_000_000, note: null,
  rows: [
    { index: 0, op: 'flag', field: '*', note: 'Skaneeringud on teine teos.', sources: [PAGE],
      status: st(states[0]), review_state: states[0] as never },
    { index: 1, op: 'set', field: 'title', sources: [{ kind: 'ester', ref: 'b2077327' }, PAGE],
      status: st(states[1]), review_state: states[1] as never,
      current: 'Sveciae elogia', proposed: 'SveoGothicum jus civile' },
    { index: 2, op: 'set', field: 'dating', sources: [PAGE], status: st(states[2]), review_state: states[2] as never,
      current: { start: '1651-12-20' }, proposed: { start: '1651-06-04' } },
    { index: 3, op: 'set', field: 'type', sources: [PAGE], status: st(states[3]), review_state: states[3] as never,
      current: 'Q1261026', proposed: 'Q87167' },
  ],
});

beforeEach(() => {
  notify.mockReset();
  api.listMetadataProposals.mockReset();
  api.decideMetadataProposals.mockReset();
  api.decideMetadataProposals.mockResolvedValue({ accepted: 1, rejected: 0, updated: true });
});
afterEach(() => cleanup());

const rowOf = (text: string) => screen.getByText(text).closest('tr') as HTMLElement;

describe('MetadataProposalsTab', () => {
  it('teose identiteedi kahtlus on hoiatusena ettepaneku kohal', async () => {
    api.listMetadataProposals.mockResolvedValue([proposal()]);
    render(<MetadataProposalsTab workId="w1" token="tok" />);
    const banner = await screen.findByTestId('work-flag');
    expect(banner.textContent).toContain('manage.metadataProposals.workFlag');
    expect(banner.textContent).toContain('Skaneeringud on teine teos.');
    // Kahtluse kinnitus on „Nähtud", mitte „Kinnita".
    const flagRow = screen.getAllByText('manage.metadataProposals.wholeWork')[0].closest('tr') as HTMLElement;
    expect(flagRow.textContent).toContain('manage.metadataProposals.acknowledge');
  });

  it('näitab praegust ja pakutud väärtust ning allikaid', async () => {
    api.listMetadataProposals.mockResolvedValue([proposal()]);
    render(<MetadataProposalsTab workId="w1" token="tok" />);
    const title = rowOf(await screen.findByText('SveoGothicum jus civile').then(e => e.textContent!));
    expect(title.textContent).toContain('Sveciae elogia');
    const links = Array.from(title.querySelectorAll('a')).map(a => a.getAttribute('href'));
    expect(links).toEqual(['https://www.ester.ee/record=b2077327*est', '/work/w1/1']);
    // Dateeringul tuletatud aasta, tüübil hoiatus.
    expect(rowOf('1651-06-04').textContent).toContain('manage.metadataProposals.derivedYear');
    expect(rowOf('manage.metadataProposals.types.Q87167').textContent).toContain('manage.metadataProposals.typeWarning');
  });

  it('valitud read lähevad ühe päringuga, valimata jäävad kõrvale', async () => {
    api.listMetadataProposals.mockResolvedValue([proposal()]);
    const onChanged = vi.fn();
    render(<MetadataProposalsTab workId="w1" token="tok" onChanged={onChanged} />);
    await screen.findByText('SveoGothicum jus civile');
    const boxes = screen.getAllByRole('checkbox');
    expect(boxes).toHaveLength(4);
    fireEvent.click(boxes[1]);
    fireEvent.click(boxes[2]);
    fireEvent.click(screen.getByText(/manage.metadataProposals.acceptSelected/));
    await waitFor(() => expect(api.decideMetadataProposals).toHaveBeenCalledTimes(1));
    expect(api.decideMetadataProposals).toHaveBeenCalledWith('w1',
      [{ proposal_id: 'p1', index: 1 }, { proposal_id: 'p1', index: 2 }], 'accept', 'tok');
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });

  it('aegunud rida ei ole valitav, aga selle saab tagasi lükata', async () => {
    api.listMetadataProposals.mockResolvedValue([proposal(['accepted', 'stale', 'pending', 'pending'])]);
    render(<MetadataProposalsTab workId="w1" token="tok" />);
    await screen.findByText('SveoGothicum jus civile');
    expect(screen.queryByTestId('work-flag')).toBeNull();        // otsustatud kahtlus ei hoiata enam
    expect(screen.getAllByRole('checkbox')).toHaveLength(2);
    const stale = rowOf('SveoGothicum jus civile');
    expect(stale.textContent).toContain('manage.metadataProposals.state.stale');
    fireEvent.click(stale.querySelector('button')!);
    await waitFor(() => expect(api.decideMetadataProposals).toHaveBeenCalledWith('w1',
      [{ proposal_id: 'p1', index: 1 }], 'reject', 'tok'));
  });

  it('kinnituse ajal on ooteteade, edu järel teade taustal uuenevast indeksist', async () => {
    api.listMetadataProposals.mockResolvedValue([proposal()]);
    let resolve: (v: unknown) => void = () => {};
    api.decideMetadataProposals.mockReturnValue(new Promise(r => { resolve = r; }));
    render(<MetadataProposalsTab workId="w1" token="tok" />);
    await screen.findByText('SveoGothicum jus civile');
    expect(screen.queryByTestId('decide-status')).toBeNull();
    fireEvent.click(rowOf('SveoGothicum jus civile').querySelector('button')!);
    expect((await screen.findByTestId('decide-status')).textContent).toContain('manage.metadataProposals.saving');
    resolve({ accepted: 1, rejected: 0, updated: true });
    await waitFor(() => expect(notify).toHaveBeenCalledWith('manage.metadataProposals.acceptedIndexing', 'success'));
    await waitFor(() => expect(screen.queryByTestId('decide-status')).toBeNull());
  });

  it('commitimata salvestus on hoiatus, mitte edu', async () => {
    api.listMetadataProposals.mockResolvedValue([proposal()]);
    api.decideMetadataProposals.mockResolvedValue({ accepted: 1, rejected: 0, updated: true, git_committed: false });
    render(<MetadataProposalsTab workId="w1" token="tok" />);
    await screen.findByText('SveoGothicum jus civile');
    fireEvent.click(rowOf('SveoGothicum jus civile').querySelector('button')!);
    await waitFor(() => expect(notify).toHaveBeenCalledWith('manage.metadataProposals.notCommitted', 'warning'));
  });
});
