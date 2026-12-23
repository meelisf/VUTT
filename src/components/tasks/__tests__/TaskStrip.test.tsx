/** @vitest-environment jsdom */
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { createMemoryRouter, RouterProvider, useParams } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const t = (k: string) => k;
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t }) }));
const notify = vi.fn();
vi.mock('../../../contexts/FeedbackContext', () => ({ useNotify: () => notify, useConfirm: () => vi.fn() }));
vi.mock('../../../contexts/UserContext', () => ({ useUser: () => ({ user: { username: 'mina' }, authToken: 'tok' }) }));
vi.mock('../../../services/tasksService', () => ({
  getTask: vi.fn(), closeTask: vi.fn(), reopenTask: vi.fn(), onTasksChanged: () => () => {},
}));

import * as api from '../../../services/tasksService';
import { rememberTasksUrl } from '../taskHelpers';
import { ScopedTaskStrip } from '../TaskStrip';

const Page = () => <ScopedTaskStrip scope={useParams().workId} />;
const show = (path: string) => {
  const router = createMemoryRouter([{ path: '/work/:workId/:n?', element: <Page /> }], { initialEntries: [path] });
  render(<RouterProvider router={router} />);
  return (to: string) => act(() => router.navigate(to, { replace: true }));
};
let status = 'open';

beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  status = 'open';
  vi.mocked(api.getTask).mockImplementation(async (_t, id) => ({ id, text: 'Kontrolli', status }) as never);
  vi.mocked(api.closeTask).mockImplementation(async () => { status = 'done'; return {} as never; });
});
afterEach(() => cleanup());

describe('TaskStrip', () => {
  it('ilma `?task=`-ita riba ega päringut ei ole', () => {
    show('/work/w/1');
    expect(screen.queryByRole('region')).toBeNull();
    expect(api.getTask).not.toHaveBeenCalled();
  });

  it('püsib lehe pööramisel, kaob teise teose juures', async () => {
    const go = show('/work/w?task=x');
    await screen.findByText('Kontrolli');
    await go('/work/w/1');
    await go('/work/w/2');
    expect(screen.getByText('Kontrolli')).toBeTruthy();
    expect(api.getTask).toHaveBeenCalledTimes(1);
    await go('/work/muu/1');
    expect(screen.queryByRole('region')).toBeNull();
  });

  it('tehtuks märkimine jätab tagasitee nimekirja viimasesse seisu', async () => {
    rememberTasksUrl('?tab=shared&q=moller');
    show('/work/w/1?task=x');
    fireEvent.click(await screen.findByRole('button', { name: 'strip.markDone' }));
    expect(await screen.findByRole('button', { name: 'strip.undo' })).toBeTruthy();
    expect(api.closeTask).toHaveBeenCalledWith('tok', 'x', 'done');
    expect(notify).not.toHaveBeenCalled();
    expect(screen.getByRole('link', { name: 'strip.back' }).getAttribute('href')).toBe('/tasks?tab=shared&q=moller');
  });

  it('peidetud riba ei tule lehe pööramisel tagasi', async () => {
    const go = show('/work/w/1?task=x');
    fireEvent.click(await screen.findByRole('button', { name: 'strip.close' }));
    await go('/work/w/2');
    expect(screen.queryByRole('region')).toBeNull();
  });

  it('nähtamatu või kustutatud ülesanne ei näita midagi', async () => {
    vi.mocked(api.getTask).mockRejectedValue(new Error('404'));
    show('/work/w/1?task=x');
    await waitFor(() => expect(api.getTask).toHaveBeenCalled());
    expect(screen.queryByRole('region')).toBeNull();
  });
});
