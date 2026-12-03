# Gemini vigase JSON-i parandus (#897): mõnel lehel jätab mudel `"box": [` vahele →
# `{"i": 96, 387, 122, 914]}` (96 = ymin, mitte rea number). Koordinaadid on korras:
# 5 arvu = i + kast, 4 arvu = kast (rea number järjekorrast). Kordused maha (esimene jääb).
# Kasutus: python3 paranda.py out_gemini/   — kirjutab `boxes` kohapeal üle, `raw` jääb.
import glob, json, re, sys

OBJ = re.compile(r'\{[^{}]*\}')
NUM = re.compile(r'-?\d+(?:\.\d+)?')

parandatud = 0
for f in sorted(glob.glob(sys.argv[1].rstrip('/') + '/*.json')):
    r = json.load(open(f))
    if len(r['boxes']) == r['n_lines'] or r['raw'].startswith('VIGA'):
        continue
    boxes, seen = [], set()
    for k, m in enumerate(OBJ.finditer(r['raw'])):
        nums = [float(x) for x in NUM.findall(m.group(0))]
        if len(nums) == 5:
            i, box = int(nums[0]), nums[1:]
        elif len(nums) == 4:
            i, box = len(boxes) + 1, nums      # rea number puudub → järjekord
        else:
            continue
        if i in seen:
            continue
        seen.add(i)
        boxes.append({'i': i, 'box': box})
    if len(boxes) > len(r['boxes']):
        print(f'{f}: {len(r["boxes"])} → {len(boxes)} / {r["n_lines"]}')
        r['boxes'], r['parse'] = boxes, 'paranda.py'
        json.dump(r, open(f, 'w'), ensure_ascii=False, indent=1)
        parandatud += 1
print('parandatud', parandatud)
