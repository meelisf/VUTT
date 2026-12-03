# Rea joonduse partii valim AINULT kinnitatud lehtedest (#897, kasutaja 2026-12-03):
# Toores tekstis on vana mudeli valed reavahetused; Valmis lehed õpetavad ka marginaalia käitumist.
# Käsikirjad rühmade kaupa (Kant, Klinger, konstitutsioonid, EMIL, muu, [vennastekogudus]);
# trükised fraktuur ≈ antiikva (fraktuur = <f>-i osa tähtedest > 50 %, ADR 0077).
# Kasutus: python3 valim_kinnitatud.py inventuur.tsv valim.tsv [--privaatne]
import collections, csv, random, sys

SEED = 20261203
HOLDOUT = 50
KINNITATUD = ('Valmis', 'Annoteeritud', 'Parandatud')
KATSELEHED = {('8tmwgd', '1'), ('j3u24o', '21'), ('jbc88t', '10'), ('klwtxd', '8'), ('o17ekb', '415'),
              ('occgcn', '1'), ('occgcn', '2'), ('or8dxu', '1'), ('or8dxu', '4'), ('szbnsm', '20'),
              ('wm6fhd', '6'), ('zyxaki', '5')}

args = [a for a in sys.argv[1:] if not a.startswith('--')]
privaatne = '--privaatne' in sys.argv
rows = [r for r in csv.DictReader(open(args[0], encoding='utf-8'), delimiter='\t')
        if r['status'] in KINNITATUD and int(r['n_lines']) >= 3
        and (privaatne or r['public'] == '1') and (r['work_id'], r['page']) not in KATSELEHED]

kasikiri = lambda r: r['type'] == 'Q87167'
fraktuur = lambda r: float(r['f_share']) > 0.5
topelt = lambda r: int(r['img_h'] or 0) and int(r['img_w']) > int(r['img_h']) * 1.05
kogu = lambda r: r['collections'].split(',')[0]

# (rühm, valik, kvoot, teose lagi) — järjekord loeb: esimene sobiv rühm võtab lehe
RUHMAD = [
    ('kant', lambda r: kasikiri(r) and r['work_id'] == '65fgpj', 250, None),
    ('klinger', lambda r: kasikiri(r) and kogu(r) == 'klingeriana', 100, None),
    ('konstitutsioonid', lambda r: kasikiri(r) and 'onstitu' in r['title'], 60, None),
    ('emil', lambda r: kasikiri(r) and kogu(r) == 'emil-manuskriptid', 40, 6),
    ('vennastekogudus', lambda r: kasikiri(r) and kogu(r) == 'vennastekoguduse-materjalid', 150, 12),
    ('käsikiri muu', kasikiri, 60, 6),
    ('fraktuur', lambda r: not kasikiri(r) and fraktuur(r), 200, None),
    ('antiikva üksik', lambda r: not kasikiri(r) and not topelt(r), 130, 3),
    ('antiikva topelt', lambda r: not kasikiri(r) and topelt(r), 100, 2),
]

rng = random.Random(SEED)
ruhm_lehed = collections.defaultdict(list)
for r in rows:
    for nimi, f, *_ in RUHMAD:
        if f(r):
            ruhm_lehed[nimi].append(r); break


def uhtlaselt(pool, n, lagi):
    """n lehte ühtlaselt üle teose(te) (eri kirjad/kirjutajad), marginaaliaga lehed eelistatud."""
    pool = sorted(pool, key=lambda r: (r['work_id'], int(r['page'])))
    if lagi:  # teose kaupa ühtlane lagi, siis ühtlane samm
        per = collections.defaultdict(list)
        for r in pool:
            per[r['work_id']].append(r)
        pool = []
        for v in per.values():
            samm = max(1, len(v) / lagi)
            pool += [v[int(i * samm)] for i in range(min(lagi, len(v)))]
    if len(pool) <= n:
        return pool
    samm = len(pool) / n
    out = []
    for i in range(n):
        aken = pool[int(i * samm):int((i + 1) * samm)] or [pool[int(i * samm)]]
        marg = [r for r in aken if int(r['n_marg']) > 0]
        out.append(rng.choice(marg if marg and rng.random() < 0.6 else aken))
    return out


valitud = []
for nimi, _, kvoot, lagi in RUHMAD:
    for r in uhtlaselt(ruhm_lehed[nimi], kvoot, lagi):
        r['ruhm'] = nimi
        valitud.append(r)

# holdout: terved väiksemad teosed (≤ 60 valitud lehte), et naaberleht poleks treeningus
teose_lehed = collections.Counter(r['work_id'] for r in valitud)
kandidaat_teosed = sorted({r['work_id'] for r in valitud if teose_lehed[r['work_id']] <= 60})
rng.shuffle(kandidaat_teosed)
ho, n = set(), 0
for w in kandidaat_teosed:
    if n >= HOLDOUT:
        break
    ho.add(w); n += teose_lehed[w]
for r in valitud:
    r['osa'] = 'holdout' if r['work_id'] in ho else 'treening'

cols = list(rows[0].keys()) + ['ruhm', 'osa']
with open(args[1], 'w', encoding='utf-8', newline='') as f:
    w = csv.DictWriter(f, fieldnames=cols, delimiter='\t')
    w.writeheader()
    for r in sorted(valitud, key=lambda r: (r['osa'], r['ruhm'], r['work_id'], int(r['page']))):
        w.writerow(r)

C = collections.Counter
print(f'valitud {len(valitud)} lehte, {len(teose_lehed)} teost; holdout {n} lehte / {len(ho)} teost')
print('rühm (valitud / saadaval):', {k: f'{v}/{len(ruhm_lehed[k])}' for k, v in C(r['ruhm'] for r in valitud).items()})
for nimi, f in [('marginaalia', lambda r: int(r['n_marg']) > 0), ('paigutus', lambda r: 'topelt' if topelt(r) else 'üksik'),
                ('sajand', lambda r: r['year'][:2] + 'xx' if r['year'] else '?'), ('keel', lambda r: r['languages'] or '?'),
                ('numbrid >15 %', lambda r: float(r['digit_share']) > 0.15), ('avalik', lambda r: r['public'])]:
    print(f'{nimi:14}', dict(C(f(r) for r in valitud).most_common(8)))
