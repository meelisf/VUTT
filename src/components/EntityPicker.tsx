import React, { useState, useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { Globe, User, MapPin, BookOpen, Tag, X, Loader2, ExternalLink, Database, Library, BookMarked, UserPlus, Users, IdCard, Landmark } from 'lucide-react';
import { searchWikidata, getEntityLabels, WikidataSearchResult } from '../services/wikidataService';
import { searchViaf, ViafSearchResult } from '../services/viafService';
import { searchGnd, GndSearchResult } from '../services/gndService';
import { LinkedEntity } from '../types/LinkedEntity';
import { getLabel } from '../utils/metadataUtils';
import { getEntityUrl } from '../utils/entityUrl';
import { listPersons } from '../prosopography/services/prosopographyService';
import type { ProsopoIndexEntry } from '../prosopography/types';
import PersonAddPanel from '../prosopography/components/PersonAddPanel';
import { normalizeExtId } from '../prosopography/utils/externalIds';
import { useUser } from '../contexts/UserContext';
import AlsoKnownAs from '../prosopography/components/AlsoKnownAs';
import { isAtLeast } from '../utils/roleUtils';

export interface SuggestionItem {
  label: string;
  id: string | null;
  labels?: Record<string, string> | null;
  aliases?: string[];   // muud nimekujud (nt kohtade registri ajaloolised nimed), ainult sobitamiseks
}

// Kohalik soovitus sobib, kui sisend esineb sildis, mõnes keelesildis või nimekujus.
const localNames = (s: SuggestionItem): string[] =>
  [s.label, ...Object.values(s.labels ?? {}), ...(s.aliases ?? [])].map(n => n.toLowerCase());

// Normaliseerib "Perenimi, Eesnimi" → "Eesnimi Perenimi" (GND/VIAF formaat)
function normalizePersonName(name: string): string {
  if (!name.includes(',')) return name;
  const commaIdx = name.indexOf(',');
  const surname = name.substring(0, commaIdx).trim();
  const rest = name.substring(commaIdx + 1).trim();
  return rest ? `${rest} ${surname}` : name;
}

export interface PeopleRegisterEntry {
  primary_name: string;
  aliases: string[];
  ids: { wikidata?: string; gnd?: string; viaf?: string };
}

interface EntityPickerProps {
  label?: string;
  placeholder?: string;
  type: 'place' | 'person' | 'printer' | 'genre' | 'topic';
  value: string | LinkedEntity | undefined | null;
  onChange: (value: LinkedEntity | null) => void;
  className?: string;
  lang?: string;
  localSuggestions?: SuggestionItem[];
  peopleRegister?: PeopleRegisterEntry[];
  alreadySelected?: LinkedEntity[];
  // Prosopograafia toggle — nähtav creators/publisher/tags kontekstis
  showPersonToggle?: boolean;
  defaultPersonSearch?: boolean;
  // Token isikupaneeli jaoks (uue isiku loomine / otsing person-režiimis)
  token?: string;
  // Teose kontekst isikupaneelile (nt loomisel salvestatav seos) — ainult person-režiimis
  personContext?: { work_id: string; role?: string };
  // Eelvasted (nt VUTT-i ameti-/asutuseregister, ADR 0059): sünkroonne ja kohalik,
  // näidatakse enne muid. Valik läheb onLeadingSelect-ile, MITTE onChange-ile —
  // kutsuja otsustab, mida kirjele salvestada. `typed` = otsingukasti tekst valiku hetkel.
  leadingSuggestions?: (query: string) => LeadingSuggestion[];
  onLeadingSelect?: (item: LeadingSuggestion, typed: string) => void;
}

export interface LeadingSuggestion {
  key: string;
  label: string;
  description: string;
  id?: string | null;
}

type Suggestion = WikidataSearchResult & {
  isLocal?: boolean;
  isViaf?: boolean;
  isGnd?: boolean;
  isRegister?: boolean;
  isAlreadyAdded?: boolean;
  leading?: LeadingSuggestion;
  displayLabel?: string; // Kuvatav nimi dropdownis (võib erineda salvestatavast label-ist)
  labels?: Record<string, string> | null;
};

// Tagastab tulemuse välise lingi (Wikidata, GND, VIAF)
function getResultUrl(result: Suggestion): string | null {
  if (result.url) return result.url;
  if (result.id && !result.id.startsWith('local-') && !result.isLocal) {
    return `https://www.wikidata.org/wiki/${result.id}`;
  }
  return null;
}

const EntityPicker: React.FC<EntityPickerProps> = ({
  label,
  placeholder,
  type,
  value,
  onChange,
  className = '',
  lang = 'et',
  localSuggestions = [],
  peopleRegister = [],
  alreadySelected = [],
  showPersonToggle = false,
  defaultPersonSearch = false,
  token,
  personContext,
  leadingSuggestions,
  onLeadingSelect,
}) => {
  const { t, i18n } = useTranslation('common');
  const { user } = useUser();
  // I1: token üksi ei tähenda "tohib luua" — contributor'il on token
  // PageTagsPanel'i tarbeks (showPersonToggle + valik), aga /candidates ja
  // isiku loomine nõuavad serveris vähemalt editor rolli.
  const canCreatePerson = !!token && isAtLeast(user?.role, 'editor');
  const panelLang: 'et' | 'en' = i18n.language.startsWith('en') ? 'en' : 'et';
  const [inputValue, setInputValue] = useState('');
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [selectedIndex, setSelectedIndex] = useState(0);

  // Prosopograafia režiim
  const [isPersonSearch, setIsPersonSearch] = useState(defaultPersonSearch);
  const [prosopoResults, setProsopoResults] = useState<ProsopoIndexEntry[]>([]);
  const [showExternalSearch, setShowExternalSearch] = useState(false);
  const [externalResults, setExternalResults] = useState<Suggestion[]>([]);
  const [isExternalLoading, setIsExternalLoading] = useState(false);
  // Isikupaneel (Task 6) — avaneb samal lehel, loomine/valik käib onDone kaudu
  const [personPanel, setPersonPanel] = useState<{ focusRef?: { scheme: 'wikidata' | 'gnd' | 'viaf'; id: string } } | null>(null);

  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const justSelectedRef = useRef(false);
  const localSuggestionsRef = useRef(localSuggestions);
  // Jälgib milliseid Q-koode on juba enrichitud — väldib lõputut silmust
  const enrichedIdsRef = useRef<Set<string>>(new Set());
  localSuggestionsRef.current = localSuggestions;
  const leadingRef = useRef(leadingSuggestions);
  leadingRef.current = leadingSuggestions;
  const peopleRegisterRef = useRef(peopleRegister);
  peopleRegisterRef.current = peopleRegister;
  const alreadySelectedRef = useRef(alreadySelected);
  alreadySelectedRef.current = alreadySelected;
  // Race condition vältimiseks: iga otsingutsükkel saab unikaalse ID
  const searchIdRef = useRef(0);
  const prosopoSearchIdRef = useRef(0);
  const externalSearchIdRef = useRef(0);

  useEffect(() => {
    if (!value) {
      setInputValue('');
      return;
    }
    setInputValue(getLabel(value, lang));

    // Kui Q-koodiga LinkedEntity-l puudub praeguse keele label, fetch Wikidatast
    if (typeof value !== 'string' && !Array.isArray(value) && value.id && /^Q\d+$/.test(value.id)) {
      const baseLang = lang.split('-')[0];
      if (!value.labels?.[baseLang] && !enrichedIdsRef.current.has(value.id)) {
        enrichedIdsRef.current.add(value.id);
        getEntityLabels(value.id).then(multilingualLabels => {
          if (Object.keys(multilingualLabels).length > 0) {
            // Uuenda ainult display-labeli, ära kutsu onChange — see põhjustaks vale "dirty" flag
            const enriched = { ...value, labels: { ...(value.labels || {}), ...multilingualLabels } };
            setInputValue(getLabel(enriched, lang));
          }
        }).catch(() => {});
      }
    }
  }, [value, lang]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setShowSuggestions(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Märksõnaväli (isikutugi, aga vaikimisi märksõnaotsing): VUTT-i isikud
  // otsitakse alati kaasa ja näidatakse Wikidata vastete ees. Lülitit siin ei
  // ole — seda oli kerge märkamata jätta; isikurežiimi (GND/VIAF, „Lisa isik")
  // viivad loendi lõpu nupud ja see kestab ainult kuni rippmenüü sulgumiseni.
  const isTagField = showPersonToggle && !defaultPersonSearch;
  const mixedPersonSearch = isTagField && !isPersonSearch;
  const mixedProsopo = mixedPersonSearch ? prosopoResults : [];
  // Kohalikes soovitustes võib sama isik juba olla (teiselt teoselt lisatud) — ära näita kaks korda
  const mixedIds = new Set(mixedProsopo.map(p => p.id));
  const topicSuggestions = mixedIds.size ? suggestions.filter(s => !mixedIds.has(s.id)) : suggestions;

  useEffect(() => {
    if (isTagField && !showSuggestions) {
      setIsPersonSearch(false);
      setShowExternalSearch(false);
    }
  }, [isTagField, showSuggestions]);

  // Prosopograafia otsing (person-režiimis ja märksõnaväljal)
  useEffect(() => {
    if (!(isPersonSearch || mixedPersonSearch) || !showSuggestions) {
      setProsopoResults([]);
      return;
    }
    const isLinkedAndUnchanged = value &&
      typeof value !== 'string' &&
      value.source !== 'manual' &&
      value.label === inputValue;
    if (!inputValue || isLinkedAndUnchanged) {
      setProsopoResults([]);
      return;
    }

    const timer = setTimeout(async () => {
      const currentId = ++prosopoSearchIdRef.current;
      try {
        // Relevantsus, mitte tähestik: server lõikab 48 peale ja valija veel
        // 6 peale — tähestikuline lõige oleks otsituga risti.
        const res = await listPersons(
          { q: inputValue, sort_by: 'relevance' }, token);
        if (prosopoSearchIdRef.current !== currentId) return;
        setProsopoResults(res.results.slice(0, 6));
      } catch {
        if (prosopoSearchIdRef.current === currentId) setProsopoResults([]);
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [inputValue, showSuggestions, isPersonSearch, mixedPersonSearch, value, token]);

  // Väline otsing (Wikidata/GND/VIAF) — person-režiimis ainult nõudmisel, muidu automaatne
  useEffect(() => {
    if (isPersonSearch && !showExternalSearch) {
      setExternalResults([]);
      return;
    }
    const isLinkedAndUnchanged = value &&
      typeof value !== 'string' &&
      value.source !== 'manual' &&
      value.label === inputValue;
    if (!inputValue || !showSuggestions || isLinkedAndUnchanged) {
      setExternalResults([]);
      setSuggestions([]);
      return;
    }

    const run = async () => {
      if (isPersonSearch) {
        // Person-režiimis: ainult Wikidata/GND/VIAF, lokaalset ei lisa
        const currentId = ++externalSearchIdRef.current;
        setIsExternalLoading(true);
        const promises: Promise<any>[] = [searchWikidata(inputValue, lang), searchGnd(inputValue), searchViaf(inputValue)];
        const results = await Promise.allSettled(promises);
        if (externalSearchIdRef.current !== currentId) return;

        const alreadyProsopoIds = new Set(prosopoResults.map(p => p.id));
        const wdMatches: Suggestion[] = results[0].status === 'fulfilled'
          ? (results[0].value as WikidataSearchResult[]).filter(m => !alreadyProsopoIds.has(m.id))
          : [];
        const gndMatches: Suggestion[] = results[1]?.status === 'fulfilled'
          ? (results[1].value as GndSearchResult[]).map(g => ({ id: g.id, label: g.label, description: g.description, url: g.url, isGnd: true }))
          : [];
        const viafMatches: Suggestion[] = results[2]?.status === 'fulfilled'
          ? (results[2].value as ViafSearchResult[]).map(v => ({ id: v.id, label: v.label, description: v.description, url: v.url, isViaf: true }))
          : [];
        setExternalResults([...gndMatches, ...viafMatches, ...wdMatches]);
        setIsExternalLoading(false);
      } else {
        // Tavaline režiim — olemasolev loogika
        const currentSearchId = ++searchIdRef.current;
        setIsLoading(true);

        const normalizedInput = inputValue.toLowerCase();
        const localDbText = lang === 'en' ? 'Local database' : 'Kohalik andmebaas';
        const linkedText = lang === 'en' ? 'linked' : 'seotud';
        const unlinkedText = lang === 'en' ? 'unlinked' : 'sidumata';

        const alreadyAddedMatches: Suggestion[] = alreadySelectedRef.current
          .filter(s => {
            if (s.label.toLowerCase().includes(normalizedInput)) return true;
            if (s.labels && typeof s.labels === 'object') {
              return Object.values(s.labels).some(
                l => typeof l === 'string' && l.toLowerCase().includes(normalizedInput)
              );
            }
            return false;
          })
          .map(s => ({
            id: s.id || ('local-' + s.label),
            label: s.label,
            description: lang === 'en' ? 'Already added' : 'Juba lisatud',
            url: '',
            isLocal: true,
            isAlreadyAdded: true
          }));

        const alreadyAddedIds = new Set(alreadyAddedMatches.filter(m => m.id && !m.id.startsWith('local-')).map(m => m.id));

        const localMatches: Suggestion[] = localSuggestionsRef.current
          .filter(s => localNames(s).some(n => n.includes(normalizedInput)))
          .filter(s => !alreadyAddedIds.has(s.id || ''))
          .sort((a, b) => {
            const aStarts = localNames(a).some(n => n.startsWith(normalizedInput)) ? 0 : 1;
            const bStarts = localNames(b).some(n => n.startsWith(normalizedInput)) ? 0 : 1;
            return aStarts - bStarts;
          })
          .slice(0, 3)
          .map(s => ({
            id: s.id || ('local-' + s.label),
            label: s.label,
            labels: s.labels,
            description: s.id ? `${localDbText} (${linkedText}: ${s.id})` : `${localDbText} (${unlinkedText})`,
            url: '',
            isLocal: true
          }));

        const localIds = new Set(localMatches.filter(m => !m.id.startsWith('local-')).map(m => m.id));

        let registerMatches: Suggestion[] = [];
        if ((type === 'person' || type === 'printer') && peopleRegisterRef.current.length > 0) {
          const registerText = lang === 'en' ? 'People register' : 'Isikute register';
          const seenRegisterIds = new Set<string>();

          for (const person of peopleRegisterRef.current) {
            const nameMatch = person.primary_name.toLowerCase().includes(normalizedInput);
            const matchingAlias = person.aliases.find(a => a.toLowerCase().includes(normalizedInput));

            if (nameMatch || matchingAlias) {
              const bestId = person.ids.wikidata ? `Q${person.ids.wikidata.replace(/^Q/, '')}` :
                             person.ids.gnd ? `GND:${person.ids.gnd}` :
                             person.ids.viaf ? `VIAF:${person.ids.viaf}` : null;
              const dedupeKey = bestId ?? `local-${person.primary_name}`;
              if (seenRegisterIds.has(dedupeKey)) continue;
              seenRegisterIds.add(dedupeKey);
              if (bestId && localIds.has(bestId)) continue;

              const primaryLabel = normalizePersonName(person.primary_name);
              const displayLabel = matchingAlias && !nameMatch
                ? `${matchingAlias} → ${primaryLabel}`
                : undefined;

              registerMatches.push({
                id: bestId ?? `local-${person.primary_name}`,
                label: primaryLabel,
                displayLabel,
                description: registerText,
                url: '',
                isLocal: true,
                isRegister: true
              });
            }
          }
          registerMatches = registerMatches.slice(0, 3);
        }

        const allLocalIds = new Set([...alreadyAddedIds, ...localIds, ...registerMatches.map(m => m.id)]);

        const externalPromises: Promise<any>[] = [searchWikidata(inputValue, lang)];
        if (type === 'person' || type === 'printer') {
          externalPromises.push(searchGnd(inputValue));
          externalPromises.push(searchViaf(inputValue));
        }

        const results = await Promise.allSettled(externalPromises);
        if (searchIdRef.current !== currentSearchId) return;

        const wikidataMatches: Suggestion[] = results[0].status === 'fulfilled'
          ? (results[0].value as WikidataSearchResult[]).filter(m => !allLocalIds.has(m.id))
          : [];

        let gndMatches: Suggestion[] = [];
        let viafMatches: Suggestion[] = [];

        if (type === 'person' || type === 'printer') {
          gndMatches = results[1]?.status === 'fulfilled'
            ? (results[1].value as GndSearchResult[])
                .filter(m => !allLocalIds.has(m.id))
                .map(g => ({ id: g.id, label: g.label, description: g.description, url: g.url, isGnd: true }))
            : [];

          viafMatches = results[2]?.status === 'fulfilled'
            ? (results[2].value as ViafSearchResult[])
                .filter(m => !allLocalIds.has(m.id))
                .map(v => ({ id: v.id, label: v.label, description: v.description, url: v.url, isViaf: true }))
            : [];
        }

        const leadingMatches: Suggestion[] = (leadingRef.current?.(inputValue) ?? []).map(item => ({
          id: `leading-${item.key}`, label: item.label, description: item.description, url: '',
          isLocal: true, leading: item,
        }));
        setSuggestions([...leadingMatches, ...alreadyAddedMatches, ...localMatches, ...registerMatches, ...gndMatches, ...viafMatches, ...wikidataMatches]);
        setIsLoading(false);
        setSelectedIndex(0);
      }
    };

    const timer = setTimeout(run, 300);
    return () => clearTimeout(timer);
  }, [inputValue, showSuggestions, isPersonSearch, showExternalSearch, value]);

  // Prosopograafia kirje valimisel
  const handleSelectProsopo = (entry: ProsopoIndexEntry) => {
    justSelectedRef.current = true;
    const entity: LinkedEntity = {
      id: entry.id,
      label: entry.label,
      source: 'local',
      entity_type: 'person',
      labels: { et: entry.label },
    };
    onChange(entity);
    // value === null: lisav väli (märksõnad, „Kelle kohta") — tühjenda nagu handleSelect
    setInputValue(value === null ? '' : entry.label);
    setShowSuggestions(false);
  };

  // Isikupaneeli onDone: olemasolev või äsja loodud kirje → LinkedEntity onChange-i
  const handlePersonPanelDone = (p: { id: string; label: string; created: boolean }) => {
    justSelectedRef.current = true;
    onChange({ id: p.id, label: p.label, source: 'local', entity_type: 'person', labels: { et: p.label } });
    setInputValue(value === null ? '' : p.label);
    setPersonPanel(null);
    setShowSuggestions(false);
  };

  const handleSelect = async (result: Suggestion) => {
    if (result.leading) {
      justSelectedRef.current = true;
      onLeadingSelect?.(result.leading, inputValue);
      setShowSuggestions(false);
      return;
    }
    // Person-režiimis avab välise tulemuse klikk isikupaneeli fokuseeritud viitega —
    // paneel on nüüd isiku loomise/valimise tee valijast (PR 3), aga AINULT
    // editor+ jaoks (I1). Contributor'i klikk lingib välise kirje otse, nagu
    // enne PR 1-t — paneel/loomine jääks talle niikuinii 401-ks.
    if (isPersonSearch && canCreatePerson && !result.id.startsWith('local-') && !(result.isLocal && !/^Q\d+$/.test(result.id))) {
      justSelectedRef.current = true;
      let scheme: 'wikidata' | 'gnd' | 'viaf';
      let rawId: string;
      if (result.isGnd || result.id.startsWith('GND:')) {
        scheme = 'gnd';
        rawId = result.id.replace(/^GND:/i, '');
      } else if (result.isViaf || result.id.startsWith('VIAF:')) {
        scheme = 'viaf';
        rawId = result.id.replace(/^VIAF:/i, '');
      } else {
        scheme = 'wikidata';
        rawId = result.id;
      }
      // Kanooniline kuju (ADR 0022) — server normaliseerib iga viite id `candidates()`-is,
      // seega `candidateGroups.ts` grupi `ids[scheme]` on samuti normaliseeritud; toores id
      // ei matchiks focusRef'i kaudu õiget gruppi.
      setPersonPanel({ focusRef: { scheme, id: normalizeExtId(scheme, rawId) } });
      setShowSuggestions(false);
      return;
    }

    justSelectedRef.current = true;
    setIsLoading(true);

    let entity: LinkedEntity;

    if (result.id.startsWith('local-')) {
      entity = { id: null, label: result.label, source: 'manual', labels: { et: result.label } };
    } else if (result.isGnd || result.id.startsWith('GND:')) {
      const label = normalizePersonName(result.label);
      entity = { id: result.id, label, source: 'gnd', labels: { et: label } };
    } else if (result.isViaf || result.id.startsWith('VIAF:')) {
      const label = normalizePersonName(result.label);
      entity = { id: result.id, label, source: 'viaf', labels: { et: label } };
    } else if (result.isLocal && !/^Q\d+$/.test(result.id)) {
      entity = { id: result.id.startsWith('local-') ? null : result.id, label: result.label, source: 'manual', labels: { et: result.label } };
    } else {
      // Wikidata Q-kood — fetch kõik keeled.
      // NB: `et`-i EI seemendata otsingutulemuse labeliga — see on tavaliselt
      // ingliskeelne ja jääks püsivalt ette, sest registri gap-fill täidab
      // ainult TÜHJU keeli. Kuvamisel katab puuduva `et` niikuinii `label`.
      let multilingualLabels: Record<string, string> = result.labels ? { ...result.labels } : {};
      try {
        multilingualLabels = { ...multilingualLabels, ...(await getEntityLabels(result.id)) };
      } catch (e) {
        console.warn("Ei saanud silte Wikidatast", e);
      }
      const baseLang = lang.split('-')[0];
      const bestLabel = multilingualLabels[baseLang] || multilingualLabels.en || result.label;
      entity = { id: result.id, label: bestLabel, source: 'wikidata', labels: multilingualLabels };
    }

    onChange(entity);
    setInputValue(value === null ? '' : entity.label);
    setShowSuggestions(false);
    setIsLoading(false);
  };

  const handleManualEntry = () => {
    if (!inputValue.trim()) { onChange(null); return; }
    const existingId = value && typeof value !== 'string' ? value.id : null;
    const existingSource = value && typeof value !== 'string' ? value.source : null;
    const existingLabels = value && typeof value !== 'string' ? (value.labels || {}) : {};
    const baseLang = lang.split('-')[0];
    onChange({
      id: existingId,
      label: inputValue.trim(),
      source: existingId ? (existingSource || 'manual') : 'manual',
      labels: { ...existingLabels, [baseLang]: inputValue.trim() }
    });
    if (value === null) setInputValue('');
    setShowSuggestions(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (isPersonSearch) {
        setSelectedIndex(prev => Math.min(prev + 1, prosopoResults.length + externalResults.length));
      } else {
        setSelectedIndex(prev => Math.min(prev + 1, mixedProsopo.length + topicSuggestions.length));
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelectedIndex(prev => Math.max(prev - 1, 0));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (isPersonSearch) {
        if (selectedIndex < prosopoResults.length) handleSelectProsopo(prosopoResults[selectedIndex]);
        else if (selectedIndex < prosopoResults.length + externalResults.length) handleSelect(externalResults[selectedIndex - prosopoResults.length]);
        else handleManualEntry();
      } else {
        if (selectedIndex < mixedProsopo.length) handleSelectProsopo(mixedProsopo[selectedIndex]);
        else if (selectedIndex < mixedProsopo.length + topicSuggestions.length) handleSelect(topicSuggestions[selectedIndex - mixedProsopo.length]);
        else handleManualEntry();
      }
    } else if (e.key === 'Escape') {
      setShowSuggestions(false);
    }
  };

  const getIcon = () => {
    switch (type) {
      case 'place': return <MapPin size={16} />;
      case 'person': return <User size={16} />;
      case 'genre': return <BookOpen size={16} />;
      case 'printer': return <Globe size={16} />;
      default: return <Tag size={16} />;
    }
  };

  const isLinked = value && typeof value !== 'string' && value.source !== 'manual';
  const entityId = value && typeof value !== 'string' ? value.id : null;
  const entitySource = value && typeof value !== 'string' ? value.source : undefined;
  const entityUrl = entityId?.startsWith('vutt:P') ? null : getEntityUrl(entityId, entitySource);

  const openExtendedPersonSearch = () => {
    setIsPersonSearch(true);
    setShowExternalSearch(true);
    setSelectedIndex(0);
  };

  const togglePersonSearch = () => {
    setIsPersonSearch(p => !p);
    setShowExternalSearch(false);
    setProsopoResults([]);
    setExternalResults([]);
    setSelectedIndex(0);
  };

  const hasResults = isPersonSearch
    ? (prosopoResults.length > 0 || externalResults.length > 0)
    : (mixedProsopo.length > 0 || topicSuggestions.length > 0);

  // Prosopograafia tulemuse rida — sama nii isikurežiimis kui märksõnaväljal
  const renderProsopoRow = (entry: ProsopoIndexEntry, idx: number) => (
    <div
      key={entry.id}
      className={`w-full px-3 py-2 border-b border-gray-50 flex items-start gap-2 cursor-pointer ${
        idx === selectedIndex ? 'bg-primary-50 ring-1 ring-inset ring-primary-200' : 'bg-indigo-50/40 hover:bg-indigo-100/40'
      }`}
      onMouseDown={() => { justSelectedRef.current = true; }}
      onClick={() => handleSelectProsopo(entry)}
    >
      <User size={12} className="mt-0.5 shrink-0 text-indigo-500" />
      <span className="flex-1 min-w-0">
        <span className="font-medium text-gray-900 text-sm block truncate">
          {entry.label}
          {entry.qualifier && <span className="ml-1.5 font-normal italic text-gray-500">{entry.qualifier}</span>}
          <AlsoKnownAs person={entry} query={inputValue} className="ml-1.5 font-normal text-xs text-gray-500" />
        </span>
        <span className="text-[10px] text-indigo-500/80 italic flex items-center gap-1.5">
          <span>{entry.id}</span>
          {entry.birth_year && <span>*{entry.birth_year}</span>}
          {entry.death_year && <span>†{entry.death_year}</span>}
          {entry.has_wikidata && <span className="text-blue-400">WD</span>}
          {entry.has_gnd && <span className="text-orange-400">GND</span>}
          {/* Teeb järjestuse loetavaks; 0 jäetakse välja (enamik kirjeid). */}
          {entry.work_count > 0 && (
            <span className="text-gray-500 not-italic">
              {entry.work_count} {t('prosopography.works', { count: entry.work_count })}
            </span>
          )}
        </span>
      </span>
    </div>
  );

  return (
    <div className={`relative ${className}`} ref={containerRef}>
      {label && (
        <label className="block text-xs font-bold text-gray-500 uppercase tracking-wide mb-1 px-1">
          {label}
        </label>
      )}

      <div className="relative">
        <div className={`absolute left-3 top-1/2 -translate-y-1/2 ${isLinked ? 'text-green-500' : 'text-gray-400'}`}>
          {isLoading ? <Loader2 size={16} className="animate-spin" /> : getIcon()}
        </div>

        <input
          ref={inputRef}
          type="text"
          value={inputValue}
          onChange={(e) => { setInputValue(e.target.value); setShowSuggestions(true); setShowExternalSearch(false); }}
          onFocus={() => { justSelectedRef.current = false; setShowSuggestions(true); }}
          onBlur={() => {
            if (justSelectedRef.current) { justSelectedRef.current = false; return; }
            const currentLabel = value ? (typeof value === 'string' ? value : value.label) : '';
            if (inputValue.trim() !== currentLabel) handleManualEntry();
          }}
          onKeyDown={handleKeyDown}
          placeholder={placeholder || `Otsi ${label?.toLowerCase() || 'väärtust'}...`}
          className={`w-full pl-10 ${entityUrl ? 'pr-16' : 'pr-10'} py-2 text-sm border rounded-md outline-none transition-all ${
            isLinked
              ? 'border-green-200 bg-green-50/30 focus:border-green-400 focus:ring-2 focus:ring-green-100'
              : 'border-gray-300 focus:border-primary-500 focus:ring-2 focus:ring-primary-100'
          }`}
        />

        {entityId?.startsWith('vutt:P') ? (
          <Link
            to={`/persons/${entityId}`}
            className="absolute right-9 top-1/2 -translate-y-1/2 text-gray-400 hover:text-primary-600 p-0.5 rounded-full hover:bg-primary-50 transition-colors"
            title={t('entityPicker.viewPersonProfile')}
            onClick={(e) => e.stopPropagation()}
          >
            <IdCard size={14} />
          </Link>
        ) : entityUrl ? (
          <a
            href={entityUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="absolute right-9 top-1/2 -translate-y-1/2 text-gray-400 hover:text-blue-600 p-0.5 rounded-full hover:bg-blue-50 transition-colors"
            title={t('entityPicker.viewInDatabase')}
            onClick={(e) => e.stopPropagation()}
          >
            <ExternalLink size={14} />
          </a>
        ) : null}

        {inputValue && (
          <button
            onClick={() => { setInputValue(''); onChange(null); inputRef.current?.focus(); }}
            className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 p-0.5 rounded-full hover:bg-gray-100"
          >
            <X size={14} />
          </button>
        )}
      </div>

      {showSuggestions && (inputValue.length >= 2 || hasResults) && (
        <div className="absolute z-50 w-full mt-1 bg-white border border-gray-200 rounded-lg shadow-xl overflow-hidden max-h-80 flex flex-col">

          {/* Person-toggle */}
          {isTagField && isPersonSearch && (
            <div
              className="flex items-center gap-2 px-3 py-1.5 bg-gray-50 border-b border-gray-100"
              onMouseDown={(e) => { e.preventDefault(); justSelectedRef.current = true; }}
            >
              <User size={11} className="text-blue-600" />
              <span className="text-[11px] font-medium text-blue-700">{t('entityPicker.extendedPersonSearchActive')}</span>
              <button type="button" onClick={togglePersonSearch} className="ml-auto text-[11px] text-gray-500 hover:text-gray-800">
                {t('entityPicker.backToKeywordSearch')}
              </button>
            </div>
          )}
          {showPersonToggle && !isTagField && (
            <div
              className="flex items-center gap-2 px-3 py-1.5 bg-gray-50 border-b border-gray-100"
              onMouseDown={(e) => { e.preventDefault(); justSelectedRef.current = true; }}
            >
              <label className="flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={isPersonSearch}
                  onChange={togglePersonSearch}
                  className="w-3 h-3 rounded accent-blue-600"
                />
                <User size={11} className={isPersonSearch ? 'text-blue-600' : 'text-gray-400'} />
                <span className={`text-[11px] font-medium ${isPersonSearch ? 'text-blue-700' : 'text-gray-500'}`}>
                  {lang === 'en' ? 'Person' : 'Isik'}
                </span>
              </label>
              {isPersonSearch && (
                <span className="text-[10px] text-blue-500 italic">
                  {lang === 'en' ? 'searching persons register' : 'otsib isikute registrist'}
                </span>
              )}
            </div>
          )}

          <div className="overflow-y-auto flex-1">
            {isPersonSearch ? (
              <>
                {/* Prosopograafia tulemused */}
                {prosopoResults.map(renderProsopoRow)}

                {/* Wikidata sekundaarne otsing */}
                {!showExternalSearch ? (
                  <button
                    onMouseDown={() => { justSelectedRef.current = true; }}
                    onClick={() => setShowExternalSearch(true)}
                    className="w-full px-4 py-2.5 text-left flex items-center gap-2 text-gray-500 hover:bg-gray-50 border-b border-gray-100 text-xs"
                  >
                    <Globe size={12} className="text-blue-400 shrink-0" />
                    <span>{lang === 'en' ? 'Search Wikidata / GND / VIAF...' : 'Otsi Wikidatast / GND / VIAF...'}</span>
                  </button>
                ) : (
                  <>
                    {isExternalLoading && (
                      <div className="px-4 py-2 flex items-center gap-2 text-xs text-gray-400">
                        <Loader2 size={11} className="animate-spin shrink-0" />
                        {/* Välisallikad (eriti GND) vastavad vahel sekundeid — ütle, et ootamine on normaalne. */}
                        {lang === 'en'
                          ? 'Searching Wikidata, GND and VIAF… this can take a few seconds.'
                          : 'Otsib Wikidatast, GND-st ja VIAF-ist… võib võtta mõne sekundi.'}
                      </div>
                    )}
                    {externalResults.map((result, idx) => {
                      const isGnd = result.isGnd || result.id.startsWith('GND:');
                      const isViaf = result.isViaf || result.id.startsWith('VIAF:');
                      const rowUrl = getResultUrl(result);
                      const absIdx = prosopoResults.length + idx;
                      return (
                        <div
                          key={result.id}
                          className={`w-full px-3 py-2 border-b border-gray-50 flex items-start gap-2 group cursor-pointer ${
                            absIdx === selectedIndex ? 'bg-primary-50 ring-1 ring-inset ring-primary-200' : 'hover:bg-gray-50'
                          }`}
                          onMouseDown={() => { justSelectedRef.current = true; }}
                          onClick={() => handleSelect(result)}
                        >
                          <span className="mt-0.5 shrink-0">
                            {isGnd && <BookMarked size={12} className="text-orange-600" />}
                            {isViaf && <Library size={12} className="text-purple-600" />}
                            {!isGnd && !isViaf && <Globe size={12} className="text-blue-400" />}
                          </span>
                          <span className="flex-1 min-w-0">
                            <span className="font-medium text-gray-900 text-sm block truncate">{result.label}</span>
                            {result.description && (
                              <span className={`text-xs block truncate ${isGnd ? 'text-orange-500/80' : isViaf ? 'text-purple-500/80' : 'text-gray-500'}`}>
                                {result.description}
                              </span>
                            )}
                          </span>
                          {rowUrl && (
                            <a href={rowUrl} target="_blank" rel="noopener noreferrer" tabIndex={-1}
                              onClick={e => e.stopPropagation()}
                              onMouseDown={e => { justSelectedRef.current = true; e.preventDefault(); e.stopPropagation(); }}
                              className="shrink-0 mt-0.5 p-1 rounded text-gray-300 hover:text-blue-600 hover:bg-blue-50 transition-colors opacity-0 group-hover:opacity-100">
                              <ExternalLink size={12} />
                            </a>
                          )}
                        </div>
                      );
                    })}
                  </>
                )}

                {/* Lisa isik — avab isikupaneeli samal lehel (PR 3, task 6); editor+ (I1) */}
                {canCreatePerson && (
                  <button
                    type="button"
                    onMouseDown={() => { justSelectedRef.current = true; }}
                    onClick={() => setPersonPanel({})}
                    className="w-full px-4 py-2.5 flex items-center gap-2 text-gray-500 hover:bg-green-50 hover:text-green-700 text-xs transition-colors border-b border-gray-100"
                  >
                    <UserPlus size={12} className="text-green-500 shrink-0" />
                    <span>{t('prosopography.panel.openButton')}</span>
                  </button>
                )}

                {/* Käsitsi sisestus */}
                <button
                  onMouseDown={() => { justSelectedRef.current = true; }}
                  onClick={handleManualEntry}
                  className={`w-full text-left px-4 py-3 hover:bg-gray-50 flex items-center gap-2 text-gray-600 italic ${
                    selectedIndex === prosopoResults.length + externalResults.length ? 'bg-primary-50 ring-1 ring-inset ring-primary-200' : ''
                  }`}
                >
                  <Tag size={14} className="opacity-50" />
                  <span className="text-xs">
                    {lang === 'en' ? `Use manual entry: "${inputValue}"` : `Kasuta käsitsi sisestust: "${inputValue}"`}
                  </span>
                </button>
              </>
            ) : (
              <>
                {/* Tavaline režiim; märksõnaväljal VUTT-i isikud eespool */}
                {mixedProsopo.map(renderProsopoRow)}
                {topicSuggestions.map((result, sIdx) => {
                  const idx = mixedProsopo.length + sIdx;
                  const isLocal = result.isLocal;
                  const isRegister = result.isRegister;
                  const isGnd = result.isGnd || result.id.startsWith('GND:');
                  const isViaf = result.isViaf || result.id.startsWith('VIAF:');
                  const rowUrl = getResultUrl(result);
                  const isAlreadyAdded = result.isAlreadyAdded;

                  return (
                    <div
                      key={result.id}
                      className={`w-full px-3 py-2 border-b border-gray-50 flex items-start gap-2 group cursor-pointer ${
                        idx === selectedIndex ? 'bg-primary-50 ring-1 ring-inset ring-primary-200' :
                        isAlreadyAdded ? 'bg-blue-50/60 hover:bg-blue-100/60' :
                        isRegister || result.leading ? 'bg-teal-50/60 hover:bg-teal-100/60' :
                        isLocal ? 'bg-amber-50/60 hover:bg-amber-100/60' :
                        'hover:bg-gray-50'
                      }`}
                      onMouseDown={() => { justSelectedRef.current = true; }}
                      onClick={() => handleSelect(result)}
                    >
                      <span className="mt-0.5 shrink-0">
                        {isAlreadyAdded && <Tag size={12} className="text-blue-500" />}
                        {!isAlreadyAdded && isRegister && <Users size={12} className="text-teal-600" />}
                        {result.leading && <Landmark size={12} className="text-teal-600" />}
                        {!isAlreadyAdded && isLocal && !isRegister && !result.leading && <Database size={12} className="text-amber-600" />}
                        {isGnd && <BookMarked size={12} className="text-orange-600" />}
                        {isViaf && <Library size={12} className="text-purple-600" />}
                        {!isLocal && !isGnd && !isViaf && <Globe size={12} className="text-blue-400" />}
                      </span>

                      <span className="flex-1 min-w-0">
                        <span className="font-medium text-gray-900 text-sm block truncate">{result.displayLabel || result.label}</span>
                        {result.description && (
                          <span className={`text-xs block truncate ${
                            isAlreadyAdded ? 'text-blue-600/80 italic' :
                            isRegister || result.leading ? 'text-teal-600/80 italic' :
                            isLocal ? 'text-amber-600/80 italic' :
                            isGnd ? 'text-orange-500/80' :
                            isViaf ? 'text-purple-500/80' :
                            'text-gray-500'
                          }`}>{result.description}</span>
                        )}
                      </span>

                      {rowUrl && (
                        <a
                          href={rowUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          tabIndex={-1}
                          title={lang === 'en' ? 'View in database' : 'Vaata andmebaasis'}
                          onClick={e => e.stopPropagation()}
                          onMouseDown={e => { justSelectedRef.current = true; e.preventDefault(); e.stopPropagation(); }}
                          className="shrink-0 mt-0.5 p-1 rounded text-gray-300 hover:text-blue-600 hover:bg-blue-50 transition-colors opacity-0 group-hover:opacity-100"
                        >
                          <ExternalLink size={12} />
                        </a>
                      )}
                    </div>
                  );
                })}

                {/* Märksõnaväljal: laiendatud isikuotsing ja uue isiku lisamine */}
                {isTagField && (
                  <button
                    type="button"
                    onMouseDown={() => { justSelectedRef.current = true; }}
                    onClick={openExtendedPersonSearch}
                    className="w-full px-4 py-2.5 text-left flex items-center gap-2 text-gray-500 hover:bg-gray-50 border-b border-gray-100 text-xs"
                  >
                    <Users size={12} className="text-indigo-400 shrink-0" />
                    <span>{t('entityPicker.extendedPersonSearch')}</span>
                  </button>
                )}
                {isTagField && canCreatePerson && (
                  <button
                    type="button"
                    onMouseDown={() => { justSelectedRef.current = true; }}
                    onClick={() => setPersonPanel({})}
                    className="w-full px-4 py-2.5 flex items-center gap-2 text-gray-500 hover:bg-green-50 hover:text-green-700 text-xs transition-colors border-b border-gray-100"
                  >
                    <UserPlus size={12} className="text-green-500 shrink-0" />
                    <span>{t('prosopography.panel.openButton')}</span>
                  </button>
                )}

                {/* Käsitsi sisestus */}
                <button
                  onMouseDown={() => { justSelectedRef.current = true; }}
                  onClick={handleManualEntry}
                  className={`w-full text-left px-4 py-3 hover:bg-gray-50 flex items-center gap-2 text-gray-600 italic ${
                    selectedIndex === mixedProsopo.length + topicSuggestions.length ? 'bg-primary-50 ring-1 ring-inset ring-primary-200' : ''
                  }`}
                >
                  <Tag size={14} className="opacity-50" />
                  <span className="text-xs">
                    {value && typeof value !== 'string' && value.id
                      ? (lang === 'en' ? `Update name to "${inputValue}" (keep ${value.id})` : `Muuda nimeks "${inputValue}" (säilita ${value.id})`)
                      : (lang === 'en' ? `Use manual entry: "${inputValue}"` : `Kasuta käsitsi sisestust: "${inputValue}"`)}
                  </span>
                </button>
              </>
            )}
          </div>

          <div className="bg-gray-50 px-3 py-1.5 border-t border-gray-100 flex justify-between items-center shrink-0">
            <span className="text-[10px] text-gray-400 font-medium uppercase tracking-wider flex items-center gap-2">
              {isPersonSearch ? (
                <>
                  <span className="flex items-center gap-1"><User size={10} className="text-indigo-400" /> {t('entityPicker.prosopographySource')}</span>
                  {showExternalSearch && <>
                    <span className="flex items-center gap-1"><Globe size={10} /> Wikidata</span>
                    <span className="flex items-center gap-1"><BookMarked size={10} className="text-orange-500" /> GND</span>
                    <span className="flex items-center gap-1"><Library size={10} className="text-purple-500" /> VIAF</span>
                  </>}
                </>
              ) : (
                <>
                  {mixedPersonSearch && <span className="flex items-center gap-1"><User size={10} className="text-indigo-400" /> {t('entityPicker.prosopographySource')}</span>}
                  <span className="flex items-center gap-1"><Globe size={10} /> Wikidata</span>
                  {(type === 'person' || type === 'printer') && <>
                    <span className="flex items-center gap-1"><BookMarked size={10} className="text-orange-500" /> GND</span>
                    <span className="flex items-center gap-1"><Library size={10} className="text-purple-500" /> VIAF</span>
                  </>}
                </>
              )}
            </span>
            {(isLoading || isExternalLoading) && <Loader2 size={10} className="animate-spin text-gray-400" />}
          </div>
        </div>
      )}
      {personPanel && canCreatePerson && token && createPortal(
        <PersonAddPanel
          initialQuery={inputValue}
          token={token}
          lang={panelLang}
          context={personContext}
          focusRef={personPanel.focusRef}
          onDone={handlePersonPanelDone}
          onClose={() => { setPersonPanel(null); setShowSuggestions(false); }}
        />,
        document.body
      )}
    </div>
  );
};

export default EntityPicker;
