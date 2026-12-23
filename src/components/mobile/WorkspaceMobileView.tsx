/**
 * Mobiilne read-only vaade Workspace'ile.
 * Tab-ide abil saab vaadata pilti, teksti VÕI teose infot täiskraanina
 * (desktop 50/50 jaotuse asemel, mis mobiilis ei tööta).
 */
import React, { useState, useRef, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { ChevronLeft, ChevronRight, BookOpen, User, ExternalLink, Bookmark, FolderOpen, Copy, Check, X } from 'lucide-react';
import ImageViewer from '../ImageViewer';
import LanguageSwitcher from '../LanguageSwitcher';
import type { Page, Work } from '../../types';
import { PageStatus } from '../../types';
import { getLabel } from '../../utils/metadataUtils';
import { getEntityUrl } from '../../utils/entityUrl';
import { useCollection } from '../../contexts/CollectionContext';
import { getCollectionColorClasses, getCollectionHierarchy } from '../../services/collectionService';
import { renderVuttMarkup } from '../../utils/renderVuttMarkup';
import { getLangCode } from '../../utils/getLangCode';
import { workDisplayTitle } from '../../utils/workTitle';
import { formatYearDisplay } from '../../utils/yearDisplayUtils';
import SafeHtml from '../SafeHtml';
import WorkPartsPanel from '../editor/WorkPartsPanel';
import TasksButton from '../tasks/TasksButton';
import { taskPage } from '../tasks/taskHelpers';
import { canEditWork, isAtLeast } from '../../utils/roleUtils';
import { useUser } from '../../contexts/UserContext';

interface WorkspaceMobileViewProps {
  page: Page;
  imageSrc: string;
  work?: Work;
  workId: string;
  currentPageNum: number;
  onNavigatePage: (delta: number) => void;
  onNavigateBack: () => void;
  inputPage: string;
  onInputPageChange: (value: string) => void;
  onPageInputSubmit: () => void;
  // Grid view props
  gridPages: { pageNum: number; imageUrl: string; hasAnnotations: boolean }[];
  gridLoading: boolean;
  onOpenGrid: () => void;
  onSelectPage: (pageNum: number) => void;
  /** Ruudustikust valitud leht — vt ImageViewer prop `skipFade`. */
  skipImageFade?: boolean;
}

const WorkspaceMobileView: React.FC<WorkspaceMobileViewProps> = ({
  page,
  imageSrc,
  work,
  workId,
  currentPageNum,
  onNavigatePage,
  onNavigateBack,
  inputPage,
  onInputPageChange,
  onPageInputSubmit,
  gridPages,
  gridLoading,
  onOpenGrid,
  onSelectPage,
  skipImageFade = false,
}) => {
  const { t, i18n } = useTranslation(['workspace', 'common', 'dashboard']);
  const { authToken, user } = useUser();
  const { collections } = useCollection();
  const lang = getLangCode(i18n.language);
  const [activeTab, setActiveTab] = useState<'image' | 'text' | 'info'>('image');
  const [copied, setCopied] = useState(false);
  const [isMobileGridView, setIsMobileGridView] = useState(false);
  const [statusHelpOpen, setStatusHelpOpen] = useState(false);
  const currentRef = useRef<HTMLButtonElement>(null);

  // Skrolli praegusele lehele kui grid avatakse
  useEffect(() => {
    if (isMobileGridView && !gridLoading && currentRef.current) {
      currentRef.current.scrollIntoView({ block: 'center', behavior: 'instant' });
    }
  }, [isMobileGridView, gridLoading]);

  const handleCopyPermalink = () => {
    if (!workId) return;
    const permalinkUrl = `${window.location.origin}/work/${workId}`;
    navigator.clipboard.writeText(permalinkUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleOpenGrid = () => {
    onOpenGrid();
    setIsMobileGridView(true);
  };

  const handleSelectPage = (pageNum: number) => {
    onSelectPage(pageNum);
    setIsMobileGridView(false);
  };

  return (
    <div className="flex flex-col h-full relative">
      {/* Grid view overlay (mobiilis üle kogu sisu) */}
      {isMobileGridView && (
        <div className="absolute inset-0 z-[100] bg-slate-900 flex flex-col">
          <div className="flex items-center justify-between px-4 py-3 border-b border-white/10 bg-slate-800 shrink-0 shadow-lg">
            <span className="text-white font-bold tracking-wide uppercase text-xs">{t('mobile.gridTab', 'Ruudustik')}</span>
            <button 
              onClick={() => setIsMobileGridView(false)}
              className="p-2 text-white/70 hover:text-white bg-white/10 rounded-full transition-colors active:scale-95"
            >
              <X size={20} />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto overscroll-contain">
            {gridLoading ? (
              <div className="flex items-center justify-center h-full">
                <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-white/30"></div>
              </div>
            ) : (
              <div className="grid grid-cols-3 gap-2 p-3 pb-20">
                {gridPages.map((p) => {
                  const isCurrent = p.pageNum === currentPageNum;
                  return (
                    <button
                      key={p.pageNum}
                      ref={isCurrent ? currentRef : undefined}
                      onClick={() => handleSelectPage(p.pageNum)}
                      className={`relative aspect-[3/4] bg-slate-800 rounded overflow-hidden border-2 transition-all ${
                        isCurrent
                          ? 'border-primary-500 ring-2 ring-primary-500/50'
                          : 'border-transparent'
                      }`}
                    >
                      <img
                        src={p.imageUrl}
                        alt={`Lk ${p.pageNum}`}
                        loading="lazy"
                        className="w-full h-full object-contain"
                      />
                      <div className="absolute bottom-0 left-0 right-0 bg-black/60 text-white text-[10px] py-0.5 text-center flex items-center justify-center gap-1">
                        {p.hasAnnotations && (
                          <span className="w-1.5 h-1.5 rounded-full bg-yellow-400 shrink-0" />
                        )}
                        {p.pageNum}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Kompaktne navigatsiooniriba */}
      <div className="flex items-center justify-between px-3 py-2 bg-white border-b border-gray-200 shrink-0">
        <div className="flex items-center gap-2">
          <button
            onClick={onNavigateBack}
            className="p-1.5 hover:bg-gray-100 rounded-md text-gray-600 transition-colors"
            title={t('navigation.backToDashboard')}
          >
            <img src="/logo.png" alt="VUTT" className="h-5 w-auto" />
          </button>
          <span className="hidden text-xs text-gray-500 min-[440px]:inline">ID:</span>
          <button
            onClick={handleCopyPermalink}
            className="group flex items-center gap-1 font-mono text-gray-700 bg-gray-100 active:bg-gray-200 px-1.5 py-0.5 rounded text-xs transition-colors"
            title={t('navigation.copyPermalink', 'Kopeeri permalink (vutt:ID)')}
          >
            {workId}
            {copied ? (
              <Check size={10} className="text-green-600" />
            ) : (
              <Copy size={10} className="text-gray-400" />
            )}
          </button>
        </div>

        {/* Lehekülje navigatsioon */}
        <div className="flex items-center gap-1">
          <button
            onClick={() => onNavigatePage(-1)}
            disabled={currentPageNum <= 1}
            className="p-2.5 hover:bg-gray-100 active:bg-gray-200 rounded-lg text-gray-600 disabled:opacity-30 transition-all"
          >
            <ChevronLeft size={24} />
          </button>
          <div className="flex items-center gap-1">
            <span className="text-xs text-gray-500">{t('navigation.page')}</span>
            <input
              className="w-10 text-center text-sm font-medium border border-gray-300 rounded px-1 py-0.5 focus:ring-2 focus:ring-primary-500 outline-none text-gray-700"
              value={inputPage}
              onChange={(e) => onInputPageChange(e.target.value)}
              onBlur={onPageInputSubmit}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  onPageInputSubmit();
                  e.currentTarget.blur();
                }
              }}
            />
            {work?.page_count && (
              <span className="text-xs text-gray-500">/{work.page_count}</span>
            )}
          </div>
          <button
            onClick={() => onNavigatePage(1)}
            disabled={work?.page_count ? currentPageNum >= work.page_count : false}
            className="p-2.5 hover:bg-gray-100 active:bg-gray-200 rounded-lg text-gray-600 disabled:opacity-30 transition-all"
          >
            <ChevronRight size={24} />
          </button>
          {/* Staatuse täpp — klikitav selgitusega */}
          {page.status && (() => {
            const dotClass =
              page.status === PageStatus.DONE ? 'bg-green-500' :
              page.status === PageStatus.CORRECTED ? 'bg-blue-500' :
              page.status === PageStatus.IN_PROGRESS ? 'bg-amber-400' :
              page.status === PageStatus.ANNOTATED ? 'bg-purple-500' :
              'bg-gray-300';
            return (
              <button
                onClick={() => setStatusHelpOpen(o => !o)}
                className="p-1.5 active:opacity-70"
                title={t(`common:status.${page.status}`)}
              >
                <span className={`block w-2.5 h-2.5 rounded-full ${dotClass}`} />
              </button>
            );
          })()}
        </div>

        <div className="flex items-center">
          <TasksButton scope={{ work_id: workId }} page={taskPage(page)} />
          <LanguageSwitcher />
        </div>
      </div>

      {/* Staatuse selgitus (klikitav) */}
      {statusHelpOpen && page.status && (
        <div className="mx-3 mt-1 px-3 py-2 bg-gray-800 text-white text-xs rounded-lg flex items-start gap-2 shrink-0">
          <span className="flex-1">{t(`common:statusHelp.${page.status}`)}</span>
          <button onClick={() => setStatusHelpOpen(false)} className="text-gray-400 shrink-0 mt-0.5">✕</button>
        </div>
      )}

      {/* Tab-riba */}
      <div className="flex bg-gray-100 p-1 mx-3 mt-2 rounded-lg shadow-inner shrink-0">
        <button
          onClick={() => setActiveTab('image')}
          className={`flex-1 py-1.5 text-sm font-medium rounded-md transition-colors ${
            activeTab === 'image'
              ? 'bg-white text-gray-900 shadow-sm'
              : 'text-gray-500 hover:text-gray-700'
          }`}
        >
          {t('mobile.imageTab')}
        </button>
        <button
          onClick={() => setActiveTab('text')}
          className={`flex-1 py-1.5 text-sm font-medium rounded-md transition-colors ${
            activeTab === 'text'
              ? 'bg-white text-gray-900 shadow-sm'
              : 'text-gray-500 hover:text-gray-700'
          }`}
        >
          {t('mobile.textTab')}
        </button>
        <button
          onClick={() => setActiveTab('info')}
          className={`flex-1 py-1.5 text-sm font-medium rounded-md transition-colors ${
            activeTab === 'info'
              ? 'bg-white text-gray-900 shadow-sm'
              : 'text-gray-500 hover:text-gray-700'
          }`}
        >
          {t('mobile.infoTab')}
        </button>
      </div>

      {/* Täiskraani sisu */}
      <div className="flex-1 min-h-0 overflow-hidden mt-2">
        {activeTab === 'image' ? (
          <div className="h-full bg-slate-900">
            {imageSrc ? (
              <ImageViewer src={imageSrc} pageNum={page.page_number} skipFade={skipImageFade} onGridView={handleOpenGrid} />
            ) : (
              <div className="flex items-center justify-center h-full text-white/50">
                {t('info.noImage')}
              </div>
            )}
          </div>
        ) : activeTab === 'text' ? (
          <div className="h-full overflow-y-auto bg-white px-4 pt-3 pb-16">
            {page.text_content ? (
              <SafeHtml
                kind="generated"
                html={renderVuttMarkup(page.text_content)}
                className="whitespace-pre-wrap font-serif text-gray-800 leading-relaxed text-base"
              />
            ) : (
              <div className="whitespace-pre-wrap font-serif text-gray-400 leading-relaxed text-base">
                {t('editor.placeholder')}
              </div>
            )}
          </div>
        ) : (
          /* Info tab - teose metaandmed (read-only) */
          <div className="h-full overflow-y-auto bg-gray-50 px-4 pt-4 pb-16">
            {work ? (
              <div className="space-y-4">
                {/* Pealkiri */}
                <div className="bg-white p-4 rounded-lg border border-gray-200 shadow-sm">
                  <div className="flex items-center gap-2 mb-3 text-gray-800 border-b border-gray-100 pb-2">
                    <BookOpen size={16} className="text-primary-600" />
                    <h4 className="font-bold text-sm">{t('info.workInfo')}</h4>
                  </div>
                  <div className="space-y-3 text-sm">
                    {/* Pealkiri */}
                    <div>
                      <span className="text-gray-500 block text-xs uppercase tracking-wide mb-1">{t('metadata.workTitle')}</span>
                      <p className="text-gray-900 font-medium">{workDisplayTitle(work, lang).main}</p>
                    </div>

                    {/* Isikud */}
                    {work.creators && work.creators.length > 0 && (
                      <div>
                        <span className="text-gray-500 block text-xs uppercase tracking-wide mb-1.5">{t('metadata.creators')}</span>
                        <div className="space-y-1.5">
                          {work.creators.map((creator, idx) => {
                            const roleLabel = t(`metadata.roles.${creator.role}`, { defaultValue: creator.role });
                            const hasProsopoId = creator.id?.startsWith('vutt:P');
                            return (
                              <div key={idx} className="flex items-center gap-2 flex-wrap">
                                <div className="flex items-center gap-1.5 text-gray-900">
                                  <User size={13} className="text-gray-400 shrink-0" />
                                  {hasProsopoId ? (
                                    <Link
                                      to={`/persons/${creator.id}`}
                                      className="font-medium hover:text-primary-600 transition-colors"
                                    >
                                      {creator.name}
                                    </Link>
                                  ) : (
                                    <span className="font-medium">{creator.name}</span>
                                  )}
                                </div>
                                {!hasProsopoId && getEntityUrl(creator.id, creator.source) ? (
                                  <a
                                    href={getEntityUrl(creator.id, creator.source)!}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="text-gray-400 hover:text-blue-600 p-0.5"
                                    title={creator.id || ''}
                                  >
                                    <ExternalLink size={11} />
                                  </a>
                                ) : null}
                                <span className="text-xs text-gray-400 bg-gray-100 px-1.5 py-0.5 rounded">{roleLabel}</span>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {/* Aasta, tüüp, koht, trükkal */}
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <span className="text-gray-500 block text-xs uppercase tracking-wide mb-1">{t('metadata.year')}</span>
                        <p className="text-gray-900">{formatYearDisplay(work.year_display, work.year, t, work.dating)}</p>
                      </div>
                      {work.type && (
                        <div>
                          <span className="text-gray-500 block text-xs uppercase tracking-wide mb-1">{t('metadata.type')}</span>
                          <div className="flex items-center gap-1">
                            <p className="text-gray-900">{getLabel(work.type, lang)}</p>
                            {getEntityUrl((work.type as any)?.id, (work.type as any)?.source) && (
                              <a href={getEntityUrl((work.type as any)?.id, (work.type as any)?.source)!} target="_blank" rel="noopener noreferrer" className="text-gray-400 hover:text-blue-600">
                                <ExternalLink size={11} />
                              </a>
                            )}
                          </div>
                        </div>
                      )}
                      {work.location && (
                        <div>
                          <span className="text-gray-500 block text-xs uppercase tracking-wide mb-1">{t('metadata.place')}</span>
                          <div className="flex items-center gap-1">
                            <p className="text-gray-900">{getLabel(work.location, lang)}</p>
                            {getEntityUrl((work.location as any)?.id, (work.location as any)?.source) && (
                              <a href={getEntityUrl((work.location as any)?.id, (work.location as any)?.source)!} target="_blank" rel="noopener noreferrer" className="text-gray-400 hover:text-blue-600">
                                <ExternalLink size={11} />
                              </a>
                            )}
                          </div>
                        </div>
                      )}
                      {work.publisher && (
                        <div>
                          <span className="text-gray-500 block text-xs uppercase tracking-wide mb-1">{t('metadata.printer')}</span>
                          <div className="flex items-center gap-1">
                            <p className="text-gray-900 truncate">{getLabel(work.publisher, lang)}</p>
                            {getEntityUrl((work.publisher as any)?.id, (work.publisher as any)?.source) && (
                              <a href={getEntityUrl((work.publisher as any)?.id, (work.publisher as any)?.source)!} target="_blank" rel="noopener noreferrer" className="text-gray-400 hover:text-blue-600 shrink-0">
                                <ExternalLink size={11} />
                              </a>
                            )}
                          </div>
                        </div>
                      )}
                    </div>

                    {/* Žanr */}
                    {work.genre && (
                      <div className="pt-3 border-t border-gray-100">
                        <span className="text-gray-500 block text-xs uppercase tracking-wide mb-1.5">{t('metadata.genre')}</span>
                        <div className="flex items-center gap-1.5">
                          <span className="flex items-center gap-1 text-sm font-medium px-2 py-0.5 rounded bg-violet-50 text-violet-700">
                            <Bookmark size={12} className="fill-violet-200" />
                            {getLabel(work.genre, lang)}
                          </span>
                          {(() => {
                            const genreObj = Array.isArray(work.genre) ? work.genre[0] : work.genre;
                            const url = getEntityUrl((genreObj as any)?.id, (genreObj as any)?.source);
                            return url && (
                              <a href={url} target="_blank" rel="noopener noreferrer" className="text-gray-400 hover:text-blue-600">
                                <ExternalLink size={11} />
                              </a>
                            );
                          })()}
                        </div>
                      </div>
                    )}

                    {/* Kollektsioonid */}
                    {(work.collections || []).some(cid => collections[cid]) && (
                      <div className="pt-3 border-t border-gray-100">
                        <span className="text-gray-500 block text-xs uppercase tracking-wide mb-1.5">{t('metadata.collection')}</span>
                        <div className="flex flex-col gap-2">
                          {(work.collections || []).filter(cid => collections[cid]).map(rootId => {
                            const hierarchyIds = getCollectionHierarchy(collections, rootId);
                            return (
                              <div key={rootId} className="flex items-center gap-2">
                                <FolderOpen size={14} className="text-gray-400 shrink-0" />
                                <div className="flex flex-wrap items-center gap-1 text-sm">
                                  {hierarchyIds.map((colId, idx, arr) => {
                                    const col = collections[colId];
                                    const colorClasses = getCollectionColorClasses(col);
                                    const name = col?.name[lang] || col?.name.et || colId;
                                    const isLast = idx === arr.length - 1;
                                    return (
                                      <React.Fragment key={colId}>
                                        {idx > 0 && <span className="text-gray-300 select-none">›</span>}
                                        <span className={isLast ? `${colorClasses.bg} ${colorClasses.text} px-1.5 py-0.5 rounded font-medium` : 'text-gray-500'}>
                                          {name}
                                        </span>
                                      </React.Fragment>
                                    );
                                  })}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {/* ESTER link */}
                    {work.ester_id && (
                      <div className="pt-3 border-t border-gray-100">
                        <a
                          href={`https://www.ester.ee/record=${work.ester_id}*est`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="flex items-center gap-2 text-sm text-primary-600 hover:text-primary-800"
                        >
                          <ExternalLink size={14} />
                          {t('info.viewInEster')}
                        </a>
                      </div>
                    )}
                  </div>
                </div>

                {/* Teose osade sisukord (#464) */}
                <WorkPartsPanel workId={work.work_id} token={authToken} currentPage={currentPageNum}
                  canEdit={isAtLeast(user?.role, 'editor') && canEditWork(user, work)} />

                {/* Teose märksõnad */}
                {work && work.tags && work.tags.length > 0 && (
                  <div className="bg-white p-4 rounded-lg border border-gray-200 shadow-sm">
                    <div className="flex items-center gap-2 mb-3 text-gray-800 border-b border-gray-100 pb-2">
                      <BookOpen size={16} className="text-green-600" />
                      <h4 className="font-bold text-sm">{t('metadata.tags')}</h4>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {work.tags.map((tag, idx) => {
                        const label = getLabel(tag, lang);
                        const tagId = typeof tag !== 'string' ? (tag as any).id : null;
                        return (
                          <span key={idx} className="inline-flex items-center bg-green-50 border border-green-100 rounded-full px-2.5 py-1 text-sm text-green-800">
                            {label}
                            {getEntityUrl(tagId, typeof tag !== 'string' ? (tag as any).source : undefined) && (
                              <a
                                href={getEntityUrl(tagId, typeof tag !== 'string' ? (tag as any).source : undefined)!}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="ml-1 text-green-600 hover:text-green-800"
                                title={tagId || ''}
                              >
                                <ExternalLink size={10} />
                              </a>
                            )}
                          </span>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="text-center py-8 text-gray-400 text-sm">
                {t('common:labels.loading')}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export default WorkspaceMobileView;
