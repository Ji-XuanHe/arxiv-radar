#!/usr/bin/env python3
"""Export the generated local radar as a compact, public GitHub Pages site."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
import json
from pathlib import Path
import re

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def read_payload(path):
    match = re.search(r'=\s*(\{"(?:weeks|domains|week)":.*\})\s*;\s*$', path.read_text(), re.S)
    if not match:
        raise ValueError(f'Invalid radar payload: {path.name}')
    return json.loads(match[1])


def write_payload(path, name, value):
    text = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    text = text.replace('<', '\\u003c').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'{name} = {text};\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path, help='Generated local radar directory')
    parser.add_argument('--workers', type=int, default=6)
    args = parser.parse_args()
    source = args.source.expanduser().resolve()
    web = source / '.web'
    out = ROOT / 'docs'
    out.mkdir(exist_ok=True)
    index = read_payload(web / 'index.js')
    atlas = read_payload(web / 'map.js')
    issues = [read_payload(web / 'week' / (w['week'] + '.js')) for w in index['weeks']]

    # Local research lines are private editorial context, not public paper metadata.
    private_names = {s['name'] for issue in issues for s in issue['sections'] if s['kind'] == 'line'}
    private_names.update(str(d['line']) for domain in atlas['domains'] for d in domain['directions'] if d.get('line'))
    published_text = '\n'.join(p['zh'] + p['abs_zh'] for issue in issues for s in issue['sections'] for p in s['papers'])
    # Names without Latin letters are kept as ordinary vocabulary only when papers use them too.
    project_names = {x for x in private_names if re.search(r'[A-Za-z]', x) or x not in published_text}
    marker = re.compile('|'.join(re.escape(x) for x in sorted(project_names, key=len, reverse=True)) +
                        r'|在研(?!究)|近况|投稿|rebuttal|咱们|我们这|本线|本稿|稿中|对比表|核心问题|related work'
                        r'|正面(?:区分|回应)|~/|/Users/|ResearchKB/', re.I)
    # Notes in these sections are written against private claims, whatever words they use.
    private_kinds = {'line', 'team'}
    private_notes = {}

    def public_text(text, fallback=''):
        return fallback if marker.search(str(text)) else text

    domains = {d['id']: d for d in atlas['domains']}
    for domain in atlas['domains']:
        domain['directions'] = []
        domain['group'] = public_text(domain['group'], '交叉研究方向')
        for key in ('question', 'lens'):
            domain[key] = public_text(domain[key], f'沿领域与方法路线阅读{domain["name"]}的精选论文。')
        for route in domain['routes']:
            for key in ('question', 'summary'):
                if key in route:
                    route[key] = public_text(route[key], '')

    papers = {}
    for issue in issues:
        grouped = {}
        for section in issue['sections']:
            for paper in section['papers']:
                p = copy.deepcopy(paper)
                if section['kind'] in private_kinds:
                    private_notes[(p['week'], p['id'])] = [p[key] for key in ('why', 'transfer') if p.get(key)]
                    # The story falls back to the private note when the abstract has no method sentence.
                    if p['story']['idea'] == p['why']:
                        p['story']['idea'] = p['story']['problem']
                    p['why'], p['transfer'] = p['story']['idea'], ''
                p['why'] = public_text(p['why'], p['story']['problem'])
                p['must'] = '编辑推荐 · 建议优先阅读' if p['must'] else ''
                for key in ('transfer', 'failure', 'lab'):
                    p[key] = public_text(p.get(key, ''), '')
                p['note'] = ''
                # These source annotations may contain private project membership.
                p['reading_routes'] = []
                for key, value in p['story'].items():
                    p['story'][key] = public_text(value, '请阅读全文核查。')
                grouped.setdefault(p['domain'], []).append(p)
                papers[(p['week'], p['id'])] = p
        issue['sections'] = [dict(name=d['name'], kind='dir', note=d['question'], stage='', papers=grouped[d['id']])
                             for d in atlas['domains'] if d['id'] in grouped]
        for key in ('brief', 'transfer', 'teams'):
            issue[key] = []
        issue['brief_text'] = ''
        for key in ('terms', 'topics'):
            issue[key] = [item for item in issue[key] if not marker.search(json.dumps(item, ensure_ascii=False))]

    for p in atlas['papers']:
        full = papers[(p['week'], p['id'])]
        p.update(why=full['why'], must=full['must'], kind='dir', sec=domains[p['domain']]['name'], reading_routes=[])
    for p in index['search']:
        full = papers[(p['week'], p['id'])]
        p.update(why=full['why'], sec=domains[p['domain']]['name'])
        p['text'] = public_text(p.get('text', ''), ' '.join(full['methods'] + full['tags']))

    images = set()

    def collect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == 'src' and isinstance(item, str) and item.startswith('.web/fig/'):
                    images.add(item)
                else:
                    collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect(issues)
    cache_path = ROOT / '.export-cache.json'
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    next_cache = {}

    def compress(src):
        rel = Path(src.removeprefix('.web/'))
        origin = web / rel
        target = out / 'assets' / rel
        stat = origin.stat()
        signature = [stat.st_size, stat.st_mtime_ns, 1800, 80]
        cached = cache.get(src)
        if cached and cached['signature'] == signature and target.exists():
            return src, cached
        target.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(origin) as image:
            image.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
            if image.mode not in ('RGB', 'RGBA'):
                image = image.convert('RGB')
            image.save(target, 'WEBP', quality=80, method=4)
            return src, dict(signature=signature, size=list(image.size))

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(compress, src) for src in sorted(images)]
        for n, future in enumerate(as_completed(futures), 1):
            src, info = future.result()
            next_cache[src] = info
            if n % 250 == 0 or n == len(futures):
                print(f'Images: {n}/{len(futures)}', flush=True)
                cache_path.write_text(json.dumps({**cache, **next_cache}))

    def rewrite(value):
        if isinstance(value, dict):
            src = value.get('src')
            if src in next_cache:
                value['w'], value['h'] = next_cache[src]['size']
                if 'full' in value:
                    value.update(full=src, fw=value['w'], fh=value['h'])
            # Internal crop diagnostics are unnecessary for readers.
            for key in ('box', 'risks', 'scale', 'check', 'render_v', 'full_codec'):
                value.pop(key, None)
            return {key: rewrite(item) for key, item in value.items()}
        if isinstance(value, list):
            return [rewrite(item) for item in value]
        if isinstance(value, str):
            return value.replace('.web/', 'assets/')
        return value

    index, atlas, issues = rewrite(index), rewrite(atlas), rewrite(issues)
    def private_fields(value, path=''):
        if isinstance(value, dict):
            # Published titles, abstracts and figure captions can legitimately
            # share a name with a local research line.
            published = {'zh', 'en', 'abs_zh', 'abs_en', 'authors', 'cap'}
            return [x for key, item in value.items() if key not in published
                    for x in private_fields(item, path + '.' + key)]
        if isinstance(value, list):
            return [x for n, item in enumerate(value) for x in private_fields(item, path + f'[{n}]')]
        if isinstance(value, str) and marker.search(value):
            return [(path, marker.search(value).group())]
        return []
    exported = json.dumps([index, atlas, issues], ensure_ascii=False)
    leaked = [key for key, notes in private_notes.items()
              if any(json.dumps(note, ensure_ascii=False)[1:-1] in exported for note in notes)]
    if leaked:
        raise ValueError('Private notes remain in exported data: ' + repr(leaked[:20]))
    for payload in (index, atlas, *issues):
        findings = private_fields(payload)
        if findings:
            # Do not publish until every remaining source field has been reviewed.
            raise ValueError('Private research context remains in exported data: ' + repr(findings[:20]))

    write_payload(out / 'assets/index.js', 'window.RADAR_INDEX', index)
    write_payload(out / 'assets/map.js', 'window.RADAR_MAP', atlas)
    for issue in issues:
        write_payload(out / 'assets/week' / (issue['week'] + '.js'),
                      'window.RADAR_WEEK = window.RADAR_WEEK || {}; window.RADAR_WEEK[' + json.dumps(issue['week']) + ']', issue)

    shell = (source / 'arXiv雷达.html').read_text()
    shell = shell.replace('.web/', 'assets/').replace(r'\.web\/fig\/', r'assets\/fig\/')
    shell = shell.replace('研究地图</strong>', 'arXiv 雷达</strong>')
    shell = shell.replace('本地图文 · 阅读记录留在浏览器', '分享版 · 阅读记录留在你的浏览器')
    shell = shell.replace('本周简报', '本期导读').replace('在研线', '研究领域')
    shell = shell.replace("issue.brief.length+' 条与研究领域相关'", "issue.sections.length+' 个研究领域'")
    shell = shell.replace('研究领域在前，沿两张图读懂一篇论文。', '按领域浏览，沿配图读懂一篇论文。')
    shell = shell.replace('包含研究领域、团队、关注方向与圈外热门，按入选周组织。', '按领域、方法路线与入选周组织论文。')
    shell = shell.replace('仅点「读原文」（或按 o）后，阅读窗才连接 arxiv.org，PDF 不存本地；打开页面、浏览和搜索仍不联网。',
                          '图文数据由本站提供；点「读原文」（或按 o）后，阅读窗连接 arxiv.org，PDF 不存本站。')
    shell = shell.replace('请启用 JavaScript 查看本地数据；原始 Markdown 周报仍可直接阅读。', '请启用 JavaScript 查看论文、配图与研究路线。')
    shell = shell.replace('<title>', '<meta name="description" content="按研究领域和方法路线浏览 arXiv 精选论文、中文摘要与配图，支持跨期搜索和个人阅读清单。"><title>', 1)
    shell = shell.replace('研究地图 · arXiv Research Atlas', 'arXiv 雷达 · 研究地图')
    (out / 'index.html').write_text(shell)
    (out / '.nojekyll').touch()
    allowed = {out / 'index.html', out / '.nojekyll', out / 'assets/index.js', out / 'assets/map.js'}
    allowed.update(out / 'assets/week' / (i['week'] + '.js') for i in issues)
    allowed.update(out / src.replace('.web/', 'assets/') for src in images)
    for path in out.rglob('*'):
        if path.is_file() and path not in allowed:
            path.unlink()
    total = sum(path.stat().st_size for path in allowed)
    if total >= 900_000_000:
        raise ValueError('Export exceeds the 900 MB publishing budget')
    print(f'{len(issues)} issues · {len(index["search"])} papers · {len(images)} images · {total / 1e6:.1f} MB', flush=True)


if __name__ == '__main__':
    main()
