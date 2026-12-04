import React from 'react';
import { useAdminImageTicket } from '../../hooks/useAdminImageTicket';
import { useTranslation } from 'react-i18next';
import { Check, Loader2, FileCheck2, AlertCircle } from 'lucide-react';
import { CropIcon, LineBoxesIcon, PageEditorIcon, RotateRightIcon, SplitIcon } from '../../components/icons';
import PageThumbnail from '../../components/PageThumbnail';
import { useUser } from '../../contexts/UserContext';
import { ReocrState } from '../../utils/reocrStatus';
import { cardLineLeftPercent } from '../../components/pagePrep/geometry';
import { PendingPageOp, effectiveSplitX, showsCardLine } from './pageOpsPlan';
import { manageThumb } from './pageThumb';
import type { LineBoxPageState } from '../../services/lineBoxApi';

interface PageCardProps {
  workId: string;
  filename: string;
  imageName: string;
  visiblePageNum: number;
  status: string;
  hasText: boolean;
  reocrState?: ReocrState;
  isSelected: boolean;
  isChanged: boolean;
  thumbCacheBust: number;
  imageToken?: { exp: number; sig: string } | null;
  onToggle: (filename: string, shiftKey: boolean) => void;
  /** Avab pildiredaktori (pööre, kärbe, poolitus ühes vaates — ADR 0085). */
  onEdit: () => void;
  isFocused?: boolean;
  /** Ootel pööre/kärbe/poolitus (#431, ADR 0061) — kaart näitab eelvaadet, fail ei ole veel muutunud. */
  pendingOp?: PendingPageOp;
  /** Üldjoon (0..1) ootel poolitusele. */
  splitX: number;
  /** Äsja PDF-ist lisatud leht (ADR 0074) — vaate olek, ei salvestata. */
  isHighlighted?: boolean;
  /** Reakastide olek (#897); `missing`/puudub = märki ei näidata. */
  lineBoxState?: LineBoxPageState;
}

// Reakastide märgi värv oleku järgi: roheline = kinnitatud, punane = vigane,
// merevaik = vajab tähelepanu (aegunud/mittetäielik), hall = üle vaatamata.
const lineBoxColor: Record<Exclude<LineBoxPageState, 'missing'>, string> = {
  ok: 'bg-green-100 text-green-700 border-green-300',
  bad: 'bg-red-100 text-red-700 border-red-300',
  stale: 'bg-amber-100 text-amber-700 border-amber-300',
  incomplete: 'bg-amber-100 text-amber-700 border-amber-300',
  unreviewed: 'bg-white/90 text-gray-600 border-gray-400',
};

const statusColor = (status: string) => {
  switch (status) {
    case 'Valmis': return 'bg-green-100 text-green-700';
    case 'Kontrollitud': return 'bg-blue-100 text-blue-700';
    default: return 'bg-gray-100 text-gray-600';
  }
};

const PageCard = React.forwardRef<HTMLDivElement, PageCardProps>((p, ref) => {
  const { t } = useTranslation(['workspace', 'common']);
  const { authToken } = useUser();
  const ticket = useAdminImageTicket(`work:${p.workId}`, authToken);
  const [aspect, setAspect] = React.useState<number | undefined>(undefined);
  const op = p.pendingOp;
  // 180° ei muuda kuvatud pildi mõõte → joon käib sama valemi järgi.
  const lineLeft = showsCardLine(op) ? cardLineLeftPercent(aspect, effectiveSplitX(op, p.splitX)) : null;
  // Pisipilt + ootel pööre/kärbe: sama allikas mis redaktori pisipiltide ribal.
  const thumb = manageThumb({
    workId: p.workId, imageName: p.imageName, filename: p.filename, op,
    ticket, imageToken: p.imageToken ?? null, cacheBust: p.thumbCacheBust,
  });
  return (
    <div
      ref={ref}
      className={`relative flex flex-col rounded-lg border overflow-hidden bg-white ${
        p.isFocused ? 'ring-2 ring-blue-500 motion-safe:animate-pulse'
          : p.isSelected ? 'border-primary-500 ring-2 ring-primary-400'
          : p.isChanged || op ? 'border-amber-400 ring-1 ring-amber-300'
          : p.isHighlighted ? 'border-sky-400 ring-1 ring-sky-300' : 'border-gray-200'
      }`}
    >
      {/* Kogu pisipildi-ala on valiku-sihtmärk: klõps valib, Shift+klõps vahemiku.
          select-none väldib Shift+klõpsu teksti-esiletõstu üle ruudustiku. */}
      <div
        className="relative aspect-[3/4] bg-gray-100 overflow-hidden cursor-pointer select-none"
        onClick={(e) => p.onToggle(p.filename, e.shiftKey)}
        title={t('manage.select.toggleHint')}
      >
        {/* Valiku-märkeruut — vasakus ülanurgas (eraldi klõpsatav, klaviatuuri jaoks) */}
        <button
          onClick={(e) => { e.stopPropagation(); p.onToggle(p.filename, e.shiftKey); }}
          className={`absolute top-1 left-1 z-10 w-5 h-5 flex items-center justify-center rounded border shadow-sm ${
            p.isSelected ? 'bg-primary-600 border-primary-600 text-white' : 'bg-white/90 border-gray-600 text-transparent'
          }`}
          title={t('manage.select.toggleHint')}
          aria-pressed={p.isSelected}
        >
          <Check size={13} />
        </button>
        {/* Tekstita märk — üleval paremal (eraldi reocr-märgist) */}
        {!p.hasText && !p.reocrState && (
          <span
            className="absolute top-1 right-1 z-10 px-1 py-0.5 rounded text-[10px] leading-none bg-amber-100 text-amber-700 border border-amber-300 shadow-sm"
            title={t('manage.reocr.badge.noText')}
          >
            {t('manage.reocr.badge.noText')}
          </span>
        )}
        {/* Re-OCR olek — üleval paremal, märgib sõltumatult has_text-st.
            "ocr_ready" tähendab "OCR valmis ülevaatamiseks", MITTE "leht korras". */}
        {p.reocrState === 'processing' && (
          <span className="absolute top-1 right-1 z-10 p-1 rounded bg-white/90 border border-gray-300 shadow-sm"
            title={t('manage.reocr.badge.processing')}>
            <Loader2 size={12} className="animate-spin text-gray-600" />
          </span>
        )}
        {p.reocrState === 'ocr_ready' && (
          <span className="absolute top-1 right-1 z-10 flex items-center gap-0.5 px-1 py-0.5 rounded text-[10px] leading-none bg-green-100 text-green-700 border border-green-300 shadow-sm"
            title={t('manage.reocr.badge.ready')}>
            <FileCheck2 size={11} /> {t('manage.reocr.badge.ready')}
          </span>
        )}
        {p.reocrState === 'error' && (
          <span className="absolute top-1 right-1 z-10 p-1 rounded bg-red-100 border border-red-300 shadow-sm"
            title={t('manage.reocr.badge.error')}>
            <AlertCircle size={12} className="text-red-600" />
          </span>
        )}
        {/* Reakastide märk — üleval, valikuruudu kõrval (nurgad on valikul ja OCR-il). */}
        {p.lineBoxState && p.lineBoxState !== 'missing' && (
          <span
            data-testid="page-card-line-boxes"
            className={`absolute top-1 left-7 z-10 p-0.5 rounded border shadow-sm ${lineBoxColor[p.lineBoxState]}`}
            title={t(`manage.lineBoxes.badge.${p.lineBoxState}`)}
            aria-label={t(`manage.lineBoxes.badge.${p.lineBoxState}`)}
          >
            <LineBoxesIcon size={12} />
          </span>
        )}
        <PageThumbnail
          retry
          workId={p.workId}
          src={thumb.src}
          /* `object-contain`, MITTE `cover` (sama kuju nagu upload'i kontaktlehel
             ja UploadStepReview'l): rõhtne leht ON lapiti ja peab ka ruudustikus
             lapiti välja nägema. `cover` lõikas küljed 3/4 portreeks ja peitis
             just selle — lehe tegelikku formaati polnud kaardilt näha. */
          className="w-full h-full object-contain"
          onAspect={setAspect}
          imgStyle={thumb.imgStyle}
        />
        {/* Äsja lisatud lehe märk — all vasakul (ülemised nurgad on valikul ja OCR-il). */}
        {p.isHighlighted && (
          <span
            data-testid="page-card-new"
            className="absolute bottom-1 left-1 z-10 px-1 py-0.5 rounded text-[10px] leading-none bg-sky-100 text-sky-800 border border-sky-400 shadow-sm"
          >
            {t('manage.addPdf.newBadge')}
          </span>
        )}
        {/* Ootel poolituse joon — sama värv ja kuju nagu upload'i kontaktlehel. */}
        {lineLeft !== null && (
          <div
            data-testid="pending-split-line"
            className="absolute top-0 bottom-0 w-px bg-rose-600 pointer-events-none"
            style={{ left: `${lineLeft}%` }}
          />
        )}
        {/* Ootel toimingute märk — all keskel, et nurgad jääksid vabaks. */}
        {op && (
          <span
            data-testid="pending-op-badge"
            className="absolute bottom-1 left-1/2 -translate-x-1/2 z-10 flex items-center gap-1 px-1 py-0.5 rounded text-[10px] leading-none bg-amber-100 text-amber-800 border border-amber-300 shadow-sm"
          >
            {op.rotate !== 0 && (<><RotateRightIcon size={11} />{op.rotate}°</>)}
            {op.adjust && (<><CropIcon size={11} />{t('manage.pageOps.badgeCrop')}</>)}
            {op.split && (<><SplitIcon size={11} />{t('manage.pageOps.badgeSplit')}</>)}
          </span>
        )}
        {/* Nähtav number — all vasakul */}
        <span className={`absolute bottom-1 left-1 text-xs px-1 py-0.5 rounded leading-tight shadow-sm ${statusColor(p.status)}`}>
          {p.visiblePageNum}
        </span>
        {/* Redaktor — all paremal: üks nupp (ADR 0085). Pööre, kärbe ja poolitus on
            redaktoris ühes vaates; varem kaks nuppu, kumbki oma vahekaardile (ADR 0061). */}
        <div className="absolute bottom-1 right-1 flex gap-1">
          <button
            data-testid="card-open-editor"
            onClick={(e) => { e.stopPropagation(); p.onEdit(); }}
            className="p-1 bg-white/90 border border-gray-600 hover:bg-gray-100 text-gray-600 hover:text-gray-800 rounded shadow-sm transition-colors"
            title={t('manage.editor.openEditor')}
            aria-label={t('manage.editor.openEditor')}
          >
            <PageEditorIcon size={14} />
          </button>
        </div>
      </div>
    </div>
  );
});

PageCard.displayName = 'PageCard';

export default React.memo(PageCard);
