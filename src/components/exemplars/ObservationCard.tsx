/**
 * Vesimärgi/paberi vaatluse kaart eksemplari lehe „Paber" vahekaardil (#696, spets
 * „Lugemisvaade"). Ainult lugemiseks; fotod ja „Muuda" tulevad 2. sammus.
 */
import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, ChevronRight } from 'lucide-react';
import type { Observation } from '../../services/exemplarObservationsService';
import { PAPER_ORDER, observationText, paperSummary } from './observationFields';

const ObservationCard: React.FC<{ observation: Observation; index: number }> = ({ observation: o, index }) => {
  const { t, i18n } = useTranslation(['workspace', 'common']);
  const [paperOpen, setPaperOpen] = useState(false);
  const lang = i18n?.language ?? 'et';
  const txt = (f: Parameters<typeof observationText>[1]) => observationText(o, f, lang);
  const unmarked = o.kind === 'unmarked';
  const summary = paperSummary(o.paper, t);
  const number = o.source?.ref && !o.source.ref.startsWith('db:') ? o.source.ref : String(index + 1);

  return (
    <article data-testid="observation-card" data-kind={o.kind}
      className={`rounded-lg p-3 text-sm text-gray-800 ${unmarked ? 'border border-dashed border-gray-300' : 'border border-gray-200'}`}>
      <div className="flex flex-wrap items-baseline gap-2">
        <strong className="text-gray-900">{number}</strong>
        <span className={`text-[11px] px-1.5 rounded-full ${unmarked ? 'bg-gray-100 text-gray-600' : 'bg-primary-50 text-primary-800'}`}>
          {t(`exemplarPaper.kind.${o.kind}`)}
        </span>
        {txt('locus') && <span><span className="text-gray-500">{t('exemplarPaper.locus')}:</span> <b>{txt('locus')}</b></span>}
        {o.source?.url && (
          <a href={o.source.url} target="_blank" rel="noopener noreferrer"
            className="ml-auto text-xs text-primary-700 hover:text-primary-900">
            {t('exemplarPaper.source', { ref: o.source.ref ?? '' })} ↗
          </a>
        )}
      </div>
      {!unmarked && (o.iph?.length ?? 0) > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {o.iph!.map(c => (
            <span key={c.code} className="text-[11px] px-1.5 py-0.5 rounded-full bg-gray-100 text-gray-700">
              {c.label ? `${c.code} ${c.label}` : c.code}
            </span>
          ))}
        </div>
      )}
      {!unmarked && txt('description') && <p className="mt-2 whitespace-pre-wrap">{txt('description')}</p>}
      {!unmarked && (txt('text') || txt('placement')) && (
        <p className="mt-1 text-gray-600">
          {txt('text') && <span data-testid="obs-text">{t('exemplarPaper.text')}: {txt('text')}</span>}
          {txt('text') && txt('placement') && ' · '}
          {txt('placement') && <span>{t('exemplarPaper.placement')}: {txt('placement')}</span>}
        </p>
      )}
      {txt('comment') && (
        <p className="mt-2 rounded bg-amber-50 px-2 py-1 text-amber-900 whitespace-pre-wrap">
          <span className="sr-only">{t('exemplarPaper.comment')}: </span>{txt('comment')}
        </p>
      )}
      {summary && (
        <div className="mt-2">
          <button type="button" data-testid="obs-paper-toggle" aria-expanded={paperOpen}
            onClick={() => setPaperOpen(v => !v)}
            className="inline-flex items-start gap-1 text-left text-primary-700 hover:text-primary-900">
            {paperOpen ? <ChevronDown size={14} className="mt-0.5 shrink-0" /> : <ChevronRight size={14} className="mt-0.5 shrink-0" />}
            <span>{t('exemplarPaper.paper')}: {summary}</span>
          </button>
          {paperOpen && (
            <dl className="mt-1 ml-5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-gray-700">
              {PAPER_ORDER.filter(k => o.paper?.[k]).map(k => (
                <React.Fragment key={k}>
                  <dt className="text-gray-500">{t(`exemplarPaper.paperField.${k}`)}</dt>
                  <dd>{o.paper![k]}</dd>
                </React.Fragment>
              ))}
            </dl>
          )}
        </div>
      )}
    </article>
  );
};

export default ObservationCard;
