# Redaktor — invariandid

Lehe vahetus (ADR 0010) ja salvestamata olek: `src/CLAUDE.md`. Fraktuur: `server/CLAUDE.md`.
Juurfail: `/CLAUDE.md` (üks rida reegli kohta). Põhjendused: `docs/decisions/`.

**Marginaalia (ADR 0003, 0009)** — iga sisuline füüsiline marginaaliarida on eraldi `<m>…</m>`
plokk; `<m>` on VÄLIMINE täg ega sisalda reavahetust. Järjestikused plokid koondatakse üheks
kaardiks ainult renderduses (`groupMarginaliaBlocks`). Normaliseerimine toimub **ainult
salvestamisel** (`normalize_marginalia_tags` — `<m>` väliseks + `strip_empty_tags`), MITTE elavalt
iga klahvivajutuse peal. Kopeeritud marginaalia-sisu on alati **plain**; vormingu määrab sihtkoht.

**CodeMirror `VuttMarkupExtension`** — paaristägid (`<i> <b> <f> <m> <hi> <ann>`) on
**mark-dekoratsioon + `atomicRanges`**, MITTE `Decoration.replace` (replace murdis plain-kursori
nooleliikumise, kuigi Shift+Nool töötas). Replace/widget on ainult `<pb/>`, `<lb/>` (ADR 0096) ja `<fn>…</fn>` jaoks.
`RangeSetBuilder.add()` nõuab `from ASC`, sama `from` korral `to ASC` (**mitte DESC**).
Replace-dekoratsioonid EI TOHI kattuda (`isReplace && r.from < lastReplaceEnd`); mark-dekoratsioonid
VÕIVAD — ära blokeeri neid `lastReplaceEnd`-iga. Naaber-atomic-vahemikke EI ühendata (kursor jäi
ühendatud vahemikku kinni). Orvud tägid koristab `vuttAutoSanitizer` (updateListener) — ainult
pärast userEvent-tehingut, `SANITIZE`-annotatsioon väldib rekursiooni.

Kustutamise eest kaitseb `marginaliaProtectionFilter` (`MarginaliaExtension.ts`): peidetud plokid
lõigatakse kasutaja muudatusest välja. See peab jääma `marginaliaExtension()` listis **viimaseks**
ja tegutseb ainult `Transaction.userEvent`-tehingutel; ümberkirjutatud tehing peab `effects`-id
kaasa võtma. `wrapWithTag` ja annotatsioonitegevused kasutavad `userEvent.of('input.format')` —
filtrid peavad selle läbi laskma.
