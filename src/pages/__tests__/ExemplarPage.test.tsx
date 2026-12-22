/** @vitest-environment jsdom */
import { render, screen, cleanup, fireEvent, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest';
import type { WorkExemplarsResponse } from '../../services/workApi';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (k: string, o?: unknown) => (o && typeof o === 'object' ? `${k}:${JSON.stringify(o)}` : typeof o === 'string' ? o : k),
    i18n: { language: 'et' },
  }),
}));
vi.mock('../../components/Header', () => ({ default: () => <div data-testid="header" /> }));
vi.mock('../../components/ImageViewer', () => ({ default: ({ src }: { src: string }) => <img data-testid="viewer" src={src} /> }));
vi.mock('../../components/UnsavedChangesDialog', () => ({ default: () => null }));
const guard = vi.hoisted(() => ({
  opts: null as null | { isDirty: boolean; onSave: () => Promise<boolean> },
  runGuarded: null as unknown as ReturnType<typeof vi.fn>,
}));
vi.mock('../../hooks/useUnsavedChangesGuard', () => ({
  useUnsavedChangesGuard: (opts: { isDirty: boolean; onSave: () => Promise<boolean> }) => {
    guard.opts = opts;
    return { dialogProps: { open: false }, runGuarded: guard.runGuarded };
  },
}));

const state = { role: null as string | null };
vi.mock('../../contexts/UserContext', () => ({
  useUser: () => ({ user: state.role ? { username: 'u', role: state.role } : null, authToken: state.role ? 'tok' : null }),
}));
vi.mock('../../contexts/ImageTokenContext', () => ({
  useImageToken: () => null,
  withImageToken: (u: string) => u,
}));
vi.mock('../../contexts/MeilisearchContext', () => ({ useMeiliIndex: () => ({}) }));
vi.mock('../../contexts/FeedbackContext', () => ({ useNotify: () => vi.fn(), useConfirm: () => vi.fn() }));
vi.mock('../../services/workService', () => ({
  getWorkMetadata: () => Promise.resolve({ title: 'Teos', type: { id: 'Q1261026' } }),
}));
vi.mock('../../services/apiClient', async (orig) => ({
  ...(await orig<typeof import('../../services/apiClient')>()),
  apiGet: () => Promise.resolve({ archives: { TÜR: { name: 'Tartu Ülikooli raamatukogu' } } }),
}));

const getWorkExemplars = vi.fn();
vi.mock('../../services/workApi', async (orig) => ({
  ...(await orig<typeof import('../../services/workApi')>()),
  getWorkExemplars: (...a: unknown[]) => getWorkExemplars(...a),
}));
const fetchExemplarImages = vi.fn();
const patchExemplarImages = vi.fn();
const fetchExemplarNotes = vi.fn();
vi.mock('../../services/exemplarImagesService', async (orig) => ({
  ...(await orig<typeof import('../../services/exemplarImagesService')>()),
  fetchExemplarImages: (...a: unknown[]) => fetchExemplarImages(...a),
  patchExemplarImages: (...a: unknown[]) => patchExemplarImages(...a),
  fetchExemplarNotes: (...a: unknown[]) => fetchExemplarNotes(...a),
}));

import ExemplarPage from '../ExemplarPage';

const files = (n: number) => Array.from({ length: n }, (_, i) => `w-${String(i + 1).padStart(3, '0')}.jpg`);
const resp = (over: Partial<WorkExemplarsResponse> = {}, n = 25): WorkExemplarsResponse => ({
  exemplars: [], unknown_pages: [],
  page_numbers: Object.fromEntries(files(n).map((f, i) => [f.replace('.jpg', ''), i + 1])),
  page_files: files(n), page_count: n, convolutes: [], images: {}, ...over,
});

const manifest = {
  revision: 2, imports: {},
  images: [
    { id: 'img001', label: 'tiitelleht', page: 'w-003', source: { kind: 'ada', ref: '10062/14332', page: 3 } },
    { id: 'img002', page: 'kadunud', source: { kind: 'photo', ref: 'M. F.' } },
    ...['img003', 'img004', 'img005', 'img006'].map(id => ({ id, source: { kind: 'photo' } })),
  ],
};

function Loc() {
  const l = useLocation();
  return <div data-testid="loc">{l.pathname}{l.search}</div>;
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/work/:workId/exemplar/:exemplarId?" element={<><ExemplarPage /><Loc /></>} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(cleanup);
beforeEach(() => {
  state.role = null;
  getWorkExemplars.mockReset();
  fetchExemplarImages.mockReset();
  fetchExemplarImages.mockResolvedValue({ revision: 0, imports: {}, images: [] });
  fetchExemplarNotes.mockReset();
  fetchExemplarNotes.mockResolvedValue({ image_notes: {}, page_comments: {} });
  patchExemplarImages.mockReset();
  guard.runGuarded = vi.fn((fn: () => void) => fn());
});

describe('ExemplarPage', () => {
  it('1. eksemplare ja lehti pole → tühi seis, pildikaarti pole', async () => {
    getWorkExemplars.mockResolvedValue(resp({}, 0));
    renderAt('/work/w1/exemplar');
    expect(await screen.findByText('exemplarPage.none')).toBeTruthy();
    expect(screen.queryByTestId('exemplar-material')).toBeNull();
  });

  it('2. hõre: id-ta URL → valitud „Teose lehed", 24 pisipilti + „Näita kõiki"', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'a1', holder: 'TÜR' }, { id: 'b2', holder: 'EAA' }, { id: 'c3', holder: 'LUAB' }],
    }));
    renderAt('/work/w1/exemplar');
    await waitFor(() => expect(screen.getByTestId('loc').textContent).toBe('/work/w1/exemplar/pages'));
    const material = await screen.findByTestId('exemplar-material');
    expect(within(material).getAllByTestId('material-thumb')).toHaveLength(24);
    fireEvent.click(within(material).getByText(/exemplarPage\.showAll/));
    expect(within(material).getAllByTestId('material-thumb')).toHaveLength(25);
  });

  it('id-ta URL → alus ka siis, kui teisel eksemplaril on pildid (2026-12-03)', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'a1', holder: 'TÜR', text_witness: true }, { id: 'b2', holder: 'UUB' }],
      images: { b2: { count: 6, preview: [] } },
    }));
    renderAt('/work/w1/exemplar');
    await waitFor(() => expect(screen.getByTestId('loc').textContent).toBe('/work/w1/exemplar/a1'));
  });

  it('3. piltidega eksemplar: 6 kaarti, paarimärk kehtival paaril, rippuval mitte', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'a1', holder: 'TÜR', text_witness: true }, { id: 'b2', holder: 'UUB' }],
      images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    renderAt('/work/w1/exemplar/b2');
    const material = await screen.findByTestId('exemplar-material');
    await waitFor(() => expect(within(material).getAllByTestId('material-thumb')).toHaveLength(6));
    const badges = within(material).getAllByTestId('pair-badge');
    expect(badges).toHaveLength(1);
    expect(badges[0].textContent).toContain('"n":3');
  });

  it('aluse vahetus on kokkupandav plokk (vaikimisi kinni); alusel puudub', async () => {
    state.role = 'admin';
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'a1', holder: 'TÜR', text_witness: true }, { id: 'b2', holder: 'UUB' }],
      images: { a1: { count: 6, preview: [] }, b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    renderAt('/work/w1/exemplar/b2');
    const callout = await screen.findByTestId('promote-callout');
    // Vaikimisi kokku pandud: ainult päis, selgitust ega nuppu ei ole.
    expect(within(callout).queryByText('exemplarPage.promote.openButton')).toBeNull();
    fireEvent.click(within(callout).getByText('exemplarPage.promote.open'));
    expect(within(callout).getByText('exemplarPage.promote.callout')).toBeTruthy();
    expect(within(callout).getByText('exemplarPage.promote.openButton')).toBeTruthy();
    cleanup();
    renderAt('/work/w1/exemplar/a1');
    await screen.findByTestId('exemplar-material');
    expect(screen.queryByTestId('promote-callout')).toBeNull();
  });

  it('4. avalik + pildita eksemplar: „Pilte ei ole" puudub, kaarti pole', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'a1', holder: 'TÜR', text_witness: true }, { id: 'b2', holder: 'LUAB' }],
    }));
    renderAt('/work/w1/exemplar/b2');
    await screen.findByText('LUAB');
    await waitFor(() => expect(getWorkExemplars).toHaveBeenCalled());
    expect(screen.queryByText('exemplarPage.noImages')).toBeNull();
    expect(screen.queryByTestId('exemplar-material')).toBeNull();
  });

  it('4b. admin + pildita eksemplar: üks rida „Pilte ei ole"', async () => {
    state.role = 'admin';
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'a1', holder: 'TÜR', text_witness: true }, { id: 'b2', holder: 'LUAB' }],
    }));
    renderAt('/work/w1/exemplar/b2');
    expect(await screen.findByText('exemplarPage.noImages')).toBeTruthy();
  });

  it('5. klõps pisipildil → ?image=<key>, modaal ja allikarida', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB' }], images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    renderAt('/work/w1/exemplar/b2');
    const material = await screen.findByTestId('exemplar-material');
    await waitFor(() => expect(within(material).getAllByTestId('material-thumb')).toHaveLength(6));
    fireEvent.click(within(material).getAllByTestId('material-thumb')[0]);
    await waitFor(() => expect(screen.getByTestId('loc').textContent).toContain('?image=img001'));
    const modal = await screen.findByTestId('exemplar-image-modal');
    expect(within(modal).getByTestId('viewer').getAttribute('src')).toBe('/api/images/w1/_exemplars/b2/img001.jpg');
    const src = within(modal).getByTestId('exemplar-source');
    expect(src.querySelector('a')?.getAttribute('href')).toBe('https://hdl.handle.net/10062/14332');
  });

  it('6. ?page=7 → tagasilink lehele 7', async () => {
    getWorkExemplars.mockResolvedValue(resp({ exemplars: [{ id: 'a1', holder: 'TÜR' }] }));
    renderAt('/work/w1/exemplar/a1?page=7');
    const back = await screen.findByText(/exemplarPage\.backToPage/);
    expect(back.closest('a')?.getAttribute('href')).toBe('/work/w1/7');
  });

  it('7. alus valitud + erandleht → aluse lehtede hulgas erandlehte pole', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'a1', holder: 'TÜR', text_witness: true }, { id: 'b2', holder: 'LUAB', pages: ['w-002'] }],
    }, 3));
    renderAt('/work/w1/exemplar/a1');
    const material = await screen.findByTestId('exemplar-material');
    const imgs = within(material).getAllByTestId('material-thumb').map(b => b.querySelector('img')?.getAttribute('src'));
    expect(imgs).toHaveLength(2);
    expect(imgs.some(s => s?.includes('w-002'))).toBe(false);
  });

  it('?cmp=katkine → kõrvutust ei ole, leht renderdub', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB' }], images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    renderAt('/work/w1/exemplar/b2?cmp=katkine');
    await screen.findByTestId('exemplar-material');
    expect(screen.queryByTestId('exemplar-compare-modal')).toBeNull();
  });

  it('piirist väljas indeks → kõrvutust ei ole', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB' }], images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    renderAt('/work/w1/exemplar/b2?cmp=b2:99~pages:0');
    await screen.findByTestId('exemplar-material');
    await waitFor(() => expect(fetchExemplarImages).toHaveBeenCalled());
    expect(screen.queryByTestId('exemplar-compare-modal')).toBeNull();
  });

  it('teose lehtede ploki „Kõrvuta" → vasakul ploki esimene leht, paremal temaga paaris pilt', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB', pages: ['w-004', 'w-005'] }, { id: 'a1', holder: 'TÜR', text_witness: true }],
      images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue({
      ...manifest, images: manifest.images.map(im => (im.id === 'img003' ? { ...im, page: 'w-004' } : im)),
    });
    renderAt('/work/w1/exemplar/b2');
    await screen.findByTestId('exemplar-images');
    fireEvent.click(within(screen.getByTestId('pages-section')).getByText('exemplarPage.compare'));
    await waitFor(() => expect(screen.getByTestId('loc').textContent).toContain('cmp=pages%3Aw-004%7Eb2%3Aimg003'));
  });

  it('„Kõrvuta" → parem pool paari lehel; admin salvestab paari', async () => {
    state.role = 'admin';
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB' }], images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    patchExemplarImages.mockResolvedValue({ ...manifest, revision: 3 });
    renderAt('/work/w1/exemplar/b2');
    const material = await screen.findByTestId('exemplar-material');
    await waitFor(() => expect(within(material).getAllByTestId('material-thumb')).toHaveLength(6));
    fireEvent.click(within(material).getByText('exemplarPage.compare'));
    // img001 paar on w-003 → parem pool sellel lehel; URL kannab võtmeid, mitte indekseid
    await waitFor(() => expect(screen.getByTestId('loc').textContent).toContain('cmp=b2%3Aimg001%7Epages%3Aw-003'));
    const modal = await screen.findByTestId('exemplar-compare-modal');
    expect(within(modal).getByText('compare.pairSaved')).toBeTruthy();
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    await waitFor(() => expect(screen.getByTestId('loc').textContent).toContain('cmp=b2%3Aimg002%7Epages%3Aw-004'));
    fireEvent.click(within(screen.getByTestId('exemplar-compare-modal')).getByText(/compare\.savePair/));
    await waitFor(() => expect(patchExemplarImages).toHaveBeenCalled());
    const [, eid, rev, imgs] = patchExemplarImages.mock.calls[0];
    expect(eid).toBe('b2');
    expect(rev).toBe(2);
    expect(imgs[1].page).toBe('w-004');
  });

  it('vana indeksilink (enne 2026-11-11) avab sama kõrvutuse', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB' }], images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    renderAt('/work/w1/exemplar/b2?cmp=b2:0~pages:2');
    const modal = await screen.findByTestId('exemplar-compare-modal');
    const srcs = within(modal).getAllByTestId('viewer').map(v => v.getAttribute('src'));
    expect(srcs[0]).toContain('/b2/img001.jpg');
    expect(srcs[1]).toContain('w-003');
  });

  it('võtmelink jääb samale pildile ka pärast piltide ümberjärjestust', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB' }], images: { b2: { count: 6, preview: [] } },
    }));
    // img005 on nüüd esimene — indeksilink näitaks valet pilti, võtmelink mitte
    fetchExemplarImages.mockResolvedValue({ ...manifest, images: [...manifest.images].reverse() });
    renderAt('/work/w1/exemplar/b2?cmp=b2:img005~pages:w-010');
    const modal = await screen.findByTestId('exemplar-compare-modal');
    const srcs = within(modal).getAllByTestId('viewer').map(v => v.getAttribute('src'));
    expect(srcs[0]).toContain('/b2/img005.jpg');
    expect(srcs[1]).toContain('w-010');
  });

  it('„Kopeeri link": püsiv link ilma ?page= kontekstita (pilt ja kõrvutus)', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB' }], images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    renderAt('/work/w1/exemplar/b2?page=7&image=img004');
    const modal = await screen.findByTestId('exemplar-image-modal');
    fireEvent.click(within(modal).getByTestId('copy-link'));
    await waitFor(() => expect(writeText).toHaveBeenCalled());
    expect(writeText.mock.calls[0][0]).toBe(`${window.location.origin}/work/w1/exemplar/b2?image=img004`);

    cleanup();
    renderAt('/work/w1/exemplar/b2?page=7&cmp=b2:img001~pages:w-003');
    const cmpModal = await screen.findByTestId('exemplar-compare-modal');
    fireEvent.click(within(cmpModal).getByTestId('copy-link'));
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(2));
    expect(writeText.mock.calls[1][0])
      .toBe(`${window.location.origin}/work/w1/exemplar/b2?cmp=b2%3Aimg001%7Epages%3Aw-003`);
  });

  it('pildi märge (#888): admin salvestab vaaturis, kirjutus kannab ainult selle pildi märget', async () => {
    state.role = 'admin';
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB' }], images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    patchExemplarImages.mockImplementation(async (_w, _e, _rev, images) => ({ ...manifest, revision: 3, images }));
    renderAt('/work/w1/exemplar/b2?image=img003');
    const modal = await screen.findByTestId('exemplar-image-modal');
    fireEvent.click(within(modal).getByTestId('item-note-button'));
    fireEvent.change(within(modal).getByLabelText('exemplarNote.note'), { target: { value: 'Lk 5–8 puudu' } });
    fireEvent.click(within(modal).getByText('common:buttons.save'));
    await waitFor(() => expect(patchExemplarImages).toHaveBeenCalled());
    const [, eid, rev, imgs, , opts] = patchExemplarImages.mock.calls[0];
    expect([eid, rev, opts]).toEqual(['b2', 2, { noteImageId: 'img003' }]);
    expect(imgs.find((i: { id: string }) => i.id === 'img003').note).toBe('Lk 5–8 puudu');
    await waitFor(() => expect(within(screen.getByTestId('exemplar-image-modal')).getByTestId('item-note-button')
      .getAttribute('data-has-note')).toBe('true'));
  });

  it('teose lehe kommentaarid (#888): ruudustikus täpp, vaaturis kommentaar', async () => {
    getWorkExemplars.mockResolvedValue(resp({}, 3));
    fetchExemplarNotes.mockResolvedValue({
      image_notes: {}, page_comments: { 'w-002': [{ id: 'c', text: 'Vaata gratulatsiooni', author: 'A', created_at: '2026-12-03' }] },
    });
    renderAt('/work/w1/exemplar/pages?image=w-002');
    const modal = await screen.findByTestId('exemplar-image-modal');
    await waitFor(() => expect(within(modal).getByTestId('item-note-button').textContent).toContain('exemplarNote.pageComments'));
    expect(within(screen.getByTestId('exemplar-material')).getAllByTestId('note-dot')).toHaveLength(1);
  });

  describe('märke mustand ja valvur (#888 ülevaatus)', () => {
    const twoExemplars = () => {
      state.role = 'admin';
      getWorkExemplars.mockResolvedValue(resp({
        exemplars: [{ id: 'b2', holder: 'UUB' }, { id: 'c3', holder: 'TÜR' }],
        images: { b2: { count: 6, preview: [] }, c3: { count: 2, preview: [] } },
      }));
      fetchExemplarImages.mockImplementation(async (_w: string, eid: string) => (eid === 'b2' ? manifest
        : { revision: 1, imports: {}, images: [{ id: 'k1', source: { kind: 'photo' } }, { id: 'k2', source: { kind: 'photo' } }] }));
      patchExemplarImages.mockImplementation(async (_w, _e, _rev, images) => ({ ...manifest, revision: 3, images }));
    };

    it('kahe pildipoolega kõrvutus: vasaku poole mustand → valvur on määrdunud ja „Salvesta" kirjutab', async () => {
      twoExemplars();
      renderAt('/work/w1/exemplar/b2?cmp=b2:img003~c3:k1');
      const left = within(await screen.findByTestId('compare-side-left'));
      await waitFor(() => expect(left.getByTestId('item-note-button')).toBeTruthy());
      fireEvent.click(left.getByTestId('item-note-button'));
      fireEvent.change(left.getByLabelText('exemplarNote.note'), { target: { value: 'vasak märge' } });
      await waitFor(() => expect(guard.opts?.isDirty).toBe(true));
      await expect(guard.opts!.onSave()).resolves.toBe(true);
      expect(patchExemplarImages).toHaveBeenCalled();
      expect(patchExemplarImages.mock.calls[0][1]).toBe('b2');
    });

    it('mustandiga vaaturi sulgemine → valvur ei jää määrdunuks', async () => {
      twoExemplars();
      renderAt('/work/w1/exemplar/b2?image=img003');
      const modal = within(await screen.findByTestId('exemplar-image-modal'));
      fireEvent.click(modal.getByTestId('item-note-button'));
      fireEvent.change(modal.getByLabelText('exemplarNote.note'), { target: { value: 'x' } });
      await waitFor(() => expect(guard.opts?.isDirty).toBe(true));
      fireEvent.keyDown(window, { key: 'Escape' });
      await waitFor(() => expect(screen.queryByTestId('exemplar-image-modal')).toBeNull());
      await waitFor(() => expect(guard.opts?.isDirty).toBe(false));
    });

    it('märkemustandita pisipildi avamine ei käi valvurist läbi', async () => {
      twoExemplars();
      renderAt('/work/w1/exemplar/b2');
      const material = await screen.findByTestId('exemplar-material');
      await waitFor(() => expect(within(material).getAllByTestId('material-thumb')).toHaveLength(6));
      fireEvent.click(within(material).getAllByTestId('material-thumb')[0]);
      await waitFor(() => expect(screen.getByTestId('loc').textContent).toContain('?image=img001'));
      expect(guard.runGuarded).not.toHaveBeenCalled();
    });
  });

  it('järjekorra mustand (#888, 2. osa) → valvur määrdunud ja „Salvesta" salvestab järjekorra', async () => {
    state.role = 'admin';
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB' }], images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    patchExemplarImages.mockImplementation(async (_w, _e, _rev, images) => ({ ...manifest, revision: 3, images }));
    renderAt('/work/w1/exemplar/b2');
    const material = await screen.findByTestId('exemplar-material');
    await waitFor(() => expect(within(material).getAllByTestId('material-thumb')).toHaveLength(6));
    fireEvent.click(within(material).getByText('exemplarImages.manage.select'));
    fireEvent.click(within(material).getAllByTestId('material-thumb')[0]);
    fireEvent.change(screen.getByLabelText('exemplarImages.manage.moveLabel'), { target: { value: '3' } });
    fireEvent.click(screen.getByText('manage.move.button'));
    await waitFor(() => expect(guard.opts?.isDirty).toBe(true));
    await expect(guard.opts!.onSave()).resolves.toBe(true);
    expect(patchExemplarImages).toHaveBeenCalled();
    expect(patchExemplarImages.mock.calls[0][3].map((i: { id: string }) => i.id).slice(0, 3)).toEqual(['img002', 'img003', 'img001']);
  });

  it('?tab=paper vaatlusteta eksemplaril lugejale → param eemaldatakse (#696)', async () => {
    getWorkExemplars.mockResolvedValue(resp({
      exemplars: [{ id: 'b2', holder: 'UUB' }], images: { b2: { count: 6, preview: [] } },
    }));
    fetchExemplarImages.mockResolvedValue(manifest);
    renderAt('/work/w1/exemplar/b2?tab=paper');
    await screen.findByTestId('exemplar-material');
    await waitFor(() => expect(screen.getByTestId('loc').textContent).toBe('/work/w1/exemplar/b2'));
  });

  it('aluse eksemplar: „Pildid (N)" = teose lehed + pildid (#696)', async () => {
    state.role = 'admin';
    getWorkExemplars.mockResolvedValue(resp({ exemplars: [{ id: 'a1', holder: 'TÜR', text_witness: true }] }));
    renderAt('/work/w1/exemplar/a1');
    await screen.findByTestId('exemplar-material');
    expect(await screen.findByText('exemplarPaper.tabImages:{"count":25}')).toBeTruthy();
  });
});
