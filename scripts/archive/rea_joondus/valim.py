# Rea joonduse partii kihitatud valim (#897) inventuur.py väljundist.
# Kasutus: python3 valim.py inventuur.tsv valim.tsv [--privaatne] [--kinnitatud] [--kasikiri=N --trukis=N]
# --kinnitatud: ainult Valmis/Annoteeritud/Parandatud — Toores tekstis on vana mudeli
# valed reavahetused (poolitus rea lõpus kokku kirjutatud), mis õpetaks valesti joondama.
# Kihid: tüüp × sajand × keelerühm × paigutus; kvoot ∝ √(kihi suurus) tüübi eelarve sees.
# Marginaalia- ja numbrilehed (tabelid) kolmekordse kaaluga; teose lagi max(2, √lehti / 2)
# (avalikke käsikirjateoseid on ~170, suured köited 300–700 lk mitme kirjutajaga).
import collections, csv, math, random, sys

SEED = 20261203
EELARVE = {'Q87167': 550, 'Q1261026': 450}   # käsikiri, trükis
HOLDOUT = 50


def teose_lagi(n_lehti):
    return max(2, round(math.sqrt(n_lehti) / 2))


# Katse 2/3 lehed jäävad välja (võrdlusalus, mitte treening)
KATSELEHED = {('8tmwgd', '1'), ('j3u24o', '21'), ('jbc88t', '10'), ('klwtxd', '8'), ('o17ekb', '415'),
              ('occgcn', '1'), ('occgcn', '2'), ('or8dxu', '1'), ('or8dxu', '4'), ('szbnsm', '20'),
              ('wm6fhd', '6'), ('zyxaki', '5')}

args = [a for a in sys.argv[1:] if not a.startswith('--')]
privaatne = '--privaatne' in sys.argv
kinnitatud = '--kinnitatud' in sys.argv
for a in sys.argv[1:]:
    if a.startswith('--kasikiri='): EELARVE['Q87167'] = int(a.split('=')[1])
    if a.startswith('--trukis='): EELARVE['Q1261026'] = int(a.split('=')[1])
rows = list(csv.DictReader(open(args[0], encoding='utf-8'), delimiter='\t'))


def sajand(r):
    y = r['year'][:4]
    if not y.isdigit():
        return '?'
    c = int(y) // 100 + 1
    return '≤16' if c <= 16 else '≥19' if c >= 19 else str(c)


def keel(r):
    L = set(filter(None, r['languages'].split(',')))
    if not L:
        return '?'
    if len(L) > 1:
        return 'mitu'
    return next(iter(L)) if L & {'lat', 'deu', 'swe', 'est'} else 'muu'


def paigutus(r):
    w, h = int(r['img_w'] or 0), int(r['img_h'] or 0)
    return 'topelt' if h and w > h * 1.05 else 'üksik'


def kaal(r):
    eri = int(r['n_marg']) > 0 or float(r['digit_share']) > 0.15
    return 3.0 if eri else 1.0


kandidaadid = [r for r in rows
               if r['type'] in EELARVE and int(r['n_lines']) >= 3
               and (privaatne or r['public'] == '1')
               and (not kinnitatud or r['status'] in ('Valmis', 'Annoteeritud', 'Parandatud'))
               and (r['work_id'], r['page']) not in KATSELEHED]
lehti_teoses = collections.Counter(r['work_id'] for r in kandidaadid)
kihid = collections.defaultdict(list)
for r in kandidaadid:
    kihid[(r['type'], sajand(r), keel(r), paigutus(r))].append(r)

rng = random.Random(SEED)
valitud, teosed = [], collections.Counter()
for tyyp, eelarve in EELARVE.items():
    tk = {k: v for k, v in kihid.items() if k[0] == tyyp}
    juur = {k: math.sqrt(len(v)) for k, v in tk.items()}
    s = sum(juur.values())
    kvoot = {k: max(1, round(eelarve * j / s)) for k, j in juur.items()}
    # ümardusvea parandus suurimate kihtide arvelt
    while sum(kvoot.values()) > eelarve:
        k = max(kvoot, key=kvoot.get); kvoot[k] -= 1
    while sum(kvoot.values()) < eelarve:
        k = max(juur, key=lambda k: juur[k] - kvoot[k] / (eelarve / s)); kvoot[k] += 1
    jaak = 0
    for k in sorted(tk, key=lambda k: len(tk[k])):   # väikesed enne: nende puudujääk kandub edasi
        pool = tk[k][:]
        # kaalutud juhuslik järjestus (Efraimidis–Spirakis)
        pool.sort(key=lambda r: -rng.random() ** (1 / kaal(r)))
        vaja, saadud = kvoot[k] + jaak, 0
        for r in pool:
            if saadud >= vaja:
                break
            if teosed[r['work_id']] >= teose_lagi(lehti_teoses[r['work_id']]):
                continue
            teosed[r['work_id']] += 1
            r['kiht'] = '|'.join(k[1:])
            valitud.append(r); saadud += 1
        jaak = vaja - saadud
    # teine ring: kihtide puudujääk tüübi eelarve piires kihtideüleselt täis
    juba = {id(r) for r in valitud}
    pool = [r for v in tk.values() for r in v if id(r) not in juba]
    pool.sort(key=lambda r: -rng.random() ** (1 / kaal(r)))
    puudu = eelarve - sum(r['type'] == tyyp for r in valitud)
    for r in pool:
        if puudu <= 0:
            break
        if teosed[r['work_id']] >= teose_lagi(lehti_teoses[r['work_id']]):
            continue
        teosed[r['work_id']] += 1
        r['kiht'] = '|'.join((sajand(r), keel(r), paigutus(r))) + '|täide'
        valitud.append(r); puudu -= 1

rng.shuffle(valitud)
# holdout: terved teosed, et hindamislehe naaberleht ei oleks treeningus
ho_teosed, holdout = set(), 0
for r in valitud:
    if holdout >= HOLDOUT:
        break
    if r['work_id'] not in ho_teosed:
        ho_teosed.add(r['work_id'])
        holdout += teosed[r['work_id']]
for r in valitud:
    r['osa'] = 'holdout' if r['work_id'] in ho_teosed else 'treening'

cols = list(rows[0].keys()) + ['kiht', 'osa']
with open(args[1], 'w', encoding='utf-8', newline='') as f:
    w = csv.DictWriter(f, fieldnames=cols, delimiter='\t')
    w.writeheader()
    for r in sorted(valitud, key=lambda r: (r['osa'], r['type'], r['work_id'], int(r['page']))):
        w.writerow(r)

C = collections.Counter
print(f'valitud {len(valitud)} lehte, {len(teosed)} teost; '
      f'holdout {sum(r["osa"] == "holdout" for r in valitud)} lehte / {len(ho_teosed)} teost')
for nimi, f in [('tüüp', lambda r: 'käsikiri' if r['type'] == 'Q87167' else 'trükis'),
                ('sajand', sajand), ('keel', keel), ('paigutus', paigutus),
                ('marginaalia', lambda r: int(r['n_marg']) > 0),
                ('numbrid >15 %', lambda r: float(r['digit_share']) > 0.15),
                ('staatus', lambda r: r['status'] or '?'),
                ('kogu', lambda r: (r['collections'].split(',')[0] or '-'))]:
    print(f'{nimi:14}', dict(C(f(r) for r in valitud).most_common()))
