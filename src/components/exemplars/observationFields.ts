/**
 * Vaatluse väljade kuvamine (#696). AINUS koht, mis teab, millist välja ja millises keeles
 * näidata: praegu ainult eesti keel (paljas võti); hilisem `*_en` (ADR 0091) lisandub siia.
 */
import type { TFunction } from 'i18next';
import type { Observation, ObservationPaper } from '../../services/exemplarObservationsService';

export type ObservationTextField = 'locus' | 'description' | 'text' | 'placement' | 'comment';

export function observationText(o: Observation, field: ObservationTextField, _lang: string): string | undefined {
  // Keel ei mõjuta veel midagi — inglise väljad tulevad hiljem (`${field}_en`).
  const v = o[field];
  return v || undefined;
}

export const PAPER_ORDER: (keyof ObservationPaper)[] = [
  'type', 'quality', 'mould', 'edge', 'sheet_size', 'chain_lines', 'laid_lines', 'characterization',
];

/** Paberiandmed ühe reana: „veržee, hea, kahekordne sõel, lõigatud, 174 x 140 mm, …"; tühi → ''. */
export function paperSummary(p: ObservationPaper | undefined, t: TFunction): string {
  if (!p) return '';
  return PAPER_ORDER
    .filter(k => p[k])
    .map(k => (k === 'mould' ? `${p[k]} ${t('exemplarPaper.mouldSuffix')}` : String(p[k])))
    .join(', ');
}
