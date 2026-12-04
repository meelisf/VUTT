import { describe, it, expect } from 'vitest';
import { EditorState } from '@codemirror/state';
import { publishEditorState, getLineFollowSnapshot, setLineFollowToggle } from '../lineFollowStore';

describe('lineFollowStore', () => {
  it('publishEditorState annab curDocLine ja docTexts', () => {
    setLineFollowToggle(true);
    const doc = 'esimene rida\n<m>märkus</m>teine rida\nkolmas';
    const state = EditorState.create({ doc, selection: { anchor: doc.indexOf('teine') } });
    publishEditorState(state);
    const snap = getLineFollowSnapshot();
    expect(snap.docTexts).toEqual(['esimene rida', '<m>märkus</m>teine rida', 'kolmas']);
    expect(snap.curDocLine).toBe(2);
  });

  it('sama doc, kursor liigub → docTexts sama viide', () => {
    setLineFollowToggle(true);
    const s1 = EditorState.create({ doc: 'a\nb\nc' });
    publishEditorState(s1);
    const before = getLineFollowSnapshot().docTexts;
    publishEditorState(s1.update({ selection: { anchor: 4 } }).state);
    const after = getLineFollowSnapshot();
    expect(after.curDocLine).toBe(3);
    expect(after.docTexts).toBe(before);
  });

  it('lüliti väljas → pood ei uuene; sisselülitamine avaldab viimase oleku', () => {
    setLineFollowToggle(false);
    publishEditorState(EditorState.create({ doc: 'x\ny', selection: { anchor: 2 } }));
    expect(getLineFollowSnapshot().docTexts).not.toEqual(['x', 'y']);
    setLineFollowToggle(true);
    expect(getLineFollowSnapshot()).toEqual({ docTexts: ['x', 'y'], curDocLine: 2 });
  });
});
