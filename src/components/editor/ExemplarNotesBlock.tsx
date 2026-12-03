/**
 * Töölaua „Lehekülje märkmed" alla: selle lehega PAARIS olevate eksemplari piltide märkmed
 * (#888, spets „Töölaua sild"). Ainult lugemiseks; link viib kõrvutusse, kus märget muudetakse.
 * Paarita pildi märge siia ei jõua — lehte, kuhu see kuuluks, pole.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { NotesIcon } from '../icons';
import type { ExemplarImageNote } from '../../services/exemplarImagesService';

interface ExemplarNotesBlockProps {
  workId: string;
  stem: string;
  notes: ExemplarImageNote[];
}

const ExemplarNotesBlock: React.FC<ExemplarNotesBlockProps> = ({ workId, stem, notes }) => {
  const { t } = useTranslation(['workspace', 'common']);
  if (notes.length === 0) return null;
  return (
    <div data-testid="exemplar-notes-block" className="mt-4 rounded-lg border border-amber-200 bg-amber-50/60 p-4">
      <h3 className="flex items-center gap-1.5 text-sm font-semibold text-amber-900 mb-2">
        <NotesIcon size={14} />{t('exemplarNote.workspaceTitle')}
      </h3>
      <ul className="space-y-2">
        {notes.map(n => (
          <li key={`${n.eid}/${n.image_id}`} data-testid="exemplar-note-row" className="text-sm text-gray-800">
            <span className="font-medium">{[n.holder, n.shelfmark].filter(Boolean).join(' ')}</span>
            {n.label && <span className="text-gray-500"> · {n.label}</span>}
            <span>: </span>
            <span className="whitespace-pre-wrap">{n.note}</span>
            <Link to={`/work/${workId}/exemplar/${n.eid}?cmp=${n.eid}:${n.image_id}~pages:${stem}`}
              className="ml-2 text-xs text-primary-700 hover:text-primary-900">
              {t('exemplarNote.openCompare')}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
};

export default ExemplarNotesBlock;
