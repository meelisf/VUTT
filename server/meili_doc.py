"""
Puhas _metadata.json → Meilisearch dokumendi kaardistusloogika (side-effect-vaba).

See moodul sisaldab AINULT puhast kaardistamist (teksti puhastus, aliase arvutus,
dokumendi ehitamine) — ilma Meili-kliendi, ThreadPoolExecutori, git_opsi või
Muud raske sõltuvuseta. Sõltub ainult stdlibist (re, os) + server.utils +
server.marginalia_normalize.

Eesmärk (issue #23): ühine moodul, mida impordivad MÕLEMAD indekseerimisteega:
  - server/meilisearch_ops.py (live-tee) — otse-import (sama pakett);
  - scripts/1-1_consolidate_data.py (seed/reseed-tee) — fake-package muster
    (juba kasutusel `from server.utils import ...` jaoks).

Nii ei saa kaks teed enam vaikselt lahku minna (varem olid split_marginalia,
clean_text_for_search jms dubleeritud). Divergeerumine on nüüd konstruktsiooni
järgi võimatu.

Väljanimede ORTOGRAAFIA: Meilisearch kasutab vanemat 'y'-ortograafiat
(lehekylje_tekst, teose_lehekylgede_arv jne). Neid EI TOHI ümber nimetada —
otsingufiltrid eeldavad neid (vt issue #16, CLAUDE.md).
"""
from .work_dating import index_dating, dating_updates
from .collection_tree import is_work_public_in
import os
import re
import json

from .utils import (
    get_label, get_id, get_all_labels, get_all_ids, get_primary_labels,
    get_labels_by_lang, sanitize_id, parse_year_range, normalize_genre,
)
from .marginalia_normalize import normalize_marginalia_tags
from .work_exemplars import convolute_keys, derive_archive_refs
from .table_markup import linearize_tables
from .vutt_tags import page_mark_entries, remove_page_marks

# Pealkirja lisaväljad (ADR 0064) — tõlge(d) ja transkribeeritud originaal.
# Uus keel = uus väli siia; ta jõuab metaandmete valge nimekirja
# (`metadata_ops`) ja dokumenti automaatselt, aga otsingusse alles siis, kui ta
# on ka `SEARCHABLE_ATTRIBUTES`-is JA dashboardi `attributesToSearchOn`-is.
TITLE_TEXT_FIELDS = ("title_en", "title_original")


# =========================================================
# TEKSTI PUHASTUS (otsinguindeksi jaoks)
# =========================================================

# <m>...</m> marginaalia plokkide regex. [\s\S]*? → mitmerealune, mitteahne.
M_CONTENT_RE = re.compile(r'<m>([\s\S]*?)</m>')


def split_marginalia(text):
    """Eraldab marginaalia plokid põhitekstist enne indekseerimist.

    Tagastab (põhitekst ilma <m>-plokkideta, marginaaliate sisu reavahetustega liidetult).
    Põhiteksti fraasid jätkuvad üle eemaldatud ploki koha — clean_text_for_search
    liidab poolitused ja kollapsib tühikud ka mitme järjestikuse reavahetuse korral.
    """
    if not text:
        return "", ""
    # Normaliseeri ristuvad/mässitud <m>-tägid (<i><m>X</i></m> → <m><i>X</i></m>)
    # enne eraldamist — muidu jääks orv inline-täg põhiteksti / marginaaliasse.
    text = normalize_marginalia_tags(text)
    notes = M_CONTENT_RE.findall(text)
    # Tühik (mitte tühi string) väldib inline <m> korral ümbritsevate sõnade kokkuliimimist
    # (nt "foo<m>note</m>bar" → "foo bar", mitte "foobar")
    main = M_CONTENT_RE.sub(' ', text)
    return main, "\n".join(notes)


def normalize_eszett(text):
    """Asendab ß → ss otsinguväljadel (#228).

    Meilisearch voldib täpitähed ise (`Königsberg` == `Konigsberg`), aga ß-i mitte,
    sest Unicode NFKD ei lagunda seda. Kirjaveataluvus ei kata auku: `daß` on 4 märki,
    mille puhul Meili lubab null kirjaviga — korpuses on `daß` 12 386 korda, aga
    „dass" otsimine leiaks neist murdosa.

    Kehtib ka ladina materjalis, kus ß on pikk-s + s ligatuur (`auspicatißimos`).
    Sama teisendus PEAB käima ka päringule (`normalizeSearchQuery`
    `src/services/searchService.ts`-s) — ainult ühe poole normaliseerimine
    tähendaks, et `Schluß` otsimine ei leiaks enam midagi.

    NB: rakendub AINULT otsinguväljadele. `text_content` (toores redaktoritekst,
    mida töölaud loeb) jääb puutumata.
    """
    if not text:
        return ""
    return text.replace("ß", "ss").replace("ẞ", "SS")


def _normalize_comment_texts(comments):
    """ß → ss kommentaaride tekstis (#228), ülejäänud väljad ja algne objekt puutumata."""
    out = []
    for c in comments or []:
        if isinstance(c, dict) and c.get("text"):
            out.append({**c, "text": normalize_eszett(c["text"])})
        else:
            out.append(c)
    return out


# Ajutised märgid `keep_ann`-režiimile. Eraala (U+E000…) ei esine korpuse
# tekstis ega ole tühikuklassi liige — nii elab ankur puhastuse üle ja
# taastub `_restore_ann_tags`-is täpselt endisel kujul.
_ANN_OPEN = '\ue000'
_ANN_CLOSE = '\ue001'
_ANN_END = '\ue002'


def _restore_ann_tags(text):
    """Eraala-sentinelid tagasi `<annN>` / `</annN>` kujule."""
    text = re.sub(_ANN_OPEN + r'(\d+)' + _ANN_END, r'<ann\1>', text)
    return re.sub(_ANN_CLOSE + r'(\d+)' + _ANN_END, r'</ann\1>', text)


def clean_text_for_search(text, keep_ann=False):
    """Puhastab teksti otsinguindeksi jaoks, eemaldades vormindusmärgid ja liites poolitused.

    Toetab mõlemat märgendusformaati:
    - Uus XML: <i>, <b>, <f>, <m>, <hi>, <add>, <fn>n</fn>, <pb/>; lehe tähistus
      <fw>/<sig>/<catch>/<rh> eemaldatakse koos sisuga (ADR 0070)
    - Vana pseudo-markdown: *italic*, **bold*, ~cs~, [[m:text]], --lk--, [^n]

    `keep_ann=True` jätab `<annN>…</annN>` ankrud alles — kõik ÜLEJÄÄNUD
    märgendus kaob ikka. Nii saab `lehekylje_tekst_ann`, mille peal agent
    näeb, MILLISE kohta toimetaja märkuse tegi (ADR 0041). Vaikeväärtus on
    `False`: `lehekylje_tekst` on otsinguväli ja peab jääma märgenditest
    puhtaks.
    """
    if not text:
        return ""

    # 0. Lehe tähistus (ADR 0070): kehtivad paarid KOOS sisuga välja ENNE tägieemaldust ja
    # poolituste liitmist; asendus = tühi string (`dem⸗` ⏎ `<sig>B</sig>` ⏎ `Wort` → `demWort`).
    # Tabel ja looksulud (ADR 0096) lamendatakse samas, tabeli poolitus liidetakse veeru kaupa.
    text = linearize_tables(remove_page_marks(text))

    # 1. Uus XML märgendus — eemalda kõik VUTT tägid
    # <fn>n</fn> ja <pb/> asendame tühikuga, ülejäänud tägid eemaldame
    text = re.sub(r'<fn>\d+</fn>', ' ', text)  # joonealuse viite marker
    text = re.sub(r'<pb/>', ' ', text)           # leheküljevahetus
    if keep_ann:
        # Ankur peab elama üle nii üldise tägi-eemaldaja (samm 1) kui ka
        # poolituste liitmise (3) ja ws-kollapsi (4). Peidame ta ajutiselt
        # Unicode'i eraalasse: need märgid ei esine korpuse tekstis, ei ole
        # tühikuklassi liikmed ega satu ühegi allpoolse mustri alla.
        text = re.sub(r'<ann(\d+)>', _ANN_OPEN + r'\1' + _ANN_END, text)
        text = re.sub(r'</ann(\d+)>', _ANN_CLOSE + r'\1' + _ANN_END, text)
    text = re.sub(r'</?[a-z]+\d*>', '', text)    # avamis/sulgemistägid (<i>, </i>, <f>, <ann1>, </ann1> jne)

    # 2. Vana pseudo-markdown (legacy, kui faile pole veel migreeritud)
    text = text.replace('*', ' ')               # bold/italic tärnid
    text = text.replace('~', ' ')               # koodivahetus
    text = text.replace('[[m:', ' ').replace(']]', ' ')  # ääremärkus
    text = text.replace('--lk--', ' ')          # leheküljevahetus
    text = re.sub(r'\[\^\d+\]', ' ', text)      # joonealuse viite marker

    # 3. Käitle reavahetuse poolituskriipse PÄRAST tägide eemaldamist
    # (nt "<i>Sueco¬</i>\n<i>rum" -> pärast tägide eemaldust "Sueco¬\nrum" -> "Suecorum")
    text = re.sub(r'[-⸗¬]\s*\n\s*', '', text)

    # 4. Eemalda üleliigsed tühikud
    text = re.sub(r'\s+', ' ', text).strip()

    # 5. ß → ss (#228). Käib PÄRAST poolituste liitmist, et „gro⸗\nße" liidetaks
    # enne normaliseerimist üheks sõnaks.
    text = normalize_eszett(text)

    # 6. Ankrud sentinelitest tagasi. Viimane samm: enne seda ei tohi `<`
    # tekstis olla, muidu satuks ankur ise tägi-eemaldaja alla.
    return _restore_ann_tags(text) if keep_ann else text


def _clean_search_text(page_text):
    """Eraldab marginaalia ja puhastab mõlemad osad otsinguindeksi jaoks.

    Võtab toore lehekülje teksti (raw editoritekst) ja tagastab tuple
    (põhitekst_puhastatud, marginaalia_puhastatud), kus:
    - põhitekst = marginaalia `<m>`-plokidest vabastatud ja vormindusmärkidest
      puhastatud (poolitused liidetud, ws kollapseeritud) — otsinguks `lehekylje_tekst`;
    - marginaalia = `<m>`-plokkide sisu samuti puhastatud — otsinguks `marginaalia_tekst`.

    Kombineerib `split_marginalia` (eraldab plokid, sh ristuvad tägiga) ja
    `clean_text_for_search` (eemaldab XML/markdown märgid, liidab poolitused).
    """
    main_text, marginalia_text = split_marginalia(page_text)
    return clean_text_for_search(main_text), clean_text_for_search(marginalia_text)


def build_annotated_search_text(page_text, text_annotations):
    """Põhitekst, mille `<annN>` ankrud on ALLES — või `None` (ADR 0041).

    Tagastab `None`, kui lehel ei ole ühtki kirjega seotud ankrut. Väli on
    seetõttu TINGIMUSLIK: korpuses on annotatsioone 171 lehel ~20 000-st, ja
    tingimusteta väli tähendaks teise täisteksti koopiat igas dokumendis.

    Kirjeta ankur (`<ann7>` ilma `text_annotations` kirjeta) EEMALDATAKSE:
    mudelile näidatud märgend, mille kohta märkust ei ole, on seletamatu müra.
    Andmed ise parandab `scripts/reconcile_annotations.py`.
    """
    ids = {
        a["id"] for a in (text_annotations or [])
        if isinstance(a, dict) and isinstance(a.get("id"), int)
    } if isinstance(text_annotations, list) else set()
    if not ids:
        return None

    main_text, _ = split_marginalia(page_text)
    annotated = clean_text_for_search(main_text, keep_ann=True)
    orvud = {
        int(m.group(1)) for m in re.finditer(r"</?ann(\d+)>", annotated)
    } - ids
    if orvud:
        annotated = re.sub(
            r"</?ann(\d+)>",
            lambda m: "" if int(m.group(1)) in orvud else m.group(0),
            annotated,
        )
    return annotated if re.search(r"<ann\d+>", annotated) else None




def page_sequence(json_path):
    """Lehe `sequence` (juur või `meta_content`); `None`, kui puudub või fail on loetamatu."""
    try:
        with open(json_path, 'r', encoding='utf-8') as fj:
            d = json.load(fj)
    except (OSError, ValueError):
        return None
    s = d.get('sequence')
    if s is None:
        s = (d.get('meta_content') or {}).get('sequence')
    try:
        return int(s) if s is not None else None
    except (TypeError, ValueError):
        return None


def enumerate_page_images(doc_path):
    """Teose pildifailid lehejärjekorras — ÜKS reegel kõigile (N19-07).

    Kasutavad indekseerija, seed, `work_parts`, `work_exemplars`, bot-prerender,
    teose haldus (`admin_page_ops.get_sorted_images`) ja git-ajalugu. Varem oli
    haldusel ja ajalool oma varureegel (tähestikuline positsioon × 100) ning
    osalise `sequence`-iga teosel lahknesid lehenumbrid.

    `sequence`-ita leht läheb LÕPPU (failinime järgi) — seed/live pariteet,
    `tests/test_meili_seed_live_parity.py`. Tootmises osalise `sequence`-iga
    teoseid 2026-11-19 seisuga ei ole (1514-st 0). Jätab välja `_thumb_` failid.
    """
    return [f for _, f in page_order_keys(doc_path)]


def page_order_key(doc_path, img_name) -> tuple:
    """Ühe lehe sortimisvõti `(sequence, failinimi)`; `sequence`-ita leht → `inf` (lõppu)."""
    s = page_sequence(os.path.join(doc_path, os.path.splitext(img_name)[0] + '.json'))
    return (s if s is not None else float('inf'), img_name)


def page_order_keys(doc_path) -> list:
    """`enumerate_page_images`-i sortimisvõtmed järjekorras: `[(sequence, failinimi), …]`.

    Pakk-toiming, mis muudab lehti ükshaaval (teose halduse poolitus, N19-12), hoiab
    seda loendit mälus ja sisestab uued lehed `bisect`-iga — sama reegel ilma iga
    sammu järel kõiki lehe-JSON-e uuesti lugemata.
    """
    all_imgs = [f for f in os.listdir(doc_path)
                if f.lower().endswith(('.jpg', '.jpeg', '.png')) and not f.startswith('_thumb_')]
    return sorted(page_order_key(doc_path, f) for f in all_imgs)

def build_text_annotations_text(text_annotations):
    """Koostab otsitava teksti text_annotations kommentaaridest.

    Tagastab None kui annotatsioonid puuduvad (väli jäetakse dokumendist välja).
    """
    if not text_annotations:
        return None
    parts = [
        a["comment"]
        for a in text_annotations
        if isinstance(a, dict) and a.get("comment")
    ]
    return " ".join(parts) if parts else None


# =========================================================
# ISIKUTE ALIASED JA NORMALISEERIMINE
# =========================================================

def _invert_name(name: str):
    """Teisendab 'Perenimi, Eesnimi' → 'Eesnimi Perenimi'. Tagastab None kui komat pole."""
    if ',' in name:
        parts = name.split(',', 1)
        return f"{parts[1].strip()} {parts[0].strip()}"
    return None


def compute_autor_respondens(creators):
    """Tuletab teose 'autor' ja 'respondens' kuvaväljad creators-massiivist.

    Autori prioriteet: auctor > praeses > esimene isik (kui esimene EI OLE
    respondens/gratulator/dedicator/editor/aui). Respondens = esimene respondens-roll.
    Tagastab (autor, respondens) tuple (tühjad stringid kui puuduvad).

    NB: hoia loogika ÜHISENA — seda kutsuvad nii live (meilisearch_ops.sync_work)
    kui seed (1-1_consolidate_data) work_ctx ehitamisel (vt issue #23).
    """
    autor = ''
    respondens = ''
    if not creators:
        return autor, respondens
    praeses = next((c for c in creators if c.get('role') == 'praeses'), None)
    auctor = next((c for c in creators if c.get('role') == 'auctor'), None)
    resp = next((c for c in creators if c.get('role') == 'respondens'), None)
    if auctor:
        autor = auctor.get('name', '')
    elif praeses:
        autor = praeses.get('name', '')
    else:
        first_creator = creators[0]
        if first_creator.get('role') not in ['respondens', 'gratulator', 'dedicator', 'editor', 'aui']:
            autor = first_creator.get('name', '')
    if resp:
        respondens = resp.get('name', '')
    return autor, respondens


def get_creator_aliases(creators, people_data):
    """Leiab isikutele aliased (nimevariandid).
    Lisab igale 'Perenimi, Eesnimi' aliasele ka inverteeritud 'Eesnimi Perenimi' versiooni."""
    aliases = []
    for creator in creators:
        creator_id = creator.get('id')
        if creator_id and people_data.get(creator_id):
            person = people_data[creator_id]
            for alias in person.get('aliases', []):
                aliases.append(alias)
                inverted = _invert_name(alias)
                if inverted:
                    aliases.append(inverted)
    return aliases


def normalize_creator(creator, people_data):
    """Normaliseerib isiku nime ja ID people.json kaudu.

    Tagastab (kanooniline_nimi, eelistatud_id) tuple.
    Eelistab Wikidata Q-koodi teiste ID-de üle.
    """
    cid = creator.get('id')
    name = creator.get('name', '')

    if not cid or not people_data or cid not in people_data:
        return name, cid

    person = people_data[cid]
    canonical_name = person.get('primary_name', name)

    # Eelistatavalt Wikidata Q-kood
    ids = person.get('ids', {})
    wikidata_id = ids.get('wikidata')
    if wikidata_id:
        # Veendu et Q-prefiks on olemas
        best_id = wikidata_id if wikidata_id.startswith('Q') else f'Q{wikidata_id}'
    else:
        best_id = cid

    return canonical_name, best_id


def _compute_work_aliases(creators, publisher, tags, people_data):
    """Arvutab work-level aliased ja authors_text ühe teose jaoks.

    Need väärtused sõltuvad AINULT teose metadatast (creators/publisher/tags +
    people register), mitte konkreetsest lehest — seega arvutatakse üks kord
    enne lehtede tsüklit, mitte igal lehel uuesti (vt issue #16 refaktoor).

    Tagastab (aliases, authors_text, publisher_aliases, tag_aliases):
    - aliases: kõikide creatorite nimevariandid (+ invereedid 'Pere, Ees' → 'Ees Pere');
    - authors_text: creatorite nimed + aliased (otsingu jaoks, nt 'Lorenz' → 'Laurentius');
    - publisher_aliases: trükkali nimevariandid;
    - tag_aliases: isiku-märksõnade nimevariandid (nt 'Ludenius' → 'Luden').
    """
    aliases = get_creator_aliases(creators, people_data)
    authors_text = [c['name'] for c in creators if c.get('name')] + aliases

    # Trükkali aliased (trükkalid on ka mitme nimega)
    publisher_aliases = []
    pub_id = get_id(publisher)
    if pub_id and people_data.get(pub_id):
        for alias in people_data[pub_id].get('aliases', []):
            publisher_aliases.append(alias)
            inverted = _invert_name(alias)
            if inverted:
                publisher_aliases.append(inverted)

    # Märksõna aliased (isiku märksõnade nimevariandid)
    tag_aliases = []
    for tag in tags if isinstance(tags, list) else []:
        tag_id = get_id(tag) if isinstance(tag, dict) else None
        if tag_id and people_data.get(tag_id):
            for alias in people_data[tag_id].get('aliases', []):
                tag_aliases.append(alias)
                inverted = _invert_name(alias)
                if inverted:
                    tag_aliases.append(inverted)

    return aliases, authors_text, publisher_aliases, tag_aliases


def compute_part_persons_text(parts, people_data):
    """Osade isikud teose otsingusse (ADR 0072): nimed + nimevariandid, kordusteta.

    Teose tasemel, mitte lehe kaupa — dashboard otsib teose esimese lehe dokumendist.
    Need EI ole teose isikud: ei lähe `creators`-isse ega `authors_text`-i.
    """
    names = []
    for part in parts if isinstance(parts, list) else []:
        if not isinstance(part, dict):
            continue
        creators = [c for c in part.get('creators') or [] if isinstance(c, dict)]
        names += [c['name'] for c in creators if c.get('name')]
        names += get_creator_aliases(creators, people_data)
    return list(dict.fromkeys(normalize_eszett(n) for n in names if n))


# =========================================================
# KOLLEKTSIOONIDE HIERARHIA
# =========================================================

def get_collection_hierarchy(collections, collection_ids):
    """Tagastab kollektsioonide hierarhia (kõigi kuuluvate kollektsioonide esivanemate union).

    Args:
        collections: Kõigi kollektsioonide dict (state/collections.json)
        collection_ids: Üks kollektsiooni ID (str) või list ID-sid

    Returns:
        Kõigi kollektsioonide ja nende esivanemate ID-de list (duplikaadid eemaldatud)
    """
    if not collection_ids or not collections:
        return []

    # Normaliseeri listiks
    if isinstance(collection_ids, str):
        ids = [collection_ids]
    else:
        ids = [c for c in collection_ids if c]

    seen = set()
    result = []

    for cid in ids:
        current = cid
        while current:
            if current not in seen:
                seen.add(current)
                result.append(current)
            col = collections.get(current)
            current = col.get('parent') if col else None

    return result


# =========================================================
# LEHE DOKUMENDI EHITAMINE
# =========================================================

def _build_page_document(work_ctx, page_id, page_num, page_text, page_meta, img_name, txt_path):
    """Ehitab ühe lehekülje Meilisearch dokumendi.

    work_ctx sisaldab teose-tasandi konstantseid väärtusi (konstantsed üle kõikide
    lehtede — ehitatud üks kord enne lehtede tsüklit sync_work_to_meilisearch-is).
    Lehe-spetsiifilised sisendid (page_num/page_text/page_meta/img_name/txt_path)
    eraldi, sest need muutuvad lehe kaupa.

    NB: Meilisearchi väljanimesid (vanem 'y'-ortograafia: lehekylje_tekst,
    teose_lehekylgede_arv jne) EI TOHI ümber nimetada — otsingufiltrid eeldavad
    neid (vt issue #16).
    """
    page_tags_data = page_meta.get('tags', [])
    lehekylje_tekst, marginaalia_tekst = _clean_search_text(page_text)

    dir_name = work_ctx['dir_name']
    dir_path = work_ctx['dir_path']
    labels_store = work_ctx['labels_store']
    people_data = work_ctx['people_data']
    creators = work_ctx['creators']
    tags = work_ctx['tags']

    # Normaliseeri tühi location/publisher → None (mitte '').
    # _metadata.json-is võib location/publisher olla tühi string '' — seed-tee
    # get_work_metadata teisendab selle `or`-iga None-iks, live-tee jättis '' alles
    # → *_object väljad lahknesid (issue #23 verifitseerimine leidis 51 teost).
    # Ühtlustame ÜHES kohas → mõlemad teed annavad None. Flat väljad (get_label jms)
    # ei muutu, sest get_label('') == get_label(None) == ''.
    location = work_ctx['location'] or None
    publisher = work_ctx['publisher'] or None

    doc = {
        "id": page_id,
        "work_id": work_ctx['work_id'],  # Nanoid (püsiv lühikood)
        "title": normalize_eszett(work_ctx['title']),   # OTSING+KUVA: ß→ss (#228)
        # OTSING+KUVA (ADR 0064): alati olemas, ka tühjana — attributesToSearchOn nõuab
        **{key: normalize_eszett(work_ctx[key]) for key in TITLE_TEXT_FIELDS},
        "title_devised": work_ctx['title_devised'],
        "autor": work_ctx['autor'],      # Filtreerimiseks (jääb)
        "respondens": work_ctx['respondens'],  # Filtreerimiseks (jääb)
        "aasta": work_ctx['year'],       # Filtreerimiseks ja sortimiseks (jääb)
        "year": work_ctx['year'],
        "year_display": work_ctx['year_display'],
        "year_start": work_ctx['year_start'],  # Filtreerimiseks (vahemike kattuvus)
        "year_end": work_ctx['year_end'],
        **{key: work_ctx.get(key) for key in ("dating", "date_start", "date_end", "date_sort")},
        "lehekylje_number": page_num,
        "teose_lehekylgede_arv": work_ctx['teose_lehekylgede_arv'],
        "lehekylje_tekst": lehekylje_tekst,               # OTSING: põhitekst ILMA marginaaliata
        "marginaalia_tekst": marginaalia_tekst,           # OTSING: marginaalia eraldi väljal (alati olemas, ka tühjana — attributesToSearchOn nõuab)
        "text_content": page_text,                             # REDAKTOR: algne tekst koos kõigi märkidega
        "page_marks": page_mark_entries(page_text),            # KUVA (ei otsita): lehe tähistus [{kind,text,seg}], ADR 0070
        "lehekylje_pilt": os.path.join(dir_name, img_name),
        "first_page_image": work_ctx['first_page_image'],      # KUVA: loendivaate pisipilt (#587)
        "originaal_kataloog": dir_name,
        "status": page_meta['status'],
        "page_tags": get_primary_labels(page_tags_data),                          # Eesti label, capitalize_first (teose tags-iga ühtlane)
        "page_tags_et": get_labels_by_lang(page_tags_data, 'et', labels_store), # Eesti label, capitalize_first
        "page_tags_en": get_labels_by_lang(page_tags_data, 'en', labels_store), # Inglise label, capitalize_first
        "page_tags_ids": get_all_ids(page_tags_data),              # Q-koodid (filtreeritav, nagu tags_ids)
        "page_tags_suggest_et": [
            f"{(get_labels_by_lang(t, 'et', labels_store) or [''])[0]}|||{t.get('id') or '' if isinstance(t, dict) else ''}"
            for t in page_tags_data
        ],
        "page_tags_suggest_en": [
            f"{(get_labels_by_lang(t, 'en', labels_store) or [''])[0]}|||{t.get('id') or '' if isinstance(t, dict) else ''}"
            for t in page_tags_data
        ],
        "page_tags_object": page_tags_data,
        "has_annotations": bool(page_tags_data or page_meta['comments'] or page_meta['text_annotations']),
        "comments": _normalize_comment_texts(page_meta['comments']),
        "text_annotations": page_meta['text_annotations'],
        "history": page_meta['history'],
        # Lehestiku asenduse põlvkond (ADR 0089 p 4) — KUVA/REDAKTOR, ei otsita ega filtreerita.
        "content_generation": page_meta.get('content_generation'),
        "last_modified": int(os.path.getmtime(txt_path if os.path.exists(txt_path) else os.path.join(dir_path, img_name)) * 1000),
        "tags": get_primary_labels(tags),
        "tags_et": get_labels_by_lang(tags, 'et', labels_store),
        "tags_en": get_labels_by_lang(tags, 'en', labels_store),
        "tags_object": tags,
        "tags_search": get_all_labels(tags) + work_ctx['tag_aliases'],
        "tags_ids": get_all_ids(tags),
        "notes": normalize_eszett(work_ctx.get('notes')),
        "collections": work_ctx['work_collections'],
        "collections_hierarchy": work_ctx['collections_hierarchy'],
        "is_public": is_work_public_in(work_ctx['work_collections'], work_ctx['collections']),
        "shareable": work_ctx['shareable'],
        "location": get_label(location),
        "location_object": location,
        "location_id": get_id(location),
        "location_search": get_all_labels(location),
        "publisher": get_label(publisher),
        "publisher_object": publisher,
        "publisher_id": get_id(publisher),
        "publisher_search": get_all_labels(publisher) + work_ctx['publisher_aliases'],
        "genre": get_label(work_ctx['genre']),
        "genre_et": get_labels_by_lang(work_ctx['genre'], 'et', labels_store),
        "genre_en": get_labels_by_lang(work_ctx['genre'], 'en', labels_store),
        "genre_object": work_ctx['genre'],
        "genre_search": get_all_labels(work_ctx['genre']),
        "genre_ids": get_all_ids(work_ctx['genre']),
        "type": get_label(work_ctx['work_type']),
        "type_et": get_labels_by_lang(work_ctx['work_type'], 'et', labels_store),
        "type_en": get_labels_by_lang(work_ctx['work_type'], 'en', labels_store),
        "type_object": work_ctx['work_type'],
        "type_ids": get_all_ids(work_ctx['work_type']),
        "languages": work_ctx['languages'],
        "creators": creators,
        "authors_text": [normalize_eszett(a) for a in work_ctx['authors_text']],
        "part_persons_text": work_ctx['part_persons_text'],      # osade isikud, mitte teose isikud (ADR 0072)
        "author_names": list(dict.fromkeys(
            name for c in creators
            if c.get('name') and c.get('role') != 'respondens'
            for name in ([normalize_creator(c, people_data)[0], c['name']] if normalize_creator(c, people_data)[0] != c['name'] else [c['name']])
        )),
        "respondens_names": list(dict.fromkeys(
            name for c in creators
            if c.get('name') and c.get('role') == 'respondens'
            for name in ([normalize_creator(c, people_data)[0], c['name']] if normalize_creator(c, people_data)[0] != c['name'] else [c['name']])
        )),
        "creator_ids": [normalize_creator(c, people_data)[1] for c in creators if c.get('id')]
        # NB: pealkiri, koht, trükkal eemaldatud - kasuta title, location, publisher
    }

    if work_ctx['ester_id']:
        doc['ester_id'] = work_ctx['ester_id']
    if work_ctx['external_url']:
        doc['external_url'] = work_ctx['external_url']

    # Seeria ja relatsioonid (kuvamiseks; frontend loeb hit.series/series_title/relations).
    # .get() — vanad work_ctx-id (nt osatestid) ei pruugi neid sisaldada.
    if work_ctx.get('series'):
        doc['series'] = work_ctx['series']
        doc['series_title'] = normalize_eszett(work_ctx.get('series_title', ''))
    if work_ctx.get('relations'):
        doc['relations'] = work_ctx['relations']
    if work_ctx.get('convolute_count'):
        doc['convolute_count'] = work_ctx['convolute_count']

    if work_ctx['archive_refs']:
        doc['archive_refs'] = work_ctx['archive_refs']
        # Denormaliseeritud otsingutekst: kood + arhiivi täisnimi + viide
        parts = []
        for ref in work_ctx['archive_refs']:
            if not isinstance(ref, dict):
                continue
            archive_id = ref.get('archive_id', '')
            if archive_id:
                parts.append(archive_id)
                archive_name = work_ctx['_archives'].get(archive_id, {}).get('name', '')
                if archive_name:
                    parts.append(archive_name)
            if ref.get('reference'):
                parts.append(ref['reference'])
        if parts:
            doc['archive_refs_text'] = ' '.join(parts)

    text_anns = page_meta.get('text_annotations') or []
    ann_text = build_text_annotations_text(text_anns)
    if ann_text is not None:
        doc['text_annotations_text'] = ann_text

    # Ankrutega otsingutekst. TINGIMUSLIK väli (ADR 0041): ilma kirjeteta ei
    # kirjutata, muidu kannaks iga dokument teise täisteksti koopia.
    annotated = build_annotated_search_text(page_text, text_anns)
    if annotated is not None:
        doc["lehekylje_tekst_ann"] = annotated

    return doc


# =========================================================
# TEOSE METAANDMED + KÕIKIDE LEHTEDE DOKUMENDID
# =========================================================

def get_work_metadata(doc_path, dir_name, collections):
    """Loeb teose V2 metaandmed _metadata.json-ist. Tagastab (teose_id, dict).

    AINULT V2 formaat (ingliskeelsed väljad: title, year, location, publisher,
    creators[], tags). V1 fallback (pealkiri/aasta/koht/trükkal/teose_tags/autor/
    respondens) on eemaldatud — kõik andmed on migreeritud (issue #23
    verifitseerimine 2026-06-24: 0 V1-teost serveris).

    NB: kui _metadata.json puudub või on tühi, ei genereerita siin default-metadata-t
    (nanoid + pealkiri nimest). Varasem live-tee tegi seda (`generate_default_metadata`),
    aga seda kaitset hoiavad nüüd teised teed, mis LUOVAD teose enne sünkroonimist:
    `metadata_watcher_loop` (jälgib piltidega kaustu) ja `import_as_work` (upload).
    Seega sync-i jõudmisel on _metadata.json alati olemas koos nanoid'iga. Puuduva faili
    korral tagastatakse id=None (work_id fallback'ub slugile) — pariteet säilib, sest
    mõlemad teed kasutavad sama get_work_metadata-t.

    Vaikeväärtused ja avaldised peegeldavad live-tee inline-lugemist
    (vt eelnev sync_work_to_meilisearch), et mõlemad teed loeksid identselt.
    """
    metadata_json_path = os.path.join(doc_path, '_metadata.json')
    teose_id = sanitize_id(dir_name)
    result = {
        'id': None,
        'slug': teose_id,
        'type': None,
        'genre': None,
        'collections': [],
        'collections_hierarchy': [],
        'title': 'Pealkiri puudub',
        **{key: '' for key in TITLE_TEXT_FIELDS},
        'title_devised': False,
        'year': 0,
        'year_display': None,
        'year_start': 0,
        'year_end': 0,
        'date_start': 0,
        'date_end': 0,
        'date_sort': 0,
        'dating': None,
        'location': None,
        'publisher': None,
        'creators': [],
        'tags': [],
        'notes': None,
        'languages': [],
        'ester_id': None,
        'external_url': None,
        'archive_refs': [],
        'convolute_count': 0,
        'shareable': False,
        'parts': [],
    }

    if not os.path.exists(metadata_json_path):
        print(f"⚠️  Puudub _metadata.json: {dir_name}")
        return teose_id, result

    try:
        with open(metadata_json_path, 'r', encoding='utf-8') as f:
            meta = json.load(f)
    except json.JSONDecodeError as e:
        print(f"!!! SÜNTAKSI VIGA: {metadata_json_path} (rida {e.lineno})")
        return teose_id, result
    except Exception as e:
        print(f"Viga _metadata.json lugemisel {metadata_json_path}: {e}")
        return teose_id, result

    meta = dating_updates(meta)
    result['id'] = meta.get('id')
    result['slug'] = meta.get('slug', teose_id)
    teose_id = result['slug']  # Kasuta slug'i teose ID-na (fallback nanoidile)

    result['type'] = meta.get('type')
    result['genre'] = meta.get('genre')
    result['collections'] = meta.get('collections', [])
    if result['collections']:
        result['collections_hierarchy'] = get_collection_hierarchy(collections, result['collections'])

    result['title'] = meta.get('title', 'Pealkiri puudub')
    for key in TITLE_TEXT_FIELDS:
        result[key] = meta.get(key) or ''
    result['title_devised'] = meta.get('title_devised') is True
    year = meta.get('year', 0)
    result['year_display'] = meta.get('year_display') or None
    _yr = parse_year_range(year, result['year_display'])
    # Kui year puudub aga year_display annab vahemiku (nt "ca. 1750"), kasuta keskpaika.
    if not year and _yr:
        year = (_yr[0] + _yr[1]) // 2
    result['year'] = year
    result['year_start'] = _yr[0] if _yr else 0
    result['year_end'] = _yr[1] if _yr else 0
    result.update(index_dating(meta, _yr))

    result['location'] = meta.get('location')
    result['publisher'] = meta.get('publisher')
    result['tags'] = meta.get('tags', [])
    result['notes'] = meta.get('notes') or None
    result['creators'] = meta.get('creators', [])
    result['languages'] = meta.get('languages', [])
    result['ester_id'] = meta.get('ester_id')
    result['external_url'] = meta.get('external_url')
    result['archive_refs'] = derive_archive_refs(meta)
    # Mitmes konvoluudis teose eksemplarid on (ADR 0076 p 6) — ainult kuvamiseks:
    # kaart näitab selle järgi „Samas köites" nuppu. Filtreeritav EI ole.
    result['convolute_count'] = len(convolute_keys(meta))
    result['shareable'] = meta.get('shareable', False)
    result['parts'] = meta.get('parts') or []

    if meta.get('series'):
        result['series'] = meta['series']
        result['series_title'] = meta['series'].get('title', '')
    if meta.get('relations'):
        result['relations'] = meta['relations']

    return teose_id, result


def build_work_documents(doc_path, dir_name, collections, people_data, archives, labels_store):
    """Ehitab ühe teose KÕIKIDE lehekülgede Meilisearch dokumendid.

    Tagastab (teose_id, [dokumendid]). See on AINUS dokumendi-ehitamise tee —
    seda kutsuvad MÕLEMAD indekseerimisteed (issue #23):
      - live: server/meilisearch_ops.sync_work_to_meilisearch → _upsert_work_documents;
      - seed: scripts/1-1_consolidate_data.create_meilisearch_data_per_page → JSONL.
    Nii on lahknemine konstruktsiooni järgi võimatu.

    teose_staatus lisatakse hiljem (kutsuja poolt), sest see sõltub kõikide lehtede
    koondstaatusest. Lehe number tuleneb pildi POSITSIOONIST sequence järgi sorteeritud
    nimekirjas (fallback: float('inf') → lõppu, siis tähestik).
    """
    teose_id, doc_metadata = get_work_metadata(doc_path, dir_name, collections)

    jpg_files = enumerate_page_images(doc_path)
    if not jpg_files:
        return teose_id, []

    # Kasuta nanoid't page ID-s (kui olemas), muidu fallback slugile.
    work_id_for_keys = doc_metadata.get('id') or teose_id

    creators = doc_metadata.get('creators', [])
    autor, respondens = compute_autor_respondens(creators)

    # Tags normaliseeritakse (vana string-andmestiku ühtlustus).
    tags = doc_metadata.get('tags', []) or []
    if isinstance(tags, list):
        tags = [normalize_genre(t) for t in tags]

    aliases, authors_text, publisher_aliases, tag_aliases = _compute_work_aliases(
        creators, doc_metadata.get('publisher'), tags, people_data
    )

    series = doc_metadata.get('series')
    work_ctx = {
        'dir_name': dir_name,
        'dir_path': doc_path,
        'work_id': work_id_for_keys,
        'title': doc_metadata.get('title', ''),
        **{key: doc_metadata.get(key) or '' for key in TITLE_TEXT_FIELDS},
        'title_devised': doc_metadata.get('title_devised') is True,
        'autor': autor,
        'respondens': respondens,
        'year': doc_metadata.get('year') or 0,
        'year_display': doc_metadata.get('year_display'),
        'year_start': doc_metadata.get('year_start', 0),
        'year_end': doc_metadata.get('year_end', 0),
        **{key: doc_metadata.get(key) for key in ('dating', 'date_start', 'date_end', 'date_sort')},
        'teose_lehekylgede_arv': len(jpg_files),
        # Esimese lehe pilt igas lehedokumendis: kõigilt lehtedelt otsiv päring
        # (distinct + last_modified:desc) annab teose suvalise lehe, aga
        # loendivaate pisipilt peab olema esimene leht (#587).
        'first_page_image': os.path.join(dir_name, jpg_files[0]),
        'tags': tags,
        'notes': doc_metadata.get('notes'),
        'tag_aliases': tag_aliases,
        'work_collections': doc_metadata.get('collections', []),
        'collections': collections,
        'collections_hierarchy': doc_metadata.get('collections_hierarchy', []),
        'shareable': doc_metadata.get('shareable', False),
        'location': doc_metadata.get('location'),
        'publisher': doc_metadata.get('publisher'),
        'publisher_aliases': publisher_aliases,
        'genre': doc_metadata.get('genre'),
        'work_type': doc_metadata.get('type'),
        'languages': doc_metadata.get('languages', []),
        'creators': creators,
        'authors_text': authors_text,
        'part_persons_text': compute_part_persons_text(doc_metadata.get('parts'), people_data),
        'people_data': people_data,
        'labels_store': labels_store,
        'ester_id': doc_metadata.get('ester_id'),
        'external_url': doc_metadata.get('external_url'),
        'series': series,
        'series_title': doc_metadata.get('series_title', '') if series else '',
        'relations': doc_metadata.get('relations'),
        'archive_refs': doc_metadata.get('archive_refs') or [],  # juba tuletatud (get_work_metadata)
        'convolute_count': doc_metadata.get('convolute_count') or 0,
        '_archives': archives,
    }

    pages = []
    for page_index, jpg_filename in enumerate(jpg_files):
        page_num = page_index + 1
        page_id = f"{work_id_for_keys}-{page_num}"
        base_name = os.path.splitext(jpg_filename)[0]

        # Lehe tekst (.txt on autoriteet)
        txt_path = os.path.join(doc_path, base_name + '.txt')
        page_text = ""
        if os.path.exists(txt_path):
            try:
                with open(txt_path, 'r', encoding='utf-8') as f:
                    page_text = f.read()
            except Exception:
                pass

        # Lehe metaandmed (annotatsioonid, staatus)
        json_path = os.path.join(doc_path, base_name + '.json')
        page_meta = {
            'tags': [],
            'comments': [],
            'text_annotations': [],
            'status': 'Toores',
            'history': [],
            'content_generation': None,
        }
        if os.path.exists(json_path):
            try:
                with open(json_path, 'r', encoding='utf-8') as jf:
                    file_json = json.load(jf)
                    source = file_json.get('meta_content', file_json)
                    # tags-fallback: serveril on vana 'tags' väljaga lehti (OCR-artefaktid).
                    page_meta['tags'] = source.get('page_tags', source.get('tags', []))
                    page_meta['comments'] = source.get('comments', [])
                    page_meta['text_annotations'] = source.get('text_annotations', [])
                    page_meta['status'] = source.get('status', 'Toores')
                    page_meta['history'] = source.get('history', [])
                    # Lehe põlvkond (ADR 0089 p 4): redaktor saadab selle /save-ga tagasi.
                    page_meta['content_generation'] = file_json.get('content_generation') or source.get('content_generation')
                    # JSON text_content on fallback ainult kui .txt puudub/tühi.
                    if not page_text and 'text_content' in file_json:
                        page_text = file_json['text_content']
            except Exception as e:
                print(f"Viga JSON lugemisel {json_path}: {e}")

        pages.append(_build_page_document(
            work_ctx, page_id, page_num, page_text, page_meta, jpg_filename, txt_path
        ))

    return teose_id, pages


def _page_stem(page_doc):
    """Lehedokumendi failitüvi (osa `pages` viitab tüvedele, ADR 0057)."""
    return os.path.splitext(os.path.basename(page_doc.get('lehekylje_pilt') or ''))[0]


def build_letter_documents(meta, page_documents, people_data):
    """Teose kirja-osad → `kirjad`-indeksi dokumendid (#526, ADR 0065).

    Tuletatakse SAMA teose juba ehitatud lehedokumentidest: ligipääsuväljad
    (`is_public`, `collections_hierarchy`) ja puhastatud tekst tulevad sealt,
    kust teosed-is — kaks indeksit ei saa neis lahku minna. Leht, mis kuulub
    kahte kirja, läheb mõlemasse (lehe sisest kirjapiiri VUTT ei tea).

    Puuduv väli jäetakse dokumendist välja; otsitavad väljad on alati olemas
    (attributesToSearchOn nõuab). Teose aasta kirja EI dateeri.
    """
    if not page_documents:
        return []
    by_stem = {_page_stem(d): d for d in page_documents}
    first = page_documents[0]
    work_id = first['work_id']

    docs = []
    for part in meta.get('parts') or []:
        if not isinstance(part, dict) or part.get('kind') != 'letter' or not part.get('id'):
            continue
        # Puuduv tüvi (sünk hilineb lehetoimingust) jäetakse vahele, ei visata.
        pages = sorted((by_stem[s] for s in part.get('pages') or [] if s in by_stem),
                       key=lambda d: d['lehekylje_number'])
        if not pages:
            continue

        creators = [c for c in part.get('creators') or [] if isinstance(c, dict)]

        def names(role):
            return [c.get('name') or c.get('id') for c in creators if c.get('role') == role]

        def ids(role):
            return [c['id'] for c in creators if c.get('role') == role and c.get('id')]

        all_names = [c.get('name') or '' for c in creators]
        aliases = get_creator_aliases(creators, people_data)
        place_from = part.get('place') or {}
        place_to = part.get('place_to') or {}

        # Kirja tekst = lehed järjest; `pages[].start` on lehe algus selles tekstis
        # UTF-8 BAITIDES — Meili `_matchesPosition` loeb baite, nii et klient leiab
        # vaste lehe ilma lehtede indeksita (#526). Tühi leht saab järgmise lehe
        # alguse: vaste ei saa temale langeda.
        chunks, page_refs, offset = [], [], 0
        for d in pages:
            page_refs.append({
                'n': d['lehekylje_number'],
                'img': os.path.basename(d.get('lehekylje_pilt') or ''),
                'start': offset + (1 if chunks else 0),
            })
            for t in (d.get('lehekylje_tekst'), d.get('marginaalia_tekst')):
                if t:
                    offset += (1 if chunks else 0) + len(t.encode('utf-8'))
                    chunks.append(t)

        doc = {
            'id': f"{work_id}__{part['id']}",
            'work_id': work_id,
            'part_id': part['id'],
            'is_public': first.get('is_public'),
            'collections_hierarchy': first.get('collections_hierarchy') or [],
            'title': normalize_eszett(part.get('title') or ''),
            'incipit': normalize_eszett(part.get('incipit') or ''),
            'abstract': normalize_eszett(' '.join(
                x for x in (part.get('abstract_et'), part.get('abstract_en')) if x)),
            'authors': names('auctor'),
            'addressees': names('addressee'),
            'names_text': normalize_eszett(' '.join(n for n in all_names + aliases if n)),
            'place_from': place_from.get('label') or '',
            'place_to': place_to.get('label') or '',
            'letter_text': '\n'.join(chunks),
            'pages': page_refs,
            'first_page': pages[0]['lehekylje_number'],
            'page_count': len(pages),
            'work_title': first.get('title') or '',
            'archive_refs_text': first.get('archive_refs_text') or '',
            'needs_review': bool(part.get('needs_review')),
        }
        for key, role in (('author_ids', 'auctor'), ('addressee_ids', 'addressee')):
            found = ids(role)
            if found:
                doc[key] = found
        for key, place in (('place_from_id', place_from), ('place_to_id', place_to)):
            if place.get('id'):
                doc[key] = place['id']
        if part.get('languages'):
            doc['languages'] = part['languages']
        # Regest kuvamiseks originaalkujul; otsitav `abstract` on normaliseeritud ja liidetud.
        for key in ('abstract_et', 'abstract_en'):
            if part.get(key):
                doc[key] = part[key]
        # Ainult kirja enda dateering: year_range=None, teose aasta ei ole varuvariant.
        if part.get('dating'):
            dating = index_dating({'dating': part['dating']}, None)
            if dating['dating']:
                doc.update(dating)
        docs.append(doc)
    return docs
