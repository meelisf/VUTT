# 0090 — Väline MCP-kasutaja saab avaliku tenant-tokeni, mitte serveri otsinguvõtit

**Staatus:** vastu võetud, teostatud (2026-11-30); otsuse p 1–2 asendatud täiendusega 2026-12-04.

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

## Täiendus 2026-12-04: väline kasutaja ei vaja tokenit

Nimeline token (p 1) osutus asjatuks: ta kandis SAMA reeglit (`_access_rule(None)`) kui
token, mille sait annab igale sisselogimata külastajale (`GET /api/files/api/meili-token`,
1 h). Tühistus ei kaitsnud midagi — tühistatud kasutaja saab samad andmed veebist. Pikka
tokenit oli aga vaja tavakanali kaudu edasi anda ja kopeerida.

1. **`VUTT_MEILI_SEARCH_KEY` on valikuline.** Võtmeta käivitub MCP anonüümses režiimis:
   klient küsib avaliku tokeni ise, hoiab seda JWT `exp`-ini (2 min varuga) ja küsib 401/403
   järel ühe korra uue (`mcp/vutt_mcp/client.py`). `/mcp/work-sets` saab päise
   `X-Vutt-Search-Key`-ta päringu → anonüümne (p 3 kehtib).
2. **`scripts/mcp_tenant_token.py` on eemaldatud** (ainus loodud võti `mcp-doktorant-ove`
   tühistati enne). Backendi ei muudetud.
3. Serveri võti jääb adminile (piiratud kogud, kõik töökollektsioonid).

Kasutajapõhine MCP-ligipääs (oma õigused, liikmete-kogud) on endiselt eraldi projekt.
