# Prosopograafia — invariandid

Kehtib ka frontendi `src/prosopography/` kohta.
Juurfail: `/CLAUDE.md` (üks rida reegli kohta). Põhjendused: `docs/decisions/`.

**Eluloo keeleväljad (ADR 0039)** — sisuvälja keel on VÄLJANIMES: `biography_et`,
`biography_en`, `aa_raw`. `biography` on skeemist eemaldatud ja `update_person`
lükkab ta tagasi (identne → vaikselt maha, erinev → 409). Vananemisankur
(`biography_et_src` / `biography_en_src`) kirjutatakse AINULT selgesõnalise
kinnituse peale (`_confirm_translation`) ja kannab **teise keele** teksti räsi;
`null` = „seost ei ole salvestatud", mitte „originaal". Ankru pop kliendi
sisendist on kohustuslik. Indeks kannab NELJA katget
(`biography_snippet_et/_en`, `notes_snippet`, `aa_snippet`) — varuvariandi valib
VAADE (`biographyChain.ts`), mitte indeks. AA-kirje ei ole KUNAGI eluloo
varuvariant, aga on katke ahela lõpp.

**Isikukaardi ülevaatus ja ID-d (ADR 0048)** — `review` on serveri väli: kõik kliendi
kirjutusteed läbivad `strip_server_fields`-i (ka `review.*` rajad). Kaardi salvestus
käib `_save_person_locked` kaudu — see uuendab `ext_id_index`-i samas kriitilises
sektsioonis. ID-lisav tee võtab `ext_id_claim_lock`-i ENNE `person_lock`-i.
Automaatrikastus täidab ainult tühja; välisallika päringut ei tehta luku all.
Uus isik ainult `create_person_checked` kaudu (`POST /prosopography/persons/create`).

**Isiku seosed (ADR 0056)** — seose liik tuleneb rollipaarist AINULT
`network_rules.classify_pair`-is (sümmeetriline); võrgustiku ehitaja on üks
(`network.build_person_network`) nii isikulehele kui `/persons` seoste kaardile.
`works_creators_index.json` kirjutab AINULT `update_work_facts` (tingimusteta,
`update_work_collections` kõrval); kogud ja `restricted` tulevad
`work_collections_index.json`-ist. Trükikoht EI OLE kohtumiskoht. Osadega teosel
paaritatakse ainult ühises ulatuses (teos↔teos, osa↔sama osa; #464) — ka klient.

**Ameti- ja asutuseregister (ADR 0059)** — identiteet on VUTT-i võti (`occupation_key`,
`institution_key`), Q-kood on valikuline ühilduvusväli. Seotud AMETI `label` on registrile tuntud nimi
(nimi või variant); muu sõnastus läheb salvestusel fakti `notes`-i („Allikas: …"), asutuse
sõnastust salvestus ei puutu. Fakti `notes` PEAB vormi mustandis olema — server asendab
loendi tervikuna (täiendus 2026-10-05). Ametil on kas
`institution_key` VÕI `place_key`, haridusel ainult `institution_key`; koht ajas elab
registrikirje `place_periods`-is, mitte isikufaktis. Registrikirje on admini eraldi
toiming (`save_config_with_git`); isikufakti kinnitamine EI loo kirjet, v.a agendi
ettepaneku kinnitus `registries.ensure` kaudu (luku all, sama Q → seotakse).

**Album Academicumi toorik** — `aa_raw` on KIRJE, mitte tekst: masinkopeeritud
struktureeritud allikakirje saksakeelsete lühenditega. Seda **ei tõlgita** ja
ta ei ole eluloo varuvariant. **Toimetatav** (2026-09-15): vormis oma väli,
`font-mono`, nähtav ainult AA-koodiga või juba täidetud kirjega isikul — AA on
niikuinii ainult AA-koodiga isikutel. Isikulehel on plokk kokkupandav; see
olek on VAATE mugavus ja seda ei salvestata.

**Isikute nimevariandid** — *Lorenz Luden* vs *Laurentius Ludenius*: admin salvestab Wikidata/GND
ID, `people_ops.py` tõmbab taustal aliased (`et, en, de, la`) → `person_aliases.json` →
`authors_text` Meilis. Otsing leiab kõik variandid, kuvatakse kanooniline nimi.

**`person_to_works.json` — kaks kirjutajat:** metaandmete rollid (autor jne) JA lehe-tägide
`mentioned`. **Kumbki ei tohi teise kirjeid pühkida.**
`/save` skannib `mentioned`-e ainult isikutägide muutusel (ADR 0055) — lehenumbreid nihutav
tee (järjestus, poolitus, lisamine, kustutamine, taaste) PEAB kutsuma `refresh_work_mentions`-it.
