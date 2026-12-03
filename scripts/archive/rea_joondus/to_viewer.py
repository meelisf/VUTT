# Mudelite väljund → töölaua katse-JSON (rea-joondus.local/<allikas>.json, ainult dev).
# Kasutus: python3 to_viewer.py SISENDKAUST(in/) VÄLJUNDKAUST(out_x/) ALLIKAS SIHTKAUST [--yxyx]
# Koordinaatide järjekord tuvastatakse (tekstirea kast on laiem kui kõrge); --yxyx sunnib
# Gemini kuju (Gemini annab alati yxyx — tuvastus eksis sedelkataloogi/kitsaste ridade peal).
import json, glob, os, statistics, sys

pos = [a for a in sys.argv[1:] if not a.startswith('--')]
src, res, name, dst = pos[:4]
force_yxyx = '--yxyx' in sys.argv
out = {}
for j in sorted(glob.glob(f'{res}/*.json')):
    stem = os.path.basename(j)[:-5]
    wid, pg = stem.rsplit('_', 1)
    r = json.load(open(j))
    lines = open(f'{src}/{stem}.lines', encoding='utf-8').read().split('\n')
    raw = [(int(b['i']), [q / 1000 for q in b['box']]) for b in r['boxes'] if len(b.get('box', [])) == 4]
    # yxyx (Gemini kuju) vs xyxy (Qwen kuju): vali, kumma tõlgenduse korral on kastid laiad
    ratio = lambda f: statistics.median([abs(f(v)[2] - f(v)[0]) / max(1e-6, abs(f(v)[3] - f(v)[1])) for _, v in raw]) if raw else 0
    yxyx = lambda v: [v[1], v[0], v[3], v[2]]
    xyxy = lambda v: v
    conv = yxyx if force_yxyx or ratio(yxyx) >= ratio(xyxy) else xyxy
    boxes = [None] * len(lines)
    for i, v in raw:
        x0, y0, x1, y1 = conv(v)
        if 1 <= i <= len(lines):
            boxes[i - 1] = [round(min(x0, x1), 4), round(min(y0, y1), 4), round(max(x0, x1), 4), round(max(y0, y1), 4)]
    out[f'{wid}/{int(pg)}'] = {'model': name, 'format': 'yxyx' if conv is yxyx else 'xyxy', 'lines': lines, 'boxes': boxes}
os.makedirs(dst, exist_ok=True)
json.dump(out, open(f'{dst}/{name}.json', 'w', encoding='utf-8'), ensure_ascii=False)
print(name, {k: (v['format'], sum(b is not None for b in v['boxes'])) for k, v in out.items()})
