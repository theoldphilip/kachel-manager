"""Kachel Manager: every setting of a Kachel device, as its own menu has it (wish of 2026-12-28: all of them here too,
sorted alike, and both sides always the same).

The device says them itself (echod tessera/settings_kachel.go): its action `<domain>.<node>_settings` answers {"v", "rev",
"groups": [{id, label, icon}], "rows": [{id, group, section, label, sub, kind, on, value, options, current, here}]}, and
`<node>_settings_set` {id, value} does what a tap on that row does and answers the same. So there is no list to keep in
step here: a setting new on the device is in the editor without a new Kachel Manager. A row with `here` is only shown,
the device alone changes it (Wi-Fi, a PIN).

For a minute and a half after an answer the device tells every change by the event EVENT, wherever it was made; while
somebody looks (`stream`) this module asks again at each event and at least every RENEW seconds, which keeps that going.
A device without the action (an older version) keeps the Device page's rows (kachel_device.py).

Routes: GET /api/screens/{inbox}/kachel/settings, its /events, and POST {id, value}.
"""
import asyncio
import json

from aiohttp import web

import kachel
from i18n import t

EVENT = 'esphome.screen_settings'
READ, SET = '_settings', '_settings_set'
ANSWER_SECONDS = 10
RENEW = 45
KINDS = ('switch', 'choice', 'step')
MAX_ROWS, MAX_OPTIONS, MAX_TEXT = 300, 200, 300
# Whoever looks at a device's settings now: told by the event (`changed`).
_lookers = set()


def changed():
    """A device said its settings changed: every open page asks its own device again."""
    for wake in _lookers:
        wake.set()


def _action(manager, screen, suffix):
    node = (screen or {}).get('node')
    if not isinstance(node, str) or not node:
        return None
    domain, service = kachel.domain_of(node), node.replace('-', '_') + suffix
    offered = (getattr(manager.ha, 'services', None) or {}).get(domain) or {}
    return (domain, service) if service in offered else None


def _text(value):
    return value[:MAX_TEXT] if isinstance(value, str) else ''


def _clean(answer):
    """The device's answer as the editor takes it, or None for what is not one."""
    if isinstance(answer, dict) and isinstance(answer.get('response'), dict):
        answer = answer['response']
    if not isinstance(answer, dict) or not isinstance(answer.get('rows'), list) or not isinstance(answer.get('groups'), list):
        return None
    groups = [{'id': _text(g.get('id')), 'label': _text(g.get('label'))} for g in answer['groups'] if isinstance(g, dict) and _text(g.get('id'))]
    known = {g['id'] for g in groups}
    rows = []
    for row in answer['rows'][:MAX_ROWS]:
        if not isinstance(row, dict) or row.get('kind') not in KINDS or row.get('group') not in known or not _text(row.get('label')):
            continue
        out = {key: _text(row.get(key)) for key in ('id', 'group', 'section', 'label', 'sub', 'kind', 'value')}
        out['on'] = row.get('on') is True
        out['here'] = row.get('here') is True or not out['id']
        if out['kind'] == 'choice':
            out['options'] = [_text(o) for o in (row.get('options') or [])[:MAX_OPTIONS] if isinstance(o, str)]
            at = row.get('current')
            out['current'] = int(at) if isinstance(at, (int, float)) and not isinstance(at, bool) and 0 <= at < len(out['options']) else -1
        rows.append(out)
    return {'available': True, 'groups': groups, 'rows': rows}


async def _call(manager, action, data):
    try:
        answer = await asyncio.wait_for(manager.ha.call_answer(*action, data), ANSWER_SECONDS)
    except (asyncio.TimeoutError, TimeoutError):
        raise ValueError(t('addon.errors.kachel_settings.no_answer')) from None
    out = _clean(answer)
    if out is None:
        raise ValueError(t('addon.errors.kachel_settings.no_answer'))
    return out


def _screen(manager, inbox):
    screen = manager.screen(inbox)
    if screen is None:
        raise ValueError(t('addon.errors.not_paired'))
    return screen


async def read(manager, inbox):
    """The device's settings; {"available": false} for a device that does not say them."""
    screen = _screen(manager, inbox)
    action = _action(manager, screen, READ)
    if action is None:
        return {'available': False, 'groups': [], 'rows': []}
    return await _call(manager, action, {})


async def change(manager, inbox, row, value):
    """One change, made by the device itself; its settings afterwards. The device refuses what is not one of its own."""
    action = _action(manager, _screen(manager, inbox), SET)
    if action is None or not isinstance(row, str) or not 0 < len(row) <= 80 or not isinstance(value, str) or not 0 < len(value) <= 80:
        raise ValueError(t('addon.errors.kachel_settings.request'))
    try:
        out = await _call(manager, action, {'id': row, 'value': value})
    except ValueError:
        raise
    except Exception as error:  # noqa: BLE001 - the device's own no, through Home Assistant
        here = 'only at the device' in str(error)
        raise ValueError(t(f"addon.errors.kachel_settings.{'here' if here else 'refused'}")) from None
    changed()
    return out


async def stream(manager, request):
    """The settings again whenever the device says they changed; {"offline": true} while it does not answer."""
    inbox = request.match_info['inbox']
    _screen(manager, inbox)   # refuse an unknown screen before the stream starts
    response = web.StreamResponse(headers={'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store',
                                           'X-Accel-Buffering': 'no', 'X-Content-Type-Options': 'nosniff'})
    wake, sent = asyncio.Event(), None
    _lookers.add(wake)
    try:
        await response.prepare(request)
        while True:
            wake.clear()
            try:
                body = json.dumps(await read(manager, inbox), ensure_ascii=False)
            except (ConnectionResetError, asyncio.CancelledError):
                raise
            except Exception:  # noqa: BLE001 - offline, restarting: said, and asked again
                body = '{"offline": true}'
            await response.write(f'data: {body}\n\n'.encode() if body != sent else b': keepalive\n\n')
            sent = body
            try:
                await asyncio.wait_for(wake.wait(), 15 if 'offline' in body[:12] else RENEW)
            except (asyncio.TimeoutError, TimeoutError):
                pass
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    finally:
        _lookers.discard(wake)
    return response


def routes(app, manager):
    async def view(request):
        return web.json_response(await read(manager, request.match_info['inbox']))

    async def events(request):
        return await stream(manager, request)

    async def act(request):
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError(t('addon.errors.kachel_settings.request'))
        return web.json_response(await change(manager, request.match_info['inbox'], data.get('id'), data.get('value')))

    app.router.add_get('/api/screens/{inbox}/kachel/settings', view)
    app.router.add_get('/api/screens/{inbox}/kachel/settings/events', events)
    app.router.add_post('/api/screens/{inbox}/kachel/settings', act)
