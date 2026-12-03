/** @vitest-environment jsdom */
import { render, screen, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, afterEach } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (k: string, o?: unknown) => (o && typeof o === 'object' ? `${k}:${JSON.stringify(o)}` : k),
  }),
}));
vi.mock('../../../contexts/FeedbackContext', () => ({ useNotify: () => () => {}, useConfirm: () => async () => true }));

import ExemplarMaterial from '../ExemplarMaterial';
import type { WorkExemplarsResponse } from '../../../services/workApi';

afterEach(cleanup);

const data: WorkExemplarsResponse = {
  exemplars: [{ id: 'e1', holder: 'TÜR' }], unknown_pages: [],
  page_numbers: { s1: 1, s2: 2 }, page_files: ['s1.jpg', 's2.jpg'], page_count: 2, convolutes: [],
};

describe('ExemplarMaterial — täpp (#888)', () => {
  it('märkusega pildil ja kommentaaridega lehel on ruudustikus täpp', () => {
    render(
      <MemoryRouter>
        <ExemplarMaterial workId="w1" selected="pages" data={data} manifest={null} canEdit={false} canCompare={false}
          imageToken={null} authToken={null} onOpen={() => {}} onCompare={() => {}} onManifest={() => {}}
          onImported={() => {}} pageComments={{ s2: [{ id: 'c', text: 't', author: 'A', created_at: '' }] }} />
      </MemoryRouter>,
    );
    expect(screen.getAllByTestId('material-thumb')).toHaveLength(2);
    expect(screen.getAllByTestId('note-dot')).toHaveLength(1);
  });

  it('eksemplari märkusega pilt saab täpi', () => {
    render(
      <MemoryRouter>
        <ExemplarMaterial workId="w1" selected="e1" data={data}
          manifest={{ revision: 1, imports: {}, images: [{ id: 'a', note: 'x', source: { kind: 'photo' } }, { id: 'b', source: { kind: 'photo' } }] }}
          canEdit={false} canCompare={false} imageToken={null} authToken={null} onOpen={() => {}} onCompare={() => {}}
          onManifest={() => {}} onImported={() => {}} />
      </MemoryRouter>,
    );
    expect(screen.getAllByTestId('note-dot')).toHaveLength(1);
  });
});
