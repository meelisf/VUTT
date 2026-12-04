/**
 * Eksemplari pildimaterjali kaardi vahekaardid „Pildid | Paber" (#696, spets
 * „Lugemisvaade"). Puhas otsus: millised vahekaardid on, milline on aktiivne ja kas
 * URL-i `?tab=paper` tuleb eemaldada (vahekaarti, millele see osutab, pole).
 */
export type MaterialTab = 'images' | 'paper';

export interface TabInput {
  tabParam: string | null;
  isExemplar: boolean;
  canEdit: boolean;
  /** Aluse eksemplaril teose lehed + oma pildid, muul eksemplaril oma pildid. */
  materialCount: number;
  observationCount: number;
}

export interface TabDecision { tabs: MaterialTab[]; active: MaterialTab; dropParam: boolean }

export function decideMaterialTabs(i: TabInput): TabDecision {
  // Paber: ainult eksemplaril; lugejale ainult vaatluste olemasolul, toimetajale alati.
  const hasPaper = i.isExemplar && (i.canEdit || i.observationCount > 0);
  // Tühja „Pildid (0)" lugejale ei näidata, kui paber on olemas.
  const hasImages = i.canEdit || i.materialCount > 0 || !hasPaper;
  const tabs: MaterialTab[] = [];
  if (hasImages) tabs.push('images');
  if (hasPaper) tabs.push('paper');
  let active: MaterialTab = 'images';
  // Selgesõnaline ?tab=images: toimetaja materjalita, vaatlustega eksemplaril avaneks muidu
  // vaikimisi paber ja piltide lisamine poleks kättesaadav (ülevaatus I1).
  if (i.tabParam === 'images' && hasImages) active = 'images';
  else if (i.tabParam === 'paper' && hasPaper) active = 'paper';
  else if (!hasImages || (i.materialCount === 0 && hasPaper && i.observationCount > 0)) active = 'paper';
  return { tabs, active, dropParam: i.tabParam === 'paper' && !hasPaper };
}
