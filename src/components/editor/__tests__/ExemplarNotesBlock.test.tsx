/** @vitest-environment jsdom */
import { render, screen, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, afterEach } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (k: string) => k }),
}));

import ExemplarNotesBlock from '../ExemplarNotesBlock';

afterEach(cleanup);

describe('ExemplarNotesBlock (#888)', () => {
  it('iga märkusega paaris pilt = rida + link kõrvutusse', () => {
    render(
      <MemoryRouter>
        <ExemplarNotesBlock workId="w1" stem="w-003" notes={[
          { eid: 'e1', holder: 'TÜR', shelfmark: 'R 1', image_id: 'img1', note: 'Lk 5 puudu' },
          { eid: 'e2', holder: 'UUB', image_id: 'img2', note: 'Gratulatsioon' },
        ]} />
      </MemoryRouter>,
    );
    expect(screen.getAllByTestId('exemplar-note-row')).toHaveLength(2);
    expect(screen.getByText('Lk 5 puudu')).toBeTruthy();
    expect(screen.getByText(/TÜR R 1/)).toBeTruthy();
    const links = screen.getAllByText('exemplarNote.openCompare');
    expect(links[0].closest('a')?.getAttribute('href')).toBe('/work/w1/exemplar/e1?cmp=e1:img1~pages:w-003');
  });

  it('märkmeteta → ei renderda midagi', () => {
    const { container } = render(<MemoryRouter><ExemplarNotesBlock workId="w1" stem="s" notes={[]} /></MemoryRouter>);
    expect(container.firstChild).toBeNull();
  });
});
