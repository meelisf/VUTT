import { describe, it, expect, vi, beforeEach } from 'vitest';

const apiGet = vi.fn();
vi.mock('../apiClient', async (orig) => ({
  ...(await orig<typeof import('../apiClient')>()),
  apiGet: (...a: unknown[]) => apiGet(...a),
}));

import { fetchObservations } from '../exemplarObservationsService';

beforeEach(() => apiGet.mockReset());

describe('exemplarObservationsService (#696)', () => {
  it('fetchObservations: GET õigele teele tokeniga', async () => {
    apiGet.mockResolvedValue({ revision: 1, observations: [] });
    const r = await fetchObservations('w1', 'e1', 't');
    expect(apiGet).toHaveBeenCalledWith('/works/w1/exemplars/e1/observations', { token: 't' });
    expect(r.revision).toBe(1);
  });
});
