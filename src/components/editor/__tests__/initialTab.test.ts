import { describe, expect, it } from 'vitest';
import { initialEditorTab } from '../initialTab';

describe('initialEditorTab', () => {
  it('?part= avab märgenduse vahekaardi ka siis, kui vaikevalik on redaktor', () => {
    expect(initialEditorTab('p1', 'edit')).toBe('annotate');
  });
  it('ilma osata kehtib kasutaja vaikevalik', () => {
    expect(initialEditorTab(null, 'annotate')).toBe('annotate');
    expect(initialEditorTab(null, undefined)).toBe('edit');
  });
  it('?notes=add (kõrvutuse link „Lisa märge töölaual", #888) avab märgenduse', () => {
    expect(initialEditorTab(null, 'edit', 'add')).toBe('annotate');
    expect(initialEditorTab(null, 'edit', null)).toBe('edit');
  });
});
