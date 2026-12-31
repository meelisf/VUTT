/**
 * Märke nupp eksemplari vaate tööriistaribal (#888, spets „Pildivaade ja kõrvutus").
 *
 * - Eksemplari pilt (`kind: 'image'`): kollane „Märge", kui märge on; toimetajale hall
 *   „Lisa märge"; lugejale märketa pildil nuppu pole. Hüpikaknas märge + toimetajale „Muuda"
 *   (silt ja märge). Baas seotakse redigeerimise avamisel väljapõhiselt; konflikti korral jääb
 *   sisestatud tekst kasti ja kõrval näidatakse serveri praegust väärtust.
 * - Teose leht (`kind: 'page'`): lehe kommentaarid lugemiseks + link töölauale (ainult
 *   muutmisõigusega kasutajale). Kõrvutusest kommentaari EI salvestata.
 *
 * Hüpikaken on nupu all (pilt jääb täislaiusesse), mitte püsiv paneel.
 */
import React, { useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Trash2, X } from 'lucide-react';
import { CommentIcon, EditIcon, NotesIcon } from '../icons';
import type { Annotation } from '../../types';
import type { ImageMetaFields } from './imageNoteDraft';
import type { SeqItem, Sequence } from './exemplarSequences';

/** `error`: kirjutus ebaõnnestus (teade on näidatud), mustand jääb kasti ilma võrdluseta. */
export type SaveResult = { ok: true } | { ok: false; fresh: ImageMetaFields } | { ok: false; error: true };

export type ItemNoteButtonProps =
  | {
    kind: 'image';
    imageId: string;
    note?: string;
    label?: string;
    canEdit: boolean;
    onSave: (imageId: string, base: ImageMetaFields, draft: ImageMetaFields) => Promise<SaveResult>;
    /** Mustandi register lehel: võti = selle eksemplari id, `save` = „Salvesta ja jätka" jaoks;
     *  `null` = mustandit pole (ka unmount'il). Kõrvutuses on kaks eksemplari korraga. */
    registerDraft: (key: string, save: (() => Promise<boolean>) | null) => void;
    /** Mustandiga sulgemine käib lehe valvuri (`UnsavedChangesDialog`) kaudu. */
    guard: (fn: () => void) => void;
  }
  | { kind: 'page'; comments: Annotation[]; workspaceHref?: string };

const btnBase = 'text-[11px] px-2 py-0.5 rounded-full border inline-flex items-center gap-1';
const btnHas = 'border-amber-300 bg-amber-100 text-amber-900 hover:bg-amber-200';
const btnEmpty = 'border-gray-300 bg-white text-gray-600 hover:bg-gray-50';

// z-30: vaaturi tööriistariba (ImageViewer) on z-10 ja tuleb DOM-is hiljem — sama kihi korral
// kattis suumiriba hüpikakna (tootmises leitud 2026-12-03).
const Popover: React.FC<{ onClose: () => void; children: React.ReactNode }> = ({ onClose, children }) => {
  const { t } = useTranslation(['workspace', 'common']);
  return (
    <div data-testid="item-note-popover" onClick={e => e.stopPropagation()}
      className="absolute left-0 top-full mt-1 z-30 w-80 max-w-[80vw] rounded-lg border border-gray-200 bg-white shadow-lg p-3 text-sm text-gray-800">
      <button type="button" onClick={onClose} aria-label={t('common:buttons.close')}
        className="absolute right-1.5 top-1.5 p-0.5 rounded text-gray-400 hover:text-gray-700">
        <X size={14} />
      </button>
      {children}
    </div>
  );
};

const PageNotes: React.FC<{ comments: Annotation[]; workspaceHref?: string }> = ({ comments, workspaceHref }) => {
  const { t } = useTranslation(['workspace', 'common']);
  const [open, setOpen] = useState(false);
  if (comments.length === 0 && !workspaceHref) return null;
  const has = comments.length > 0;
  return (
    <span className="relative inline-block">
      <button type="button" data-testid="item-note-button" data-has-note={has ? 'true' : 'false'}
        onClick={() => setOpen(v => !v)} className={`${btnBase} ${has ? btnHas : btnEmpty}`}>
        <CommentIcon size={12} />
        {has ? t('exemplarNote.pageComments', { count: comments.length }) : t('exemplarNote.add')}
      </button>
      {open && (
        <Popover onClose={() => setOpen(false)}>
          <div className="space-y-2 max-h-72 overflow-y-auto pr-4">
            {comments.map(c => (
              <div key={c.id}>
                <p className="text-xs text-gray-500">{c.author} · {new Date(c.created_at).toLocaleDateString()}</p>
                <p className="whitespace-pre-wrap">{c.text}</p>
                {(c.replies ?? []).map(r => (
                  <div key={r.id} className="ml-3 mt-1 border-l-2 border-gray-200 pl-2">
                    <p className="text-xs text-gray-500">{r.author} · {new Date(r.created_at).toLocaleDateString()}</p>
                    <p className="whitespace-pre-wrap">{r.text}</p>
                  </div>
                ))}
              </div>
            ))}
          </div>
          {workspaceHref && (
            <a href={workspaceHref} className="mt-2 inline-block text-primary-700 hover:text-primary-900">
              {t('exemplarNote.addOnWorkspace')}
            </a>
          )}
        </Popover>
      )}
    </span>
  );
};

type ImageProps = Extract<ItemNoteButtonProps, { kind: 'image' }>;

const ImageNote: React.FC<ImageProps> = ({
  imageId, note = '', label = '', canEdit, onSave, registerDraft, guard,
}) => {
  const { t } = useTranslation(['workspace', 'common']);
  const [open, setOpen] = useState(false);
  const [base, setBase] = useState<ImageMetaFields | null>(null);   // null = ei redigeeri
  const [draft, setDraft] = useState<ImageMetaFields>({ note: '', label: '' });
  const [fresh, setFresh] = useState<ImageMetaFields | null>(null);
  const [busy, setBusy] = useState(false);

  const dirty = !!base && (draft.note.trim() !== base.note || draft.label.trim() !== base.label);
  const key = useId();

  // Pildi vahetus (lehe valvur on selle juba kinnitanud) → mustand ja hüpikaken lähtestuvad.
  // Esmasel renderdusel EI lähtesta: efekt võib joosta pärast esimest klõpsu ja sulgeks akna kohe.
  const shownId = useRef(imageId);
  useEffect(() => {
    if (shownId.current === imageId) return;
    shownId.current = imageId;
    setOpen(false); setBase(null); setFresh(null);
  }, [imageId]);

  const startEdit = () => {
    const b = { note, label };
    setBase(b);
    setDraft(b);
    setFresh(null);
  };
  const stopEdit = () => { setBase(null); setFresh(null); };

  const save = async (withBase: ImageMetaFields, values: ImageMetaFields = draft): Promise<boolean> => {
    setBusy(true);
    try {
      const r = await onSave(imageId, withBase, values);
      // Märge tühjaks → hüpikaken kinni (tühja „Muuda" vaadet ei jää).
      if (r.ok) { stopEdit(); if (!values.note.trim()) setOpen(false); return true; }
      if ('error' in r) return false;
      setBase(withBase);
      setFresh(r.fresh);
      return false;
    } finally {
      setBusy(false);
    }
  };

  // Register: viimane salvestus refis, et registreeritud funktsioon näeks alati värsket mustandit.
  const saveLatest = useRef<() => Promise<boolean>>(() => Promise.resolve(true));
  saveLatest.current = () => (base ? save(base) : Promise.resolve(true));
  useEffect(() => { registerDraft(key, dirty ? () => saveLatest.current() : null); }, [dirty, key, registerDraft]);
  // Unmount (vaaturi/kõrvutuse sulgemine) → mustandit enam pole.
  useEffect(() => () => registerDraft(key, null), [key, registerDraft]);

  if (!note && !canEdit) return null;

  const toggle = () => {
    if (open) { guard(() => { stopEdit(); setOpen(false); }); return; }
    setOpen(true);
    if (!note && canEdit) startEdit();
  };
  const cancel = () => guard(() => { stopEdit(); if (!note) setOpen(false); });

  return (
    <span className="relative inline-block">
      <button type="button" data-testid="item-note-button" data-has-note={note ? 'true' : 'false'}
        onClick={toggle} className={`${btnBase} ${note ? btnHas : btnEmpty}`}>
        <NotesIcon size={12} />
        {note ? t('exemplarNote.has') : t('exemplarNote.add')}
      </button>
      {open && (
        <Popover onClose={toggle}>
          {!base ? (
            <div className="pr-4">
              <p className="whitespace-pre-wrap">{note}</p>
              {canEdit && (
                // Muuda + kustuta ikoonidena nagu tekstiannotatsioonil (TextAnnotationsPanel).
                <div className="mt-2 flex justify-end gap-1">
                  <button type="button" onClick={startEdit} aria-label={t('exemplarNote.edit')} title={t('exemplarNote.edit')}
                    className="text-gray-400 hover:text-primary-600 p-1 rounded hover:bg-gray-100 transition-colors">
                    <EditIcon size={14} />
                  </button>
                  <button type="button" disabled={busy} aria-label={t('exemplarNote.delete')} title={t('exemplarNote.delete')}
                    onClick={() => void save({ note, label }, { note: '', label })}
                    className="text-gray-400 hover:text-red-600 p-1 rounded hover:bg-gray-100 transition-colors disabled:opacity-50">
                    <Trash2 size={14} />
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-2 pr-4">
              <label className="block">
                <span className="text-xs text-gray-600">{t('exemplarNote.label')}</span>
                <input type="text" aria-label={t('exemplarNote.label')} value={draft.label} maxLength={500}
                  onChange={e => setDraft(d => ({ ...d, label: e.target.value }))}
                  className="w-full border border-gray-300 rounded px-2 py-1 text-sm" />
              </label>
              <label className="block">
                <span className="text-xs text-gray-600">{t('exemplarNote.note')}</span>
                <textarea aria-label={t('exemplarNote.note')} value={draft.note} maxLength={2000} rows={4}
                  onChange={e => setDraft(d => ({ ...d, note: e.target.value }))}
                  className="w-full border border-gray-300 rounded px-2 py-1 text-sm" />
              </label>
              {fresh && (
                <div data-testid="item-note-conflict" className="rounded border border-amber-300 bg-amber-50 p-2 text-xs text-amber-900 space-y-1">
                  <p>{t('exemplarNote.conflict')}</p>
                  <p className="font-medium">{t('exemplarNote.serverNow')}:</p>
                  {fresh.label && <p>{t('exemplarNote.label')}: {fresh.label}</p>}
                  <p className="whitespace-pre-wrap">{fresh.note}</p>
                  <button type="button" disabled={busy} onClick={() => void save(fresh)}
                    className="text-red-700 hover:text-red-900 disabled:opacity-50">{t('exemplarNote.overwrite')}</button>
                </div>
              )}
              <div className="flex justify-end gap-2">
                <button type="button" onClick={cancel}
                  className="px-2.5 py-1 text-sm rounded border border-gray-300 hover:bg-gray-50">{t('common:buttons.cancel')}</button>
                <button type="button" disabled={busy || !dirty || !!fresh} onClick={() => void save(base)}
                  className="px-2.5 py-1 text-sm rounded bg-primary-600 text-white hover:bg-primary-700 disabled:opacity-50">
                  {t('common:buttons.save')}
                </button>
              </div>
            </div>
          )}
        </Popover>
      )}
    </span>
  );
};

/** Modaalide ühine märkmete sisend (pildivaade ja kõrvutus). */
export interface NoteProps {
  canEdit: boolean;
  /** Pildi id → märge ja silt (kõigi jadade pildid). */
  imageNotes: Record<string, { note?: string; label?: string }>;
  /** Tüvi → lehe kommentaarid. */
  pageComments: Record<string, Annotation[]>;
  /** Puudub = muutmisõiguseta (link töölauale ei ilmu). */
  workspaceHref?: (stem: string) => string;
  onSave: (eid: string, imageId: string, base: ImageMetaFields, draft: ImageMetaFields) => Promise<SaveResult>;
  registerDraft: (key: string, save: (() => Promise<boolean>) | null) => void;
  guard: (fn: () => void) => void;
}

/** Jada üksuse märke nupp: pildijadas pildi märge, teose lehtedel lehe kommentaarid. */
export const ItemNote: React.FC<{ np?: NoteProps; seq?: Sequence; item?: SeqItem }> = ({ np, seq, item }) => {
  if (!np || !seq || !item) return null;
  if (seq.kind === 'pages') {
    const stem = item.stem ?? item.key;
    return <ItemNoteButton kind="page" comments={np.pageComments[stem] ?? []} workspaceHref={np.workspaceHref?.(stem)} />;
  }
  const eid = seq.exemplarId;
  if (!eid) return null;
  const meta = np.imageNotes[item.key] ?? {};
  return (
    <ItemNoteButton kind="image" imageId={item.key} note={meta.note} label={meta.label} canEdit={np.canEdit}
      onSave={(id, base, draft) => np.onSave(eid, id, base, draft)}
      registerDraft={np.registerDraft} guard={np.guard} />
  );
};

/** Kollane täpp pisipildi nurgas (märkusega pilt või kommentaaridega leht). */
export const NoteDot: React.FC<{ item: SeqItem }> = ({ item }) => {
  const { t } = useTranslation(['workspace', 'common']);
  if (!item.note && !item.commentCount) return null;
  return (
    <span data-testid="note-dot" title={item.note ? t('exemplarNote.dot') : t('exemplarNote.pageDot')}
      className="absolute top-0.5 right-0.5 w-2 h-2 rounded-full bg-amber-400 ring-1 ring-white" />
  );
};

const ItemNoteButton: React.FC<ItemNoteButtonProps> = props =>
  (props.kind === 'page'
    ? <PageNotes comments={props.comments} workspaceHref={props.workspaceHref} />
    : <ImageNote {...props} />);

export default ItemNoteButton;
