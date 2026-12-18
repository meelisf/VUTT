"""MCP-tööriistade registreerimine. Hoia õhuke: loogika elab teistes moodulites.

KÕIK tööriistad on @mcp.tool(structured_output=False) — SDK v2 tuletaks muidu
-> str tagastusest ka structured_content'i, mille tugi on klientide vahel
ebaühtlane (Codex CLI, Gemini CLI, Antigravity).

Tööriistade kirjeldused on tahtlikult iseseletavad: mudel, kes VUTT-ist midagi
ei tea, peab kirjeldusest aru saama, mis on work_id ja mida „Toores" tähendab.
"""
import re

from mcp.server.mcpserver import MCPServer

from . import format as fmt
from . import page_text
from . import parts as work_parts_mod
from . import exemplars as exemplars_mod
from . import work_metadata as work_metadata_mod
from . import persons
from . import queries
from .schemas import EnrichmentItem, ExemplarRow, MetadataRow, PageTextEdit, ProposedPerson, WorkPart
from . import work_sets as work_sets_mod
from .client import VuttClient
from .config import load_settings
from .errors import VuttError, VuttNotFound
from .instructions import SERVER_INSTRUCTIONS
from .images import register_image_tools

MAX_PAGE_SPAN = 20

_QKOOD = re.compile(r"^Q\d+$")


def _scope_fields(scope: str) -> list[str]:
    """`scope` → otsinguväljad; vigane nimi tuleb mudelini `VuttError`-ina.

    `VuttError` (ToolError alamtüüp) sellepärast, et alates `mcp` 2.1.0-st
    jõuab mudelini AINULT ToolError-i sõnum — muu asendub tekstiga „Error
    executing tool X" ja agent kaotab juhise lubatud väärtuste kohta.
    """
    try:
        return queries.scope_search_fields(scope)
    except ValueError as e:
        raise VuttError(str(e)) from None


def build_server(client=None, base_url: str | None = None) -> MCPServer:
    """Koostab serveri. `client`/`base_url` on testide jaoks süstitavad."""
    if client is None:
        settings = load_settings()
        client = VuttClient(settings)
        base_url = settings.base_url
    mcp = MCPServer("vutt", instructions=SERVER_INSTRUCTIONS)
    _register_text_tools(mcp, client, base_url)
    register_image_tools(mcp, client, base_url)
    _register_person_tools(mcp, client, base_url)

    # Valikuline kirjanduskogu: registreerub ainult siis, kui indeks on olemas.
    from .library.config import load_library_settings
    from .library.tools import register_library_tools

    register_library_tools(mcp, load_library_settings())
    return mcp


def _register_text_tools(mcp: MCPServer, client, base_url: str) -> None:
    # Sildiregister (Q-kood → {et, en, de, la}) tuleb avalikust
    # /entity-labels endpointist. Kaader elab serveri-eksemplari kohta;
    # tõrget EI kaadrita, et mööduv katkestus ise paraneks.
    _sildid: dict = {}

    def entity_labels() -> dict:
        if not _sildid:
            try:
                laetud = client.api_get("/entity-labels")
            except VuttError:
                # Sildid on mugavus, mitte tingimus: filtriväärtused peavad
                # tulema ka siis, kui register ei vasta.
                return {}
            if isinstance(laetud, dict):
                _sildid.update(laetud)
        return _sildid

    @mcp.tool(structured_output=False)
    async def search_pages(
        query: str,
        collection: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        language: str | None = None,
        genre_id: str | None = None,
        type_id: str | None = None,
        tag_id: str | None = None,
        work_id: str | None = None,
        work_set: str | None = None,
        relax_matching: bool = False,
        compact: bool = False,
        scope: str = "text",
        limit: int = 10,
        offset: int = 0,
    ) -> str:
        """Otsib VUTT-i varauusaegsete tekstide transkriptsioonidest ja tagastab
        lehekülje-katked. Kasuta, kui tahad teada, KUS midagi mainitakse.

        Otsing on vaikimisi range: kõik päringu sõnad peavad leheküljel esinema.
        Kui tulemusi ei tule, proovi relax_matching=true.

        SÕNAOSA: ühesõnaline päring otsib sõnaosana, nii et "orati" leiab
        "orationem", "orationes" jne — käändelõpuga täissõna leiab VÄHEM.
        Mitmesõnalises päringus tohib ainult VIIMANE sõna olla poolik:
        "oratio panegyr" ei leia "orationem panegyricam". Vaste algab alati
        sõna algusest — "gyricus" ei leia sõna "panegyricus".

        Lehekülgitakse tabamusi, mitte teoseid: sama teos võib ilmuda kahel
        järjestikusel lehel, kui ta tabamused jäävad lehepiiri peale.

        Tulemus on rühmitatud teose kaupa ja laotatud korpuse peale: ühest
        teosest näidatakse kuni 3 lehekülge, et üks teos ei täidaks kogu
        akent. KÕIK ühe teose vasted saad, kui annad work_id.

        compact=true jätab tekstikatked välja ja annab ainult teose, lehed ja
        lingimustri — laia tüve-otsingu avastusrežiim, kus katked (~2/3
        vastuse mahust) ainult ujutavad üle. Katkeid vaata siis sihitud
        järelpäringuga.

        work_id on teose püsiv lühikood (nanoid, nt "v7Kq2mXp") — kasuta seda
        otsingu piiramiseks ühe teosega. Filtriväärtusi saad list_filter_values'ist.

        work_set piirab töökollektsiooni (kureeritud teoste valiku) liikmetega;
        id saad list_work_sets'ist. Kombineerub teiste filtritega AND-iga.

        type_id piirab teose tüübiga: "Q87167" = käsikiri, "Q1261026" = trükis.
        tag_id piirab teose märksõnaga (Wikidata Q-kood, loend:
        list_filter_values("tags")). Filtrid kombineeruvad AND-iga.

        scope valib, MILLEST otsitakse: "text" (vaikimisi) = alliktekst ja
        marginaalia; "annotation" = toimetaja kiht (tekstisisesed märkused,
        lehe kommentaarid, lehe märksõnad) — nii leiad lehed, mille kohta
        keegi on midagi öelnud, nt märkuse "kahtlane"; "all" = mõlemad.
        Toimetaja sõna EI OLE allika sõna, seepärast ei ole see vaikimisi sees.

        Tulemuse `seisund` ütleb, kui usaldusväärne transkriptsioon on
        (skaala serveri juhendis). `märkusi: N` lehereal tähendab, et lehel on
        N tekstisisest toimetajamärkust — get_pages näitab neid ankru juures.

        LEHE TÄHISTUS (leheküljenumber, signatuur, siirdeviit, veerutiitel) ei ole
        otsingutekstis — „A iij" või „Vorrede" otsimine ei leia märgendatud tähistust.
        get_pages näitab tähistust lehe päises.
        """
        search_fields = _scope_fields(scope)
        work_ids = None
        if work_set is not None:
            work_ids = work_sets_mod.member_ids(client, work_set)
            if not work_ids:
                return work_sets_mod.empty_set_message(work_set)
        offset = max(0, int(offset))
        limit = max(1, min(int(limit), queries.MAX_LIMIT))
        # Teoseülene otsing laotatakse teoste peale: tõmbame üle ja kärbime
        # kuni PAGES_PER_WORK lehte teose kohta. Teosesiseses otsingus
        # (work_id antud) on kapp vale — seal ongi küsimus „kus SELLES teoses".
        kapp = 0 if work_id else queries.PAGES_PER_WORK
        body = queries.build_search_body(
            query,
            collection=collection,
            year_from=year_from,
            year_to=year_to,
            language=language,
            genre_id=genre_id,
            type_id=type_id,
            tag_id=tag_id,
            work_id=work_id,
            work_ids=work_ids,
            relax_matching=relax_matching,
            search_fields=search_fields,
            limit=limit,
            offset=offset if work_id else 0,
        )
        if work_id:
            data = client.meili_search(body)
            hits = data.get("hits", [])
            total = data.get("totalHits", len(hits))
            on_veel = total > offset + len(hits)
        else:
            # Kärpimine käib enne offsetit, muidu ei oleks lehekülgede
            # järjestus lehelt lehele sama.
            hits, total, on_veel = queries.spread_search(
                client.meili_search, body, offset=offset, limit=limit, cap=kapp)
        # Järgmise lehe vihje ainult siis, kui aken sai täis JA vasteid on veel.
        # Muidu lubaks see tühja järelpäringut.
        edasi = offset + len(hits)
        return fmt.format_search_hits(
            hits, total, base_url=base_url, compact=compact,
            next_offset=edasi if len(hits) == limit and on_veel else None,
        )

    @mcp.tool(structured_output=False)
    async def search_works(
        query: str,
        collection: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        language: str | None = None,
        genre_id: str | None = None,
        type_id: str | None = None,
        tag_id: str | None = None,
        work_set: str | None = None,
        relax_matching: bool = False,
        compact: bool = False,
        limit: int = 10,
        offset: int = 0,
    ) -> str:
        """Otsib sama päringuga, aga tagastab TEOSED, mitte üksikuid lehekülgi.
        Kasuta, kui tahad teada, MILLISED teosed teemat käsitlevad.

        Iga teose juures näidatakse kõige tugevama vastega lehekülg ja katke —
        see ütleb, miks teos vaste oli. „Teoseid kokku" on siin TEOSTE arv,
        mitte lehekülgede oma (search_pages loendab lehekülgi).

        compact=true jätab katked välja — kasuta laia päringu puhul, kus
        pealkirjad ja katked koos annavad kümnete kilobaitide kaupa teksti.

        Filtrid (collection, language, genre_id, type_id, tag_id, aastad) on
        samad mis search_pages'il: type_id "Q87167" = käsikiri, "Q1261026" =
        trükis; tag_id = teose märksõna Q-kood (list_filter_values("tags")).
        work_set = töökollektsiooni id (list_work_sets) — ainult selle liikmed.
        """
        work_ids = None
        if work_set is not None:
            work_ids = work_sets_mod.member_ids(client, work_set)
            if not work_ids:
                return work_sets_mod.empty_set_message(work_set)
        body = queries.build_search_body(
            query,
            distinct_works=True,
            work_ids=work_ids,
            collection=collection,
            year_from=year_from,
            year_to=year_to,
            language=language,
            genre_id=genre_id,
            type_id=type_id,
            tag_id=tag_id,
            relax_matching=relax_matching,
            search_fields=queries.WORK_SEARCH_FIELDS,
            limit=limit,
            offset=offset,
        )
        data = client.meili_search(body)
        hits = data.get("hits", [])
        total = data.get("totalHits", len(hits))
        edasi = offset + len(hits)
        return fmt.format_search_hits(
            hits, total, base_url=base_url, compact=compact, unit="works",
            next_offset=edasi if len(hits) == limit and total > edasi else None,
        )

    @mcp.tool(structured_output=False)
    async def list_work_sets() -> str:
        """Loetleb töökollektsioonid — kureeritud teoste valikud (nt ühe
        konverentsi või projekti teosed), mis EI OLE kollektsioonid.

        Kui kasutaja nimetab töökollektsiooni või projekti, leia siit id ja
        anna see search_works / search_pages parameetrina work_set. Arv on
        otsingus nähtavate liikmete arv. Arhiveeritud kogud on loendi lõpus.
        """
        return work_sets_mod.format_work_sets(client.mcp_get("/mcp/work-sets"))

    @mcp.tool(structured_output=False)
    async def get_work(work_id: str) -> str:
        """Tagastab ühe teose metaandmed ja lehekülgede loendi seisunditega.

        work_id on teose püsiv lühikood (nanoid), mille saad search_works'ist
        või search_pages'ist.
        """
        data = client.meili_search(queries.build_work_overview_body(work_id))
        hits = data.get("hits", [])
        if not hits:
            raise VuttNotFound(
                f"Teost work_id={work_id} ei leitud. Otsi õige ID üles "
                f"search_works tööriistaga."
            )
        return _format_work(hits, base_url=base_url)

    @mcp.tool(structured_output=False)
    async def get_pages(work_id: str, from_page: int, to_page: int) -> str:
        """Tagastab teose lehekülgede vahemiku TÄISTEKSTI (kaasa arvatud mõlemad).

        NUMERATSIOON: from_page=12 tähendab VUTT-i sisemist 1-põhist
        järjestusnumbrit (skaneeringute järjekord) — MITTE trükise paginatsiooni
        ega foliatsiooni. Varauusaegse teose puhul on „p. 12", „fol. B2r" ja
        VUTT-i kaheteistkümnes skaneering üldjuhul kolm eri asja.

        Kui lehel on märgendatud lehe tähistus, on see päises (`signatuur A iij ·
        siirdeviit Vor⸗`) — see on trükise/käsikirja enda tähistus, mitte VUTT-i number.

        Korraga kuni 20 lehekülge. Marginaalia tagastatakse eraldi märgistatuna,
        sest see on füüsiliselt eraldi tekstikiht.

        TOIMETAJA MÄRKUSED on tekstis kohapeal kujul
        ⟦1662 ← toimetaja: kahtlane! (Administraator)⟧ — nooleni jääb
        ALLIKATEKST, noolest edasi INIMESE märkus selle kohta. Märkus ei ole
        allika osa: kui toimetaja on aastaarvu, nime või lugemi kahtlaseks
        märkinud, siis on küsimus juba tõstatatud — ära arutle selle üle, nagu
        oleks anomaalia märkamata. Teksti järel võivad olla lehe märksõnad,
        lehe kommentaarid ja [ankruta märkus] (märkus, mille kinnituskoht
        tekstis on kaotsi läinud).
        """
        span = int(to_page) - int(from_page) + 1
        if span < 1:
            raise VuttError("to_page peab olema >= from_page.")
        if span > MAX_PAGE_SPAN:
            raise VuttError(
                f"Küsisid {span} lehekülge, lubatud on kuni {MAX_PAGE_SPAN}. "
                f"Kitsenda vahemikku (nt {from_page}–{int(from_page) + MAX_PAGE_SPAN - 1}). "
                f"Teose mahu näed get_work tööriistaga."
            )
        data = client.meili_search(
            queries.build_work_pages_body(work_id, from_page, to_page)
        )
        return fmt.format_pages(
            data.get("hits", []), base_url=base_url, work_id=work_id
        )

    @mcp.tool(structured_output=False)
    async def list_filter_values(field: str) -> str:
        """Loetleb legaalsed väärtused ühe filtrivälja kohta koos teoste arvuga.

        Kasuta ENNE filtriga otsimist — ilma selleta on lihtne pakkuda väärtust,
        mida indeksis ei ole, ja saada tühi tulemus.

        Lubatud väljad: collections, languages, genres, types, tags.
        Keeled on ISO-koodid (lat, deu, grc, est…), žanrid, tüübid ja
        märksõnad (tags — teose märksõnad, mitte lehe omad) Wikidata Q-koodid — need tulevad koos eesti- ja ingliskeelse sildiga, nii et
        koodi tähendust ei pea oletama. Filtrisse anna KOOD, mitte silt.

        Sildid on Wikidatast ja võivad teose juures kuvatavast erineda:
        Q861911 on siin „kõne / oration", teose väljal `žanr` aga
        „Oratsioon". Sama žanr, eri sildistus — ühendav lüli on kood.
        """
        attribute = queries.FACET_FIELDS.get(field)
        if attribute is None:
            raise VuttError(
                f"Tundmatu filtriväli „{field}\". Lubatud: "
                + ", ".join(sorted(queries.FACET_FIELDS))
            )
        data = client.meili_search(queries.build_facets_body(attribute))
        values = (data.get("facetDistribution") or {}).get(attribute) or {}
        if not values:
            return f"Väljal „{field}\" ei ole indeksis ühtki väärtust."

        rows = sorted(values.items(), key=lambda kv: (-kv[1], kv[0]))
        # Sildiregistrit küsime ainult siis, kui väärtused ON Q-koodid:
        # keeled (ISO) ja kollektsioonid seletavad end ise.
        sildid = entity_labels() if any(_QKOOD.match(n) for n, _ in rows) else {}
        lines = [f"{field} ({len(rows)} väärtust):"]
        lines += [
            f"  {fmt.format_facet_value(name, sildid)} — {count} lk"
            for name, count in rows
        ]
        if len(rows) >= queries.FACET_VALUE_CAP:
            # Meili maxValuesPerFacet piirab tagastust; loend võib olla poolik.
            lines.append(
                f"  NB: loend on mittetäielik — Meili tagastab kuni "
                f"{queries.FACET_VALUE_CAP} facet-väärtust."
            )
        return "\n".join(lines)


def _zanr_koodiga(hit: dict) -> str:
    """„Oratsioon (Q861911)" — silt kuvamiseks, kood filtri jaoks.

    Sildistus lahkneb teadlikult (ADR 0014: inline silt võidab, register
    täidab augud), nii et kood on ainus kindel lüli `list_filter_values`
    loendini.
    """
    silt = hit.get("genre") or ""
    koodid = [k for k in (hit.get("genre_ids") or []) if k]
    if not silt:
        return ", ".join(koodid)
    return f"{silt} ({', '.join(koodid)})" if koodid else silt


def _format_work(hits: list[dict], *, base_url: str) -> str:
    """Teose metaandmed esimesest hitist + lehekülgede loend kanoonilises korras.

    Päring sorteerib lehekylje_number:asc (build_work_pages_body), aga
    `format_page_index` järjestab igaks juhuks ise — vahemike kodeering
    annaks vales järjekorras sisendil vaikselt vale tulemuse.
    """
    first = hits[0]
    work_id = first.get("work_id", "")
    header = fmt.format_fields([
        ("pealkiri", first.get("title")),
        ("aasta", first.get("year_display") or first.get("aasta")),
        ("koht", first.get("location")),
        ("žanr", _zanr_koodiga(first)),
        ("keeled", first.get("languages")),
        ("kollektsioonid", first.get("collections")),
        ("work_id", work_id),
        ("ester_id", fmt.ester_ref(first["ester_id"]) if first.get("ester_id") else None),
        ("lehekülgi", first.get("teose_lehekylgede_arv") or len(hits)),
        ("vaata", fmt.work_url(work_id, base_url=base_url)),
    ])
    lines = [header]
    archive_refs = fmt.format_archive_refs(first.get("archive_refs"))
    if archive_refs:
        lines += ["", archive_refs]

    # Loojad rollidega: praeses, gratulandid ja eessõna autor (aui) elavad
    # AINULT `creators`-massiivis — tuletatud `autor`/`respondens` neid ei kata.
    creator_list = first.get("creators") or []
    creators = fmt.format_creators(creator_list)
    if creators:
        lines += ["", "Isikud:", creators]
        # Legend ainult siis, kui on midagi seletada — vt needs_role_legend.
        if fmt.needs_role_legend(creator_list):
            lines += ["", fmt.CREATOR_ROLE_LEGEND]
    elif first.get("autor") or first.get("respondens"):
        lines += ["", fmt.format_fields([
            ("autor", first.get("autor")),
            ("respondens", first.get("respondens")),
        ])]

    lines += ["", fmt.format_page_index(hits, base_url=base_url, work_id=work_id)]
    return "\n".join(lines)


def _check_literature_evidence(items: list) -> None:
    """`literature`-tõend peab olema kirjanduskogu päris doc_id (server kogu ei näe).
    Igale tõendile kirjutatakse loetav `citation` kogu reast — doc_id (Zotero võti)
    on toimetajale loetamatu; agendi oma viide asendatakse."""
    from .library.config import load_library_settings
    from .library.tools import literature_citations

    sources = [source for item in items if isinstance(item, dict)
               for source in (item.get("evidence") or []) if isinstance(source, dict)
               and source.get("source_kind") == "literature"]
    # #834: eluloo „Allikad" kirjanduskogu viide asendatakse loetava tekstiga
    added = [(item, index) for item in items if isinstance(item, dict)
             for index, source in enumerate(item.get("sources_add") or [])
             if isinstance(source, dict) and source.get("source_kind") == "literature"]
    sources += [item["sources_add"][index] for item, index in added]
    if not sources:
        return
    doc_ids = {source.get("source_id") for source in sources}
    if any(not isinstance(doc_id, str) or not doc_id for doc_id in doc_ids):
        raise VuttError("literature-tõendi source_id peab olema list_literature'i doc_id.")
    citations = literature_citations(load_library_settings(), doc_ids)
    if citations is None:
        raise VuttError(
            "Kirjanduskogu ei ole selles masinas saadaval, literature-tõendit ei saa "
            "kontrollida. Kasuta vutt_page tõendit või jäta kirje esitamata.")
    unknown = doc_ids - set(citations)
    if unknown:
        raise VuttError(
            f"Tundmatu kirjanduskogu doc_id {sorted(unknown)}: source_id peab olema "
            "list_literature'i doc_id, mitte pealkiri. Kui allikat kogus ei ole, ära "
            "esita seda tõendina — ütle kasutajale, et allikas on väärt lisamist "
            "(autor, pealkiri, aasta, URL), ta lisab selle kirjanduskogusse.")
    for source in sources:
        source["citation"] = citations[source["source_id"]][:500]
    for item, index in added:
        source = item["sources_add"][index]
        locator = (source.get("locator") or "").strip()
        item["sources_add"][index] = {
            "text": (source["citation"] + (f", {locator}" if locator else ""))[:1000]}


def _register_person_tools(mcp: MCPServer, client, base_url: str) -> None:
    @mcp.tool(structured_output=False)
    async def search_persons(
        q: str | None = None,
        gender: str | None = None,
        occupation: str | None = None,
        origin_group: str | None = None,
        institution: str | None = None,
        status_id: str | None = None,
        source: str | None = None,
        imm_year_from: int | None = None,
        imm_year_to: int | None = None,
        collection: str | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> str:
        """Otsib VUTT-i prosopograafia andmebaasist (~2350 varauusaegset isikut:
        professorid, üliõpilased, trükkalid, autorid).

        Nimevariandid on kaetud: „Ludenius" leiab ka „Lorenz Luden" — otsing
        arvestab ladina- ja saksapäraseid nimekujusid.

        imm_year on Tartu ülikooli immatrikuleerumise aasta.
        """
        return persons.search(
            client,
            base_url,
            q=q,
            gender=gender,
            occupation=occupation,
            origin_group=origin_group,
            institution=institution,
            status_id=status_id,
            source=source,
            imm_year_from=imm_year_from,
            imm_year_to=imm_year_to,
            collection=collection,
            limit=min(int(limit), 50),
            offset=offset,
        )

    @mcp.tool(structured_output=False)
    async def get_person(person_id: str, include_relations: bool = False) -> str:
        """Tagastab ühe isiku täisandmed: elukäik, haridus, ametid, päritolu ja
        seotud teosed rollidega (autor, praeses, respondens jne).

        person_id on kujul „vutt:Pfxxxsc" — saad selle search_persons'ist.

        include_relations=true lisab teostest tuletatud isiku-isiku seosed
        (kellega on ühiseid teoseid).

        Väljundi maht on piiratud: seotud teoseid näidatakse kuni 50 (koguarv
        on alati näha) — produktiivsel professoril võib neid olla üle 170.
        """
        return persons.detail(client, base_url, person_id, include_relations)

    @mcp.tool(structured_output=False)
    async def get_work_parts(work_id: str) -> str:
        """Teose olemasolevad osad (kirjad, luuletused, kõned, istungid, lisad).

        Tagastab osad leheküljenumbritega (koos pealkirja, alguse, märkuste ja
        keeltega), teose lehtede arvu (`page_count`) ja `pages_version`-i — see
        seob osade ettepaneku nähtud lehtede järjekorraga.
        Kasuta enne submit_work_parts_proposal'it, et mitte pakkuda juba olemasolevat osa.
        `address` on käsikirja enda viide (ainult käsikirjadel, kui teosel on
        `page_numbering`; nt "fol. 10r–[10v]"): nurksulgudes osa on tuletatud,
        `?` = aadress teadmata; `pages` jääb VUTT-i leheküljenumbriks.
        """
        return work_parts_mod.work_parts(client, work_id)

    @mcp.tool(structured_output=False)
    async def submit_work_parts_proposal(
        handoff_code: str, work_id: str, pages_version: str, parts: list[WorkPart],
        persons: list[ProposedPerson] | None = None,
    ) -> str:
        """Esitab teose osade (sisukorra) ettepaneku toimetaja ülevaatuseks.

        handoff_code tuleb toimetajalt VUTT-i agentide lehelt (/admin/agents → „Loo
        agendikood"); üks kood kehtib osade, lehe teksti ja isikukaartide
        ettepanekutele, kõigis teostes, 8 h. pages_version tuleb get_work_parts'ist;
        kui lehti on vahepeal muudetud, lükatakse ettepanek tagasi (stale_pages) —
        loe osad uuesti.

        Iga osa: kind (letter | poem | prose | speech | session | section | attachment)
        on teksti VORM: prose = proosatekst (eessõna, järelsõna, hinnang, proosas
        pühendus); section = žanrineutraalne struktuuriüksus (raamatu peatükk,
        register) — kasuta ainult siis, kui ükski vormiliik ei sobi. Gratulatsioon või leinaluuletus EI OLE liik — see on auctor +
        subject (õnnitletav / lahkunu), pöördumise saaja addressee. pages =
        LEHEKÜLJENUMBRID nagu get_pages'is (1-põhised, võivad olla katkendlikud;
        leht võib kuuluda mitmesse osasse), valikuliselt title, incipit,
        abstract_et / abstract_en (AVALIK sisukokkuvõte; keel väljanimes, kirjuta
        eesti keeles ja võimalusel ka inglise keeles), notes (TOIMETAJA märkus:
        indeksinumber, lehtede/aadressi kirjeldus, kahtlused samastamisel — avalikus
        vaates ei näidata; ära pane sinna sisukokkuvõtet),
        creators [{id?, name, role}] (role: auctor | addressee | praeses |
        participant | subject; id = search_persons'i vutt:P… kui isik on
        registris), dating {start: "1684-03-02", end?}, place {id?: Q-kood, label},
        place_to (ainult kirjal), languages, attached_to (lisa korral: sama
        ettepaneku osa INDEKS või olemasoleva osa id), evidence [{page, quote}].

        ISIKUD: otsi iga isik enne search_persons'iga. Kui ta on VUTT-is, anna
        creators'is `id`. Kui teda pole, lisa ta `persons` loendisse ja viita
        osas `{"person_ref": "<ref>", "role": ...}`. `persons` kirje: ref (lühike
        oma tähis, nt "p1"), name (kanooniline nimi), aliases (allika nimekujud),
        birth_year, death_year, identifiers [{scheme: gnd | wikidata | viaf, id}]
        — ainult kontrollitud ID-d, mitte oletused —, note (kes ta on, 1–2 lauset),
        evidence [{page, quote}]. Toimetaja otsustab: loo kaart, seo olemasolevaga
        või jäta nimeks. Ära paku uut isikut, kui search_persons leiab ta.

        OLEMASOLEVA OSA PARANDUS: kui osa on get_work_parts'is juba olemas (sama
        kiri), ÄRA paku seda uuena — lisa osale `part_id` (olemasoleva osa id) ja
        ainult parandatud/lisatud väljad. Toimetaja vastuvõtt uuendab siis seda
        osa: `part_id`-ga saadetud title, incipit, abstract_et ja abstract_en
        ASENDAVAD täidetud väärtuse, notes ainult TÄIENEB (lisatakse olemasoleva
        järele); tühi väli ei kustuta olemasolevat; isikud liidetakse. Toimetaja
        näeb vana ja uut teksti enne kinnitamist. Samade lehtedega ja sama liigiga
        osa tuvastatakse ka ise parandusena, aga siis täidetud teksti ei asendata.

        Kirja piirid tunneb ära pöördumisest, dateeringust ja allkirjast;
        istungi protokolli kuupäevast ja osalejate loetelust. Ära paku juba
        olemasolevat osa. Kuni 50 osa ühes esituses; see talletab AINULT
        ettepaneku — teost ei muudeta, toimetaja otsustab osa kaupa.
        Võrguvea järel ära saada sama ettepanekut pimesi uuesti.
        Kui sinu tööriistakiht kaotab objektide massiivi (saabub null), anna sama massiiv JSON-stringina.
        """
        return work_parts_mod.submit_parts(client, handoff_code, work_id, pages_version, parts, persons)

    @mcp.tool(structured_output=False)
    async def get_work_exemplars(work_id: str) -> str:
        """Teose eksemplarid (füüsilised koopiad) ja hoidjate register.

        Tagastab iga eksemplari püsiva `id`-ga: holder (hoidja võti), shelfmark
        (kohaviit), url, condition, binding, provenance, notes, convolute
        ({reference, position, total, contents}) ja text_witness (kas skaneering
        on sellest eksemplarist). `holders` = hoidjate register (võti → nimi);
        uue eksemplari hoidja peab olema selle võti. `holder_aliases` = teised
        nimekujud (ajaloolised nimed, Jaansoni lühendid) → võti.
        Kasuta enne submit_exemplar_proposal'it: olemasolevat eksemplari ei
        pakuta uuena, ja muudatuse `base` tuleb siit. Piiratud teose eksemplare
        ei anta (ettepanekut ei saa teha).
        """
        return exemplars_mod.work_exemplars(client, work_id)

    @mcp.tool(structured_output=False)
    async def get_works_exemplars(work_ids: list[str]) -> str:
        """Mitme teose eksemplarid ÜHE päringuga (kuni 50 work_id-d).

        Kasuta selle asemel, et kutsuda get_work_exemplars teose kaupa tsüklis:
        server piirab sagedust (~10 päringut sekundis kogu ülikooli IP kohta) ja
        tsükkel jookseb selle lakke. Vastus: `works` ({work_id: {exemplars: [...]}},
        väljad nagu get_work_exemplars'is), `holders`, `holder_aliases` ja
        `errors` ({work_id: põhjus}) piiratud/puuduvate teoste kohta — need ei
        kuku kogu vastust. Pikema loendi jaga 50 kaupa osadeks.
        """
        return exemplars_mod.works_exemplars(client, work_ids)

    @mcp.tool(structured_output=False)
    async def submit_exemplar_proposal(handoff_code: str, work_id: str, rows: list[ExemplarRow],
                                       note: str | None = None) -> str:
        """Esitab teose eksemplaride ettepaneku (ESTERi põhjal) toimetaja ülevaatuseks.

        handoff_code tuleb toimetajalt VUTT-i agentide lehelt (/admin/agents → „Loo
        agendikood"); kehtib 8 h, kõigis teostes. Loe ENNE get_work_exemplars.
        ESTERi kirje (www.ester.ee/record=b…) loe OMA veebivahendiga — MCP ESTERit
        ei puuduta. Eksemplaride tabeli märkus on lehel kärbitud („… >>"); täistekst
        on ainult lehe HTML-is — loe toor-HTML (nt curl), mitte kokkuvõtvat lugejat.
        Kärbitud teksti tsitaadiks ega väljaks ei esitata.

        Iga rida lähtub ÜHEST allikaolukorrast ja kannab allikat:
        source = {kind: "ester", ref: "b2648642" (ESTERi kirje number),
        quote: SÕNASÕNALINE lõik ESTERi kirjest, ≤ 500 märki}.
        Rida on kas
        - uus eksemplar: {op: "create", fields: {holder, shelfmark?, url?,
          condition?, binding?, provenance?, notes?, convolute?}, source};
        - olemasoleva muudatus: {op: "update", exemplar_id, fields: {ainult
          muudetavad väljad}, base: {samad võtmed, praegune väärtus
          get_work_exemplars'ist; puuduv = null}, source}.
        Kui eksemplar on get_work_exemplars'is juba olemas (sama hoidja +
        kohaviit — migratsioon lõi need vanadest viidetest), esita UPDATE, mitte
        CREATE: topelt-rida blokeeritakse. Hoidja AINULT `holders` võtmete seast
        (`holder_aliases` kuju lahendab server võtmeks);
        kui õiget pole, kirjuta lähim võti ja maini seda `note`-is (toimetaja
        lisab hoidja registrisse).

        Konvoluut (mitu trükist ühes köites): convolute = {reference (konvoluudi
        kohaviit nagu allikas, nt "R Est.B-954"), position (0 = põhiteos,
        N = N. kaasköide; ESTERi märkusest), total (trükiste arv köites),
        contents (sisukord vabatekstina)}. Rühmavõtme normaliseerib server.

        Koopia (TÜR-i paberkoopia, mikrofilm …): reproduction = {kind: koopia |
        paberkoopia | mikrofilm | fotokoopia | digikoopia, of?: originaali
        eksemplari id SAMAS teoses (get_work_exemplars'ist)}. `of` ainult siis,
        kui allikas ütleb, mille koopia see on (ESTERi märkus „Koopia …
        eksemplarist").

        ÄRA paku text_witness'i, lehti (pages), needs_review'd, seoseid teiste
        teostega, poolitust ega teose ester_id-d. Kuni 30 rida; see talletab
        AINULT ettepaneku — teost ei muudeta, toimetaja kinnitab või lükkab read
        tagasi. Võrguvea järel ära saada sama ettepanekut pimesi uuesti.
        Kui sinu tööriistakiht kaotab objektide massiivi (saabub null), anna sama massiiv JSON-stringina.
        """
        return exemplars_mod.submit_exemplars(client, handoff_code, work_id, rows, note)

    @mcp.tool(structured_output=False)
    async def get_work_metadata_source(handoff_code: str, work_id: str) -> str:
        """Teose parandatavate metaandmeväljade PRAEGUNE väärtus ettepaneku aluseks (JSON).

        handoff_code tuleb toimetajalt VUTT-i agentide lehelt (/admin/agents); kehtib 8 h,
        kõigis teostes. Lugemine kasutuskorda ei kuluta. Vastuses: fields (title, dating,
        location, publisher, genre, languages, type, creators), pages (skaneeringute arv),
        types (lubatud Q-koodid), roles (lubatud isikurollid). submit_work_metadata_proposal'i
        `seen` = fields[väli] TÄPSELT siit, mitte get_work'i kuvatekst.
        """
        return work_metadata_mod.source(client, handoff_code, work_id)

    @mcp.tool(structured_output=False)
    async def submit_work_metadata_proposal(handoff_code: str, work_id: str, rows: list[MetadataRow],
                                            note: str | None = None) -> str:
        """Esitab teose metaandmete paranduse OOTEL ettepanekuna; teost ei muudeta.

        Loe ENNE get_work_metadata_source. Rida on üks kahest:
        - {op: "set", field, value, seen, sources, note?} — väli uueks väärtuseks; seen =
          get_work_metadata_source'i fields[field]. Iga väli ettepanekus ainult üks kord.
        - {op: "flag", field (väli või "*" = terve teos), note, sources} — kahtlus, väärtust
          ei muuda. Kasuta, kui sa EI tea õiget väärtust.
        Väljad ja value kuju:
          title: string · dating: {start: "YYYY[-MM[-DD]]", end?, kind?: span|uncertain,
          calendar?: julian|gregorian|swedish, approximate?: bool, note?, source_text?} —
          aastat (year) eraldi EI pakuta, see tuletatakse · location: {label, id?: "Q…"} või
          null · publisher (trükkal): {id: "vutt:P…"} või null · genre: [{id: "Q…", label}] ·
          languages: ["lat", "deu", …] (ISO 639-3; teoses SISULISELT esinevad keeled) ·
          type: "Q1261026" (trükis) | "Q87167" (käsikiri) · creators: [{id: "vutt:P…", role}]
          — TERVE loend, ainult olemasolevad VUTT-i isikud (search_persons), nime paneb server.
        Kogusid, osi, seoseid ega eksemplare/arhiiviviiteid siin EI muudeta (neil on oma
        tööriistad).
        sources (vähemalt üks igal real): {kind: "ester", ref: "b2077327", quote?} ja/või
        {kind: "page", page: N (skaneeringu järjekorranumber), quote: SÕNASÕNALINE lõik lehelt}.

        TEOSE IDENTITEET: kui skaneeringud ja metaandmed kirjeldavad ERI teoseid (tiitelleht
        on teine trükis), esita ESMALT {op: "flag", field: "*", note: …} ja lisa väljaread
        samasse ettepanekusse — toimetaja otsustab, kas parandada metaandmed või pildid.
        Kuni 20 rida. Võrguvea järel ära saada sama ettepanekut pimesi uuesti.
        Kui sinu tööriistakiht kaotab objektide massiivi (saabub null), anna sama massiiv JSON-stringina.
        """
        return work_metadata_mod.submit(client, handoff_code, work_id, rows, note)

    @mcp.tool(structured_output=False)
    async def get_page_source(handoff_code: str, work_id: str, page: int) -> str:
        """Tagastab lehe TOORTEKSTI parandusettepaneku aluseks (märgendus ja reavahetused alles).

        get_pages EI kõlba aluseks: see on otsinguks puhastatud tekst (reavahetused
        tühikuks, poolitused liidetud, märgendus eemaldatud, ß → ss). Parandus selle
        põhjal kustutaks lehe struktuuri.

        handoff_code tuleb toimetajalt VUTT-i agentide lehelt (/admin/agents); sama kood
        kehtib ka osade ja isikukaartide ettepanekutele, 8 h, kõigis teostes. page = VUTT-i 1-põhine
        järjestusnumber nagu get_pages'is. Vastuses: stem (lehe püsiv tunnus), text_hash
        (räsi täpselt sellest tekstist), status, text ja tags — VUTT-i lubatud tägid
        (paired=false: üksiktäg nagu <pb/>). Muid tägisid ära leiuta (nt tabelit pole).
        <m>…</m> on üks füüsiline ääremärkuse rida ja ei sisalda reavahetust; <fw>,
        <sig>, <catch>, <rh> märgivad leheküljenumbrit, signatuuri, kustost ja
        veerutiitlit. Lugemine koodi kasutuskorda ei kuluta.
        """
        return page_text.page_source(client, handoff_code, work_id, page)

    @mcp.tool(structured_output=False)
    async def submit_page_text_proposal(handoff_code: str, work_id: str, pages: list[PageTextEdit],
                                        note: str = "") -> str:
        """Esitab lehe teksti parandused OOTEL ettepanekuna; lehti ei muudeta.

        pages = [{stem, text_hash, edits: [{old, new}], note?}], kus stem ja text_hash
        tulevad get_page_source'ist. Iga `old` peab lehe toortekstis esinema TÄPSELT
        üks kord (anna vajadusel pikem kontekst); asendused rakenduvad järjest.
        <annN>/</annN> ankrutokeneid ei tohi old ega new sisaldada — ankru sees olevat
        teksti tohib parandada. Märgendus peab jääma terveks: muudatus ei tohi tekitada
        paarita ega ristuvat tägi ega tundmatut tägi.

        Kontrolli iga muudatus pildi järgi (get_page_image) ja kirjuta note'i, mida ja
        kuidas kontrollisid (nt „kustosed lk 1–80, pildi järgi"). Kuni 200 lehte ja
        100 asendust lehel. Kui leht on vahepeal muutunud (stale_page) või old ei
        leidu, loe leht uuesti get_page_source'iga. Sama lehe uus esitus asendab sinu
        varasema ootel ettepaneku. Võrguvea järel ära saada pimesi uuesti.
        Kui sinu tööriistakiht kaotab objektide massiivi (saabub null), anna sama massiiv JSON-stringina.
        """
        return page_text.submit(client, handoff_code, work_id, pages, note)

    @mcp.tool(structured_output=False)
    async def get_person_enrichment_context(person_id: str) -> str:
        """Tagastab isiku ametid ja hariduse TÄPSE JSON-kujuga koos `updated_at`-iga.

        Kasuta enne ametite või hariduse rikastuse ettepanekut. Erinevalt
        get_person'ist sisaldab kõiki olemasolevaid kirjeid, kuupäevi, asutuse
        ID-sid ja kirjetaseme allikaviiteid, kui need on kaardil olemas.
        `updated_at` seob ettepaneku nähtud kaardiversiooniga. See tööriist ei
        salvesta midagi; olemasolevaid kirjeid ei kärbita vaikimisi.

        person_id on kujul „vutt:Pfxxxsc” ja tuleb search_persons'ist.
        """
        return persons.enrichment_context(client, person_id)

    @mcp.tool(structured_output=False)
    async def search_enrichment_registry(kind: str, query: str) -> str:
        """Otsib VUTT-i ametite või asutuste registrist isikufakti kandidaate.

        kind on occupation või institution. Vastuses on VUTT-i püsivõti,
        valikuline Q-kood, sildid, tabanud nimevariant ning asutuse kinnitatud
        place_key.

        VALI LÄHIM OLEMASOLEV KIRJE: kõige täpsem, mis veel sobib
        („Feldprediger" → kaplan). Kui täpsemat pole, sobib laiem (vaimulik);
        detail jääb raw_occupation'i allika sõnastuses. Mitme võrdse vaste korral
        ära vali pimesi. Uus registrikirje on erand (vt
        submit_person_enrichment_proposal). Kui registry_available=false, pole
        register kasutusel ja tühi loend EI tähenda uut kirjet.
        """
        return persons.enrichment_registry_candidates(client, kind, query)

    @mcp.tool(structured_output=False)
    async def submit_person_enrichment_proposal(
        handoff_code: str, person_id: str, base_updated_at: str,
        items: list[EnrichmentItem],
    ) -> str:
        """Esitab ootel isikukaardi ettepaneku VUTT-i isikuvormis ülevaatuseks:
        amet, haridus, sünd, surm, päritolu, sugu, elulugu (vt LIIGID allpool).

        handoff_code tuleb toimetajalt VUTT-i agentide lehelt (/admin/agents); sama kood
        kehtib ka lehe teksti ja teose osade ettepanekutele. Kood kehtib tööpäeva (8 h)
        ja lubab mitu esitust igale isikule, kuni esituste laeni. Ära kasuta selleks editori
        sessioonitokenit. `base_updated_at` tuleb iga isiku kohta värskest
        get_person_enrichment_context vastusest — aegunud versioon lükatakse
        tagasi (stale_person) ega kuluta koodi. Üks kutse kuni 20 kirjet.

        Item on RANGE kujuga — muu võti (nt note, confidence, label) lükkab
        kogu ettepaneku tagasi. Lubatud võtmed:
        - kind: "occupation" | "education" (kohustuslik)
        - match_status: "already_present" | "matched" | "ambiguous" |
          "new_registry_candidate" (kohustuslik)
        - raw_occupation (occupation puhul kohustuslik) / raw_institution
          (education puhul kohustuslik): allika sõnastus SÕNASÕNALT, allika
          keeles — ära tõlgi ega normaliseeri ("Notarius publicus", mitte
          "avalik notar"); normaliseerimine on registrivõtme töö.
          raw_occupation on ametinimetus, mitte lause. Registriga seotud rea
          nimeks saab registri nimi; kui raw_occupation pole registri nimi
          ega variant, läheb ta rea märkusesse („Allikas: …"). Kasuta
          ajaloolist terminit, kui allikas seda tsiteerib
          ("poeta laureatus caesareus"), muidu lühikest nimetust allika
          keeles ("inspector", mitte "inspector at a copper mine in
          Småland"); koht, asutus ja aeg lähevad oma väljadele.
          ERAND: vene keelt VUTT-i ei kirjutata (server lükkab kirillitsa
          tagasi: cyrillic_not_allowed). Venekeelne allikas (Levitski jt) on
          ainult viide: literature + locator, ilma quote'ita; raw_* on siis
          registri nimi või saksa/ladina allika sõnastus
        - occupation_key, institution_key, place_key: registrivõtmed
          search_enrichment_registry'st; occupation_variant /
          institution_variant ainult koos vastava võtmega. Ametil on KAS
          institution_key VÕI place_key, mitte mõlemad — asutuse koht tuleb
          asutuse kirjest; haridusel ainult institution_key
        - edu_type: rida ise tähendab, et isik õppis seal. Pane "imm."
          ainult siis, kui allikas ütleb immatrikuleerimist; muidu jäta
          välja. Akadeemilisele kraadile (magister, doktor) välja ei ole —
          ära esita seda hariduse reana; anna kraad koos tõendiga
          vestluses kasutajale, ta lisab selle vabatekstina elulukku
        - existing_index: valikuline vihje (sama liigi kirje indeks
          get_person_enrichment_context'is); server leiab kirje SISU järgi
        - occupation_entry / institution_entry: UUS registrikirje, ainult kui
          ükski olemasolev ei sobi ka laiemalt. {"key": "valipreester",
          "labels": {"et": ..., "en": ...}, "id": "Q…" (kui Wikidatas on),
          "variants": [allika sõnastus]}; institution_entry lisaks "type" ja
          valikuline "place_key". Nõuab match_status="new_registry_candidate";
          vastav *_key puudub või võrdub key-ga. Liiga detailne amet ei ole
          registrikirje põhjus — vali lähim olemasolev.
        - ambiguous rida toimetaja kinnitada ei saa — lahenda vaste ise.
        - date_from, date_to: {"date": "YYYY[-MM[-DD]]", "precision":
          day|month|year, "bound": before|after, "calendar":
          julian|gregorian, "is_circa": bool} — ainult "date" kohustuslik
        - evidence (kohustuslik, 1–5): [{"source_kind": "vutt_page",
          "work_id": ..., "page": int, "printed_page", "part_id", "quote"}]
          või {"source_kind": "literature", "source_id": <list_literature'i
          doc_id>, "locator": "lk 64", "quote"} — `citation` täidab MCP ise
          kirjanduskogust
        Veateade nimetab vigase kirje (items[i]) ja välja.

        PRIMAARALLIKAS ENNE SEKUNDAARI: otsi fakti kõigepealt korpusest
        (search_pages / get_pages — isiku enda teosed, tema kohta käivad
        trükised) ja esita tõendiks korpuse leht. Kirjanduskogu on täiendus
        või varuvariant, kui korpuses fakti ei leidu.

        TÕEND AINULT VUTT-IST: korpuse leht või kirjanduskogu dokument.
        Veebiallikas (ka akadeemiline artikkel või leksikon) EI OLE tõend.
        Kui leiad hea allika, mida VUTT-is ega kirjanduskogus pole, ära esita
        sellel põhinevat kirjet — ütle kasutajale vestluses, et allikas on
        väärt lisamist (autor, pealkiri, aasta, URL, mida see kinnitab). See talletab AINULT ettepaneku: isikukaart ja registrid jäävad
        muutmata. Toimetaja ainult kinnitab või lükkab rea tagasi; parandused teeb ta
        hiljem kaardil — esita seega kohe õige võti ja aeg.

        LIIGID PEALE AMETI JA HARIDUSE (#834) — match_status'it neil ei ole, server
        arvutab oleku (uus / juba kaardil / konflikt = toimetaja otsustab asendada).
        Igat liiki (elulool iga keelt) kuni üks rida ettepanekus. Võtmed rangelt:
        - {"kind": "birth", "date": {...}, "evidence": [...]} — kuupäev nagu date_from.
          Sünnikoht EI käi siia: see on päritolu (origin).
        - {"kind": "death", "date": {...}, "place_key"?, "evidence": [...]}
        - {"kind": "origin", "place_key", "evidence": [...]} — kõige täpsem teadaolev
          sünni- või päritolukoht. place_key peab olema VUTT-i koharegistris; kui pole,
          ütle kasutajale, et koht tuleb lisada (ettepanek kohta ei loo).
        - {"kind": "gender", "value": "M"|"F", "evidence": [...]}
        - {"kind": "biography", "lang": "et"|"en", "text", "base_hash", "sources_add"?}
          — TERVE uus tekst (asendab olemasoleva; toimetaja näeb erinevust).
          base_hash = get_person_enrichment_context'i biography_<lang>_hash; kui
          tekst on vahepeal muutunud, on rida vananenud — loe kontekst uuesti.
          Markdown, ilma HTML-ita. Kirjuta välja keeles, ka lingitekst
          („dedication", mitte „pühendus" ingliskeelses). Viited TEKSTIS nagu
          olemasolevates elulugudes: VUTT-i leht ([VUTT, *pealkiri*, lk](https://vutt.utlib.ut.ee/work/<id>/<lk>))
          või lühiviide (Autor aasta: lk), mille täiskirje lisa sources_add-i:
          {"text"} | {"work_id", "page"?, "printed_page"?} | {"source_kind":
          "literature", "source_id", "locator"} (MCP teeb viimasest loetava teksti).
          Tõlkevastavust (ankrut) ei kinnita agent — seda teeb toimetaja.
        LOENDIVÄLJAD (2. osa) — lisavad: agent ei eemalda ega muuda olemasolevat rida.
        Sama väärtusega kaks rida ettepanekus on viga. Igal real evidence 1–5.
        - {"kind": "alias", "value"} — kirjaviisi variant (name.aliases).
        - {"kind": "name", "label", "type", "from"?, "to"?} — liigiga nimi (ADR 0083):
          type ∈ birth, latinized, ennobled, married, pseudonym, religious, other.
        - {"kind": "status"|"confession", "id"} — Q-kood VUTT-i suletud sõnastikust;
          vale koodi korral loetleb serveri veateade lubatud koodid.
        - {"kind": "floruit", "year_from"?, "year_to"?} — tegutsemisaeg (kui sünd/surm
          pole teada); erinev olemasolev = konflikt.
        - {"kind": "relation", "name", "type", "type_id"?, "target_id"?} — seos teise
          isikuga; target_id = VUTT-i isik (search_persons), siis lisab VUTT ka
          vastastikuse seose tema kaardile. type on seose liik vabatekstina (õpetaja).
        - {"kind": "identifier", "scheme": "wikidata"|"gnd"|"viaf"|"album_academicum",
          "id"} — salvestatakse AINULT ID (VUTT ei päri Wikidatat ega täida välju —
          esita leitud faktid ise eraldi ridadena). ID teisel kaardil = blokeeritud.
        Vene keelt ei kirjutata ühtegi neist (server lükkab kirillitsa tagasi);
        vene allikas on ainult viide (sources_add / literature locator).

        Pärast võrguviga ära saada sama ettepanekut pimesi uuesti: server võis
        selle juba vastu võtta ja tekiks topelt ettepanek. Vaata tulemust vormis.
        Kui sinu tööriistakiht kaotab objektide massiivi (saabub null), anna sama massiiv JSON-stringina.
        """
        if not isinstance(items, list) or not 1 <= len(items) <= 20:
            raise VuttError("Ettepanekus peab olema 1–20 kirjet.")
        _check_literature_evidence(items)
        result = client.api_post_once(
            "/prosopography/enrichment-proposals/submit",
            {"code": handoff_code, "person_id": person_id,
             "base_updated_at": base_updated_at, "items": items},
        )
        return (
            f"Ettepanek talletatud isiku {person_id} jaoks: "
            f"proposal_id={result['proposal_id']}. "
            "Toimetaja vaatab kirjed VUTT-i isikuvormis üle; kaarti ei muudetud."
        )
