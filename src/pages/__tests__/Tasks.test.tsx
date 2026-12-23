/** @vitest-environment jsdom */
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const t = (k: string, o?: { text?: string }) => (o?.text ? `${k}:${o.text}` : k);
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t, i18n: { language: 'et' } }) }));
vi.mock('../../components/Header', () => ({ default: () => null }));
const notify = vi.fn();
const confirm = vi.fn();
vi.mock('../../contexts/FeedbackContext', () => ({ useNotify: () => notify, useConfirm: () => confirm }));
const auth = { user: { username: 'mina', role: 'editor' }, authToken: 'tok', isLoading: false };
vi.mock('../../contexts/UserContext', () => ({ useUser: () => auth }));
vi.mock('../../services/tasksService', () => ({
  listTasks: vi.fn(), createTask: vi.fn(), claimTask: vi.fn(), releaseTask: vi.fn(), reopenTask: vi.fn(),
  closeTask: vi.fn(), updateTask: vi.fn(), deleteTask: vi.fn(),
}));

import Tasks from '../Tasks';
import { ApiError } from '../../services/apiClient';
import * as api from '../../services/tasksService';

const task = (id: string, extra = {}) => ({
  id, text: id, private: false, check_kind: null, source: 'user', status: 'open',
  created_by: { username: 'mina', name: 'Mina' }, created_at: 1, assignee: null, closed_by: null,
  closed_at: null, reason: null, targets: [],
  can: { edit: true, delete: true, claim: true, release: false, publish: false }, ...extra,
});
const open = [task('vaba'), task('oma', { private: true, can: { edit: true, delete: true, claim: false, release: false, publish: true } })];

const show = (path = '/tasks') => render(<MemoryRouter initialEntries={[path]}><Tasks /></MemoryRouter>);

beforeEach(() => {
  vi.clearAllMocks();
  auth.user.role = 'editor';
  vi.mocked(api.listTasks).mockImplementation(async (_t, closed) => (closed ? [] : open) as never);
});
afterEach(() => cleanup());

describe('Ülesannete leht', () => {
  it('sakk tuleb URL-ist ja vahetub klõpsuga', async () => {
    show('/tasks?tab=shared');
    expect(await screen.findByText('vaba')).toBeTruthy();
    expect(screen.queryByText('oma')).toBeNull();
    fireEvent.click(screen.getByRole('tab', { name: /tabs.mine/ }));
    expect(screen.getByText('oma')).toBeTruthy();
  });

  it('kaastöölisel ei ole ühiste sakki ja uus ülesanne on isiklik', async () => {
    auth.user.role = 'contributor';
    show('/tasks?tab=shared');
    await screen.findByText('oma');
    expect(screen.queryByRole('tab', { name: /tabs.shared/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'add' }));
    fireEvent.change(screen.getByLabelText('form.text'), { target: { value: ' Uus ' } });
    fireEvent.click(screen.getAllByRole('button', { name: 'add' })[1]);
    await waitFor(() => expect(api.createTask).toHaveBeenCalledWith('tok', { text: 'Uus', private: true }));
  });

  it('kellegi teise võetud ülesanne annab teate ja värskendab loendi', async () => {
    vi.mocked(api.claimTask).mockRejectedValue(new ApiError('not_claimable', 409));
    show('/tasks?tab=shared');
    fireEvent.click(await screen.findByRole('button', { name: 'claim' }));
    await waitFor(() => expect(notify).toHaveBeenCalledWith('errors.taken'));
    expect(api.listTasks).toHaveBeenCalledTimes(4);
  });

  it('„Jäta nii" nõuab põhjust ja ebaõnnestumisel jääb tekst alles', async () => {
    vi.mocked(api.closeTask).mockRejectedValue(new Error('võrk'));
    show('/tasks?tab=shared');
    const row = (await screen.findByText('vaba')).closest('li')!;
    fireEvent.click(within(row).getByRole('button', { name: 'more:vaba' }));
    fireEvent.click(within(row).getByRole('button', { name: 'keep' }));
    const save = within(row).getByRole('button', { name: 'keepConfirm' }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(within(row).getByLabelText('keepReason'), { target: { value: 'Eri isikud' } });
    fireEvent.click(save);
    await waitFor(() => expect(notify).toHaveBeenCalledWith('errors.action'));
    expect(api.closeTask).toHaveBeenCalledWith('tok', 'vaba', 'kept', 'Eri isikud');
    expect((within(row).getByLabelText('keepReason') as HTMLTextAreaElement).value).toBe('Eri isikud');
  });

  it('kustutamine küsib kinnitust', async () => {
    confirm.mockResolvedValue(false);
    show();
    const row = (await screen.findByText('oma')).closest('li')!;
    fireEvent.click(within(row).getByRole('button', { name: 'more:oma' }));
    fireEvent.click(within(row).getByRole('button', { name: 'common:buttons.delete' }));
    await waitFor(() => expect(confirm).toHaveBeenCalled());
    expect(api.deleteTask).not.toHaveBeenCalled();
  });
});
