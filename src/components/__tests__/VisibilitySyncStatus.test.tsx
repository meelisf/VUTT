/** @vitest-environment jsdom */
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (k: string) => k }),
}));
const apiGet = vi.fn();
const apiPost = vi.fn();
vi.mock('../../services/apiClient', () => ({
  apiGet: (...a: unknown[]) => apiGet(...a),
  apiPost: (...a: unknown[]) => apiPost(...a),
}));

import VisibilitySyncStatus, { isVisibilitySyncActive } from '../VisibilitySyncStatus';

afterEach(() => { cleanup(); apiGet.mockReset(); apiPost.mockReset(); });

describe('VisibilitySyncStatus (#918)', () => {
  it('pending/running on aktiivne, lõppolekud ei ole', () => {
    expect(isVisibilitySyncActive({ status: 'pending' })).toBe(true);
    expect(isVisibilitySyncActive({ status: 'running' })).toBe(true);
    expect(isVisibilitySyncActive({ status: 'failed' })).toBe(false);
    expect(isVisibilitySyncActive(null)).toBe(false);
  });

  it('varasem ebaõnnestumine on lehele tulles näha ja kordus käivitab uue töö', async () => {
    apiGet.mockResolvedValue({ visibility_sync: { status: 'failed', failed_count: 3 } });
    apiPost.mockResolvedValue({ visibility_sync: { status: 'succeeded' } });
    render(<VisibilitySyncStatus collectionId="k" token="t" canRetry />);

    await screen.findByText('collections.visibilitySync.failed');
    fireEvent.click(screen.getByText('collections.visibilitySync.retry'));
    await screen.findByText('collections.visibilitySync.succeeded');
    expect(apiPost).toHaveBeenCalledWith(expect.stringContaining('/admin/collections/k/visibility-sync'), {}, expect.anything());
  });

  it('kordusnuppu ei näidata, kui kasutaja ei tohi seadeid muuta', async () => {
    render(<VisibilitySyncStatus collectionId="k" token="t" canRetry={false}
      initial={{ status: 'failed', failed_count: 1 }} />);
    await waitFor(() => expect(screen.getByText('collections.visibilitySync.failed')).toBeTruthy());
    expect(screen.queryByText('collections.visibilitySync.retry')).toBeNull();
  });

  it('jõustamiseta kogul ei näidata midagi', async () => {
    apiGet.mockResolvedValue({ visibility_sync: null });
    const { container } = render(<VisibilitySyncStatus collectionId="k" token="t" canRetry />);
    await waitFor(() => expect(apiGet).toHaveBeenCalled());
    expect(container.textContent).toBe('');
  });
});
