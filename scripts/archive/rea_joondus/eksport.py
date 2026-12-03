# Rea joonduse partii eksport (#897). AINULT LOEB. Jookseb backend-konteineris, tar stdout'i:
#   ssh vutt "docker exec -i -e VALIM=$(cut -f1,2,3 valim.tsv | tail -n +2 | base64 -w0) vutt-backend \
#     nice -n 19 python3 -" < eksport.py | ssh loss 'mkdir -p X && tar -x -C X'
# Iga lehe kohta: {work_id}_{lk:04d}.jpg (pikem külg 1600 px), .lines (mudeli read), .meta.json.
# Read: märgendid maha; iga <m>…</m> plokk on eraldi rida (marginaalia on pildil eraldi kast).
import base64, hashlib, io, json, os, re, sys, tarfile

from PIL import Image

# serveri moodulid prindivad importimisel stdout'i — see rikuks tar-voo
TAR_OUT = sys.stdout.buffer
sys.stdout = sys.stderr
from server.config import BASE_DIR  # noqa: E402
from server.meili_doc import enumerate_page_images  # noqa: E402

MAX_SIDE = 1600
M_RE = re.compile(r'<m>(.*?)</m>', re.S)
TAG_RE = re.compile(r'<[^>]+>')

valim = [tuple(l.split('\t')[:3]) for l in base64.b64decode(os.environ['VALIM']).decode().splitlines() if l.strip()]
vaja = {w for w, _, _ in valim}
slug_of = {}
for slug in os.listdir(BASE_DIR):
    mp = os.path.join(BASE_DIR, slug, '_metadata.json')
    if slug == 'config' or not os.path.isfile(mp):
        continue
    try:
        wid = json.load(open(mp, encoding='utf-8')).get('id')
    except Exception:
        continue
    if wid in vaja:
        slug_of[wid] = slug


def clean(s):
    return re.sub(r'\s+', ' ', TAG_RE.sub('', s)).strip()


def rows_of(text):
    """Mudeli read + iga rea seos redaktoriga: doc-rida (1-põhine) ja liik."""
    lines, rows = [], []
    for n, raw in enumerate(text.split('\n'), 1):
        main = clean(M_RE.sub('', raw))
        if main:
            lines.append(main); rows.append({'doc_line': n, 'kind': 'main'})
        for m in M_RE.finditer(raw):
            t = clean(m.group(1))
            if t:
                lines.append(t); rows.append({'doc_line': n, 'kind': 'marg'})
    return lines, rows


tar = tarfile.open(fileobj=TAR_OUT, mode='w|')


def add(name, data):
    ti = tarfile.TarInfo(name); ti.size = len(data); tar.addfile(ti, io.BytesIO(data))


ok = vahele = 0
images_cache = {}
for wid, page, oodatud in valim:
    slug = slug_of.get(wid)
    if not slug:
        print(f'VAHELE {wid}/{page}: teost ei leitud', file=sys.stderr); vahele += 1; continue
    d = os.path.join(BASE_DIR, slug)
    imgs = images_cache.setdefault(wid, enumerate_page_images(d))
    k = int(page)
    if not 1 <= k <= len(imgs):
        print(f'VAHELE {wid}/{page}: lehte pole', file=sys.stderr); vahele += 1; continue
    img = imgs[k - 1]
    if img != oodatud:  # lehti on pärast inventuuri ümber järjestatud
        print(f'VAHELE {wid}/{page}: fail {img} ≠ inventuuri {oodatud}', file=sys.stderr); vahele += 1; continue
    stem_src = os.path.splitext(img)[0]
    try:
        text = open(os.path.join(d, stem_src + '.txt'), encoding='utf-8').read()
    except Exception:
        print(f'VAHELE {wid}/{page}: tekst puudub', file=sys.stderr); vahele += 1; continue
    lines, rows = rows_of(text)
    with Image.open(os.path.join(d, img)) as im:
        im = im.convert('RGB'); W, H = im.size
        s = MAX_SIDE / max(W, H)
        if s < 1:
            im = im.resize((round(W * s), round(H * s)), Image.LANCZOS)
        buf = io.BytesIO(); im.save(buf, 'JPEG', quality=90)
    stem = f'{wid}_{k:04d}'
    add(stem + '.jpg', buf.getvalue())
    add(stem + '.lines', '\n'.join(lines).encode('utf-8'))
    add(stem + '.meta.json', json.dumps({
        'work_id': wid, 'page': k, 'file': img, 'slug': slug,
        'text_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(),
        'orig_w': W, 'orig_h': H, 'rows': rows}, ensure_ascii=False).encode('utf-8'))
    ok += 1
tar.close()
print(f'eksporditud {ok}, vahele {vahele}', file=sys.stderr)
