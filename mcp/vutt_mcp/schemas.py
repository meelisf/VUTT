"""Ettepanekutööriistade sisendi kuju JSON-skeemi jaoks.

Miks: `list[dict]` annab skeemi `{"type": "object", "additionalProperties": true}`
ilma `properties`-ita. Gemini-põhine klient (`call_mcp_tool`) muutis sellised
objektid `null`-iks ja iga ettepanek kukkus valideerimisel („pages.0 Input should
be a valid dictionary … input_value=None"). Siin on iga objekti väljad kirjas,
KA pesastatud objektidel — väljadeta objekt mis tahes sügavusel on sama auk.

Kuju EI OLE valideerija: range kontroll (lubatud võtmed, väärtused, piirid) jääb
serverile, kes annab mudelile arusaadava veateate. Seepärast:
- `extra="allow"` — tundmatu võti läheb serverisse edasi ja SEE lükkab tagasi
  (pydanticu vaikimisi `ignore` viskaks ta vaikselt ära);
- valikulised võtmed on `NotRequired` — puuduvat võtit ei lisata (server eristab
  puuduvat ja tühja);
- kohustuslikuks on märgitud ainult see, mida server tingimusteta nõuab, ja
  valikuline väli lubab `null`-i (server loeb paljudel väljadel `null` = puudub);
- tüübid on leebed (pydantic v2 ei tee int → str): vale väärtuse lükkab server
  tagasi oma veateatega.
"""
from typing import Any, NotRequired, TypedDict

from pydantic import ConfigDict

_ALLOW = ConfigDict(extra="allow")


def _allow_extra(cls):
    cls.__pydantic_config__ = _ALLOW
    return cls


# --- Lehe tekst (submit_page_text_proposal) -------------------------------------------

@_allow_extra
class TextEdit(TypedDict):
    old: str
    new: str


@_allow_extra
class PageTextEdit(TypedDict):
    stem: str
    text_hash: str
    edits: list[TextEdit]
    note: NotRequired[str | None]


# --- Teose osad (submit_work_parts_proposal) ------------------------------------------

@_allow_extra
class PageEvidence(TypedDict):
    page: NotRequired[int | None]
    quote: NotRequired[str | None]


@_allow_extra
class PartCreator(TypedDict):
    id: NotRequired[str | None]
    person_ref: NotRequired[str | None]
    name: NotRequired[str | None]
    role: NotRequired[str | None]


@_allow_extra
class PartDating(TypedDict):
    start: NotRequired[str | None]
    end: NotRequired[str | None]


@_allow_extra
class PartPlace(TypedDict):
    id: NotRequired[str | None]
    label: NotRequired[str | None]


@_allow_extra
class WorkPart(TypedDict):
    part_id: NotRequired[str | None]
    kind: NotRequired[str | None]
    pages: NotRequired[list[int] | None]
    title: NotRequired[str | None]
    incipit: NotRequired[str | None]
    abstract_et: NotRequired[str | None]
    abstract_en: NotRequired[str | None]
    notes: NotRequired[str | None]
    creators: NotRequired[list[PartCreator] | None]
    dating: NotRequired[PartDating | None]
    place: NotRequired[PartPlace | None]
    place_to: NotRequired[PartPlace | None]
    languages: NotRequired[list[str] | None]
    attached_to: NotRequired[int | str | None]
    evidence: NotRequired[list[PageEvidence] | None]


@_allow_extra
class PersonIdentifier(TypedDict):
    scheme: NotRequired[str | None]
    id: NotRequired[str | None]


@_allow_extra
class ProposedPerson(TypedDict):
    ref: NotRequired[str | None]
    name: NotRequired[str | None]
    aliases: NotRequired[list[str] | None]
    birth_year: NotRequired[int | None]
    death_year: NotRequired[int | None]
    identifiers: NotRequired[list[PersonIdentifier] | None]
    note: NotRequired[str | None]
    evidence: NotRequired[list[PageEvidence] | None]


# --- Eksemplarid (submit_exemplar_proposal) -------------------------------------------

@_allow_extra
class Convolute(TypedDict):
    reference: NotRequired[str | None]
    position: NotRequired[int | None]
    total: NotRequired[int | None]
    contents: NotRequired[str | None]


@_allow_extra
class Reproduction(TypedDict):
    kind: NotRequired[str | None]
    of: NotRequired[str | None]


@_allow_extra
class ExemplarFields(TypedDict):
    holder: NotRequired[str | None]
    shelfmark: NotRequired[str | None]
    url: NotRequired[str | None]
    condition: NotRequired[str | None]
    binding: NotRequired[str | None]
    provenance: NotRequired[str | None]
    notes: NotRequired[str | None]
    convolute: NotRequired[Convolute | None]
    reproduction: NotRequired[Reproduction | None]


@_allow_extra
class ExemplarBase(TypedDict):
    """Praegune väärtus get_work_exemplars'ist; puuduv = null."""
    holder: NotRequired[str | None]
    shelfmark: NotRequired[str | None]
    url: NotRequired[str | None]
    condition: NotRequired[str | None]
    binding: NotRequired[str | None]
    provenance: NotRequired[str | None]
    notes: NotRequired[str | None]
    convolute: NotRequired[Convolute | None]
    reproduction: NotRequired[Reproduction | None]


@_allow_extra
class ExemplarSource(TypedDict):
    kind: str
    ref: str
    quote: str


@_allow_extra
class ExemplarRow(TypedDict):
    op: str
    exemplar_id: NotRequired[str | None]
    fields: NotRequired[ExemplarFields | None]
    base: NotRequired[ExemplarBase | None]
    source: NotRequired[ExemplarSource | None]


# --- Teose metaandmed (submit_work_metadata_proposal) -------------------------------

@_allow_extra
class MetadataSource(TypedDict):
    kind: str
    ref: NotRequired[str | None]
    page: NotRequired[int | None]
    quote: NotRequired[str | None]


@_allow_extra
class MetadataRow(TypedDict):
    """`value`/`seen` kuju sõltub väljast (string, objekt, massiiv või null) — server kontrollib."""
    op: str
    field: str
    value: NotRequired[Any]
    seen: NotRequired[Any]
    sources: NotRequired[list[MetadataSource] | None]
    note: NotRequired[str | None]


# --- Isikukaart (submit_person_enrichment_proposal) -----------------------------------

@_allow_extra
class EnrichmentDate(TypedDict):
    date: NotRequired[str | None]
    precision: NotRequired[str | None]
    bound: NotRequired[str | None]
    calendar: NotRequired[str | None]
    is_circa: NotRequired[bool | None]


@_allow_extra
class EnrichmentEvidence(TypedDict):
    source_kind: NotRequired[str | None]
    work_id: NotRequired[str | None]
    page: NotRequired[int | None]
    printed_page: NotRequired[str | int | None]
    part_id: NotRequired[str | None]
    source_id: NotRequired[str | None]
    locator: NotRequired[str | None]
    quote: NotRequired[str | None]


@_allow_extra
class EntryLabels(TypedDict):
    et: NotRequired[str | None]
    en: NotRequired[str | None]


@_allow_extra
class RegistryEntry(TypedDict):
    key: NotRequired[str | None]
    labels: NotRequired[EntryLabels | None]
    id: NotRequired[str | None]
    variants: NotRequired[list[str] | None]
    type: NotRequired[str | None]
    place_key: NotRequired[str | None]


@_allow_extra
class SourceAdd(TypedDict):
    text: NotRequired[str | None]
    work_id: NotRequired[str | None]
    page: NotRequired[int | None]
    printed_page: NotRequired[str | int | None]
    part_id: NotRequired[str | None]
    note: NotRequired[str | None]
    source_kind: NotRequired[str | None]
    source_id: NotRequired[str | None]
    locator: NotRequired[str | None]


# Funktsionaalne kuju: `from` on Pythoni võtmesõna. Kõigi liikide võtmete ühend —
# milline võti millisele liigile kuulub, kontrollib server (enrichment_kinds._KEYS).
EnrichmentItem = TypedDict("EnrichmentItem", {
    "kind": str,
    # amet / haridus
    "match_status": NotRequired[str | None],
    "raw_occupation": NotRequired[str | None],
    "raw_institution": NotRequired[str | None],
    "occupation_key": NotRequired[str | None],
    "institution_key": NotRequired[str | None],
    "occupation_variant": NotRequired[str | None],
    "institution_variant": NotRequired[str | None],
    "occupation_entry": NotRequired[RegistryEntry | None],
    "institution_entry": NotRequired[RegistryEntry | None],
    "edu_type": NotRequired[str | None],
    "existing_index": NotRequired[int | None],
    "date_from": NotRequired[EnrichmentDate | None],
    "date_to": NotRequired[EnrichmentDate | None],
    "place_key": NotRequired[str | None],
    # sünd / surm
    "date": NotRequired[EnrichmentDate | None],
    # sugu, alias
    "value": NotRequired[str | None],
    # elulugu
    "lang": NotRequired[str | None],
    "text": NotRequired[str | None],
    "base_hash": NotRequired[str | None],
    "sources_add": NotRequired[list[SourceAdd] | None],
    # tegutsemisaeg
    "year_from": NotRequired[int | None],
    "year_to": NotRequired[int | None],
    # nimi
    "label": NotRequired[str | None],
    "type": NotRequired[str | None],
    "from": NotRequired[int | None],
    "to": NotRequired[int | None],
    # seisus, konfessioon, ID
    "id": NotRequired[str | None],
    "scheme": NotRequired[str | None],
    # seos
    "name": NotRequired[str | None],
    "type_id": NotRequired[str | None],
    "target_id": NotRequired[str | None],
    "evidence": NotRequired[list[EnrichmentEvidence] | None],
})
EnrichmentItem.__pydantic_config__ = _ALLOW
