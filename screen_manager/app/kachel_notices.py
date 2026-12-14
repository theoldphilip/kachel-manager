"""Kachel Manager: notices (doorbell, mail, parcel) to the Kachel devices Philip picks for each (F4, decided 2026-11-28 22:34).

One event for the whole house, `kachel_notify`, and the Kachel Manager hands it on: to each Kachel device whose choice
holds the notice's kind, as that device's own action `<domain>.<node>_notify` (or `_notify_picture` with a camera). A device
of the base (Fire, Laufband, new living room) has no Home Assistant token: for a camera it gets a short-lived address of
the picture from the Kachel integration (`kachel.camera_link`, integration 0.8.0); without that action the text comes
alone. How a device shows a notice is its own (the Laufband: only the doorbell, a strip in its header).

Event data: kind (or tag) doorbell|mailbox|parcel (anything else: other), title, message, icon (also `kachel:mark`),
camera (camera./image. entity), seconds, chime (on/off). The choice is kept per Home Assistant device (the tablet, so an
inbox appearing later keeps it) in FILE. Nothing is chosen at first: a notice reaches no device until Philip picks it.
Home Assistant's automations are not changed by this (they move with the rebuild, G3). Tested by tests/test_kachel_notices.py.
"""
import asyncio
import time
import json
import logging
import re
from pathlib import Path

from aiohttp import web

import atomic
import kachel
import kachel_bare

LOG = logging.getLogger('kachel_manager')
EVENT = 'kachel_notify'
KINDS = ('doorbell', 'mailbox', 'parcel', 'other')
FILE = 'kachel_notices.json'
CAMERA = re.compile(r'^(camera|image)\.[a-z0-9_]+$')
LINK_SECONDS = (5, 900)


class Choices:
    """{device id: [kinds]} in FILE beside the add-on's other data."""

    def __init__(self, folder):
        self.path = Path(folder) / FILE
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            data = {}
        self.chosen = {key: clean(value) for key, value in data.items()} if isinstance(data, dict) else {}

    def get(self, device):
        return list(self.chosen.get(device, []))

    def put(self, device, kinds):
        self.chosen[device] = clean(kinds)
        atomic.write_text(self.path, json.dumps(self.chosen, ensure_ascii=False))
        return self.get(device)


def clean(kinds):
    """The known kinds of `kinds`, in KINDS' order."""
    kinds = kinds if isinstance(kinds, list) else []
    return [kind for kind in KINDS if kind in kinds]


def kind_of(data):
    kind = data.get('kind') or data.get('tag')
    return kind if kind in KINDS[:3] else 'other'


def tablet_of(manager, screen):
    """The Home Assistant device of the tablet itself (the top of the inbox's device), the key of its choice."""
    own = (screen or {}).get('device_id')
    devices = {d.get('id'): d for d in getattr(manager.ha, 'devices', None) or [] if isinstance(d, dict)}
    return (devices.get(own) or {}).get('via_device_id') or own


def devices(manager):
    """[(tablet device id, node, domain, name)] of every Kachel device this app knows (with an inbox or without)."""
    out, seen = [], set()
    screens = [s for s in manager.screens() if isinstance(s, dict)]
    for screen in [*screens, *kachel_bare.bare(manager, screens)]:
        key, node = tablet_of(manager, screen), screen.get('node')
        if not key or not node or key in seen:
            continue
        seen.add(key)
        slug = node.replace('-', '_')
        out.append((key, slug, kachel.domain_of(slug), screen.get('name') or slug))
    return out


def has(manager, domain, service):
    return service in ((getattr(manager.ha, 'services', None) or {}).get(domain) or {})


def seconds_of(data, kind):
    try:
        value = int(float(data.get('seconds', data.get('timeout'))))
    except (TypeError, ValueError):
        value = 60 if kind == 'doorbell' else 30
    return max(0, min(value, 3600))


def text(value, limit):
    return str(value)[:limit] if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ''


async def deliver(manager, data):
    """Hand one notice to the chosen devices. {'sent': [names], 'skipped': [names without the action]}."""
    data = data if isinstance(data, dict) else {}
    kind = kind_of(data)
    seconds = seconds_of(data, kind)
    base = {'title': text(data.get('title'), 120) or {'doorbell': 'Türklingel', 'mailbox': 'Post', 'parcel': 'Paket'}.get(kind, 'Hinweis'),
            'message': text(data.get('message'), 500), 'chime': 'off' if data.get('chime') in ('off', False) else 'on',
            'speak': 'off', 'tag': kind if kind != 'other' else text(data.get('tag'), 40), 'seconds': seconds}
    camera = data.get('camera') if isinstance(data.get('camera'), str) and CAMERA.match(data['camera']) else None
    targets = [d for d in devices(manager) if kind in manager.kachel_notices.get(d[0])]
    picture = None
    if camera and targets:
        # The ring's camera may be asked for live (kachel_ask `live` without an entity: this one) for as long as its still.
        cameras = getattr(manager, 'alert_cameras', None)
        if isinstance(cameras, dict):
            cameras[camera] = time.monotonic()
        manager.kachel_last_camera = camera
        link_seconds = max(LINK_SECONDS[0], min(LINK_SECONDS[1], max(seconds, 120)))
        try:
            answer = await manager.ha.call_answer('kachel', 'camera_link', {'entity_id': camera, 'seconds': link_seconds})
            picture = answer.get('picture') if isinstance(answer, dict) and isinstance(answer.get('picture'), str) else None
        except Exception as error:  # noqa: BLE001 - integration before 0.8.0, camera away: the text still comes
            LOG.info('Notice %s: no camera picture for the devices (%s)', kind, error)
    sent, skipped = [], []

    async def one(domain, node, name):
        if picture and has(manager, domain, f'{node}_notify_picture'):
            await manager.ha.call(f'{domain}.{node}_notify_picture', {**base, 'picture': picture, 'sound': 'off'})
        elif has(manager, domain, f'{node}_notify'):
            await manager.ha.call(f'{domain}.{node}_notify', {**base, 'icon': text(data.get('icon'), 80)})
        else:
            skipped.append(name)
            return
        sent.append(name)

    results = await asyncio.gather(*(one(domain, node, name) for _, node, domain, name in targets), return_exceptions=True)
    for (_, _, _, name), result in zip(targets, results):
        if isinstance(result, BaseException):
            LOG.warning('Notice %s to %s failed (%s)', kind, name, result)
    if targets:
        LOG.info('Notice %s: %s%s', kind, ', '.join(sent) or 'no device',
                 f' (no notify action: {", ".join(skipped)})' if skipped else '')
    return {'sent': sent, 'skipped': skipped}


async def loop(manager):
    """The house's notices (HA client's kachel_notice_events): one at a time."""
    queue = manager.ha.kachel_notice_events
    while True:
        body = await queue.get()
        try:
            await deliver(manager, body)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - one failed notice must not stop the next
            LOG.warning('A notice could not be handed on (%s)', error)


def routes(app, manager):
    """GET/PUT /api/screens/{inbox}/kachel/notices: which kinds of notices this device gets."""
    def device(request):
        screen = manager.screen(request.match_info['inbox'])
        key = tablet_of(manager, screen)
        if not screen or not key:
            raise ValueError('unknown device')
        return key

    async def view(request):
        return web.json_response({'kinds': manager.kachel_notices.get(device(request)), 'all': list(KINDS)})

    async def put(request):
        data = await request.json()
        kinds = data.get('kinds') if isinstance(data, dict) else None
        if not isinstance(kinds, list):
            raise ValueError('kinds missing')
        return web.json_response({'kinds': manager.kachel_notices.put(device(request), kinds), 'all': list(KINDS)})

    app.router.add_get('/api/screens/{inbox}/kachel/notices', view)
    app.router.add_put('/api/screens/{inbox}/kachel/notices', put)
