# Joonistab mudeli kastid pildile + rea alguse; kokkuvõte järjestuse kohta
import json, sys, glob, os
from PIL import Image, ImageDraw, ImageFont
F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 13)
XYXY = '--xyxy' in sys.argv
res, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
for j in sorted(glob.glob(f'{res}/*.json')):
    stem = os.path.basename(j)[:-5]; r = json.load(open(j))
    im = Image.open(f'in/{stem}.jpg').convert('RGB'); W, H = im.size
    lines = open(f'in/{stem}.lines').read().split('\n')
    d = ImageDraw.Draw(im, 'RGBA'); prev = -1; inv = 0
    for k, b in enumerate(r['boxes']):
        try:
            v = [q / 1000 for q in b['box']]; i = int(b['i'])
            x0, y0, x1, y1 = v if XYXY else (v[1], v[0], v[3], v[2])
            x0, x1 = sorted((x0, x1)); y0, y1 = sorted((y0, y1))
        except Exception: continue
        if y0 < prev - 0.01: inv += 1
        prev = y0
        col = [(255, 170, 0), (0, 170, 255)][k % 2]
        d.rectangle([x0 * W, y0 * H, x1 * W, y1 * H], outline=col + (255,), width=2, fill=col + (40,))
        d.text((x0 * W + 2, y1 * H - 1), f'{i}: {lines[i - 1][:40] if 0 < i <= len(lines) else "?"}', fill=(200, 0, 0, 255), font=F)
    head = f"{stem} · {r['model']} · kaste {len(r['boxes'])}/{r['n_lines']} · järjestusest väljas {inv} · {r['seconds']} s"
    d.rectangle([0, 0, W, 18], fill=(255, 255, 255, 235)); d.text((4, 2), head, fill=(0, 0, 0), font=F)
    im.save(f'{out}/{stem}.jpg', quality=85); print(head)
