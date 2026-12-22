# Pildiredaktorid — invariandid

Kehtib ka failidele `src/components/PageImageEditorModal.tsx` ja `src/pages/upload/components/SplitPageDetail.tsx`. Serveripool (lehe teisendus, ootel plaan): `server/CLAUDE.md`.
Juurfail: `/CLAUDE.md` (üks rida reegli kohta). Põhjendused: `docs/decisions/`.

**Kaks pildiredaktorit — muudatus tuleb teha MÕLEMAS (ADR 0049)** — teose halduse
`PageImageEditorModal` ja upload'i `SplitPageDetail` on kaks vaadet ühe tööriistakomplekti
peal ja peavad kasutajale tunduma ühesugused. Ühine on `src/components/pagePrep/`
(`useCropBox`, `CropOverlay`, `EditToolbar`, `PendingOutline`, `PendingGroup`,
`PageNavFooter`, `PageFilmstrip`, `SplitGuide`, `splitGeometry`, `RotateButtons`, `geometry`): sinna käib KÕIK, mis on mõlemal sama (tööriistaribad, kontuurid,
kasti loogika) — ära kopeeri oma versiooni. Muudad ühist osa → ava ja kontrolli MÕLEMAT vaadet
(`/work/<id>/manage` → lehe redaktor ja `/upload` → poolitusvaade); muudad ühes vaates midagi, mis
võiks olla mõlemas → tee mõlemasse või kirjuta, miks mitte. Päris ühte moodulisse neid ei panda:
andmeallikas (upload: plaan + 100 DPI eelvaade; haldus: ootel plaan + serveri eelvaade pileti
kaudu) ja haldusele omased toimingud (asenda pilt, taasta originaal, eksemplari päritolu) erinevad.
Päis (ootel-kapsel), tööriistaveerg, pisipiltide riba ja jalus on ühised; sõnastus elab `common:pagePrep`-is, mitte kummagi vaate nimeruumis. Vaatele omane: halduses „Rakenda kõik", asenda pilt, taasta originaal; upload'is „Välista leht" (päises) ja „Edasi" (apply).
