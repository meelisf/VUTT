/** @vitest-environment jsdom */
/** Teose halduse lehe voog üle vahekaartide — kaitseb `WorkManage`-i jagamist hookideks (#845). */
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../services/apiClient';

const t = (k: string, o?: unknown) => (o && typeof o === 'object' ? `${k}:${JSON.stringify(o)}` : k);
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t, i18n: { language: 'et' } }) }));
vi.mock('../../components/Header', () => ({ default: () => null }));
vi.mock('../../components/PageImageEditorModal', () => ({ default: () => null }));
vi.mock('../../components/UnsavedChangesDialog', () => ({ default: () => null }));
vi.mock('../manage/ScanOriginRow', () => ({ default: () => null }));
vi.mock('../../hooks/useUnsavedChangesGuard', () => ({
  useUnsavedChangesGuard: () => ({ dialogProps: {}, runGuarded: (fn: () => void) => fn() }),
}));
vi.mock('../../hooks/useAdminImageTicket', () => ({ useAdminImageTicket: () => null }));
vi.mock('../../hooks/useGeminiEnabled', () => ({ useGeminiEnabled: () => false }));
const user = { username: 'a', role: 'admin' };
vi.mock('../../contexts/UserContext', () => ({ useUser: () => ({ user, authToken: 'tok' }) }));
vi.mock('../../contexts/ImageTokenContext', () => ({ useImageToken: () => null }));
vi.mock('../../components/PageThumbnail', () => ({ default: () => null }));
const notify = vi.fn();
vi.mock('../../contexts/FeedbackContext', () => ({ useNotify: () => notify, useConfirm: () => vi.fn() }));

const api = vi.hoisted(() => Object.fromEntries([
  'getWorkPages', 'getWorkExemplars', 'getWorkMetadata', 'getReocrStatus', 'getWorkPageOpsStatus',
  'getDeletedWorkPages', 'getModifiedImages', 'restoreDeletedWorkPage', 'deleteWork', 'deleteWorkPages',
  'startReocrBatch', 'cancelReocrJob', 'applyReocrResults', 'discardReocrResults',
  'addWorkPages', 'addWorkPdf', 'startWorkPageOps',
].map(n => [n, vi.fn()])) as Record<string, ReturnType<typeof vi.fn>>);
vi.mock('../../services/workApi', async (orig) => ({
  ...(await orig<typeof import('../../services/workApi')>()), ...api,
}));

import WorkManage from '../WorkManage';

const page = (n: number, has_text = true) => ({
  page_num: n, sequence: n * 100, base_name: `p${n}`, filename: `p${n}.jpg`,
  lehekylje_pilt: `w/p${n}.jpg`, status: 'Toores', has_text,
});
const idle = { active: {}, ocr_ready: [], errors: {}, progress: null, active_job_id: null };

beforeEach(() => {
  vi.resetAllMocks();
  api.getWorkPages.mockResolvedValue({ status: 'success', pages: [page(1), page(2, false), page(3)] });
  api.getWorkExemplars.mockResolvedValue({ exemplars: [] });
  api.getWorkMetadata.mockResolvedValue({ status: 'success', metadata: { title: 'Teos', type: { id: 'Q87167' } } });
  api.getReocrStatus.mockResolvedValue(idle);
  api.getWorkPageOpsStatus.mockResolvedValue({ state: 'idle' });
  api.getModifiedImages.mockResolvedValue({ status: 'success', images: [] });
  api.getDeletedWorkPages.mockResolvedValue({ status: 'success', pages: [
    { filename: 'x.txt', base_name: 'x', deleted_at: null, deleted_by: null, commit_hash: 'h', reason: 'deleted', restorable: true, v: 1 },
  ] });
});
afterEach(cleanup);

const open = async () => {
  const view = render(
    <MemoryRouter initialEntries={['/work/w1/manage']}>
      <Routes>
        <Route path="/work/:workId/manage" element={<WorkManage />} />
        <Route path="/" element={<p>töölaud</p>} />
      </Routes>
    </MemoryRouter>,
  );
  await waitFor(() => expect(screen.getAllByTestId('card-open-editor')).toHaveLength(3));
  await screen.findByText('Teos');
  return view;
};
const button = (name: string | RegExp) => screen.getByRole('button', { name });
const selectNoText = () => fireEvent.click(button('manage.reocr.selectNoText'));

describe('WorkManage: prügikast', () => {
  it('laeb esimesel avamisel, näitab arvu vahekaardil ja vahetus ei lae uuesti', async () => {
    await open();
    expect(api.getDeletedWorkPages).not.toHaveBeenCalled();
    fireEvent.click(button(/^manage\.tabTrash/));
    await screen.findByText('manage.trash.sectionDeleted (1)');
    expect(button(/^manage\.tabTrash/).textContent).toBe('manage.tabTrash1');
    fireEvent.click(button(/^manage\.tabPages/));
    fireEvent.click(button(/^manage\.tabTrash/));
    expect(api.getDeletedWorkPages).toHaveBeenCalledTimes(1);
  });

  it('teos kustub ainult kinnitussõnaga ja viib töölauale', async () => {
    api.deleteWork.mockResolvedValue({ status: 'success' });
    await open();
    fireEvent.click(button(/^manage\.tabTrash/));
    fireEvent.click(button('management.deleteWork'));
    const go = button('management.deleteWorkConfirm') as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'management.deleteWorkConfirmWord' } });
    fireEvent.click(go);
    await screen.findByText('töölaud');
    expect(api.deleteWork).toHaveBeenCalledWith('w1', 'tok');
  });

  it('hulgikustutus värskendab juba laetud prügikasti', async () => {
    api.deleteWorkPages.mockResolvedValue({ status: 'success', pairs_removed: 2 });
    await open();
    fireEvent.click(button(/^manage\.tabTrash/));
    await screen.findByText('manage.trash.sectionDeleted (1)');
    fireEvent.click(button(/^manage\.tabPages/));
    selectNoText();
    fireEvent.click(button('manage.bulkDelete.button'));
    const confirm = screen.getByText(/^manage\.bulkDelete\.confirm/).parentElement!;
    fireEvent.click(within(confirm).getByRole('button', { name: 'manage.bulkDelete.button' }));
    await waitFor(() => expect(api.getDeletedWorkPages).toHaveBeenCalledTimes(2));
    expect(api.deleteWorkPages).toHaveBeenCalledWith('w1', 'tok', ['p2']);
    expect(notify).toHaveBeenCalledWith(expect.stringContaining('manage.pairsRemoved'), 'warning');
  });
});

describe('WorkManage: re-OCR', () => {
  it('partii läheb teose tüübi mudeliga, valik tühjeneb ja olek küsitakse uuesti', async () => {
    api.startReocrBatch.mockResolvedValue({ status: 'success' });
    await open();
    selectNoText();
    fireEvent.click(button(/^manage\.reocr\.button/));
    const before = api.getReocrStatus.mock.calls.length;
    fireEvent.click(button('manage.reocr.confirm.go'));
    await waitFor(() => expect(api.getReocrStatus.mock.calls.length).toBeGreaterThan(before));
    expect(api.startReocrBatch).toHaveBeenCalledWith('w1', 'tok',
      { page_filenames: ['p2.jpg'], material_type: 'hand', provider: 'loss' });
    expect(screen.queryByText(/^manage\.select\.count/)).toBeNull();
  });

  it('partii viga jätab valiku ja kinnituse alles', async () => {
    api.startReocrBatch.mockRejectedValue(new Error('järjekord täis'));
    await open();
    selectNoText();
    fireEvent.click(button(/^manage\.reocr\.button/));
    fireEvent.click(button('manage.reocr.confirm.go'));
    await screen.findByText('järjekord täis');
    expect(button('manage.reocr.confirm.go')).toBeTruthy();
  });

  it('aktiivse partii saab kinnitusega katkestada', async () => {
    api.getReocrStatus.mockResolvedValueOnce({ ...idle, active: { 'p2.jpg': 'job9' }, active_job_id: 'job9',
      progress: { total: 1, ready: 0, errors: 0, active: true } });
    api.cancelReocrJob.mockResolvedValue({ status: 'ok' });
    await open();
    fireEvent.click(await screen.findByTestId('cancel-batch'));
    fireEvent.click(button('manage.reocr.cancelConfirmYes'));
    await waitFor(() => expect(screen.queryByText('manage.reocr.cancelConfirm')).toBeNull());
    expect(api.cancelReocrJob).toHaveBeenCalledWith('job9', 'tok');
  });

  it('ootel tulemuste rakendamine laeb lehed uuesti ja teatab hoiatustest', async () => {
    api.getReocrStatus.mockResolvedValue({ ...idle, ocr_ready: ['p1', 'p2'] });
    api.applyReocrResults.mockResolvedValue({ applied: ['p1.jpg'], failed: [{}], git_committed: false, meili_synced: false });
    await open();
    fireEvent.click(await screen.findByRole('button', { name: 'manage.reocr.pending.applyAll' }));
    fireEvent.click(button('manage.reocr.pending.applyGo'));
    const msg = await screen.findByText(/appliedPartial/);
    expect(msg.textContent).toContain('gitWarning');
    expect(msg.textContent).toContain('indexPending');
    expect(api.applyReocrResults).toHaveBeenCalledWith('w1', 'tok', ['p1.jpg', 'p2.jpg']);
    expect(api.getWorkPages).toHaveBeenCalledTimes(2);
  });

  it('tagasilükkamine ei lae lehti uuesti', async () => {
    api.getReocrStatus.mockResolvedValue({ ...idle, ocr_ready: ['p2'] });
    api.discardReocrResults.mockResolvedValue({ discarded: ['p2.jpg'] });
    await open();
    fireEvent.click(await screen.findByRole('button', { name: 'manage.reocr.pending.discardAll' }));
    fireEvent.click(button('manage.reocr.pending.discardGo'));
    await screen.findByText('manage.reocr.pending.discarded:{"count":1}');
    expect(api.getWorkPages).toHaveBeenCalledTimes(1);
  });
});

describe('WorkManage: lehtede lisamine', () => {
  const jpg = (name: string) => new File(['x'], name, { type: 'image/jpeg' });
  const pdf = new File(['x'], 'a.pdf', { type: 'application/pdf' });
  const choose = (container: HTMLElement, files: File[]) => {
    fireEvent.click(button('manage.addPage'));
    fireEvent.change(container.querySelector('input[type=file]')!, { target: { files } });
  };
  const submit = () => fireEvent.click(button(/^manage\.addPages?Submit/));

  it('pildid lähevad loomulikus järjestuses tükkidena ja vorm sulgub', async () => {
    api.addWorkPages.mockResolvedValue({ status: 'success' });
    const { container } = await open();
    choose(container, Array.from({ length: 21 }, (_, i) => jpg(`l${21 - i}.jpg`)));
    submit();
    await waitFor(() => expect(button('manage.addPage')).toBeTruthy());
    const calls = api.addWorkPages.mock.calls;
    expect(calls.map(c => c[2].length)).toEqual([20, 1]);
    expect(calls[0][2][1].name).toBe('l2.jpg');
    expect(calls[1][2][0].name).toBe('l21.jpg');
  });

  it('teise tüki viga ütleb, mitu lehte jõudis kohale', async () => {
    api.addWorkPages.mockResolvedValueOnce({ status: 'success' }).mockRejectedValueOnce(new Error('katkes'));
    const { container } = await open();
    choose(container, Array.from({ length: 21 }, (_, i) => jpg(`l${i + 1}.jpg`)));
    submit();
    await screen.findByText('manage.addPagesPartialError:{"added":20,"error":"katkes"}');
    expect(api.getWorkPages).toHaveBeenCalledTimes(2);
  });

  it('pilte ja PDF-i korraga ei saadeta', async () => {
    const { container } = await open();
    choose(container, [jpg('a.jpg'), pdf]);
    submit();
    await screen.findByText('manage.addPdf.mixed');
    expect(api.addWorkPages).not.toHaveBeenCalled();
    expect(api.addWorkPdf).not.toHaveBeenCalled();
  });

  it('eksemplaridega teosel on päritolu kohustuslik', async () => {
    api.getWorkExemplars.mockResolvedValue({ exemplars: [{ id: 'e1', archive: 'TÜR' }] });
    const { container } = await open();
    choose(container, [jpg('a.jpg')]);
    expect((button('manage.addPageSubmit') as HTMLButtonElement).disabled).toBe(true);
  });

  it('PDF-i töö lõpp tõstab lisatud lehe esile ja jätab valituks', async () => {
    api.addWorkPdf.mockResolvedValue({ status: 'started', total: 1 });
    const { container } = await open();
    choose(container, [pdf]);
    api.getWorkPageOpsStatus.mockResolvedValue({ state: 'done', kind: 'add_pdf', result: { inserted: [{ filename: 'p3.jpg' }] } });
    submit();
    await screen.findByText('manage.addPdf.done:{"count":1}', {}, { timeout: 4000 });
    await waitFor(() => expect(screen.getAllByTestId('page-card-new')).toHaveLength(1));
    expect(screen.getByText('manage.select.count:{"count":1}')).toBeTruthy();
    expect(api.addWorkPdf).toHaveBeenCalledWith('w1', 'tok', pdf, 'end', null);
  });

  it('409 teise liigi töö ajal: teade, mitte jälgimine', async () => {
    api.addWorkPdf.mockRejectedValue(new ApiError('käib', 409));
    const { container } = await open();
    choose(container, [pdf]);
    api.getWorkPageOpsStatus.mockResolvedValue({ state: 'running', kind: 'page_ops', total: 5 });
    submit();
    await screen.findByText('manage.jobs.otherRunning');
    expect(api.addWorkPdf).toHaveBeenCalledTimes(1);
  });
});

describe('WorkManage: taustatöö jälgimine', () => {
  const planSplitAll = () => {
    fireEvent.click(button('manage.select.all'));
    fireEvent.click(button('manage.pageOps.split'));
  };
  const apply = () => {
    fireEvent.click(button('manage.pageOps.apply'));
    const dialog = screen.getByText(/^manage\.pageOps\.confirm:/).closest('div.fixed') as HTMLElement;
    const buttons = within(dialog).getAllByRole('button');
    fireEvent.click(buttons[buttons.length - 1]);
  };

  it('lehetoimingute lõpp tühjendab plaani ja valiku', async () => {
    api.startWorkPageOps.mockResolvedValue({ status: 'started', total: 3 });
    await open();
    planSplitAll();
    expect(screen.getAllByTestId('pending-op-badge')).toHaveLength(3);
    api.getWorkPageOpsStatus.mockResolvedValue({ state: 'done', kind: 'page_ops', result: { split: 3, pairs_removed: 1 } });
    apply();
    await screen.findByText(/^manage\.pageOps\.done/, {}, { timeout: 4000 });
    await waitFor(() => expect(screen.queryAllByTestId('pending-op-badge')).toHaveLength(0));
    expect(notify).toHaveBeenCalledWith(expect.stringContaining('manage.pairsRemoved'), 'warning');
    expect(api.getWorkPages).toHaveBeenCalledTimes(2);
  });

  it('vea korral jääb tegemata osa plaanist alles', async () => {
    api.startWorkPageOps.mockResolvedValue({ status: 'started', total: 3 });
    await open();
    planSplitAll();
    api.getWorkPageOpsStatus.mockResolvedValue({ state: 'error', kind: 'page_ops', error: 'ketas täis', applied: ['p1.jpg'], transformed: [] });
    apply();
    await screen.findByText('ketas täis', {}, { timeout: 4000 });
    await waitFor(() => expect(screen.getAllByTestId('pending-op-badge')).toHaveLength(2));
  });

  it('lehe avamisel jätkub PDF-i töö oma jälgijaga', async () => {
    api.getWorkPageOpsStatus.mockResolvedValueOnce({ state: 'running', kind: 'add_pdf', total: 4 })
      .mockResolvedValue({ state: 'done', kind: 'add_pdf', result: { inserted: [{ filename: 'p1.jpg' }] } });
    await open();
    await screen.findByText('manage.addPdf.progress:{"done":0,"total":4}');
    await screen.findByText('manage.addPdf.done:{"count":1}', {}, { timeout: 4000 });
  });
});
