#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from newspaper_data import (
    EDITIONS_PATH,
    PROJECTS_PATH,
    RECEIPTS_DIR,
    ROOT,
    dump_json,
    find_project,
    load_editions,
    load_projects,
    slugify,
)
from render_newspaper import run_render
from tracking_data import (
    TRACKING_PATH,
    find_tracking_item,
    load_tracking_state,
    normalize_project_slug,
    now_iso,
    resolve_priority_context,
    save_tracking_state,
    validate_tracking_state,
)

DATA_DIR = ROOT / 'data'
MUTABLE_FIELDS = [
    'title',
    'summary',
    'status',
    'progress',
    'projectSlug',
    'nextAction',
    'progressNote',
    'tags',
    'linkedEditionIds',
    'source',
]
CREATE_REQUIRED_FIELDS = [
    'title',
    'summary',
    'status',
    'progress',
    'nextAction',
    'progressNote',
    'tags',
    'source',
]


def normalize_text(value: Any) -> str:
    return str(value or '').strip()


def ensure_request_path(path: str | None) -> Path:
    if not path:
        raise ValueError('--request is required for this action')
    return Path(path)


def build_tracking_id(title: str, updated_at: str) -> str:
    stamp = updated_at[:19].replace(':', '').replace('-', '').replace('T', '').replace('+', '')
    return f"tracking-{slugify(title)}-{stamp}"


def normalize_tracking_item_payload(request: dict[str, Any], *, existing_id: str | None = None) -> dict[str, Any]:
    updated_at = normalize_text(request.get('updatedAt')) or now_iso()
    payload = {
        'id': existing_id or normalize_text(request.get('id')) or build_tracking_id(request['title'], updated_at),
        'title': normalize_text(request['title']),
        'summary': normalize_text(request['summary']),
        'status': normalize_text(request['status']),
        'progress': request['progress'],
        'projectSlug': normalize_project_slug(request.get('projectSlug')),
        'nextAction': normalize_text(request['nextAction']),
        'progressNote': normalize_text(request['progressNote']),
        'tags': request['tags'],
        'updatedAt': updated_at,
        'linkedEditionIds': request.get('linkedEditionIds', []),
        'source': request['source'],
    }
    return payload


def validate_create_request(request: dict[str, Any]) -> None:
    missing = [field for field in CREATE_REQUIRED_FIELDS if field not in request]
    if missing:
        raise ValueError(f'create_item missing required fields: {missing}')


def validate_update_request(request: dict[str, Any]) -> None:
    if not normalize_text(request.get('id')):
        raise ValueError('update_item.id must be non-empty')
    changed = [field for field in MUTABLE_FIELDS if field in request]
    if not changed:
        raise ValueError(f'update_item requires at least one mutable field: {MUTABLE_FIELDS}')


def validate_pin_request(request: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    tracking_id = normalize_text(request.get('trackingId'))
    if not tracking_id:
        raise ValueError('pin_priority.trackingId must be non-empty')
    item = find_tracking_item(items, tracking_id)
    if not item:
        raise ValueError(f'Unknown tracking id: {tracking_id}')
    reminder = normalize_text(request.get('reminderText'))
    if not reminder:
        raise ValueError('pin_priority.reminderText must be non-empty')
    project_slug = normalize_project_slug(request.get('projectSlug')) or normalize_project_slug(item.get('projectSlug'))
    if project_slug and not find_project(load_projects(), project_slug):
        raise ValueError(f'Unknown pin_priority.projectSlug: {project_slug}')
    return {
        'trackingId': tracking_id,
        'reminderText': reminder,
        'pinnedAt': normalize_text(request.get('pinnedAt')) or now_iso(),
        'projectSlug': project_slug,
    }


def build_receipt(
    *,
    action: str,
    request_path: str | None,
    tracking_id: str | None = None,
    dry_run: bool,
    changed_fields: list[str],
    rendered: bool,
) -> dict[str, Any]:
    return {
        'ok': True,
        'action': action,
        'trackingId': tracking_id,
        'trackingPath': str(TRACKING_PATH),
        'portalUrl': '/site/index.html',
        'priorityUrl': '/site/data/priority.json',
        'requestPath': request_path,
        'changedFields': changed_fields,
        'dryRun': dry_run,
        'rendered': rendered,
    }


def create_item(request: dict[str, Any], request_path: Path, dry_run: bool) -> dict[str, Any]:
    validate_create_request(request)
    state = load_tracking_state()
    item = normalize_tracking_item_payload(request)
    if find_tracking_item(state['items'], item['id']):
        raise ValueError(f'Tracking item id already exists: {item["id"]}')
    next_state = {
        'items': [item, *state['items']],
        'todayPriority': state.get('todayPriority'),
    }
    validate_tracking_state(next_state)
    if dry_run:
        return build_receipt(
            action='create_item',
            request_path=str(request_path),
            tracking_id=item['id'],
            dry_run=True,
            changed_fields=list(item.keys()),
            rendered=False,
        )

    save_tracking_state(next_state)
    run_render(PROJECTS_PATH, EDITIONS_PATH)
    receipt = build_receipt(
        action='create_item',
        request_path=str(request_path),
        tracking_id=item['id'],
        dry_run=False,
        changed_fields=list(item.keys()),
        rendered=True,
    )
    receipt_path = RECEIPTS_DIR / f"tracking-create-{item['id']}-{item['updatedAt'][:19].replace(':', '-')}.json"
    dump_json(receipt_path, receipt)
    receipt['receiptPath'] = str(receipt_path)
    return receipt


def update_item(request: dict[str, Any], request_path: Path, dry_run: bool) -> dict[str, Any]:
    validate_update_request(request)
    state = load_tracking_state()
    item = find_tracking_item(state['items'], normalize_text(request['id']))
    if not item:
        raise ValueError(f'Unknown tracking id: {request["id"]}')

    changed_fields: list[str] = []
    candidate = dict(item)
    for field in MUTABLE_FIELDS:
        if field not in request:
            continue
        value = request[field]
        if field == 'projectSlug':
            candidate[field] = normalize_project_slug(value)
        elif field in {'title', 'summary', 'status', 'nextAction', 'progressNote'}:
            candidate[field] = normalize_text(value)
        else:
            candidate[field] = value
        changed_fields.append(field)
    candidate['updatedAt'] = normalize_text(request.get('updatedAt')) or now_iso()
    validate_tracking_state({'items': [candidate] + [entry for entry in state['items'] if entry['id'] != candidate['id']], 'todayPriority': state.get('todayPriority')})

    if dry_run:
        return build_receipt(
            action='update_item',
            request_path=str(request_path),
            tracking_id=candidate['id'],
            dry_run=True,
            changed_fields=changed_fields + ['updatedAt'],
            rendered=False,
        )

    item.update({field: candidate[field] for field in changed_fields + ['updatedAt']})
    validate_tracking_state(state)
    save_tracking_state(state)
    run_render(PROJECTS_PATH, EDITIONS_PATH)
    receipt = build_receipt(
        action='update_item',
        request_path=str(request_path),
        tracking_id=item['id'],
        dry_run=False,
        changed_fields=changed_fields + ['updatedAt'],
        rendered=True,
    )
    receipt_path = RECEIPTS_DIR / f"tracking-update-{item['id']}-{item['updatedAt'][:19].replace(':', '-')}.json"
    dump_json(receipt_path, receipt)
    receipt['receiptPath'] = str(receipt_path)
    return receipt


def pin_priority(request: dict[str, Any], request_path: Path, dry_run: bool) -> dict[str, Any]:
    state = load_tracking_state()
    priority = validate_pin_request(request, state['items'])
    next_state = {'items': state['items'], 'todayPriority': priority}
    validate_tracking_state(next_state)
    if dry_run:
        return build_receipt(
            action='pin_priority',
            request_path=str(request_path),
            tracking_id=priority['trackingId'],
            dry_run=True,
            changed_fields=['todayPriority'],
            rendered=False,
        )

    save_tracking_state(next_state)
    run_render(PROJECTS_PATH, EDITIONS_PATH)
    receipt = build_receipt(
        action='pin_priority',
        request_path=str(request_path),
        tracking_id=priority['trackingId'],
        dry_run=False,
        changed_fields=['todayPriority'],
        rendered=True,
    )
    receipt_path = RECEIPTS_DIR / f"tracking-pin-{priority['trackingId']}-{priority['pinnedAt'][:19].replace(':', '-')}.json"
    dump_json(receipt_path, receipt)
    receipt['receiptPath'] = str(receipt_path)
    return receipt


def get_priority_context(output_format: str) -> dict[str, Any] | str:
    projects = load_projects()
    editions = load_editions()
    state = load_tracking_state()
    validate_tracking_state(state, projects)
    context = resolve_priority_context(state, projects, editions)
    payload = {
        'ok': True,
        'priority': context,
        'trackingPath': str(TRACKING_PATH),
        'priorityPath': str(ROOT / 'site' / 'data' / 'priority.json'),
    }
    if output_format == 'json':
        return payload
    if not context:
        return '今日优先：未设置。\n请先通过 tracking_interface.py --action pin_priority 设置唯一优先事项。'
    project_line = context['project']['label'] if context.get('project') else '未绑定项目'
    latest = context.get('latestLinkedEdition')
    latest_line = latest['url'] if latest else '暂无关联版次'
    item = context['item']
    return (
        f"今日优先：{item['title']}\n"
        f"提醒：{context['reminderText']}\n"
        f"项目：{project_line}\n"
        f"进度：{item['progress']}% · {item['status']}\n"
        f"下一步：{item['nextAction']}\n"
        f"关联版次：{latest_line}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description='Tracking interface for OpenClaw Newspaper')
    parser.add_argument('--action', required=True, choices=['create_item', 'update_item', 'pin_priority', 'get_priority_context'])
    parser.add_argument('--request', help='Path to JSON request file for mutations')
    parser.add_argument('--format', choices=['json', 'text'], default='json', help='Output format for get_priority_context')
    parser.add_argument('--dry-run', action='store_true', help='Validate without writing source-of-truth')
    args = parser.parse_args()

    try:
        if args.action == 'get_priority_context':
            result = get_priority_context(args.format)
            if args.format == 'json':
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(result)
            return

        request_path = ensure_request_path(args.request)
        request = json.loads(request_path.read_text(encoding='utf-8'))

        if args.action == 'create_item':
            receipt = create_item(request, request_path, args.dry_run)
        elif args.action == 'update_item':
            receipt = update_item(request, request_path, args.dry_run)
        else:
            receipt = pin_priority(request, request_path, args.dry_run)

        print(json.dumps(receipt, ensure_ascii=False, indent=2))
    except (ValueError, json.JSONDecodeError) as err:
        raise SystemExit(str(err))


if __name__ == '__main__':
    main()
