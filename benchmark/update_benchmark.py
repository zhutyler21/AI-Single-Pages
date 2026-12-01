"""Build a model snapshot from Artificial Analysis's public leaderboard."""

import argparse
import base64
import math
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from html import escape
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen

SOURCE = 'https://artificialanalysis.ai/leaderboards/models'


class Leaderboard(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_table = False
        self.cells = []
        self.cell = None
        self.models = []
        self.skipped = 0

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == 'table':
            self.in_table = True
        if not self.in_table:
            return
        if tag == 'tr':
            self.cells = []
            self.vendor = ''
            self.model_path = ''
        if tag == 'td':
            self.cell = []
        if self.cell is not None and not self.cells and tag == 'img' and attrs.get('alt'):
            self.vendor = attrs['alt']
        if tag == 'a' and re.fullmatch(r'/models/[a-z0-9-]+', attrs.get('href', '')):
            self.model_path = attrs['href']

    def handle_endtag(self, tag):
        if tag == 'td' and self.cell is not None:
            self.cells.append(' '.join(''.join(self.cell).split()))
            self.cell = None
        if self.in_table and tag == 'tr' and len(self.cells) >= 3:
            name, score, dollars = self.cells[:3]
            if re.fullmatch(r'\d+(?:\.\d+)?', score) and re.fullmatch(r'\$[\d,.]+', dollars):
                cost = float(dollars[1:].replace(',', ''))
                if cost > 0 and self.vendor and self.model_path:
                    self.models.append({'name': name, 'vendor': self.vendor, 'score': float(score),
                                        'cost': cost, 'url': urljoin(SOURCE, self.model_path)})
                    return
            self.skipped += 1
        if tag == 'table':
            self.in_table = False

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def fetch(url):
    with urlopen(url, timeout=16) as response:
        return response.read().decode('utf-8')


def embedded_models(value):
    if isinstance(value, dict):
        if 'intelligenceIndex' in value and 'intelligenceIndexCostPerTask' in value:
            yield value
        for child in value.values():
            yield from embedded_models(child)
    elif isinstance(value, list):
        for child in value:
            yield from embedded_models(child)


def read_model_page(url, version):
    for attempt in range(2):
        try:
            page = fetch(url)
            if f'Intelligence Index {version}' not in page:
                raise ValueError('mismatched Intelligence Index version')
            models = {}
            for entry in re.findall(r'<script>self\.__next_f\.push\((.*?)\)</script>', page, re.S):
                packet = json.loads(entry)
                if len(packet) < 2 or not isinstance(packet[1], str):
                    continue
                for line in packet[1].splitlines():
                    if '"intelligenceIndexCostPerTask"' not in line:
                        continue
                    try:
                        payload = json.loads(line.partition(':')[2])
                    except json.JSONDecodeError:
                        continue
                    for record in embedded_models(payload):
                        if record.get('id'):
                            models[record['id']] = record
            return models
        except (OSError, ValueError) as error:
            if attempt == 1:
                print(f'Could not read {url}: {error}', flush=True)
    return {}


def fetch_snapshot():
    page = fetch(SOURCE)
    match = re.search(r'Intelligence Index (v\d+\.\d+\.\d+)', page)
    if not match:
        raise RuntimeError('Could not identify the published Intelligence Index version.')
    version = match.group(1)
    leaderboard = Leaderboard()
    leaderboard.feed(page)
    by_slug = {m['url'].rsplit('/', 1)[-1]: m for m in leaderboard.models}
    if len(by_slug) < 30:
        raise RuntimeError(f'Unexpected leaderboard coverage: {len(by_slug)} model families.')
    records = {}
    urls = [m['url'] for m in by_slug.values()]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for result in pool.map(lambda url: read_model_page(url, version), urls):
            for key, record in result.items():
                if key not in records or (record.get('release') and not records[key].get('release')):
                    records[key] = record
    models = []
    covered = set()
    for record in records.values():
        release = record.get('release') or {}
        slug = release.get('slug') or record.get('slug')
        if slug not in by_slug or record.get('deprecated'):
            continue
        cost = (record.get('intelligenceIndexCostPerTask') or {}).get('cost', {}).get('total')
        score = record.get('intelligenceIndex')
        if not isinstance(cost, (int, float)) or not cost > 0 or not isinstance(score, (int, float)):
            continue
        display = record.get('shortName') or record['name']
        tier = re.search(r'\((minimal|low|medium|high|xhigh|max|non-reasoning)(?:,|\))', display, re.I)
        effort = (record.get('effort') or {}).get('slug')
        if not effort:
            effort = tier[1].lower() if tier else ('r' if record.get('isReasoning') else 'nr')
        effort = effort.replace('non-reasoning', 'nr')
        models.append(dict(name=display, full_name=record['name'], vendor=by_slug[slug]['vendor'],
                           score=score, cost=cost, slug=slug, effort=effort, reasoning=bool(record.get('isReasoning')),
                           peak_pricing=(record.get('price1mInputTokens'), record.get('price1mOutputTokens'), record.get('cacheHitPrice'))))
        covered.add(slug)
    fallback = sorted(set(by_slug) - covered)
    for slug in fallback:
        model = by_slug[slug]
        original_name = model['name']
        models.append(dict(model, full_name=original_name, slug=slug, effort='', reasoning=None))
    if len(covered) < len(by_slug) * .75:
        raise RuntimeError(f'Insufficient detailed benchmark data: {len(covered)} / {len(by_slug)} families.')
    return version, models, len(by_slug), len(fallback)


def create_badge(vendor, color):
    label = escape(''.join(word[0] for word in vendor.split()[:2]).upper())
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">'
           f'<rect width="48" height="48" rx="11" fill="{color}"/><text x="24" y="31" text-anchor="middle" '
           f'font-family="Arial,sans-serif" font-weight="bold" font-size="19" fill="white">{label}</text></svg>')
    return 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode()


def make_ticks(xmin, xmax):
    ticks = {name: [] for name in ('major', 'secondary', 'tertiary', 'labels')}
    for exponent in range(math.floor(math.log10(xmin)), math.ceil(math.log10(xmax))):
        for step in range(10, 100):
            value = float(f'{step}e{exponent - 1}')
            if not xmin <= value <= xmax:
                continue
            if step == 10:
                ticks['major'].append({'value': value})
            elif step % 10 == 0:
                ticks['secondary'].append({'value': value})
            elif exponent < 0:
                ticks['tertiary'].append({'value': value})
            if step in (10, 20, 50):
                ticks['labels'].append({'value': value, 'text': f'${value:g}'})
    return ticks


def place_labels(points, dims):
    boxes = []
    marker_boxes = [(p['x'] - 21, p['y'] - 21, 42, 42) for p in points]

    def overlaps(a, b):
        return a[0] < b[0] + b[2] + 6 and a[0] + a[2] + 6 > b[0] and a[1] < b[1] + b[3] + 6 and a[1] + a[3] + 6 > b[1]

    for point in sorted(points, key=lambda p: (-p['score'], p['cost'])):
        x, y = point['x'], point['y']
        width = len(point['label']) * 17
        left = dims['plotLeft'] + 8
        right = dims['plotRight'] - width - 8
        candidates = []
        for dy in (offset for row in range(1, 13) for offset in (-1 - 43 * row, 43 * row - 20)):
            for dx in (23, -width-22, 85, -width-84, 185, -width-184, 335, -width-334):
                candidate = (max(left, min(right, x + dx)), y + dy, width, 34)
                if dims['plotTop'] + 7 <= candidate[1] <= dims['plotBottom'] - 42:
                    candidates.append(candidate)
        candidates.sort(key=lambda box: math.hypot(min(abs(box[0]-x), abs(box[0]+width-x)), box[1]-y))
        box = next((rect for rect in candidates if not any(overlaps(rect, earlier) for earlier in boxes)
                    and not any(overlaps(rect, marker) for marker in marker_boxes)),
                   (max(left, min(right, x + 22)), max(dims['plotTop'] + 8, y - 44), width, 34))
        boxes.append(box)
        label_x, label_y = box[:2]
        end_x = min(max(x, label_x), label_x + width)
        end_y = min(max(y, label_y), label_y + 34)
        distance = math.hypot(end_x - x, end_y - y)
        point.update(labelX=round(label_x, 3), labelY=round(label_y, 3), leader=None)
        if distance > 29:
            start_x = x + (end_x - x) * 21 / distance
            start_y = y + (end_y - y) * 21 / distance
            point['leader'] = (f'M {start_x:.3f} {start_y:.3f} Q {(start_x+end_x)/2:.3f} '
                               f'{(start_y+end_y)/2:.3f} {end_x:.3f} {end_y:.3f}')


def make_data(previous, version, snapshot_date, models, families, fallback, *, chinese=False):
    dims = previous['dimensions']
    xmin = min(m['cost'] for m in models) / 1.1
    xmax = max(m['cost'] for m in models) * 1.1
    ymax = math.ceil((max(m['score'] for m in models) + 2) / 5) * 5
    domain = dict(xmin=xmin, xmax=xmax, ymin=0, ymax=ymax)
    counts = Counter(m['vendor'] for m in models)
    displays = {c['name']: c['display'] for c in previous['creators']}
    colors = dict(previous['colors'])
    palette = ('#3875A0', '#7F5F22', '#325577', '#7554A0', '#277861', '#435982')
    for i, vendor in enumerate(sorted(set(counts) - set(colors))):
        colors[vendor] = palette[i % len(palette)]
    creators = [dict(name=v, display=displays.get(v, v), count=counts[v], color=colors[v])
                for v in sorted(counts, key=lambda v: (-counts[v], v.lower()))]
    logos = {v: previous['logos'][v] if v in previous['logos'] else create_badge(v, colors[v]) for v in counts}
    points = []
    scenarios = []
    for i, model in enumerate(sorted(models, key=lambda m: (m['cost'], -m['score'], m['name'])), 1):
        vendor = model['vendor']
        point = dict(id=f'model-{i}', sourceOrder=i, creator=vendor, creatorDisplay=displays.get(vendor, vendor),
                     shortName=model['name'], fullName=model['full_name'], label=model['name'], reasoning=model['reasoning'],
                     score=model['score'], cost=model['cost'], group=model['slug'], effort=model['effort'])
        points.append(point)
        peak = {'deepseek-v4-1-flash-1017': (0.3, 1.2, 0.006), 'deepseek-v4-pro-0813': (1.32, 3.96, 0.044),
                'deepseek-v4-pro': (1.32, 3.96, 0.044)}
        # Apply the 50% rate only when AA's token pricing matches DeepSeek's published peak figures.
        if model.get('peak_pricing') == peak.get(model['slug']) and model['slug'] in peak:
            name = model['name'] + ' · off-peak'
            scenarios.append(dict(point, id=f'scenario-{len(scenarios)}', shortName=name, fullName=name, label=name,
                                  cost=point['cost'] / 2, peakId=point['id'], scenario='off-peak'))
    if scenarios:
        xmin = min(xmin, min(p['cost'] for p in scenarios) / 1.1)
        domain['xmin'] = xmin
    for point in points + scenarios:
        x = dims['plotLeft'] + math.log(point['cost'] / xmin) / math.log(xmax / xmin) * (dims['plotRight']-dims['plotLeft'])
        y = dims['plotBottom'] - point['score'] / ymax * (dims['plotBottom']-dims['plotTop'])
        point.update(x=round(x, 3), y=round(y, 3))
    place_labels(points + scenarios, dims)
    if chinese:
        subtitle = (f'Artificial Analysis 智能指数 {version} · 数据采集于 {snapshot_date} · '
                    f'{families} 个模型系列、{len(points)} 个配置 · 黄线为性价比前沿')
        pricing_note = 'DeepSeek 低峰成本按官方峰时费率的 50% 估算，智能指数沿用峰时配置。'
    else:
        subtitle = (f'Artificial Analysis Intelligence Index {version} · Extracted {snapshot_date} · '
                    f'{len(points)} configurations from {families} families · Yellow line = Pareto frontier')
        pricing_note = 'DeepSeek off-peak is half of the official peak price. Scores are unchanged.'
    return dict(title=previous['title'], subtitle=subtitle, pricingNote=pricing_note,
                fallbackFamilies=fallback, dimensions=dims, domain=domain, ticks=make_ticks(xmin, xmax), colors=colors,
                creators=creators, effortOrder=dict(previous['effortOrder'], minimal=-0.5), models=points, scenarios=scenarios, logos=logos)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('date', help='snapshot date shown on the page, YYYY-MM-DD')
    cli.add_argument('template', type=Path)
    cli.add_argument('output', type=Path)
    args = cli.parse_args()
    template = args.template.read_text(encoding='utf-8')
    embedded = re.search(r'(?m)^const DATA = (.*);$', template)
    if not embedded:
        cli.error('the template has no DATA block')
    version, models, families, fallback = fetch_snapshot()
    chinese = bool(re.search(r'<html\b[^>]*\blang=["\']zh-CN["\']', template, re.I))
    data = make_data(json.loads(embedded[1]), version, args.date, models, families, fallback, chinese=chinese)
    payload = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    document = template[:embedded.start(1)] + payload + template[embedded.end(1):]
    args.output.write_text(document, encoding='utf-8')
    print(f"{version}: {len(models)} configurations, {families} families, {len(data['scenarios'])} off-peak estimates, {fallback} leaderboard-only families", flush=True)


if __name__ == '__main__':
    main()
