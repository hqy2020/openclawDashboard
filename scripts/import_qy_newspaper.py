#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from newspaper_data import ROOT, REQUESTS_DIR, find_project, load_projects
from render_newspaper import run_render
from tracking_data import find_tracking_item, link_edition_to_items, load_tracking_state, validate_tracking_state

PUBLISH_SCRIPT = ROOT / 'scripts' / 'publish_to_newspaper.py'
SCRIPT_TAG_RE = re.compile(r'<script\b[^<]*(?:(?!</script>)<[^<]*)*</script>', re.IGNORECASE | re.DOTALL)


def sanitize_html(html: str) -> str:
    return SCRIPT_TAG_RE.sub('', html)


def is_full_document(html: str) -> bool:
    stripped = html.lstrip().lower()
    return stripped.startswith('<!doctype html') or stripped.startswith('<html')


def load_meta(path: Path) -> dict:
    meta = json.loads(path.read_text(encoding='utf-8'))
    required = ['projectSlug', 'title', 'summary']
    missing = [field for field in required if not str(meta.get(field, '')).strip()]
    if missing:
        raise ValueError(f'QY import meta missing required fields: {missing}')
    return meta


def validate_tracking_ids(tracking_ids: list[str], project_slug: str) -> None:
    state = load_tracking_state()
    validate_tracking_state(state)
    for tracking_id in tracking_ids:
        item = find_tracking_item(state['items'], tracking_id)
        if not item:
            raise ValueError(f'Unknown tracking id: {tracking_id}')
        item_project = str(item.get('projectSlug') or '').strip()
        if item_project and item_project != project_slug:
            raise ValueError(f'Tracking item {tracking_id} belongs to {item_project}, not {project_slug}')


def build_request(html_path: Path, meta_path: Path) -> dict:
    html = sanitize_html(html_path.read_text(encoding='utf-8'))
    meta = load_meta(meta_path)
    projects = load_projects()
    project_slug = meta['projectSlug'].strip()
    if not find_project(projects, project_slug):
        raise ValueError(f'Unknown project slug: {project_slug}')

    tracking_ids = meta.get('trackingIds', [])
    if tracking_ids:
        if not isinstance(tracking_ids, list):
            raise ValueError('trackingIds must be a list')
        validate_tracking_ids(tracking_ids, project_slug)

    content = {'html': html} if is_full_document(html) else {'bodyHtml': html}
    return {
        'project': {
            'slug': project_slug,
        },
        'edition': {
            'title': meta['title'].strip(),
            'summary': meta['summary'].strip(),
            'density': meta.get('density', 'longform'),
            'tags': meta.get('tags', []),
            'publishedAt': meta.get('publishedAt'),
        },
        'content': content,
        'source': {
            'channel': 'qy-newspaper',
            'generator': 'qy-newspaper',
            'sessionId': meta.get('sourceSessionId', 'qy-newspaper'),
            'trackingIds': tracking_ids,
            'importMetaPath': str(meta_path),
        },
        'options': {
            'updateProjectMeta': False,
            'rebuildPortal': True,
            'rebuildProjectPage': True,
        },
    }


def save_request(request: dict) -> Path:
    REQUESTS_DIR.mkdir(parents=True, exist_ok=True)
    published_at = str(request['edition'].get('publishedAt') or '').strip() or 'qy-import'
    stamp = published_at[:19].replace(':', '-').replace('T', '_')
    filename = f"{request['project']['slug']}-qy-import-{stamp}.json"
    path = REQUESTS_DIR / filename
    path.write_text(json.dumps(request, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return path


def publish_request(request_path: Path) -> dict:
    result = subprocess.run(
        ['python', str(PUBLISH_SCRIPT), '--request', str(request_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def main() -> None:
    parser = argparse.ArgumentParser(description='Import qy-newspaper HTML as a normal OpenClaw Newspaper edition')
    parser.add_argument('--html', required=True, help='Path to generated HTML file')
    parser.add_argument('--meta', required=True, help='Path to sidecar metadata JSON')
    parser.add_argument('--dry-run', action='store_true', help='Print normalized PublishRequest without writing')
    args = parser.parse_args()

    html_path = Path(args.html)
    meta_path = Path(args.meta)
    if not html_path.exists():
        raise SystemExit(f'Missing HTML file: {html_path}')
    if not meta_path.exists():
        raise SystemExit(f'Missing metadata file: {meta_path}')

    try:
        request = build_request(html_path, meta_path)
        if args.dry_run:
            print(json.dumps(request, ensure_ascii=False, indent=2))
            return

        request_path = save_request(request)
        receipt = publish_request(request_path)
        tracking_ids = request['source'].get('trackingIds', [])
        if tracking_ids:
            changed = link_edition_to_items(tracking_ids, receipt['editionId'])
            if changed:
                run_render(ROOT / 'data' / 'source' / 'projects.json', ROOT / 'data' / 'source' / 'editions.json')

        result = {
            'ok': True,
            'requestPath': str(request_path),
            'receipt': receipt,
            'trackingIds': tracking_ids,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, json.JSONDecodeError) as err:
        raise SystemExit(str(err))


if __name__ == '__main__':
    main()
