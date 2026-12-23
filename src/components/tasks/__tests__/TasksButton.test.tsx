/** @vitest-environment jsdom */
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const t = (k: string, o?: { count?: number; page?: number; text?: string }) =>
  (o?.count !== undefined ? `${k}:${o.count}` : o?.page ? `${k}:${o.page}` : o?.text ? `${k}:${o.text}` : k);
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t, i18n: { language: 'et' } }) }));
vi.mock('../../../contexts/FeedbackContext', () => ({ useNotify: () => vi.fn(), useConfirm: () => vi.fn() }));
const auth: { user: { username: string; role: string } | null; authToken: string | null } = { user: null, authToken: null };
vi.mock('../../../contexts/UserContext', () => ({ useUser: () => auth }));
const get = vi.fn();
const post = vi.fn();
vi.mock('../../../services/apiClient', () => ({
  ApiError: class extends Error {},
  apiGet: (...a: unknown[]) => get(...a), apiPost: (...a: unknown[]) => post(...a), apiPatch: vi.fn(), apiDelete: vi.fn(),
}));

import TasksButton from '../TasksButton';

const page = (stem: string, n: number) => ({ kind: 'page', work_id: 'w', stem, page: n, label: 'Teos', missing: false });
const task = (id: string, targets: unknown[]) => ({
  id, text: id, private: false, check_kind: null, source: 'user', status: 'open',
  created_by: { username: 'mina', name: 'Mina' }, created_at: 1, assignee: null, closed_by: null,
  closed_at: null, reason: null, targets, can: { edit: true, delete: true, claim: true, release: false, publish: false },
});
const two = [task('mujal', [page('b', 9)]), task('siin', [page('a', 7)])];
const ui = (p = { stem: 'a', number: 7 }) => (
  <MemoryRouter><TasksButton scope={{ work_id: 'w' }} page={p} /><p>kõrval</p></MemoryRouter>
);
const openIt = async (n: number) => fireEvent.click(await screen.findByRole('button', { name: `popover.open:${n}` }));

beforeEach(() => {
  vi.clearAllMocks();
  auth.user = { username: 'mina', role: 'editor' };
  auth.authToken = 'tok';
  get.mockResolvedValue({ tasks: two, can_add: true });
  post.mockResolvedValue({});
});
afterEach(() => cleanup());

describe('TasksButton', () => {
  it('sisselogimata külastajale ikooni ega päringut ei ole', () => {
    auth.user = null;
    render(ui());
    expect(screen.queryByRole('button')).toBeNull();
    expect(get).not.toHaveBeenCalled();
  });

  it('teosel, kuhu lisada ei saa ja ülesandeid pole, ikooni ei ole', async () => {
    get.mockResolvedValue({ tasks: [], can_add: false });
    render(ui());
    await waitFor(() => expect(get).toHaveBeenCalled());
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('kaks ikooni samal lehel teevad ühe päringu', async () => {
    render(<>{ui()}{ui()}</>);
    expect(await screen.findAllByRole('button', { name: 'popover.open:2' })).toHaveLength(2);
    expect(get).toHaveBeenCalledTimes(1);
  });

  it('praeguse lehe ülesanne on eespool; lehe vahetus ei lae uuesti', async () => {
    const { rerender } = render(ui());
    await openIt(2);
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2)); // avamine värskendab
    const texts = () => screen.getAllByRole('listitem').map(li => li.querySelector('p')!.textContent);
    expect(texts()).toEqual(['siin', 'mujal']);
    expect(screen.getByRole('link', { name: 'target.page:9' }).getAttribute('href')).toBe('/work/w/9');
    rerender(ui({ stem: 'b', number: 9 }));
    expect(texts()).toEqual(['mujal', 'siin']);
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('uus ülesanne jääb selle lehe külge, kus vorm avati', async () => {
    const { rerender } = render(ui());
    await openIt(2);
    fireEvent.click(screen.getByRole('button', { name: 'add' }));
    fireEvent.change(screen.getByLabelText('form.text'), { target: { value: 'Uus' } });
    rerender(ui({ stem: 'b', number: 9 }));
    fireEvent.click(screen.getByRole('button', { name: 'add' }));
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post.mock.calls[0][1]).toEqual({ text: 'Uus', private: false, targets: [{ kind: 'page', work_id: 'w', stem: 'a' }] });
  });

  it('klõps kõrvale sulgeb akna, aga mitte pooleli teksti', async () => {
    render(ui());
    await openIt(2);
    fireEvent.click(screen.getByRole('button', { name: 'add' }));
    fireEvent.mouseDown(screen.getByText('kõrval'));
    expect(screen.getByRole('dialog')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'common:buttons.cancel' }));
    fireEvent.mouseDown(screen.getByText('kõrval'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
