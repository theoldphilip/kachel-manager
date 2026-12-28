"""Kachel Manager: a Kachel device's health (F1) and its endurance test before stable (F2), zentrale 2026-11-28.

Per device: the time since its last start ("Last boot"), its outages of the last 7 days (Home Assistant's history, read
only: every change of the watched entity to `unavailable`), its restarts in that time (changes of "Last boot"), battery,
Wi-Fi, Kachel version and update channel. Background: the old living room tablet had 107 short outages nobody saw.

A device on a test version (channel `dev`, or a version with `-b`) shows how long it has run without an outage or a
restart; from READY_HOURS on that is "ready for stable". Only a hint for Philip: nothing is released by this.

The entities are found like the Device page's (kachel_device.devices_of, echod's `original_name`). Nothing is written.
Tested by tests/test_kachel_health.py.
"""
from datetime import datetime, timezone
import re
import time

from aiohttp import web

import kachel
import kachel_device

DAYS = 7
READY_HOURS = 24
KEEP = 60           # seconds a device's health is kept before Home Assistant's history is read again
GONE = (None, '', 'unknown', 'unavailable')
# key: (echod's name of the entity, its domain)
NAMES = {
    'last_boot': ('Last boot', 'sensor'),
    'version': ('Kachel version', 'sensor'),
    'channel': ('Update channel', 'select'),
    'battery': ('Battery level', 'sensor'),
    'wifi': ('Wifi signal', 'sensor'),
    # Wi-Fi rejoins by kacheld since its start (fire-app offered it for F1, kacheld 1.0.2): shown once the device has it.
    'rejoins': ('Wifi rejoins', 'sensor'),
    # What became of the last update, for the device watcher (kachel_watch.py).
    'outcome': ('Update outcome', 'event'),
}
BY_NAME = {value: key for key, value in NAMES.items()}
_kept = {}


def found(manager, screen):
    """{key: entity_id} of NAMES on the device's entities."""
    ids = kachel_device.devices_of(manager, screen)
    out = {}
    for item in getattr(manager.ha, 'registry', None) or []:
        if not (isinstance(item, dict) and isinstance(item.get('entity_id'), str) and item.get('device_id') in ids
                and kachel.ours(item) and not item.get('disabled_by')):
            continue
        key = BY_NAME.get((item.get('original_name'), item['entity_id'].split('.')[0]))
        if key and key not in out:
            out[key] = item['entity_id']
    return out


def moment(value):
    """Unix time of an ISO time stamp, or None."""
    if not isinstance(value, str) or value in GONE:
        return None
    try:
        when = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()


def number(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def outages(changes):
    """[(begin, end or None)]: the stretches of `changes` [(unix time, state)] in which the entity was `unavailable`.
    The first row is the state at the start of the window: one already unavailable then counts from there."""
    out, begin = [], None
    for when, state in sorted(changes, key=lambda row: row[0]):
        if state == 'unavailable':
            if begin is None:
                begin = when
        elif begin is not None:
            out.append((begin, when))
            begin = None
    if begin is not None:
        out.append((begin, None))
    return out


def restarts(changes):
    """How many times "Last boot" took a new value in `changes`: each one is a start of the device."""
    seen = [state for _, state in sorted(changes, key=lambda row: row[0]) if state not in GONE]
    return sum(1 for before, after in zip(seen, seen[1:]) if before != after)


def test_version(version, channel):
    """A version still under test: the channel dev, or a version with -b (1.0.2-b1)."""
    return channel == 'dev' or bool(isinstance(version, str) and re.search(r'-b\d*$', version))


def summary(values, online, outage_rows=None, restart_count=None, now=None):
    """The health as the editor shows it. `values`: {key: state} of NAMES; `outage_rows`: outages(); None where the
    history could not be read."""
    now = now or time.time()
    boot = moment(values.get('last_boot'))
    history = outage_rows is not None
    rows = outage_rows or []
    ended = [end for _, end in rows if end is not None]
    ongoing = any(end is None for _, end in rows)
    version = values.get('version') if values.get('version') not in GONE else None
    channel = values.get('channel') if values.get('channel') not in GONE else None
    test = test_version(version, channel)
    # Quiet since the later of the last start and the end of the last outage; an outage going on now means not quiet.
    since = max([moment_ for moment_ in (boot, *ended) if moment_ is not None], default=None)
    quiet = None if (not online or ongoing or since is None or not history) else max(0.0, now - since)
    return {
        'online': bool(online),
        'last_boot': boot,
        'uptime': max(0.0, now - boot) if boot and online else None,
        'history': history,
        'days': DAYS,
        'outages': len(rows) if history else None,
        'offline': sum(((end or now) - begin) for begin, end in rows) if history else None,
        'last_outage': max((begin for begin, _ in rows), default=None) if history else None,
        'restarts': restart_count,
        'battery': number(values.get('battery')),
        'wifi': number(values.get('wifi')),
        'rejoins': number(values.get('rejoins')),
        'version': version,
        'channel': channel,
        'test': test,
        'quiet_hours': round(quiet / 3600, 1) if quiet is not None else None,
        'ready_hours': READY_HOURS,
        'ready': bool(test and quiet is not None and quiet >= READY_HOURS * 3600),
    }


async def health(manager, inbox):
    """A device's health (summary), its history read at most once a minute."""
    screen = manager.screen(inbox)
    if screen is None:
        raise ValueError('unknown device')
    kept = _kept.get(inbox)
    if kept and time.monotonic() - kept[0] < KEEP:
        return kept[1]
    entities = found(manager, screen)
    states = getattr(manager.ha, 'states', {}) or {}
    values = {key: (states.get(eid) or {}).get('state') for key, eid in entities.items()}
    # Watched for outages: "Last boot" (it changes only at a start, so its history is short), else the inbox.
    watched = entities.get('last_boot') or (inbox if '.' in str(inbox) else None)
    rows = count = None
    if watched:
        try:
            changes = await manager.ha.state_changes(watched, DAYS * 24)
            rows = outages(changes)
            if watched == entities.get('last_boot'):
                count = restarts(changes)
        except Exception:   # no history (recorder off, Home Assistant away): shown as unknown, never an error
            rows = count = None
    # Kachel light (kachel_board.APP_BOARDS): its channel does nothing (a test version is one with -b), and it has no
    # battery or Wi-Fi rejoin readings at all; the card says so instead of leaving them out unexplained.
    import kachel_board
    app = bool((kachel_board.info(manager, screen) or {}).get('app'))
    if app:
        values = {**values, 'channel': None}
    out = {**summary(values, screen.get('online'), rows, count), 'app': app}
    _kept[inbox] = (time.monotonic(), out)
    return out


def routes(app, manager):
    """GET /api/screens/{inbox}/kachel/health."""
    async def view(request):
        return web.json_response(await health(manager, request.match_info['inbox']))

    app.router.add_get('/api/screens/{inbox}/kachel/health', view)
