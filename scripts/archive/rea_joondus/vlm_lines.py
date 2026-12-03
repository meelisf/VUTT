# Ühekordne katse: VL-mudel joondab transkriptsiooniread lehe pildil kastidega.
# Ainult stdlib (jookseb ka LOSSis ilma venv-ita).
# Kasutus: python3 vlm_lines.py gemini|openrouter|local MUDEL SISENDKAUST VÄLJUNDKAUST
# Võti: GEMINI_API_KEY / OPENROUTER_API_KEY keskkonnast või --env-fail.
import base64, glob, json, os, re, sys, time, urllib.request, urllib.error

PROMPT_STD = """This is a scanned page of an early modern book or manuscript. Below is the diplomatic transcription of the page, one physical line per numbered row (marginal notes, headers, catchwords and signatures may be included as separate rows).

For EVERY numbered row, locate that line of writing on the image and return its bounding box.
Ignore ornaments, initials, show-through from the other side of the paper and anything that is not in the transcription.
If several rows lie on the same physical line (e.g. a table row), give each row the box of its own part.

Return ONLY a JSON array, one object per row, in row order:
[{{"i": <row number>, "box": [ymin, xmin, ymax, xmax]}}, ...]
Coordinates are normalized to 0-1000 relative to the image (0,0 = top-left).

Transcription:
{lines}"""


PROMPT_NATIVE = """Locate every line of the transcription below on the page image. The transcription is diplomatic, one physical line per numbered row.
Output one entry per numbered row, in the same order, and nothing else. Ignore ornaments, initials, show-through and anything not in the transcription.
Format: a JSON array of {{"bbox_2d": [x1, y1, x2, y2], "label": "<row number>"}}

Transcription:
{lines}"""
PROMPT = PROMPT_NATIVE if os.environ.get('NATIVE') else PROMPT_STD


def load_env(path):
    if path and os.path.exists(path):
        for ln in open(path):
            if '=' in ln and not ln.lstrip().startswith('#'):
                k, v = ln.strip().split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))


def post(url, body, headers):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json', **headers})
    return json.load(urllib.request.urlopen(req, timeout=300))


def call(provider, model, img_b64, prompt):
    if provider == 'gemini':
        r = post(f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                 {'contents': [{'parts': [{'inline_data': {'mime_type': 'image/jpeg', 'data': img_b64}}, {'text': prompt}]}],
                  'generationConfig': {'responseMimeType': 'application/json', 'temperature': 0}},
                 {'x-goog-api-key': os.environ['GEMINI_API_KEY']})
        return r['candidates'][0]['content']['parts'][0]['text'], r.get('usageMetadata')
    if provider == 'local':
        # llama-server (LOSS), OpenAI-ühilduv; aadress LOCAL_URL, nt http://127.0.0.1:8080
        r = post(os.environ.get('LOCAL_URL', 'http://127.0.0.1:8080') + '/v1/chat/completions',
                 {'model': model, 'temperature': 0, 'max_tokens': 4096,
                  'chat_template_kwargs': {'enable_thinking': False},
                  'messages': [{'role': 'user', 'content': [
                      {'type': 'image_url', 'image_url': {'url': f'data:image/jpeg;base64,{img_b64}'}},
                      {'type': 'text', 'text': prompt}]}]}, {})
        return r['choices'][0]['message']['content'], r.get('usage')
    r = post('https://openrouter.ai/api/v1/chat/completions',
             {'model': model, 'temperature': 0, 'reasoning': {'enabled': False},
              'messages': [{'role': 'user', 'content': [
                  {'type': 'image_url', 'image_url': {'url': f'data:image/jpeg;base64,{img_b64}'}},
                  {'type': 'text', 'text': prompt}]}]},
             {'Authorization': f"Bearer {(os.environ.get('OPENROUTER_API_KEY') or os.environ['OPENROUTER_API'])}"})
    return r['choices'][0]['message']['content'], r.get('usage')


def parse(text):
    # leebe: iga objekt eraldi (väike mudel jätab vahel koma vahele)
    out = []
    for m in re.finditer(r'"bbox_2d"\s*:\s*\[([^\]]+)\]\s*,\s*"label"\s*:\s*"(\d+)', text):
        try:
            box = [float(v) for v in m.group(1).split(',')][:4]
            if len(box) == 4: out.append({'i': int(m.group(2)), 'box': box})
        except ValueError:
            pass
    if out: return out
    for m in re.finditer(r'"i"\s*:\s*(\d+)[^\[]*?"box"\s*:\s*\[([^\]]+)\]', text):
        try:
            box = [float(v) for v in m.group(2).split(',')][:4]
            if len(box) == 4: out.append({'i': int(m.group(1)), 'box': box})
        except ValueError:
            pass
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--env=')]
    for a in sys.argv[1:]:
        if a.startswith('--env='): load_env(a[6:])
    provider, model, src, out = args
    os.makedirs(out, exist_ok=True)
    for img in sorted(glob.glob(f'{src}/*.jpg')):
        stem = os.path.basename(img)[:-4]
        dst = f'{out}/{stem}.json'
        if os.path.exists(dst): continue
        lines = open(img[:-4] + '.lines').read().split('\n')
        prompt = PROMPT.format(lines='\n'.join(f'{i + 1}. {l}' for i, l in enumerate(lines)))
        b64 = base64.b64encode(open(img, 'rb').read()).decode()
        t0 = time.time()
        text, usage, boxes = '', None, []
        for attempt in range(4):
            try:
                text, usage = call(provider, model, b64, prompt)
                break
            except urllib.error.HTTPError as e:
                text = f'VIGA: {e}'
                if e.code == 429: time.sleep(20 * (attempt + 1)); continue
                break
            except Exception as e:
                text = f'VIGA: {e}'; break
        boxes = parse(text)
        json.dump({'model': model, 'seconds': round(time.time() - t0, 1), 'usage': usage, 'n_lines': len(lines),
                   'boxes': boxes, 'raw': text}, open(dst, 'w'), ensure_ascii=False, indent=1)
        print(stem, len(boxes), '/', len(lines), f'{time.time() - t0:.0f}s', flush=True)


main()
