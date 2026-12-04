/** @vitest-environment jsdom */
import { render, cleanup, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k: string) => k }) }));
const apiGet = vi.fn();
vi.mock('../../services/apiClient', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/apiClient')>()),
  apiGet: (...a: unknown[]) => apiGet(...a),
}));

import ImageViewer from '../ImageViewer';
import { ApiError } from '../../services/apiClient';
import { AuthTokenContext } from '../../contexts/authTokenContext';
import { resetLineFollowEnabledCache } from '../lineFollow/useLineFollowEnabled';
import { setLineFollowToggle } from '../lineFollow/lineFollowStore';

afterEach(() => {
  cleanup(); apiGet.mockReset(); resetLineFollowEnabledCache();
  setLineFollowToggle(false);
});

const toggle = (c: HTMLElement) => c.querySelector('button[aria-pressed]');

describe('ImageViewer — rea järgimise lüliti (#897)', () => {
  it('lubatud + workId + imageFile → lüliti nähtav', async () => {
    apiGet.mockResolvedValue({ line_follow_enabled: true });
    const { container } = render(
      <AuthTokenContext.Provider value="tok">
        <ImageViewer src="/a.jpg" workId="w1" imageFile="a.jpg" />
      </AuthTokenContext.Provider>,
    );
    await waitFor(() => expect(toggle(container)).not.toBeNull());
    expect(apiGet).toHaveBeenCalledTimes(1);
  });

  it('juhitud režiimis lülitit ei ole', async () => {
    apiGet.mockResolvedValue({ line_follow_enabled: true });
    const { container } = render(
      <AuthTokenContext.Provider value="tok">
        <ImageViewer src="/a.jpg" workId="w1" imageFile="a.jpg" view={{ scale: 1, x: 0, y: 0 }} onViewChange={() => {}} />
      </AuthTokenContext.Provider>,
    );
    await waitFor(() => expect(apiGet).toHaveBeenCalled());
    await new Promise(r => setTimeout(r, 0));
    expect(toggle(container)).toBeNull();
  });

  it('server ei luba → lülitit ei ole; tokenita päringut ei tehta', async () => {
    apiGet.mockResolvedValue({ line_follow_enabled: false });
    const { container } = render(
      <AuthTokenContext.Provider value="tok2">
        <ImageViewer src="/a.jpg" workId="w1" imageFile="a.jpg" />
      </AuthTokenContext.Provider>,
    );
    await waitFor(() => expect(apiGet).toHaveBeenCalled());
    await new Promise(r => setTimeout(r, 0));
    expect(toggle(container)).toBeNull();
    cleanup(); apiGet.mockReset();
    render(<ImageViewer src="/a.jpg" workId="w1" imageFile="a.jpg" />);
    expect(apiGet).not.toHaveBeenCalled();
  });

  it('lüliti sees, lehel kaste pole (404) → tuhm nupp ja vihje', async () => {
    setLineFollowToggle(true);
    apiGet.mockImplementation((url: string) => (url.includes('/line-boxes/')
      ? Promise.reject(new ApiError('Not found', 404))
      : Promise.resolve({ line_follow_enabled: true })));
    const { container } = render(
      <AuthTokenContext.Provider value="tok3">
        <ImageViewer src="/a.jpg" workId="w1" imageFile="a.jpg" />
      </AuthTokenContext.Provider>,
    );
    await waitFor(() => expect(toggle(container)?.getAttribute('title'))
      .toBe('imageViewer.lineFollowNoBoxes'));
    expect(toggle(container)?.className).toContain('opacity-50');
  });
});
