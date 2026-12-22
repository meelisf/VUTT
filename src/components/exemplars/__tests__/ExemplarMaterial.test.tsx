/** @vitest-environment jsdom */
import { render, screen, cleanup, fireEvent, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (k: string, o?: unknown) => (o && typeof o === 'object' ? `${k}:${JSON.stringify(o)}` : k),
  }),
}));
const notify = vi.hoisted(() => vi.fn());
vi.mock('../../../contexts/FeedbackContext', () => ({ useNotify: () => notify, useConfirm: () => async () => true }));
const svc = vi.hoisted(() => ({ fetch: vi.fn(), patch: vi.fn(), del: vi.fn(), obs: vi.fn() }));
vi.mock('../../../services/exemplarObservationsService', async (orig) => ({
  ...(await orig<typeof import('../../../services/exemplarObservationsService')>()),
  fetchObservations: (...a: unknown[]) => svc.obs(...a),
}));
vi.mock('../../../services/exemplarImagesService', async (orig) => ({
  ...(await orig<typeof import('../../../services/exemplarImagesService')>()),
  fetchExemplarImages: (...a: unknown[]) => svc.fetch(...a),
  patchExemplarImages: (...a: unknown[]) => svc.patch(...a),
  deleteExemplarImage: (...a: unknown[]) => svc.del(...a),
}));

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

describe('ExemplarMaterial — piltide haldus valikurežiimis (#888, 2. osa)', () => {
  type M = import('../../../services/exemplarImagesService').ExemplarManifest;
  const im = (id: string, extra: Record<string, unknown> = {}) => ({ id, source: { kind: 'photo' as const }, ...extra });
  const man = (ids: string[], revision = 2): M => ({ revision, imports: {}, images: ids.map(id => im(id)) });
  const SIX = ['a', 'b', 'c', 'd', 'e', 'f'];

  beforeEach(() => { notify.mockReset(); Object.values(svc).forEach(f => f.mockReset()); });

  function setup(manifest: M = man(SIX), over: Record<string, unknown> = {}) {
    const onOpen = vi.fn();
    const onManifest = vi.fn();
    const onImported = vi.fn();
    const registerOrderDraft = vi.fn();
    const props = {
      workId: 'w1', selected: 'e1', data, manifest, canEdit: true, canCompare: false, imageToken: null,
      authToken: 'tok', onOpen, onCompare: () => {}, onManifest, onImported, registerOrderDraft, ...over,
    };
    const r = render(<MemoryRouter><ExemplarMaterial {...props} /></MemoryRouter>);
    const rerender = (m: M) => r.rerender(<MemoryRouter><ExemplarMaterial {...props} manifest={m} /></MemoryRouter>);
    return { onOpen, onManifest, onImported, registerOrderDraft, rerender };
  }
  const imageThumbs = () => within(screen.getByTestId('exemplar-images')).getAllByTestId('material-thumb');
  const order = () => imageThumbs().map(b => b.getAttribute('data-key'));
  const thumb = (id: string) => imageThumbs().find(b => b.getAttribute('data-key') === id)!;
  const startSelect = () => fireEvent.click(screen.getByText('exemplarImages.manage.select'));
  const moveFirstAfter = (n: string) => {
    startSelect();
    fireEvent.click(thumb('a'));
    fireEvent.change(screen.getByLabelText('exemplarImages.manage.moveLabel'), { target: { value: n } });
    fireEvent.click(screen.getByText('manage.move.button'));
  };

  it('valikurežiimis klõps valib, väljaspool avab pildi', () => {
    const { onOpen } = setup();
    fireEvent.click(thumb('b'));
    expect(onOpen).toHaveBeenCalledWith('e1', 1);
    startSelect();
    fireEvent.click(thumb('c'));
    expect(onOpen).toHaveBeenCalledTimes(1);
    expect(within(thumb('c')).getByTestId('image-select').getAttribute('aria-checked')).toBe('true');
  });

  it('Shift+klõps valib vahemiku', () => {
    setup();
    startSelect();
    fireEvent.click(thumb('b'));
    fireEvent.click(thumb('d'), { shiftKey: true });
    expect(screen.getByText('exemplarImages.manage.selected:{"count":3}')).toBeTruthy();
  });

  it('liiguta → mustand ruudustikus; salvestus saadab värske manifesti järjekorras', async () => {
    const { onManifest } = setup();
    moveFirstAfter('3');
    expect(order()).toEqual(['b', 'c', 'a', 'd', 'e', 'f']);
    const fresh: M = { revision: 7, imports: {}, images: SIX.map(id => im(id, id === 'b' ? { label: 'B2' } : {})) };
    svc.fetch.mockResolvedValue(fresh);
    svc.patch.mockImplementation(async (_w, _e, _rev, images) => ({ revision: 8, imports: {}, images }));
    fireEvent.click(screen.getByText('manage.reorderSave'));
    await waitFor(() => expect(svc.patch).toHaveBeenCalled());
    const [w, e, rev, images, tok] = svc.patch.mock.calls[0];
    expect([w, e, rev, tok]).toEqual(['w1', 'e1', 7, 'tok']);
    expect(images.map((i: { id: string }) => i.id)).toEqual(['b', 'c', 'a', 'd', 'e', 'f']);
    expect(images[0].label).toBe('B2');
    await waitFor(() => expect(onManifest).toHaveBeenCalledWith(expect.objectContaining({ revision: 8 })));
  });

  it('teine kasutaja kustutas pildi mustandi ajal → kirjutust ei toimu', async () => {
    const { onManifest } = setup();
    moveFirstAfter('3');
    const fresh = man(['a', 'b', 'c', 'd', 'e'], 7);
    svc.fetch.mockResolvedValue(fresh);
    fireEvent.click(screen.getByText('manage.reorderSave'));
    await waitFor(() => expect(onManifest).toHaveBeenCalledWith(fresh));
    expect(svc.patch).not.toHaveBeenCalled();
    expect(notify).toHaveBeenCalledWith('exemplarImages.manage.orderConflict', 'warning');
  });

  it('pildi lisamine mustandi ajal: uus lõppu, mustand säilib', () => {
    const { rerender } = setup();
    moveFirstAfter('3');
    rerender(man([...SIX, 'g'], 3));
    expect(order()).toEqual(['b', 'c', 'a', 'd', 'e', 'f', 'g']);
  });

  it('valikurežiimis kõik 30 pilti nähtaval', () => {
    const ids = Array.from({ length: 30 }, (_, i) => `p${i}`);
    setup(man(ids));
    expect(imageThumbs()).toHaveLength(24);
    startSelect();
    expect(imageThumbs()).toHaveLength(30);
  });

  it('kustutus peatub tõrkel: valikust kaob ainult kustutatu', async () => {
    const { onManifest, onImported } = setup();
    startSelect();
    fireEvent.click(thumb('a'));
    fireEvent.click(thumb('c'), { shiftKey: true });
    svc.del.mockResolvedValueOnce(man(['b', 'c', 'd', 'e', 'f'], 3)).mockRejectedValueOnce(new Error('409'));
    fireEvent.click(screen.getByText('manage.bulkDelete.button'));
    fireEvent.click(screen.getByTestId('image-delete-go'));
    await waitFor(() => expect(onManifest).toHaveBeenCalledWith(expect.objectContaining({ revision: 3 })));
    expect(svc.del.mock.calls.map(c => [c[2], c[3]])).toEqual([['a', 2], ['b', 3]]);
    expect(notify).toHaveBeenCalledWith(expect.stringContaining('exemplarImages.manage.deletePartial'), 'error');
    expect(onImported).toHaveBeenCalled();
    expect(screen.getByText('exemplarImages.manage.selected:{"count":2}')).toBeTruthy();
  });

  it('järjekorra mustandi ajal kustutus keelatud', () => {
    setup();
    moveFirstAfter('3');
    expect(screen.getByText('manage.bulkDelete.button').closest('button')).toHaveProperty('disabled', true);
  });

  it('„Muuda pilte" nuppu pole, „Lisa pilte" avab dialoogi', () => {
    setup();
    expect(screen.queryByText('exemplarPage.editImages')).toBeNull();
    fireEvent.click(screen.getByText('exemplarImages.editor.upload'));
    expect(screen.getByTestId('add-images-dialog')).toBeTruthy();
  });

  it('mustand registreeritakse lehe valvurile', () => {
    const { registerOrderDraft } = setup();
    moveFirstAfter('3');
    expect(registerOrderDraft).toHaveBeenLastCalledWith(expect.any(Function));
    fireEvent.click(screen.getByText('manage.reorder.discard'));
    expect(registerOrderDraft).toHaveBeenLastCalledWith(null);
  });

  it('pärast liigutust sihtnumber tühjeneb (nagu WorkManage), valik jääb', () => {
    setup();
    moveFirstAfter('3');
    expect((screen.getByLabelText('exemplarImages.manage.moveLabel') as HTMLInputElement).value).toBe('');
    expect(screen.getByText('exemplarImages.manage.selected:{"count":1}')).toBeTruthy();
  });

  it('valikurežiimis on sildiga pildil näha positsiooni number (ülevaatus I1)', () => {
    setup({ revision: 2, imports: {}, images: [im('a'), im('b'), im('c', { label: 'f. 2r' })] });
    startSelect();
    expect(within(thumb('c')).getByTestId('image-pos').textContent).toBe('3');
  });

  it('järjekorra salvestuse ajal on liigutus keelatud (ülevaatus M1)', async () => {
    setup();
    moveFirstAfter('3');
    svc.fetch.mockReturnValue(new Promise(() => {}));
    fireEvent.click(screen.getByText('manage.reorderSave'));
    fireEvent.click(thumb('d'));
    fireEvent.change(screen.getByLabelText('exemplarImages.manage.moveLabel'), { target: { value: '1' } });
    await waitFor(() => expect(screen.getByText('manage.move.button').closest('button')).toHaveProperty('disabled', true));
  });

  it('valiku tühistus sulgeb kustutuse kinnitusrea (ülevaatus M2)', () => {
    setup();
    startSelect();
    fireEvent.click(thumb('a'));
    fireEvent.click(screen.getByText('manage.bulkDelete.button'));
    expect(screen.getByTestId('image-delete-go')).toBeTruthy();
    fireEvent.click(screen.getByLabelText('exemplarImages.manage.clearSelection'));
    fireEvent.click(thumb('b'));
    expect(screen.queryByTestId('image-delete-go')).toBeNull();
  });
});

describe('ExemplarMaterial — vahekaart „Paber" (#696)', () => {
  const OBS = { revision: 1, observations: [{ id: 'o1', kind: 'watermark' as const, description: 'kroon', source: { kind: 'paber' as const, ref: '7/3', db_id: 85 } }] };
  const props = (over: Record<string, unknown> = {}) => ({
    workId: 'w1', selected: 'e1', data, manifest: { revision: 0, imports: {}, images: [] }, canEdit: false,
    canCompare: false, imageToken: null, authToken: null, onOpen: () => {}, onCompare: () => {},
    onManifest: () => {}, onImported: () => {}, observationCount: 0, tabParam: null, onTab: vi.fn(), ...over,
  });

  it('lugeja, pilte pole, vaatlusi on → kaart nähtav, Paber aktiivne, Pildid vahekaarti pole', async () => {
    svc.obs.mockResolvedValue(OBS);
    render(<MemoryRouter><ExemplarMaterial {...props({ observationCount: 1 })} /></MemoryRouter>);
    expect(screen.getByTestId('exemplar-material')).toBeTruthy();
    expect(screen.queryByText('exemplarPaper.tabImages:{"count":0}')).toBeNull();
    expect(await screen.findByText('kroon')).toBeTruthy();
  });

  it('toimetaja: mõlemad vahekaardid, klõps Paber kutsub onTab', () => {
    const onTab = vi.fn();
    render(<MemoryRouter><ExemplarMaterial {...props({ canEdit: true, onTab })} /></MemoryRouter>);
    fireEvent.click(screen.getByText('exemplarPaper.tabPaper:{"count":0}'));
    expect(onTab).toHaveBeenCalledWith('paper');
    fireEvent.click(screen.getByText('exemplarPaper.tabImages:{"count":0}'));
    expect(onTab).toHaveBeenLastCalledWith('images');
  });

  it('lugeja, pilte ega vaatlusi pole → kaarti pole', () => {
    const { container } = render(<MemoryRouter><ExemplarMaterial {...props()} /></MemoryRouter>);
    expect(container.firstChild).toBeNull();
  });
});

describe('ExemplarMaterial — mida vaadatakse: pealkirjad ja selgitused', () => {
  const two: WorkExemplarsResponse = {
    ...data, exemplars: [{ id: 'e1', holder: 'TÜR', pages: ['s2'] }, { id: 'e2', holder: 'KK', text_witness: true }],
  };
  const ada = (id: string, ref = '10062/1') => ({ id, source: { kind: 'ada' as const, ref } });
  const show = (selected: string, images: ReturnType<typeof ada>[], d = two) => render(
    <MemoryRouter>
      <ExemplarMaterial workId="w1" selected={selected} data={d} manifest={{ revision: 1, imports: {}, images }}
        canEdit={false} canCompare={false} imageToken={null} authToken={null} onOpen={() => {}} onCompare={() => {}}
        onManifest={() => {}} onImported={() => {}} />
    </MemoryRouter>,
  );

  it('erandlehed + oma pildid: ruudustikus ainult oma pildid, teose lehed lingina tekstis', () => {
    show('e1', [ada('a'), ada('b')]);
    expect(screen.queryByTestId('pages-section')).toBeNull();
    expect(screen.getAllByTestId('material-thumb').map(b => b.getAttribute('data-key'))).toEqual(['a', 'b']);
    expect(screen.getByText('exemplarPage.ownImages:{"n":2}')).toBeTruthy();
    expect(screen.getByTestId('images-hint').textContent).not.toContain('exemplarPage.ownImagesOverlap');
    expect(within(screen.getByTestId('images-hint')).getByRole('link').getAttribute('href')).toBe('https://hdl.handle.net/10062/1');
    const used = screen.getByTestId('used-pages');
    expect(used.textContent).toBe('exemplarPage.usedInWork:{"count":1} 2');
    expect(within(used).getByRole('link').getAttribute('href')).toBe('/work/w1/2');
  });

  it('erandlehed ilma oma piltideta: teose lehed on ruudustikus', () => {
    show('e1', []);
    expect(screen.getByText('exemplarPage.usedPages:{"n":1}')).toBeTruthy();
    expect(screen.getByTestId('pages-hint').textContent)
      .toBe('exemplarPage.usedPagesHint:{"pages":"2"} exemplarPage.witnessIs:{"name":"KK"}');
    expect(screen.queryByTestId('used-pages')).toBeNull();
  });

  it('alus oma piltidega: lehed ja lisapildid mõlemad', () => {
    show('e2', [ada('a')]);
    expect(screen.getByTestId('pages-section')).toBeTruthy();
    expect(screen.getByTestId('images-hint').textContent).toContain('exemplarPage.ownImagesOverlap');
    expect(screen.queryByTestId('used-pages')).toBeNull();
  });

  it('alus: selgitus, et tekst põhineb sellel eksemplaril', () => {
    show('e2', []);
    expect(screen.getByText('exemplarPage.witnessPages:{"n":1}')).toBeTruthy();
    expect(screen.getByTestId('pages-hint').textContent).toBe('exemplarPage.witnessPagesHint:{"pages":"1"}');
    expect(screen.queryByTestId('images-hint')).toBeNull();
  });

  it('ainult oma pildid: pealkiri ilma kattuvuse lauseta; eri allikatel ühist linki pole', () => {
    show('e1', [ada('a'), ada('b', '10062/2')], data);
    expect(screen.queryByTestId('pages-hint')).toBeNull();
    expect(screen.getByText('exemplarPage.ownImages:{"n":2}')).toBeTruthy();
    expect(screen.getByTestId('images-hint').textContent).toBe('exemplarPage.ownImagesHint');
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('kummalgi plokil oma „Kõrvuta": algab selle ploki lehest', () => {
    const onCompare = vi.fn();
    render(
      <MemoryRouter>
        <ExemplarMaterial workId="w1" selected="e2" data={two} manifest={{ revision: 1, imports: {}, images: [ada('a')] }}
          canEdit={false} canCompare imageToken={null} authToken={null} onOpen={() => {}} onCompare={onCompare}
          onManifest={() => {}} onImported={() => {}} />
      </MemoryRouter>,
    );
    fireEvent.click(within(screen.getByTestId('pages-section')).getByText('exemplarPage.compare'));
    expect(onCompare).toHaveBeenLastCalledWith('pages', 0);
    fireEvent.click(within(screen.getByTestId('images-section')).getByText('exemplarPage.compare'));
    expect(onCompare).toHaveBeenLastCalledWith('e2', 0);
  });
});
