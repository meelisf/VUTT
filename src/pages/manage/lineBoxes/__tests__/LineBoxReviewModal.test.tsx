/** @vitest-environment jsdom */
import { render, screen, cleanup, waitFor, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest';

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k: string) => k }) }));
vi.mock('../../../../contexts/UserContext', () => ({ useUser: () => ({ authToken: 'tok' }) }));
const notify = vi.fn();
vi.mock('../../../../contexts/FeedbackContext', () => ({ useNotify: () => notify }));
vi.mock('../../../../services/lineBoxApi', () => ({
  getPageLineBoxes: vi.fn(),
  reviewLineBoxes: vi.fn(),
}));
vi.mock('../../../../components/lineFollow/imageHash', () => ({ sha256OfUrl: vi.fn() }));

import LineBoxReviewModal from '../LineBoxReviewModal';
import { getPageLineBoxes, reviewLineBoxes } from '../../../../services/lineBoxApi';
import { sha256OfUrl } from '../../../../components/lineFollow/imageHash';

const entry = (over: Record<string, unknown> = {}) => ({
  entry_id: 'e1', image_sha256: 'h1', model: 'm', complete: true, review: null,
  rows: [
    { text: 'a', doc_line: 1, kind: 'main', box: [0.1, 0.1, 0.9, 0.2] },
    { text: 'b', doc_line: 3, kind: 'main', box: [0.1, 0.3, 0.9, 0.4] },
  ],
  ...over,
});

const renderModal = (onReviewed = vi.fn()) => render(
  <LineBoxReviewModal workId="w1" files={['a.jpg', 'b.jpg']} imageUrlOf={(f) => `/img/${f}`}
    onClose={vi.fn()} onReviewed={onReviewed} />);

beforeEach(() => {
  localStorage.clear();
  vi.mocked(sha256OfUrl).mockResolvedValue('h1');
  vi.mocked(getPageLineBoxes).mockResolvedValue(entry() as never);
  vi.mocked(reviewLineBoxes).mockResolvedValue({ status: 'ok', review: { state: 'ok' } });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe('LineBoxReviewModal', () => {
  it('räsi ei klapi → kaste ei joonistata ja nupud keelatud', async () => {
    vi.mocked(sha256OfUrl).mockResolvedValue('teine');
    renderModal();
    await screen.findByText('manage.lineBoxes.review.changed');
    expect(screen.queryAllByTestId('line-box-rect')).toHaveLength(0);
    expect((screen.getByTestId('review-ok') as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByTestId('review-bad') as HTMLButtonElement).disabled).toBe(true);
  });

  it('räsi klapib → kastid joonistatakse', async () => {
    renderModal();
    await waitFor(() => expect(screen.getAllByTestId('line-box-rect')).toHaveLength(2));
  });

  it('klahv 1 saadab reviewLineBoxes({file, entry_id, state: ok})', async () => {
    const onReviewed = vi.fn();
    renderModal(onReviewed);
    await waitFor(() => expect(screen.getAllByTestId('line-box-rect')).toHaveLength(2));
    fireEvent.keyDown(window, { key: '1' });
    await waitFor(() => expect(reviewLineBoxes).toHaveBeenCalledWith(
      'w1', 'tok', { file: 'a.jpg', entry_id: 'e1', state: 'ok' }));
    await waitFor(() => expect(onReviewed).toHaveBeenCalledWith('a.jpg', 'ok'));
  });

  it('klahv 2 → bad', async () => {
    renderModal();
    await waitFor(() => expect(screen.getAllByTestId('line-box-rect')).toHaveLength(2));
    fireEvent.keyDown(window, { key: '2' });
    await waitFor(() => expect(reviewLineBoxes).toHaveBeenCalledWith(
      'w1', 'tok', { file: 'a.jpg', entry_id: 'e1', state: 'bad' }));
  });

  it('klahv kohe pärast kastide ilmumist jõuab ülevaatuseni (#912)', async () => {
    // MutationObserver käivitub mikroülesandena kohe pärast commit'i — enne
    // passiivseid effecte. Seal saadetud klahv pidi jõudma juba uue `review`-ni.
    const observer = new MutationObserver(() => {
      if (document.querySelectorAll('[data-testid="line-box-rect"]').length === 2) {
        observer.disconnect();
        window.dispatchEvent(new KeyboardEvent('keydown', { key: '2' }));
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
    renderModal();
    await waitFor(() => expect(reviewLineBoxes).toHaveBeenCalledWith(
      'w1', 'tok', { file: 'a.jpg', entry_id: 'e1', state: 'bad' }));
    observer.disconnect();
  });

  it('mittetäielikul Sobib keelatud (klahv 1 ei saada), Vigane lubatud', async () => {
    vi.mocked(getPageLineBoxes).mockResolvedValue(entry({ complete: false }) as never);
    renderModal();
    await waitFor(() => expect(screen.getAllByTestId('line-box-rect')).toHaveLength(2));
    expect((screen.getByTestId('review-ok') as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByTestId('review-bad') as HTMLButtonElement).disabled).toBe(false);
    fireEvent.keyDown(window, { key: '1' });
    expect(reviewLineBoxes).not.toHaveBeenCalled();
  });

  it('reasilt = redaktori rea number (doc_line), mitte +1', async () => {
    renderModal();
    await waitFor(() => expect(screen.getAllByTestId('line-box-rect')).toHaveLength(2));
    expect(screen.getAllByTestId('line-box-label').map((el) => el.textContent)).toEqual(['1', '3']);
  });

  it('kinnihoitud klahv (repeat) ja Ctrl+1 ei saada ülevaatust', async () => {
    renderModal();
    await waitFor(() => expect(screen.getAllByTestId('line-box-rect')).toHaveLength(2));
    fireEvent.keyDown(window, { key: '1', repeat: true });
    fireEvent.keyDown(window, { key: '1', ctrlKey: true });
    fireEvent.keyDown(window, { key: '2', metaKey: true });
    await new Promise((r) => setTimeout(r, 20));
    expect(reviewLineBoxes).not.toHaveBeenCalled();
  });

  it('klahv sisestusväljas ei saada ülevaatust', async () => {
    renderModal();
    await waitFor(() => expect(screen.getAllByTestId('line-box-rect')).toHaveLength(2));
    const input = document.createElement('input');
    document.body.appendChild(input);
    fireEvent.keyDown(input, { key: '1' });
    await new Promise((r) => setTimeout(r, 20));
    expect(reviewLineBoxes).not.toHaveBeenCalled();
    input.remove();
  });

  it('räsi arvutuse tõrge → veavaade, mitte „pilt muutunud"', async () => {
    vi.mocked(sha256OfUrl).mockRejectedValue(new Error('network'));
    renderModal();
    await screen.findByText('manage.lineBoxes.review.loadError');
    expect(screen.queryByText('manage.lineBoxes.review.changed')).toBeNull();
    expect(screen.queryAllByTestId('line-box-rect')).toHaveLength(0);
  });

  it('aegunud kirje → teade, nupud keelatud', async () => {
    vi.mocked(getPageLineBoxes).mockResolvedValue({ stale: true });
    renderModal();
    await screen.findByText('manage.lineBoxes.review.changed');
    expect((screen.getByTestId('review-ok') as HTMLButtonElement).disabled).toBe(true);
  });

  it('tekstipaanil on read; klõps real valib kasti', async () => {
    renderModal();
    await waitFor(() => expect(screen.getAllByTestId('line-text-row')).toHaveLength(2));
    fireEvent.click(screen.getAllByTestId('line-text-row')[1]);
    const rects = screen.getAllByTestId('line-box-rect');
    expect(rects[1].getAttribute('data-selected')).toBe('true');
    expect(rects[0].getAttribute('data-selected')).toBeNull();
    expect(screen.getByTestId('handle-tl')).toBeTruthy();
    expect(screen.getByTestId('handle-br')).toBeTruthy();
  });

  it('kohendatud leht + Sobib → serverisse ei saadeta, logisse läheb uus kast', async () => {
    const onReviewed = vi.fn();
    renderModal(onReviewed);
    await waitFor(() => expect(screen.getAllByTestId('line-text-row')).toHaveLength(2));
    fireEvent.keyDown(window, { key: 'ArrowDown' });   // rida 0
    // jsdom: pildikast 0×0 → lohistus ei saa koordinaate; anname mõõdud
    const imgBox = screen.getByAltText('a.jpg').parentElement!;
    imgBox.getBoundingClientRect = () => ({ left: 0, top: 0, width: 100, height: 100 } as DOMRect);
    fireEvent.pointerDown(screen.getByTestId('handle-br'));
    fireEvent.pointerMove(window, { clientX: 95, clientY: 25 });
    fireEvent.pointerUp(window);
    fireEvent.keyDown(window, { key: '1' });
    await waitFor(() => expect(screen.getByTestId('trial-summary').textContent)
      .toContain('manage.lineBoxes.review.trial.summary'));
    expect(reviewLineBoxes).not.toHaveBeenCalled();
    expect(onReviewed).not.toHaveBeenCalled();
    const log = JSON.parse(localStorage.getItem('vutt_linebox_trial')!);
    expect(log).toHaveLength(1);
    expect(log[0]).toMatchObject({ file: 'a.jpg', entry_id: 'e1', decision: 'ok_edited' });
    expect(log[0].edits['0']).toEqual([0.1, 0.1, 0.95, 0.25]);
  });

  it('kohendamata Sobib logitakse koos serverisse saatmisega', async () => {
    renderModal();
    await waitFor(() => expect(screen.getAllByTestId('line-box-rect')).toHaveLength(2));
    fireEvent.keyDown(window, { key: '1' });
    await waitFor(() => expect(reviewLineBoxes).toHaveBeenCalled());
    await waitFor(() => expect(JSON.parse(localStorage.getItem('vutt_linebox_trial')!)[0].decision).toBe('ok'));
  });
});
