# 0090 — Väline MCP-kasutaja saab avaliku tenant-tokeni, mitte serveri otsinguvõtit

**Staatus:** vastu võetud, teostatud (2026-11-30).

## Kontekst

MCP-server (`mcp/`) käib VUTT-i vastu `VUTT_MEILI_SEARCH_KEY`-ga. Seni oli see alati
serveri `MEILI_SEARCH_KEY`, mis on kolm asja korraga:

- Meili otsinguvõti, mis näeb KÕIKI teoseid (ka piiratud kogudes);
- saidi tenant-tokenite allkirjastamisvõti (`meilisearch_ops.generate_meili_token`);
- `/mcp/work-sets` admini-luba (ADR 0042 täiendus 2026-11-15).

Välisele kasutajale (doktorant) selle andmine tähendaks: leke paljastab piiratud kogud ja
vahetus puudutab kogu saiti; ühe inimese ligipääsu ei saa eraldi tühistada.

## Otsus

1. **Välisele kasutajale antakse tenant-token**, mille teeb `scripts/mcp_tenant_token.py`
   (jookseb backendi konteineris master-võtmega):
   - Meilis luuakse kasutajale oma võti `mcp-<nimi>`: `actions: ["search"]`, indeksid
     `teosed` + `kirjad`, `expiresAt` = tokeni aegumine.
   - Token allkirjastatakse SELLE võtmega ja kannab sisselogimata kasutaja reeglit
     (`sign_tenant_token(…, user=None, …)` → `_access_rule(None)`): ainult avalik korpus.
     Reegel tuleb samast funktsioonist kui saidi tokenil — eraldi filtrit ei kirjutata.
   - Tühistus = `revoke` (võtme kustutus). Saidi otsing ja serveri võti ei muutu.
2. **MCP koodi ei muudeta**: token läheb `VUTT_MEILI_SEARCH_KEY`-sse, klient saadab ta
   Meilile `Bearer`-ina nagu võtmegi.
3. **`/mcp/work-sets` on serveri võtmeta anonüümne**, mitte 401: avalikud kogud ja neist
   avalikud teosed (`can_view_set` / `search_visible_work_ids` `user=None`-ga) — sama,
   mis sisselogimata veebikasutajal `GET /work-sets` kaudu. Mitte-avalik kogu → 404 nagu
   puuduv. Admini-luba ainult serveri võtme täpse vastega.

## Teadlikud piirangud

- Backend ei tea, kellele tenant-token kuulub: väline kasutaja ei näe oma liikmete-kogu
  ega piiratud kogusid. Kasutajapõhine MCP-token (päringud kasutaja enda õigustega,
  tühistus `/admin`-is) on eraldi projekt.
- Ettepanekute tööriistad (`submit_*`, `get_page_source`) vajavad endiselt agendikoodi
  (ADR 0058); kood on seotud selle loonud kasutajaga.
