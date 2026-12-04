/** @vitest-environment jsdom */
import { render, screen, cleanup, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest';

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k: string) => k }) }));
vi.mock('../PageCommentsPanel', () => ({ default: () => <div><textarea data-testid="comment-box" /></div> }));
vi.mock('../CommentHistoryPanel', () => ({ default: () => null }));
vi.mock('../PageTagsPanel', () => ({ default: () => null }));
vi.mock('../WorkTagsPanel', () => ({ default: () => null }));
vi.mock('../WorkSetsPanel', () => ({ default: () => null }));
vi.mock('../WorkPartsPanel', () => ({ default: () => null }));
vi.mock('../TextAnnotationsPanel', () => ({ default: () => null }));
vi.mock('../WorkInfoPanel', () => ({ default: ({ guide }: { guide: React.ReactNode }) => <div>{guide}</div> }));
const notes = vi.fn();
vi.mock('../useExemplarNotes', () => ({ useExemplarNotes: () => notes() }));

import AnnotationsTab from '../AnnotationsTab';
import type { Page } from '../../../types';

afterEach(cleanup);
beforeEach(() => { notes.mockReset(); });

const page = { id: 'w1-3', work_id: 'w1', image_url: '/api/images/slug/w-003.jpg', comments: [] } as unknown as Page;

function renderTab(url = '/work/w1/3') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <AnnotationsTab page={page} page_tags={[]} setPageTags={() => {}} comments={[]} setComments={() => {}}
        readOnly={false} user={{ username: 'u', role: 'editor' }} authToken="t" lang="et"
        textAnnotations={[]} textContent="" onSaveTextAnnotations={async () => {}} onDeleteTextAnnotation={async () => {}} />
    </MemoryRouter>,
  );
}

describe('AnnotationsTab — eksemplaride märkmed (#888)', () => {
  it('paaris pildi märge lehe märkmete juures ja juhise loenduris', () => {
    notes.mockReturnValue({ 'w-003': [{ eid: 'e1', holder: 'TÜR', image_id: 'i1', note: 'Lk 5 puudu' }] });
    renderTab();
    expect(screen.getByTestId('exemplar-notes-block').textContent).toContain('Lk 5 puudu');
    const pill = document.querySelector('[data-guide="pageNotes"]');
    expect(pill?.textContent).toContain('1');
  });

  it('teise lehe märge siia ei tule', () => {
    notes.mockReturnValue({ 'w-004': [{ eid: 'e1', image_id: 'i1', note: 'x' }] });
    renderTab();
    expect(screen.queryByTestId('exemplar-notes-block')).toBeNull();
  });

  it('?notes=add viib kommentaarikasti fookusesse', async () => {
    notes.mockReturnValue({});
    window.HTMLElement.prototype.scrollIntoView = vi.fn();
    renderTab('/work/w1/3?notes=add');
    await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId('comment-box')));
  });
});
