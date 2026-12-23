// VuttTheme.ts — CM6 visuaalne teema VUTT editorile
// Serif font, 18px, 1.7 line-height — vastab vana textarea stailile

import { EditorView } from '@codemirror/view';

export const vuttTheme = EditorView.theme({
  '&': {
    height: '100%',
  },
  '.cm-scroller': {
    overflow: 'auto',
    fontFamily: 'Georgia, Cambria, "Times New Roman", Times, serif',
    fontSize: '18px',
    lineHeight: '1.7',
  },
  '.cm-content': {
    padding: '1.5rem',
    caretColor: '#374151',
    whiteSpace: 'pre',
  },
  '.cm-focused': {
    outline: 'none',
  },
  '.cm-gutters': {
    fontFamily: 'Georgia, Cambria, "Times New Roman", Times, serif',
    fontSize: '18px',
    lineHeight: '1.7',
    backgroundColor: '#f9fafb',
    borderRight: '1px solid #e5e7eb',
    color: '#9ca3af',
    minWidth: '3rem',
  },
  '.cm-gutterElement': {
    padding: '0 0.5rem 0 0',
    lineHeight: '1.7',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'flex-end',
  },
  '.cm-lineNumbers .cm-gutterElement': {
    fontSize: '18px',
    // Kaherealise tabelilahtri kaks numbrit üksteise all (ADR 0096).
    whiteSpace: 'pre',
    textAlign: 'right',
  },
  // Taust ainult reanumbri veerus mõjus poolikuna; aktiivset rida märgib (eraldi
  // aktiivse rea lülitiga) ainult numbri värv — index.css `.vutt-active-line`.
  '.cm-activeLineGutter': {
    backgroundColor: 'transparent',
  },
  '.cm-activeLine': {
    backgroundColor: 'transparent',
  },
  '.cm-selectionBackground': {
    backgroundColor: '#dbeafe !important',
  },
  '&.cm-focused .cm-selectionBackground': {
    backgroundColor: '#bfdbfe !important',
  },
  '.cm-cursor': {
    borderLeftColor: '#374151',
    borderLeftWidth: '2px',
  },
  '.cm-line': {
    padding: '0',
  },
  // Paaristägid peidetakse CSS-iga, mitte replace-widgetina.
  // See käib kokku VuttMarkupExtensioni mark+atomic mudeliga, mis oli viimane stabiilselt töötanud
  // lahendus plain caret nooleliikumise jaoks tagide ümber.
  // Peidetud tägi PEAB jääma mõõdetavaks — `display: none` EI KÕLBA.
  // `posAtCoords` skaneerimissilmus (ainult vertikaalne kursoriliikumine) küsib
  // iga rea kohta `coordsAt(block.to, -1)` (alla) või `coordsAt(block.from, 1)`
  // (üles). `display: none` sisul ei ole DOM-kasti → `coordsAt` tagastab `null`
  // → silmus ei peatu sellel real, vaid läheb järgmisele. Üleni italic lehel ei
  // peata teda ükski rida: nool alla viib kursori `doc.length`-i (kasutaja
  // vaates kaob ära), nool üles nulli. Null-laiusega, aga OLEMASOLEV kast
  // annab ristküliku ja silmus peatub õigel real.
  '.vutt-hidden-tag': {
    display: 'inline-block',
    width: '0',
    overflow: 'hidden',
    verticalAlign: 'top',
  },
  '.vutt-ann': {
    backgroundColor: '#fef9c3',
    borderBottom: '2px solid #eab308',
    borderRadius: '2px',
    cursor: 'help',
  },
  // Agendi tekstiettepaneku diff (#641): lisatu roheline, kustutatu läbikriipsutatud.
  '.vutt-prop-ins': {
    backgroundColor: '#dcfce7',
    borderBottom: '2px solid #16a34a',
  },
  '.vutt-prop-del': {
    color: '#b91c1c',
    backgroundColor: '#fee2e2',
    textDecoration: 'line-through',
    userSelect: 'none',
  },
  // Otsingupaneel — block-layout et <br> töötaks, kõik read eraldi
  '.cm-search': {
    padding: '5px 8px 6px',
    fontFamily: 'ui-sans-serif, system-ui, sans-serif',
    fontSize: '13px',
    backgroundColor: '#f9fafb',
    borderTop: '1px solid #e5e7eb',
    lineHeight: '2',
  },
  '.cm-search .cm-textfield': {
    fontFamily: 'ui-sans-serif, system-ui, sans-serif',
    fontSize: '13px',
    padding: '2px 6px',
    border: '1px solid #d1d5db',
    borderRadius: '4px',
    outline: 'none',
    width: '130px',
  },
  '.cm-search .cm-textfield:focus': {
    borderColor: '#6366f1',
    boxShadow: '0 0 0 2px rgba(99, 102, 241, 0.2)',
  },
  '.cm-search .cm-button': {
    padding: '2px 7px',
    fontSize: '12px',
    border: '1px solid #d1d5db',
    borderRadius: '4px',
    backgroundColor: 'white',
    cursor: 'pointer',
  },
  '.cm-search .cm-button:hover': {
    backgroundColor: '#f3f4f6',
  },
  '.cm-search label': {
    fontSize: '11px !important',
    color: '#6b7280',
    cursor: 'pointer',
    marginRight: '4px',
    whiteSpace: 'nowrap !important',
  },
  '.cm-searchMatch': {
    backgroundColor: '#fef08a',
    outline: '1px solid #fbbf24',
    borderRadius: '2px',
  },
  '.cm-searchMatch-selected': {
    backgroundColor: '#fde68a',
    outline: '1px solid #f59e0b',
  },
});
