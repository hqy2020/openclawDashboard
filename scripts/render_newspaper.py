#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from html import escape
from pathlib import Path

from tracking_data import (
    load_tracking_state,
    normalize_project_slug,
    resolve_priority_context,
    validate_tracking_state,
)

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / 'templates'
PORTAL_TEMPLATE = (TEMPLATES / 'portal.html.tpl').read_text(encoding='utf-8')
PROJECT_TEMPLATE = (TEMPLATES / 'project.html.tpl').read_text(encoding='utf-8')
SITE_INDEX = ROOT / 'site' / 'index.html'
PORTAL_DATA = ROOT / 'site' / 'data' / 'portal-index.json'
PRIORITY_DATA = ROOT / 'site' / 'data' / 'priority.json'


def clean_text(value):
    return ' '.join(str(value or '').split())


def clip_text(value, limit=140):
    text = clean_text(value)
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip(' ，。、,.；;：:') + '…'


def format_stamp(value, fallback='—'):
    if not value:
        return fallback
    return str(value).replace('T', ' ')[:16]


def edition_sort_key(item):
    return item.get('publishedAt') or item.get('updatedAt') or ''


def tracking_sort_key(item):
    return item.get('updatedAt') or ''


def latest_for_project(editions, slug):
    items = [e for e in editions if e['projectSlug'] == slug]
    items.sort(key=edition_sort_key, reverse=True)
    return items


def tracking_status_label(status):
    return {
        'planned': '待排期',
        'active': '进行中',
        'blocked': '阻塞中',
        'done': '已完成',
    }.get(status, '待补充')


def density_short_label(density):
    return {
        'brief': '快报',
        'longform': '长版',
        'frontpage': '头版',
    }.get(density, '版次')


def is_qy_edition(edition):
    source = edition.get('source', {})
    return source.get('generator') == 'qy-newspaper' or source.get('channel') == 'qy-newspaper'


def edition_source_label(edition):
    return 'QY 导入' if is_qy_edition(edition) else 'OpenClaw'


def latest_linked_edition(item, edition_lookup):
    linked = [
        edition_lookup[edition_id]
        for edition_id in item.get('linkedEditionIds', [])
        if edition_id in edition_lookup
    ]
    linked.sort(key=edition_sort_key, reverse=True)
    return linked[0] if linked else None


def build_tracking_entry(item, edition_lookup, project_lookup, priority_tracking_id):
    project_slug = normalize_project_slug(item.get('projectSlug'))
    project = project_lookup.get(project_slug) if project_slug else None
    latest_edition = latest_linked_edition(item, edition_lookup)
    aggregate_url = f"/projects/{project_slug}/index.html" if project_slug else '/site/index.html'
    return {
        'id': item['id'],
        'title': item['title'],
        'summary': item['summary'],
        'status': item['status'],
        'statusLabel': tracking_status_label(item['status']),
        'progress': item['progress'],
        'nextAction': item['nextAction'],
        'progressNote': item['progressNote'],
        'updatedAt': item['updatedAt'],
        'updatedText': format_stamp(item['updatedAt']),
        'projectSlug': project_slug,
        'projectLabel': project['label'] if project else '未绑定项目',
        'aggregateUrl': aggregate_url,
        'primaryUrl': latest_edition['htmlUrl'] if latest_edition else aggregate_url,
        'primaryLabel': '查看关联版次' if latest_edition else '进入项目页',
        'latestEdition': {
            'id': latest_edition['id'],
            'title': latest_edition['title'],
            'url': latest_edition['htmlUrl'],
            'publishedAt': latest_edition.get('publishedAt'),
        }
        if latest_edition
        else None,
        'tags': item.get('tags', []),
        'isPriority': item['id'] == priority_tracking_id,
    }


def build_project_signal(project, items, tracking_count):
    latest = items[0] if items else None
    project_updated = project.get('updatedAt') or ''
    aggregate_url = f'/projects/{project["slug"]}/index.html'

    if latest:
        source_label = edition_source_label(latest)
        activity = {
            'mode': 'edition',
            'title': latest.get('title') or 'Untitled edition',
            'summary': latest.get('summary') or project.get('summary') or project.get('description') or '',
            'kind': latest.get('densityLabel') or '最新版次',
            'at': edition_sort_key(latest) or project_updated,
            'publishedAt': latest.get('publishedAt'),
            'updatedAt': latest.get('updatedAt'),
            'url': latest.get('htmlUrl') or aggregate_url,
            'sourceLabel': source_label,
            'isQy': is_qy_edition(latest),
        }
        if activity['isQy']:
            activity['kind'] = f"{activity['kind']} · QY 导入"
    else:
        activity = {
            'mode': 'project',
            'title': '尚无归档版次',
            'summary': project.get('next') or project.get('summary') or project.get('description') or '项目位已建立，等待首版出刊。',
            'kind': '项目更新',
            'at': project_updated,
            'publishedAt': None,
            'updatedAt': project_updated,
            'url': aggregate_url,
            'sourceLabel': 'Project',
            'isQy': False,
        }

    activity['atText'] = format_stamp(activity['at'])
    return {
        'slug': project['slug'],
        'label': project['label'],
        'description': project.get('description', ''),
        'summary': project.get('summary', ''),
        'stage': project.get('stage') or '待补充',
        'blockers': project.get('blockers', ''),
        'next': project.get('next', ''),
        'updatedAt': project_updated,
        'updatedText': format_stamp(project_updated),
        'editionCount': len(items),
        'trackingCount': tracking_count,
        'aggregateUrl': aggregate_url,
        'activity': activity,
        'items': items,
    }


def render_signal_card(label, value, detail, *, text=False):
    value_class = 'signal-value is-text' if text else 'signal-value'
    shown_value = clip_text(value, 26) if text else value
    shown_detail = clip_text(detail, 42)
    return (
        '<div class="signal-card">'
        f'<small>{escape(str(label))}</small>'
        f'<b class="{value_class}">{escape(str(shown_value))}</b>'
        f'<span>{escape(str(shown_detail))}</span>'
        '</div>'
    )


def render_priority_banner(priority_context):
    if not priority_context:
        return (
            '<section class="priority-banner is-empty">'
            '<div><small>Today Priority</small><h2>今日优先事项尚未设置</h2>'
            '<p>你可以先通过 tracking_interface.py 置顶唯一优先事项，门户页会在这里高亮给 OpenClaw。</p></div>'
            '<div class="priority-links"><a class="priority-link" href="#tracking-board">查看持续优化看板</a></div>'
            '</section>'
        )

    item = priority_context['item']
    project = priority_context.get('project')
    latest = priority_context.get('latestLinkedEdition')
    primary_url = latest['url'] if latest else (project['url'] if project else '/site/index.html')
    primary_label = '打开关联版次' if latest else '进入对应项目'
    project_label = project['label'] if project else '未绑定项目'
    return (
        '<section class="priority-banner">'
        '<div class="priority-copy">'
        '<small>Today Priority</small>'
        f'<h2>{escape(item["title"])}</h2>'
        f'<p>{escape(clip_text(priority_context["reminderText"], 120))}</p>'
        '<div class="priority-meta">'
        f'<span>{escape(project_label)}</span>'
        f'<span>{escape(item["status"])} · {item["progress"]}%</span>'
        f'<span>下一步：{escape(clip_text(item["nextAction"], 52))}</span>'
        '</div>'
        '</div>'
        '<div class="priority-links">'
        f'<a class="priority-link is-strong" href="{escape(primary_url)}">{escape(primary_label)}</a>'
        f'<a class="priority-link" href="#tracking-board">查看优化看板</a>'
        '</div>'
        '</section>'
    )


def render_tracking_card(entry):
    classes = ['tracking-card']
    if entry['isPriority']:
        classes.append('is-priority')
    if entry['status'] == 'blocked':
        classes.append('is-blocked')
    if entry['status'] == 'done':
        classes.append('is-done')
    tags = ''.join(f'<span class="tracking-tag">{escape(str(tag))}</span>' for tag in entry['tags'][:4])
    latest = entry.get('latestEdition')
    latest_html = (
        f'<span class="tracking-linked">关联版：{escape(clip_text(latest["title"], 24))}</span>'
        if latest
        else '<span class="tracking-linked">关联版：待补充</span>'
    )
    priority_chip = '<span class="tracking-chip">今日优先</span>' if entry['isPriority'] else ''
    return (
        f'<article class="{" ".join(classes)}">'
        '<div class="tracking-top">'
        f'<span>{escape(entry["statusLabel"])}</span>'
        f'<span>{entry["progress"]}%</span>'
        f'{priority_chip}'
        '</div>'
        f'<h3>{escape(entry["title"])}</h3>'
        f'<p class="tracking-summary">{escape(clip_text(entry["summary"], 114))}</p>'
        '<div class="tracking-progress"><span class="tracking-progress-fill" '
        f'style="width:{entry["progress"]}%"></span></div>'
        f'<div class="tracking-project">{escape(entry["projectLabel"])}</div>'
        f'<p class="tracking-note">{escape(clip_text(entry["progressNote"], 86))}</p>'
        f'<div class="tracking-foot"><span>下一步：{escape(clip_text(entry["nextAction"], 52))}</span>'
        f'<span>{escape(entry["updatedText"])}</span></div>'
        f'<div class="tracking-actions"><a class="tracking-link" href="{escape(entry["primaryUrl"])}">{escape(entry["primaryLabel"])}</a>'
        f'<a class="tracking-link secondary" href="{escape(entry["aggregateUrl"])}">项目页</a></div>'
        f'<div class="tracking-tags">{tags}</div>'
        f'{latest_html}'
        '</article>'
    )


def render_project_tracking_card(entry):
    latest = entry.get('latestEdition')
    latest_link = (
        f'<a class="tracking-inline-link" href="{escape(latest["url"])}">打开关联版次</a>'
        if latest
        else ''
    )
    priority_chip = '<span class="tracking-mini-chip">今日优先</span>' if entry['isPriority'] else ''
    return (
        '<article class="project-tracking-card">'
        '<div class="project-tracking-top">'
        f'<span>{escape(entry["statusLabel"])}</span>'
        f'<span>{entry["progress"]}%</span>'
        f'{priority_chip}'
        '</div>'
        f'<b>{escape(entry["title"])}</b>'
        f'<p>{escape(clip_text(entry["progressNote"], 84))}</p>'
        f'<p class="follow">下一步：{escape(clip_text(entry["nextAction"], 72))}</p>'
        f'{latest_link}'
        '</article>'
    )


def render_project_tracking_panel(entries):
    if not entries:
        return (
            '<section class="editor-card tracking-card-shell">'
            '<small>关联优化事项</small><b>暂无关联 tracking</b>'
            '<p>给这个项目创建 tracking item 后，这里会显示进展、状态和下一步。</p>'
            '</section>'
        )
    body = ''.join(render_project_tracking_card(entry) for entry in entries)
    return (
        '<section class="editor-card tracking-card-shell">'
        '<small>关联优化事项</small>'
        f'<b>当前共 {len(entries)} 项</b>'
        f'<div class="project-tracking-list">{body}</div>'
        '</section>'
    )


def render_portal(projects, editions, tracking_state, generated_at):
    project_lookup = {project['slug']: project for project in projects}
    edition_lookup = {edition['id']: edition for edition in editions}
    priority_context = resolve_priority_context(tracking_state, projects, editions)
    priority_tracking_id = priority_context['trackingId'] if priority_context else None
    tracking_entries = [
        build_tracking_entry(item, edition_lookup, project_lookup, priority_tracking_id)
        for item in tracking_state.get('items', [])
    ]
    tracking_entries.sort(key=lambda entry: entry['id'])
    tracking_entries.sort(key=lambda entry: entry['updatedAt'], reverse=True)
    tracking_entries.sort(key=lambda entry: entry['isPriority'], reverse=True)
    project_tracking_map = {project['slug']: [] for project in projects}
    for entry in tracking_entries:
        if entry['projectSlug'] in project_tracking_map:
            project_tracking_map[entry['projectSlug']].append(entry)

    project_signals = []
    portal_projects = {}

    for project in projects:
        items = latest_for_project(editions, project['slug'])
        signal = build_project_signal(project, items, len(project_tracking_map.get(project['slug'], [])))
        project_signals.append(signal)

        portal_projects[project['slug']] = {
            'label': signal['label'],
            'description': signal['description'],
            'items': [
                {
                    'name': Path(e['htmlUrl']).name,
                    'title': e['title'],
                    'rawTitle': e['rawTitle'],
                    'summary': e['summary'],
                    'url': e['htmlUrl'],
                    'publishedAt': e.get('publishedAt'),
                    'updatedAt': e['updatedAt'],
                    'size': e['size'],
                    'density': e['density'],
                    'densityLabel': e['densityLabel'],
                    'sourceLabel': edition_source_label(e),
                    'isQy': is_qy_edition(e),
                }
                for e in items
            ],
            'aggregateUrl': signal['aggregateUrl'],
            'recent': {
                'mode': signal['activity']['mode'],
                'title': signal['activity']['title'],
                'summary': signal['activity']['summary'],
                'kind': signal['activity']['kind'],
                'activityAt': signal['activity']['at'],
                'activityAtText': signal['activity']['atText'],
                'url': signal['activity']['url'],
                'sourceLabel': signal['activity']['sourceLabel'],
                'isQy': signal['activity']['isQy'],
            },
            'info': {
                'summary': signal['summary'],
                'stage': signal['stage'],
                'blockers': signal['blockers'],
                'updated': signal['updatedText'],
                'next': signal['next'],
                'trackingCount': signal['trackingCount'],
            },
        }

    project_signals.sort(key=lambda entry: entry['slug'])
    project_signals.sort(key=lambda entry: (entry['activity']['at'] or '', entry['updatedAt'] or ''), reverse=True)

    total_projects = len(project_signals)
    total_editions = len(editions)
    published_projects = sum(1 for entry in project_signals if entry['editionCount'])
    waiting_projects = total_projects - published_projects
    latest_edition = max(editions, key=edition_sort_key) if editions else None
    latest_project = max(projects, key=lambda project: project.get('updatedAt', '')) if projects else None
    lead_signal = project_signals[0] if project_signals else None
    lead_title = clip_text(lead_signal['activity']['title'], 56) if lead_signal else '项目门户已刷新'
    lead_summary = clip_text(lead_signal['activity']['summary'], 110) if lead_signal else '当前没有项目信号可展示。'
    lead_project = lead_signal['label'] if lead_signal else 'OpenClaw Newspaper'
    lead_time = lead_signal['activity']['atText'] if lead_signal else format_stamp(generated_at)
    lead_kind = lead_signal['activity']['kind'] if lead_signal else 'Portal Update'
    lead_url = lead_signal['activity']['url'] if lead_signal else '/site/index.html'
    lead_primary_label = '查看最新 QY 版' if lead_signal and lead_signal['activity']['isQy'] else '进入这个项目'

    active_tracking = sum(1 for entry in tracking_entries if entry['status'] == 'active')
    blocked_tracking = sum(1 for entry in tracking_entries if entry['status'] == 'blocked')
    done_tracking = sum(1 for entry in tracking_entries if entry['status'] == 'done')
    tracking_summary = {
        'itemCount': len(tracking_entries),
        'activeCount': active_tracking,
        'blockedCount': blocked_tracking,
        'doneCount': done_tracking,
        'plannedCount': sum(1 for entry in tracking_entries if entry['status'] == 'planned'),
        'priorityTrackingId': priority_tracking_id,
        'recentlyUpdatedAt': tracking_entries[0]['updatedAt'] if tracking_entries else None,
    }

    latest_edition_project = project_lookup.get(latest_edition['projectSlug']) if latest_edition else None
    signal_cards = [
        render_signal_card('Projects', total_projects, f'{published_projects} 已出刊 / {waiting_projects} 待首版'),
        render_signal_card('Editions', total_editions, f'最新 {format_stamp(edition_sort_key(latest_edition), generated_at)}'),
        render_signal_card('Tracking', tracking_summary['itemCount'], f'{active_tracking} 进行中 / {blocked_tracking} 阻塞'),
        render_signal_card(
            'Updated',
            latest_project['label'] if latest_project else '—',
            format_stamp(latest_project.get('updatedAt') if latest_project else None, generated_at),
            text=True,
        ),
        render_signal_card(
            'Lead Edition',
            clip_text(latest_edition['title'], 26) if latest_edition else '暂无归档版次',
            f'{latest_edition_project["label"] if latest_edition_project else "待补充"} · {format_stamp(edition_sort_key(latest_edition), generated_at)}',
            text=True,
        ),
    ]

    cards = []
    for entry in project_signals:
        count_text = f'{entry["editionCount"]} 版' if entry['editionCount'] else '待首版'
        signal_text = '最新 QY 版' if entry['activity']['isQy'] else ('版次信号' if entry['activity']['mode'] == 'edition' else '项目信号')
        card_href = entry['activity']['url'] if entry['activity']['isQy'] else entry['aggregateUrl']
        footer_action = '查看最新 QY 版' if entry['activity']['isQy'] else '进入项目长页'
        cards.append(
            f'<a class="project-card" href="{escape(card_href)}">'
            f'<div class="card-top"><span>{escape(entry["stage"])}</span><span>{escape(count_text)}</span></div>'
            f'<h3>{escape(entry["label"])}</h3>'
            f'<p class="card-description">{escape(clip_text(entry["description"], 60))}</p>'
            f'<div class="activity-block">'
            f'<small>最近动作 · {escape(entry["activity"]["kind"])}</small>'
            f'<b>{escape(clip_text(entry["activity"]["title"], 44))}</b>'
            f'<p>{escape(clip_text(entry["activity"]["summary"], 92))}</p>'
            '</div>'
            f'<div class="card-footer"><span>{escape(entry["activity"]["atText"])}</span>'
            f'<span>{entry["trackingCount"]} 个优化项</span><span>{escape(footer_action)}</span></div>'
            f'<div class="card-hint">{escape(signal_text)}</div>'
            '</a>'
        )

    recent_updates = []
    recent_updates_limit = min(5, len(project_signals))
    for entry in project_signals[:recent_updates_limit]:
        recent_updates.append(
            f'<a class="update-row" href="{escape(entry["activity"]["url"])}">'
            f'<span class="update-time">{escape(entry["activity"]["atText"])}</span>'
            f'<span class="update-project">{escape(entry["label"])}</span>'
            f'<span class="update-title">{escape(clip_text(entry["activity"]["title"], 36))}</span>'
            f'<span class="update-kind">{escape(entry["activity"]["kind"])}</span>'
            f'<span class="update-summary">{escape(clip_text(entry["activity"]["summary"], 72))}</span>'
            '</a>'
        )

    if tracking_entries:
        tracking_cards = ''.join(render_tracking_card(entry) for entry in tracking_entries)
        tracking_meta = f'{tracking_summary["itemCount"]} 项 · {active_tracking} 进行中 · {blocked_tracking} 阻塞'
    else:
        tracking_cards = (
            '<article class="tracking-card is-empty"><div class="tracking-top"><span>空</span><span>0%</span></div>'
            '<h3>还没有持续优化事项</h3>'
            '<p class="tracking-summary">先创建第一条 tracking item，这里会开始展示你的长期优化进展。</p>'
            '</article>'
        )
        tracking_meta = '暂无 tracking item'

    board_meta = f'按最近动作排序 · {total_editions} 版归档 · {waiting_projects} 个待首版项目'
    recent_meta = f'最近 {recent_updates_limit} 条 · 按动作时间'
    html = (
        PORTAL_TEMPLATE.replace('{{title}}', 'OpenClaw Newspaper Projects')
        .replace('{{heading}}', '项目总控台')
        .replace('{{dek}}', '把项目入口、头条、持续优化事项和唯一优先项压进一页：先扫优先提醒，再进项目长页连续读报。')
        .replace('{{heroSignals}}', ''.join(signal_cards))
        .replace('{{priorityBanner}}', render_priority_banner(priority_context))
        .replace('{{leadProject}}', escape(lead_project))
        .replace('{{leadKind}}', escape(lead_kind))
        .replace('{{leadTime}}', escape(lead_time))
        .replace('{{leadTitle}}', escape(lead_title))
        .replace('{{leadSummary}}', escape(lead_summary))
        .replace('{{leadUrl}}', escape(lead_url))
        .replace('{{leadPrimaryLabel}}', escape(lead_primary_label))
        .replace('{{recentMeta}}', escape(recent_meta))
        .replace('{{recentUpdates}}', ''.join(recent_updates))
        .replace('{{trackingMeta}}', escape(tracking_meta))
        .replace('{{trackingCards}}', tracking_cards)
        .replace('{{boardMeta}}', escape(board_meta))
        .replace('{{cards}}', ''.join(cards))
        .replace('{{generatedAt}}', generated_at)
    )
    SITE_INDEX.write_text(html, encoding='utf-8')
    PORTAL_DATA.parent.mkdir(parents=True, exist_ok=True)
    PORTAL_DATA.write_text(
        json.dumps(
            {
                'generatedAt': generated_at,
                'stats': {
                    'projectCount': total_projects,
                    'editionCount': total_editions,
                    'publishedProjectCount': published_projects,
                    'waitingProjectCount': waiting_projects,
                    'latestEdition': {
                        'projectSlug': latest_edition['projectSlug'],
                        'title': latest_edition['title'],
                        'publishedAt': latest_edition.get('publishedAt'),
                    }
                    if latest_edition
                    else None,
                    'recentlyUpdatedProject': {
                        'slug': latest_project['slug'],
                        'label': latest_project['label'],
                        'updatedAt': latest_project.get('updatedAt'),
                    }
                    if latest_project
                    else None,
                },
                'priority': priority_context,
                'trackingSummary': tracking_summary,
                'recentUpdates': [
                    {
                        'projectSlug': entry['slug'],
                        'projectLabel': entry['label'],
                        'title': entry['activity']['title'],
                        'summary': entry['activity']['summary'],
                        'kind': entry['activity']['kind'],
                        'activityAt': entry['activity']['at'],
                        'aggregateUrl': entry['aggregateUrl'],
                        'activityUrl': entry['activity']['url'],
                    }
                    for entry in project_signals
                ],
                'projects': portal_projects,
            },
            ensure_ascii=False,
            indent=2,
        )
        + '\n',
        encoding='utf-8',
    )
    PRIORITY_DATA.parent.mkdir(parents=True, exist_ok=True)
    PRIORITY_DATA.write_text(
        json.dumps(
            {
                'generatedAt': generated_at,
                'priority': priority_context,
            },
            ensure_ascii=False,
            indent=2,
        )
        + '\n',
        encoding='utf-8',
    )


def render_project(project, projects, editions, tracking_state):
    items = latest_for_project(editions, project['slug'])
    project_dir = ROOT / 'projects' / project['slug']
    project_dir.mkdir(parents=True, exist_ok=True)
    edition_lookup = {edition['id']: edition for edition in editions}
    project_lookup = {entry['slug']: entry for entry in projects}
    priority_context = resolve_priority_context(tracking_state, projects, editions)
    priority_tracking_id = priority_context['trackingId'] if priority_context else None
    project_tracking_entries = [
        build_tracking_entry(item, edition_lookup, project_lookup, priority_tracking_id)
        for item in tracking_state.get('items', [])
        if normalize_project_slug(item.get('projectSlug')) == project['slug']
    ]
    project_tracking_entries.sort(key=lambda entry: entry['id'])
    project_tracking_entries.sort(key=lambda entry: entry['updatedAt'], reverse=True)
    project_tracking_entries.sort(key=lambda entry: entry['isPriority'], reverse=True)

    switches = []
    for p in projects:
        cls = 'project-switch is-active' if p['slug'] == project['slug'] else 'project-switch'
        switches.append(f'<a class="{cls}" href="/projects/{p["slug"]}/index.html">{escape(p["label"])}</a>')

    edition_links = []
    edition_sections = []
    for idx, item in enumerate(items, start=1):
        is_qy = is_qy_edition(item)
        source_label = edition_source_label(item)
        density_name = density_short_label(item['density'])
        side_class = 'side-link is-qy' if is_qy else 'side-link'
        edition_links.append(
            f'<a class="{side_class}" href="#edition-{idx}"><small>{escape(density_name)} · 第 {idx:02d} 版</small>'
            f'<b>{escape(item["title"])}</b><span>{escape(item["publishedAt"].replace("T", " ")[:16])} · {escape(source_label)}</span></a>'
        )
        qy_link = (
            f'<a class="edition-action is-qy" href="{escape(item["htmlUrl"])}">打开最新 QY 版</a>'
            if is_qy
            else f'<a class="edition-action" href="{escape(item["htmlUrl"])}">单独打开版面</a>'
        )
        edition_sections.append(
            f'<section class="edition edition-{escape(item["density"])}" id="edition-{idx}">'
            '<div class="edition-head">'
            '<div class="edition-meta">'
            f'<small>{escape(density_name)} · 第 {idx:02d} 版</small>'
            f'<b>{escape(item["title"])}</b>'
            f'<span>{escape(item["publishedAt"].replace("T", " ")[:16])}</span>'
            '</div>'
            '<div class="edition-summary-wrap">'
            f'<div class="edition-flags"><span class="source-chip{" is-qy" if is_qy else ""}">{escape(source_label)}</span>{qy_link}</div>'
            f'<p>{escape(item["summary"])}</p>'
            '</div>'
            '</div>'
            f'<iframe class="edition-frame" src="{escape(item["htmlUrl"])}" loading="lazy" title="{escape(item["title"])}" data-edition-density="{escape(item["density"])}" sandbox="allow-same-origin"></iframe>'
            '</section>'
        )

    hero = items[0] if items else None
    if hero:
        hero_is_qy = is_qy_edition(hero)
        hero_title = f'{hero["title"]} 是当前最新版。' if not hero_is_qy else f'{hero["title"]} 是当前最新版，来自 qy-newspaper 导入。'
        hero_summary = hero['summary'] or project['summary']
        hero_links = [
            '<a class="preview-link is-strong" href="#edition-1">直达最新版</a>',
            f'<a class="preview-link{" is-qy" if hero_is_qy else ""}" href="{escape(hero["htmlUrl"])}">{"查看最新 QY 版" if hero_is_qy else "单独打开版面"}</a>',
            '<a class="preview-link" href="/site/index.html">项目门户</a>',
        ]
    else:
        hero_title = '这个项目位还没有报纸版次。'
        hero_summary = project['summary']
        hero_links = ['<a class="preview-link" href="/site/index.html">项目门户</a>']

    html = PROJECT_TEMPLATE
    replacements = {
        '{{projectLabel}}': escape(project['label']),
        '{{projectSwitches}}': ''.join(switches),
        '{{projectSummary}}': escape(project['summary']),
        '{{projectStage}}': escape(project['stage']),
        '{{editionCount}}': str(len(items)),
        '{{projectUpdated}}': escape(project['updatedAt'].replace('T', ' ')[:16]),
        '{{projectBlockers}}': escape(project['blockers']),
        '{{projectNext}}': escape(project['next']),
        '{{trackingPanel}}': render_project_tracking_panel(project_tracking_entries),
        '{{editionLinks}}': ''.join(edition_links),
        '{{heroTitle}}': escape(hero_title),
        '{{heroSummary}}': escape(hero_summary),
        '{{heroLinks}}': ''.join(hero_links),
        '{{editionSections}}': ''.join(edition_sections),
    }
    for old, new in replacements.items():
        html = html.replace(old, new)
    (project_dir / 'index.html').write_text(html, encoding='utf-8')


def run_render(projects_path: str | Path, editions_path: str | Path):
    projects_json = json.loads(Path(projects_path).read_text(encoding='utf-8'))
    editions_json = json.loads(Path(editions_path).read_text(encoding='utf-8'))
    tracking_state = load_tracking_state()
    validate_tracking_state(tracking_state, projects_json['projects'])
    projects = projects_json['projects']
    editions = editions_json['editions']
    generated_at = projects_json.get('generatedAt') or editions_json.get('generatedAt') or 'unknown'
    render_portal(projects, editions, tracking_state, generated_at)
    for project in projects:
        render_project(project, projects, editions, tracking_state)
    return len(projects)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--projects', default=str(ROOT / 'data' / 'source' / 'projects.json'))
    parser.add_argument('--editions', default=str(ROOT / 'data' / 'source' / 'editions.json'))
    args = parser.parse_args()
    count = run_render(args.projects, args.editions)
    print(f'rendered portal and {count} project pages')


if __name__ == '__main__':
    main()
