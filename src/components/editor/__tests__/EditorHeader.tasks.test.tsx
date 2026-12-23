/** @vitest-environment jsdom */
import { render } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { Work } from '../../../types';

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k: string) => k, i18n: { language: 'et' } }) }));
const seen = vi.fn();
vi.mock('../../tasks/TasksButton', () => ({ default: (p: unknown) => { seen(p); return null; } }));

import EditorHeader from '../EditorHeader';

it('ülesannete ikoon saab teose nanoid-i, mitte lehe ID (`Work.id` = „w1-1")', () => {
  const noop = () => {};
  render(<EditorHeader work={{ id: 'w1-1', work_id: 'w1', title: 'T', year: 1709 } as Work}
    page={{ stem: 's', number: 3 }} activeTab="edit" readOnly={false} isSaving={false} hasUnsavedChanges={false}
    statusDirty={false} saveError={null} onTabChange={noop} onSave={noop} onClearSaveError={noop} />);
  expect(seen.mock.calls[0][0]).toEqual({ scope: { work_id: 'w1' }, page: { stem: 's', number: 3 } });
});
