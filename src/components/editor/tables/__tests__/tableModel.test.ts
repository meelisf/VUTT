import { describe, expect, it } from 'vitest';
import {
  addBraceSign, applyChanges, braceColumns, breakCell, fillCells, findBlocks, makeBrace, makeTable, paperLines, parseTsv, removeBraceSign,
  stepCell, tableOp, type TableResult,
} from '../tableModel';

// `¤` märgib kursorit.
const at = (s: string) => ({ text: s.replace('¤', ''), pos: s.indexOf('¤') });
const show = (text: string, r: TableResult | null) => {
  if (!r) return null;
  if (!r.ok) return r.reason;
  const out = applyChanges(text, r.changes);
  return `${out.slice(0, r.cursor)}¤${out.slice(r.cursor)}`;
};
const op = (s: string, o: Parameters<typeof tableOp>[2]) => { const { text, pos } = at(s); return show(text, tableOp(text, pos, o)); };
const T = (...rows: string[]) => `x\n<tab>\n${rows.join('\n')}\n</tab>\ny`;

describe('tableOp', () => {
  it('read', () => {
    expect(op(T('a¤ | 1', 'b | 2'), 'rowBelow')).toBe(T('a | 1', '¤|', 'b | 2'));
    expect(op(T('a | 1', 'b¤ | 2'), 'rowDelete')).toBe(T('a¤ | 1'));
    expect(op(T('a¤ | 1', 'b | 2'), 'rowDelete')).toBe(T('b¤ | 2'));
  });
  it('veerud; üle laiuse rida jääb puutumata', () => {
    expect(op(T('a¤ | 1', 'vahe', 'b | 2'), 'colLeft')).toBe(T('¤| a | 1', 'vahe', '| b | 2'));
    expect(op(T('a¤ | 1', 'vahe', 'b | 2'), 'colRight')).toBe(T('a | ¤ | 1', 'vahe', 'b |  | 2'));
    expect(op(T('a | 1¤', 'b | 2'), 'colDelete')).toBe(T('a¤', 'b'));
  });
  it('nihutamine liigutab lahtreid siit paremale ja hüppab üle vaheteksti', () => {
    expect(op(T('Dnca | 11¤ | öre', 'vahe', 'V | 9 | öre'), 'shiftDown'))
      .toBe(T('Dnca |  |', 'vahe', 'V | 11¤ | öre', '| 9 | öre'));
    expect(op(T('Dnca |  |', 'vahe', 'V | 11¤ | öre', '| 9 | öre'), 'shiftUp'))
      .toBe(T('Dnca | 11¤ | öre', 'vahe', 'V | 9 | öre'));
    expect(op(T('a | 1', 'b | 2¤'), 'shiftUp')).toBe('notEmpty');
  });
  it('marginaaliarida tabeli sees jääb oma kohale', () => {
    expect(op(T('a¤ | 1', '<m>NB</m>', 'b | 2'), 'colRight')).toBe(T('a | ¤ | 1', '<m>NB</m>', 'b |  | 2'));
  });
  it('poolitamine ja ühendamine on teineteise pöördtehted; vahetekst saab reaks', () => {
    const two = op(T('a | 1', 'b¤ | 2'), 'split')!;
    expect(two).toBe('x\n<tab>\na | 1\n</tab>\n<tab>\nb¤ | 2\n</tab>\ny');
    expect(op('<tab>\na¤ | 1\n</tab>\nSumma\n<tab>\nb | 2\n</tab>', 'mergeNext')).toBe('<tab>\na¤ | 1\nSumma\nb | 2\n</tab>');
    expect(op(T('a¤ | 1'), 'mergeNext')).toBe('noNext');
    expect(op(T('a¤ | 1'), 'split')).toBe('firstRow');
    expect(op('<tab>\na¤ | 1\n</tab>\n<pb/>\n<tab>\nb | 2\n</tab>', 'mergeNext')).toBe('mixed');
  });
  it('üle laiuse ja tagasi, tekstiks', () => {
    expect(op(T('a | 1', 'S.¤ | 11'), 'toggleSpan')).toBe(T('a | 1', 'S. 11¤'));
    expect(op(T('a | 1', 'S. 11¤'), 'toggleSpan')).toBe(T('a | 1', 'S. 11¤ |'));
    expect(op(T('| a¤ | 1', 'b |  | 2'), 'unwrap')).toBe('x\n¤a 1\nb 2\ny');
    expect(op('<brace>\na¤\n{\nb\n</brace>', 'unwrap')).toBe('¤a\n{\nb');
  });
});

describe('liikumine ja kleepimine', () => {
  it('Tab lisab lõpus rea', () => {
    const { text, pos } = at(T('a¤ | 1'));
    expect(show(text, stepCell(text, pos, 1))).toBe(T('a | 1¤'));
    const e = at(T('a | 1¤'));
    expect(show(e.text, stepCell(e.text, e.pos, 1))).toBe(T('a | 1', '¤|'));
  });
  it('Excelist: ruudustik kasvab, literaalne | saab ¦-ks', () => {
    const { text, pos } = at(T('a | ¤', 'b |'));
    expect(show(text, fillCells(text, pos, parseTsv('1\töre\r\n2\tx|y\r\n3\tz\r\n')))).toBe(T('a | 1¤ | öre', 'b | 2 | x¦y', '| 3 | z'));
  });
});

describe('reavahetus lahtris', () => {
  it('jääb samasse lahtrisse; valik üle lahtripiiri keeldub', () => {
    const { text, pos } = at(T('Jaan¤ Tamm | 5'));
    expect(show(text, breakCell(text, pos, pos + 1))).toBe(T('Jaan<lb/>¤Tamm | 5'));
    expect(show(text, breakCell(text, pos, pos + 7))).toBe('mixed');
    expect(op(T('Jaan<lb/>Tamm¤ | 5'), 'unwrap')).toBe('x\n¤Jaan\nTamm 5\ny');
  });
  it('Exceli mitmerealine lahter', () => {
    expect(parseTsv('"a\nb ""c"""\t1\n"d"\t2')).toEqual([['a<lb/>b "c"', '1'], ['d', '2']]);
  });
});

describe('loomine valikust', () => {
  const all = (t: string, f: (t: string, a: number, b: number) => TableResult) => {
    const r = f(t, 0, t.length); return r.ok ? applyChanges(t, r.changes) : r.reason;
  };
  it('nimetused ja summad eri järjekorras', () => {
    const t = 'VIII.\nden 2 Bönedag\n16 öre\n12 öre\n2 feria\n0';
    expect(all(t, (x, a, b) => makeTable(x, a, b))).toBe('<tab>\nVIII. | 16 | öre\nden 2 Bönedag | 12 | öre\n2 feria | 0 |\n</tab>');
  });
  it('valmis eraldajad jäävad ridadeks; muu tekst üheveeruliseks; marginaalia → keeldumine', () => {
    expect(all('a | 1\nb\t2\nc | 3', (x, a, b) => makeTable(x, a, b))).toBe('<tab>\na | 1\nb | 2\nc | 3\n</tab>');
    expect(all('a\nb|c', (x, a, b) => makeTable(x, a, b))).toBe('<tab>\na\nb¦c\n</tab>');
    expect(all('a\n<m>b</m>', (x, a, b) => makeTable(x, a, b))).toBe('mixed');
  });
  it('kolmikklõpsu valik ei haara järgmist rida', () => {
    const t = 'a\nb\nc';
    const r = makeTable(t, 0, 4);
    expect(r.ok && applyChanges(t, r.changes)).toBe('<tab>\na\nb\n</tab>\nc');
  });
  it('Gezeliuse senine kuju → looksulud', () => {
    expect(all('πατήρ\n{ἀριστᾷν\n{δειπνεῖν}\nτῇ ὥρᾳ\n{δεκάτῃ.\n{ἕκτῃ.', makeBrace))
      .toBe('<brace>\nπατήρ\n{\nἀριστᾷν\nδειπνεῖν\n}\nτῇ ὥρᾳ\n{\nδεκάτῃ.\nἕκτῃ.\n</brace>');
  });
  it('sulg läheb omaette reale ja kursor järgmisele', () => {
    const sign = (x: string, c: '{' | '}' = '{') => { const { text, pos } = at(x); return show(text, addBraceSign(text, pos, c)); };
    expect(sign('<brace>\na¤\n</brace>')).toBe('<brace>\na\n{\n¤\n</brace>');
    expect(sign('<brace>\n¤\n</brace>')).toBe('<brace>\n{\n¤\n</brace>');
    expect(sign('<brace>\na¤b\n</brace>', '}')).toBe('<brace>\na\n}\n¤b\n</brace>');
    expect(sign('<brace>\na¤\n{\nb\n</brace>')).toBe('<brace>\na\n{\n¤b\n</brace>');
    expect(sign('<brace>\na¤\nb\n</brace>')).toBe('<brace>\na\n{\n¤b\n</brace>');
    expect(sign('a¤')).toBe(null);
  });
  it('sulu kustutamine ei liida plokkide teksti', () => {
    const rm = (x: string, d: 1 | -1) => { const { text, pos } = at(x); return show(text, removeBraceSign(text, pos, d)); };
    expect(rm('<brace>\na\n{\n¤b\n</brace>', -1)).toBe('<brace>\na\n¤b\n</brace>');
    expect(rm('<brace>\na\n{\n¤\n</brace>', -1)).toBe('<brace>\na¤\n</brace>');
    expect(rm('<brace>\na¤\n{\nb\n</brace>', 1)).toBe('<brace>\na¤\nb\n</brace>');
    expect(rm('<brace>\n{\n¤\n</brace>', -1)).toBe('<brace>\n¤\n</brace>');
    expect(rm('x\n<brace>\n¤\n</brace>\ny', -1)).toBe('x\n¤\ny');
    expect(rm('<brace>\n¤a\nb\n</brace>', -1)).toBe('<brace>\n¤a\nb\n</brace>');
  });
  it('veergudeks jaotamine', () => {
    expect(braceColumns(findBlocks('<brace>\na\n{\nb\nc\n</brace>')[0]).map(c => c.sign ?? c.items.length)).toEqual([1, '{', 2]);
  });
});

describe('sulg sulu sees', () => {
  const FLAT = '<brace>\nAdfer\n{\nepulas\ncarnes\naſſatas\nelixas\npiſces\n</brace>';
  const NESTED = '<brace>\nAdfer\n{\nepulas\n<brace>\ncarnes\n{\naſſatas\nelixas\n</brace>\npiſces\n</brace>';
  const run = (x: string, f: (t: string, p: number) => TableResult | null) => { const { text, pos } = at(x); return show(text, f(text, pos)); };
  it('plokipuu: sisemine rühm on välimise tulba üks kirje', () => {
    const [b, ...rest] = findBlocks(NESTED);
    expect(rest).toEqual([]);
    expect(b.rows.map(r => r.text)).toEqual(['Adfer', '{', 'epulas', 'piſces']);
    expect(b.children[0].rows.map(r => r.text)).toEqual(['carnes', '{', 'aſſatas', 'elixas']);
    const cols = braceColumns(b);
    expect(cols[2].items.map(i => (i.cols ? 'rühm' : i.text))).toEqual(['epulas', 'rühm', 'piſces']);
  });
  it('sulgemata välimine plokk ei peida sisemist', () => {
    expect(findBlocks('<brace>\na\n<brace>\nb\n</brace>').map(b => b.rows[0].text)).toEqual(['b']);
    expect(findBlocks('<brace>\na\n<tab>\nb\n</tab>').map(b => b.type)).toEqual(['tab']);
  });
  it('valitud read → sisemine rühm; valikuta kursori rida; kolmas tase keelatud', () => {
    const r = makeBrace(FLAT, FLAT.indexOf('carnes'), FLAT.indexOf('elixas') + 6);
    expect(r.ok && applyChanges(FLAT, r.changes)).toBe(NESTED.replace('carnes\n{', 'carnes'));
    expect(run('<brace>\na\n{\nb¤\nc\n</brace>', (t, p) => makeBrace(t, p, p))).toBe('<brace>\na\n{\n<brace>\nb¤\n</brace>\nc\n</brace>');
    expect(run(NESTED.replace('carnes', 'carnes¤'), (t, p) => makeBrace(t, p, p))).toBe('tooDeep');
    const over = makeBrace(`x\n${FLAT}`, 0, 15);
    expect(over.ok ? '' : over.reason).toBe('mixed');
  });
  it('omaette real olevad sulud jäävad teisendamisel alles', () => {
    const t = 'a\n{\nb\nc\n}\nd';
    const r = makeBrace(t, 0, t.length);
    expect(r.ok && applyChanges(t, r.changes)).toBe(`<brace>\n${t}\n</brace>`);
  });
  it('sulg ja kustutus käivad kursori rühma kohta', () => {
    expect(run(NESTED.replace('carnes\n{', 'carnes¤'), (t, p) => addBraceSign(t, p, '{'))).toBe(NESTED.replace('aſſ', '¤aſſ'));
    expect(run(NESTED.replace('piſces', '¤piſces'), (t, p) => removeBraceSign(t, p, -1))).toBe(null);
    expect(run(NESTED.replace('epulas', 'epulas¤'), (t, p) => removeBraceSign(t, p, 1))).toBe(null);
    expect(run(NESTED.replace('carnes', '¤carnes'), (t, p) => removeBraceSign(t, p, -1))).toBe(NESTED.replace('carnes', '¤carnes'));
  });
  it('„Tekstiks“ sees võtab ära ainult sisemise rühma koos suluga', () => {
    expect(run(NESTED.replace('carnes', 'carnes¤'), (t, p) => tableOp(t, p, 'unwrap'))?.replace('¤', '')).toBe(FLAT);
    expect(run('<brace>\na\n<brace>\nb¤\n}\n</brace>\nc\n</brace>', (t, p) => tableOp(t, p, 'unwrap'))?.replace('¤', '')).toBe('<brace>\na\nb\nc\n</brace>');
  });
  it('reanumbrid: sisemine rühm loeb oma kõrguse', () => {
    const p = paperLines(`x\n${NESTED}\ny`)!;
    expect([...p.braces]).toEqual([[2, [2, 3, 4, 5]]]);
    expect(p.lines.at(-1)).toEqual([6]);
  });
});

describe('reanumber = rida paberil', () => {
  it('ilma plokita number = tekstirida', () => expect(paperLines('a\nb')).toBe(null));
  it('tägi- ja suluread numbrita; looksulud = kõrgeim tulp; <lb/> lahtris = kaks rida', () => {
    const t = 'a\n<brace>\nb\n{\nc\nd\ne\n</brace>\nf\n<tab>\ng<lb/>h | 1\ni | 2\n</tab>\nj';
    const p = paperLines(t)!;
    expect(p.lines).toEqual([[1], [], [], [], [], [], [], [], [5], [], [6, 7], [8], [], [9]]);
    expect([...p.braces]).toEqual([[2, [2, 3, 4]]]);
  });
});
