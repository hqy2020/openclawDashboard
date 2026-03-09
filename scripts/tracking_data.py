#!/usr/bin/env python3
from __future__ import annotations

from datetime import datetime
from typing import Any

from newspaper_data import (
    ROOT,
    SOURCE_DIR,
    dump_json,
    find_project,
    load_editions,
    load_json,
    load_projects,
)

TRACKING_PATH = SOURCE_DIR / 'tracking.json'

TRACKING_REQUIRED = [
    'id',
    'title',
    'summary',
    'status',
    'progress',
    'nextAction',
    'progressNote',
    'tags',
    'updatedAt',
    'linkedEditionIds',
    'source',
]
PRIORITY_REQUIRED = ['trackingId', 'reminderText', 'pinnedAt']
TRACKING_STATUSES = {'planned', 'active', 'blocked', 'done'}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')


def empty_tracking_state() -> dict[str, Any]:
    return {'items': [], 'todayPriority': None}


def load_tracking_state() -> dict[str, Any]:
    data = load_json(TRACKING_PATH, None)
    if data is None:
        return empty_tracking_state()
    state = {
        'items': data.get('items', []),
        'todayPriority': data.get('todayPriority'),
    }
    return state


def save_tracking_state(state: dict[str, Any]) -> None:
    dump_json(
        TRACKING_PATH,
        {
            'items': state.get('items', []),
            'todayPriority': state.get('todayPriority'),
        },
    )


def normalize_project_slug(value: Any) -> str | None:
    text = str(value or '').strip()
    return text or None


def validate_tracking_item(item: dict[str, Any], projects: list[dict[str, Any]] | None = None) -> None:
    missing = [key for key in TRACKING_REQUIRED if key not in item]
    if missing:
        raise ValueError(f'TrackingItem missing required keys: {missing}')
    if item.get('status') not in TRACKING_STATUSES:
        raise ValueError(f'TrackingItem.status must be one of {sorted(TRACKING_STATUSES)}')
    progress = item.get('progress')
    if not isinstance(progress, int) or progress < 0 or progress > 100:
        raise ValueError('TrackingItem.progress must be an integer between 0 and 100')
    if not str(item.get('title', '')).strip():
        raise ValueError('TrackingItem.title must be non-empty')
    if not str(item.get('summary', '')).strip():
        raise ValueError('TrackingItem.summary must be non-empty')
    if not str(item.get('nextAction', '')).strip():
        raise ValueError('TrackingItem.nextAction must be non-empty')
    if not isinstance(item.get('tags'), list):
        raise ValueError('TrackingItem.tags must be a list')
    if not isinstance(item.get('linkedEditionIds'), list):
        raise ValueError('TrackingItem.linkedEditionIds must be a list')
    if not isinstance(item.get('source'), dict):
        raise ValueError('TrackingItem.source must be an object')
    project_slug = normalize_project_slug(item.get('projectSlug'))
    if project_slug:
        current_projects = projects or load_projects()
        if not find_project(current_projects, project_slug):
            raise ValueError(f'Unknown tracking projectSlug: {project_slug}')


def find_tracking_item(items: list[dict[str, Any]], tracking_id: str) -> dict[str, Any] | None:
    for item in items:
        if item.get('id') == tracking_id:
            return item
    return None


def validate_today_priority(
    priority: dict[str, Any] | None,
    items: list[dict[str, Any]],
    projects: list[dict[str, Any]] | None = None,
) -> None:
    if priority is None:
        return
    missing = [key for key in PRIORITY_REQUIRED if key not in priority]
    if missing:
        raise ValueError(f'todayPriority missing required keys: {missing}')
    tracking_id = str(priority.get('trackingId', '')).strip()
    if not tracking_id:
        raise ValueError('todayPriority.trackingId must be non-empty')
    item = find_tracking_item(items, tracking_id)
    if not item:
        raise ValueError(f'Unknown todayPriority.trackingId: {tracking_id}')
    if not str(priority.get('reminderText', '')).strip():
        raise ValueError('todayPriority.reminderText must be non-empty')
    project_slug = normalize_project_slug(priority.get('projectSlug'))
    if project_slug:
        current_projects = projects or load_projects()
        if not find_project(current_projects, project_slug):
            raise ValueError(f'Unknown todayPriority.projectSlug: {project_slug}')
        item_project_slug = normalize_project_slug(item.get('projectSlug'))
        if item_project_slug and item_project_slug != project_slug:
            raise ValueError('todayPriority.projectSlug must match the linked tracking item projectSlug')


def validate_tracking_state(state: dict[str, Any], projects: list[dict[str, Any]] | None = None) -> None:
    items = state.get('items')
    if not isinstance(items, list):
        raise ValueError('tracking.json items must be a list')
    current_projects = projects or load_projects()
    for item in items:
        validate_tracking_item(item, current_projects)
    validate_today_priority(state.get('todayPriority'), items, current_projects)


def link_edition_to_items(tracking_ids: list[str], edition_id: str) -> bool:
    if not tracking_ids:
        return False
    state = load_tracking_state()
    items = state['items']
    changed = False
    for tracking_id in tracking_ids:
        item = find_tracking_item(items, tracking_id)
        if not item:
            raise ValueError(f'Unknown tracking id: {tracking_id}')
        linked = item.setdefault('linkedEditionIds', [])
        if edition_id not in linked:
            linked.append(edition_id)
            changed = True
    if changed:
        validate_tracking_state(state)
        save_tracking_state(state)
    return changed


def resolve_priority_context(
    state: dict[str, Any] | None = None,
    projects: list[dict[str, Any]] | None = None,
    editions: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    state = state or load_tracking_state()
    priority = state.get('todayPriority')
    if not priority:
        return None
    items = state.get('items', [])
    item = find_tracking_item(items, priority['trackingId'])
    if not item:
        raise ValueError(f'Unknown todayPriority.trackingId: {priority["trackingId"]}')
    current_projects = projects or load_projects()
    current_editions = editions or load_editions()
    edition_lookup = {edition['id']: edition for edition in current_editions}
    project_slug = normalize_project_slug(priority.get('projectSlug')) or normalize_project_slug(item.get('projectSlug'))
    project = find_project(current_projects, project_slug) if project_slug else None
    linked_editions = [
        edition_lookup[edition_id]
        for edition_id in item.get('linkedEditionIds', [])
        if edition_id in edition_lookup
    ]
    linked_editions.sort(key=lambda edition: edition.get('publishedAt') or edition.get('updatedAt') or '', reverse=True)
    latest_edition = linked_editions[0] if linked_editions else None
    return {
        'trackingId': item['id'],
        'reminderText': priority['reminderText'],
        'pinnedAt': priority['pinnedAt'],
        'projectSlug': project_slug,
        'item': item,
        'project': {
            'slug': project['slug'],
            'label': project['label'],
            'url': f"/projects/{project['slug']}/index.html",
        }
        if project
        else None,
        'latestLinkedEdition': {
            'id': latest_edition['id'],
            'title': latest_edition['title'],
            'url': latest_edition['htmlUrl'],
            'publishedAt': latest_edition.get('publishedAt'),
        }
        if latest_edition
        else None,
    }
