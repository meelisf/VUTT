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
    { text: 'a', doc_line: 0, kind: 'main', box: [0.1, 0.1, 0.9, 0.2] },
    { text: 'b', doc_line: 1, kind: 'main', box: [0.1, 0.3, 0.9, 0.4] },
  ],
  ...over,
});

const renderModal = (onReviewed = vi.fn()) => render(
  <LineBoxReviewModal workId="w1" files={['a.jpg', 'b.jpg']} imageUrlOf={(f) => `/img/${f}`}
    onClose={vi.fn()} onReviewed={onReviewed} />);

beforeEach(() => {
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

  it('mittetäielikul Sobib keelatud (klahv 1 ei saada), Vigane lubatud', async () => {
    vi.mocked(getPageLineBoxes).mockResolvedValue(entry({ complete: false }) as never);
    renderModal();
    await waitFor(() => expect(screen.getAllByTestId('line-box-rect')).toHaveLength(2));
    expect((screen.getByTestId('review-ok') as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByTestId('review-bad') as HTMLButtonElement).disabled).toBe(false);
    fireEvent.keyDown(window, { key: '1' });
    expect(reviewLineBoxes).not.toHaveBeenCalled();
  });

  it('aegunud kirje → teade, nupud keelatud', async () => {
    vi.mocked(getPageLineBoxes).mockResolvedValue({ stale: true });
    renderModal();
    await screen.findByText('manage.lineBoxes.review.changed');
    expect((screen.getByTestId('review-ok') as HTMLButtonElement).disabled).toBe(true);
  });
});
