import { beforeEach, describe, expect, it, vi } from 'vitest';

// Reakastide API (#897): lugemine töölauale ja haldusvaate tuvastus.
const { fetchMock } = vi.hoisted(() => ({ fetchMock: vi.fn() }));
vi.mock('../../utils/fetchWithTimeout', () => ({
  fetchWithTimeout: fetchMock,
  getAuthHeaders: (t?: string | null) => (t ? { Authorization: `Bearer ${t}` } : {}),
}));
vi.mock('../../config', () => ({ FILE_API_URL: '/api/files', IMAGE_BASE_URL: '/api/images' }));

import {
  cancelLineBoxes, estimateLineBoxes, getLineBoxSummary, getPageLineBoxes, lineBoxRunBody, reviewLineBoxes, startLineBoxes,
} from '../lineBoxApi';

const respond = (status: number, body: unknown) => fetchMock.mockResolvedValue({
  ok: status < 400, status, headers: new Headers(), json: async () => body, text: async () => JSON.stringify(body),
});
const call = () => fetchMock.mock.calls.at(-1)!;

beforeEach(() => fetchMock.mockReset());

describe('lineBoxApi', () => {
  it('lehe kastid: GET õigele teele, tagastab kirje', async () => {
    const entry = { entry_id: 'e1', image_sha256: 'x', model: 'm', rows: [], complete: true, review: null };
    respond(200, entry);
    expect(await getPageLineBoxes('w', 'p-001.jpg', 't')).toEqual(entry);
    expect(String(call()[0])).toBe('/api/files/works/w/line-boxes/p-001.jpg');
    expect(call()[1].headers.Authorization).toBe('Bearer t');
  });

  it('lehe kastid: 404 → null (tuvastust pole)', async () => {
    respond(404, { detail: 'Lehel pole reakaste' });
    expect(await getPageLineBoxes('w', 'p-001.jpg', 't')).toBeNull();
  });

  it('lehe kastid: 403 visatakse edasi', async () => {
    respond(403, { detail: 'Puudub õigus' });
    await expect(getPageLineBoxes('w', 'p-001.jpg', 't')).rejects.toMatchObject({ status: 403 });
  });

  it('failinimi kodeeritakse', async () => {
    respond(200, { stale: true });
    expect(await getPageLineBoxes('w', 'a b#.jpg', 't')).toEqual({ stale: true });
    expect(String(call()[0])).toBe('/api/files/works/w/line-boxes/a%20b%23.jpg');
  });

  it('haldusteed', async () => {
    respond(200, { gemini_enabled: true, pages: {} });
    await getLineBoxSummary('w', 't');
    expect(String(call()[0])).toBe('/api/files/admin/work/w/line-boxes');

    respond(200, { pages: 2, empty: 0, estimate_eur: 0.1 });
    await estimateLineBoxes('w', 't', { pages: ['p-001.jpg'] });
    expect(String(call()[0])).toBe('/api/files/admin/work/w/line-boxes/estimate');
    expect(JSON.parse(call()[1].body)).toEqual({ pages: ['p-001.jpg'] });

    respond(200, { status: 'started', total: 2 });
    await startLineBoxes('w', 't', { redo: true });
    expect(String(call()[0])).toBe('/api/files/admin/work/w/line-boxes');
    expect(call()[1].method).toBe('POST');

    respond(200, { status: 'cancelling' });
    await cancelLineBoxes('w', 't');
    expect(String(call()[0])).toBe('/api/files/admin/work/w/line-boxes/cancel');

    respond(200, { status: 'ok', review: { state: 'ok' } });
    await reviewLineBoxes('w', 't', { file: 'p-001.jpg', entry_id: 'e1', state: 'ok' });
    expect(String(call()[0])).toBe('/api/files/admin/work/w/line-boxes/review');
    expect(call()[1].method).toBe('PUT');
  });

  it('käivituse keha: valik → uuesti tuvastus, valikuta → ainult vajavad lehed', () => {
    expect(lineBoxRunBody(new Set(['p-001.jpg', 'p-002.jpg']))).toEqual({ pages: ['p-001.jpg', 'p-002.jpg'], redo: true });
    expect(lineBoxRunBody(new Set())).toEqual({});
    expect(lineBoxRunBody([])).not.toHaveProperty('redo');
  });
});
