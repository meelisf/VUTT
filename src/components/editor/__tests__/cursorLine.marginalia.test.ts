/** @vitest-environment jsdom */
import { describe, it, expect, afterEach } from 'vitest';
import { EditorSelection, EditorState } from '@codemirror/state';
import { EditorView } from '@codemirror/view';
import { cursorLineHighlight } from '../cursorLine';
import { marginaliaExtension } from '../MarginaliaExtension';

let view: EditorView | null = null;
afterEach(() => { view?.destroy(); view = null; document.body.replaceChildren(); });

// Marginaalia eelmisel real (suletud grupp → block-replace kuni põhirea alguseni)
const doc = 'esimene rida\n<m>so wie</m>\n<m>auch die</m>\nkönnen drucken laßen\nviimane';

function mount(cursorAt: number) {
  const parent = document.createElement('div');
  document.body.appendChild(parent);
  view = new EditorView({
    parent,
    state: EditorState.create({
      doc,
      selection: EditorSelection.cursor(cursorAt),
      extensions: [marginaliaExtension('column'), cursorLineHighlight()],
    }),
  });
  return view;
}

describe('aktiivne rida marginaaliaga real (#897)', () => {
  it('rea tekst saab .cm-activeLineText ka siis, kui eelmine rida on peidetud marginaalia', () => {
    const at = doc.indexOf('drucken');
    const v = mount(at);
    const marked = v.contentDOM.querySelectorAll('.cm-activeLineText');
    expect(marked.length).toBeGreaterThan(0);
    expect(Array.from(marked).map(e => e.textContent).join('')).toContain('können drucken laßen');
  });

  it('tavalisel real on mõlemad: .cm-activeLine ja .cm-activeLineText', () => {
    const v = mount(doc.indexOf('viimane') + 2);
    expect(v.contentDOM.querySelector('.cm-activeLine')?.textContent).toBe('viimane');
    expect(v.contentDOM.querySelector('.cm-activeLineText')?.textContent).toBe('viimane');
  });
});
