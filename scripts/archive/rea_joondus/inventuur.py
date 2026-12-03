# Lehtede inventuur rea joonduse partii valimiks (#897). AINULT LOEB.
# Jookseb backend-konteineris (serveri enda avalikkuse ja lehejärjekorra reegel):
#   ssh vutt 'docker exec -i vutt-backend nice -n 19 python3 -' < inventuur.py > inventuur.tsv
# Väljund: üks rida lehe kohta, TSV päisega, stdout'i.
import json, os, re, sys

from PIL import Image

from server.access_ops import is_work_public
from server.config import BASE_DIR
from server.meili_doc import enumerate_page_images

M_RE = re.compile(r'<m>')
F_RE = re.compile(r'<f>(.*?)</f>', re.S)
TAG_RE = re.compile(r'<[^>]+>')
COLS = ['work_id', 'page', 'file', 'type', 'genre', 'year', 'languages', 'collections', 'public',
        'status', 'n_lines', 'n_marg', 'n_chars', 'digit_share', 'f_share', 'img_w', 'img_h', 'title']
out = sys.stdout
out.write('\t'.join(COLS) + '\n')


def label(v):
    if isinstance(v, dict):
        return v.get('id') or v.get('label') or ''
    if isinstance(v, list):
        return ','.join(label(x) for x in v)
    return str(v or '')


n_works = 0
for slug in sorted(os.listdir(BASE_DIR)):
    d = os.path.join(BASE_DIR, slug)
    mp = os.path.join(d, '_metadata.json')
    if slug == 'config' or not os.path.isfile(mp):
        continue
    try:
        meta = json.load(open(mp, encoding='utf-8'))
    except Exception:
        continue
    n_works += 1
    common = [meta.get('id') or meta.get('work_id') or '', None, None,
              label(meta.get('type')), label(meta.get('genre')), str(meta.get('year') or ''),
              ','.join(meta.get('languages') or []), ','.join(meta.get('collections') or []),
              '1' if is_work_public(meta) else '0']
    title = re.sub(r'\s+', ' ', str(meta.get('title') or ''))[:80]
    for k, img in enumerate(enumerate_page_images(d), 1):
        stem = os.path.splitext(img)[0]
        try:
            status = json.load(open(os.path.join(d, stem + '.json'), encoding='utf-8')).get('status') or ''
        except Exception:
            status = ''
        try:
            text = open(os.path.join(d, stem + '.txt'), encoding='utf-8').read()
        except Exception:
            text = ''
        lines = [l for l in text.split('\n') if l.strip()]
        plain = TAG_RE.sub('', text)
        letters = sum(c.isalnum() for c in plain)
        digits = sum(c.isdigit() for c in plain)
        # fraktuuri osa tähtedest (ADR 0077: fraktuur on ALATI <f>-is)
        f_letters = sum(c.isalnum() for m in F_RE.finditer(text) for c in TAG_RE.sub('', m.group(1)))
        try:
            with Image.open(os.path.join(d, img)) as im:
                w, h = im.size
        except Exception:
            w = h = 0
        row = common[:]
        row[1], row[2] = str(k), img
        row += [status, str(len(lines)), str(sum(bool(M_RE.search(l)) for l in lines)),
                str(len(plain.strip())), f'{digits / letters:.3f}' if letters else '0',
                f'{f_letters / letters:.3f}' if letters else '0', str(w), str(h), title]
        out.write('\t'.join(row) + '\n')
print(f'teoseid {n_works}', file=sys.stderr)
