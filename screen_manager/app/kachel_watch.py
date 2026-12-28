"""Kachel Manager: the device watcher (wish of 2026-12-28) – a message on a phone when a Kachel device needs somebody.

Off until it is turned on with a phone. Then, once a minute, for every Kachel device not left out:
- `offline`  it has been away for `minutes`; and, once told, that it is back;
- `battery`  its battery is below `level`: it hangs on a charger, so it does not charge. Told again only after it had
             recovered by RECOVERED;
- `update`   its update failed or it went back to the version before (echod's "Update outcome" event).
Each is told once: what was told is kept in FILE, so neither a restart of this app nor one of Home Assistant tells it again.
At night (NIGHT, `quiet`) nothing is sent; what still holds in the morning is said then.

The message goes to one of Home Assistant's `notify.mobile_app_…` actions and holds the device's name and a number. It is
marked told only when Home Assistant took it. Nothing here touches a device. Tested by tests/test_kachel_watch.py.
"""
import asyncio
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import web

import atomic
import kachel_bare
import kachel_health
import kachel_notices
from i18n import REQUEST_LANGUAGE, t

LOG = logging.getLogger('kachel_manager')
FILE = 'kachel_watch.json'
EVERY = 60
NIGHT = (22, 7)        # the hours in which `quiet` holds messages back
RECOVERED = 10         # points above `level` from which a battery counts as charged again
FRESH = 24 * 3600      # an update's outcome older than this is no news
PHONE = re.compile(r'^mobile_app_[a-z0-9_]{1,80}$')
DEFAULTS = {'on': False, 'phone': '', 'offline': True, 'minutes': 30, 'battery': True, 'level': 20, 'update': True, 'quiet': True, 'without': []}
RANGES = {'minutes': (5, 1440), 'level': (5, 60)}


def clean(value):
    """The settings, whole; ValueError names what does not fit."""
    if not isinstance(value, dict) or set(value) - set(DEFAULTS):
        raise ValueError('settings')
    out = {**DEFAULTS, **value}
    for key, default in DEFAULTS.items():
        given = out[key]
        if isinstance(default, bool):
            fits = isinstance(given, bool)
        elif key in RANGES:
            fits = isinstance(given, int) and not isinstance(given, bool) and RANGES[key][0] <= given <= RANGES[key][1]
        elif key == 'phone':
            fits = given == '' or (isinstance(given, str) and bool(PHONE.match(given)))
        else:
            fits = isinstance(given, list) and len(given) <= 50 and all(isinstance(v, str) and 0 < len(v) <= 80 for v in given)
        if not fits:
            raise ValueError(key)
    if out['on'] and not out['phone']:
        raise ValueError('phone')
    return {**out, 'without': list(dict.fromkeys(out['without']))}


class Watch:
    """The settings, and what was told of which device: {device: {offline: since, battery: true, update: when}}."""

    def __init__(self, folder):
        self.path = Path(folder) / FILE
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        try:
            self.settings = clean(data.get('settings') or {})
        except ValueError:
            self.settings = dict(DEFAULTS)
        self.told = {k: v for k, v in (data.get('told') or {}).items() if isinstance(v, dict)} if isinstance(data.get('told'), dict) else {}

    def save(self):
        atomic.write_text(self.path, json.dumps({'settings': self.settings, 'told': self.told}))

    def put(self, value):
        self.settings = clean(value)
        self.save()
        return self.settings


def phones(manager):
    """The phones Home Assistant can send a message to: [[service, name]]."""
    offered = (getattr(manager.ha, 'services', None) or {}).get('notify') or {}
    return [[s, s.removeprefix('mobile_app_').replace('_', ' ')] for s in sorted(offered) if PHONE.match(s)]


def devices(manager):
    """[(tablet device id, name, screen)] of every Kachel device, once."""
    out, seen = [], set()
    screens = [s for s in manager.screens() if isinstance(s, dict)]
    for screen in [*screens, *kachel_bare.bare(manager, screens)]:
        key = kachel_notices.tablet_of(manager, screen)
        if key and screen.get('node') and key not in seen:
            seen.add(key)
            out.append((key, str(screen.get('name') or screen['node'])[:60], screen))
    return out


def reading(manager, screen, now):
    """{away: seconds or None, battery: percent or None, outcome: (what, when) or None} as Home Assistant has it."""
    states = getattr(manager.ha, 'states', {}) or {}
    found = kachel_health.found(manager, screen)
    boot = states.get(found.get('last_boot')) or {}
    away = None
    if boot.get('state') == 'unavailable':
        since = kachel_health.moment(boot.get('last_changed'))
        away = max(0, now - since) if since is not None else 0
    outcome = states.get(found.get('outcome')) or {}
    when, what = kachel_health.moment(outcome.get('state')), (outcome.get('attributes') or {}).get('event_type')
    return {'away': away, 'battery': kachel_health.number((states.get(found.get('battery')) or {}).get('state')),
            'outcome': (what, when) if when is not None and what in ('failed', 'rolled_back', 'installed') else None}


def news(settings, name, read, told, now):
    """What is to be said of one device: [(text, what `told` becomes once it was sent)]; and `told` without what is over."""
    told, out = dict(told), []
    away = read['away']
    if settings['offline']:
        if away is None and 'offline' in told:
            out.append((t('addon.kachel_watch.back', name=name), {'offline': None}))
        elif away is not None and away >= settings['minutes'] * 60 and 'offline' not in told:
            out.append((t('addon.kachel_watch.offline', name=name, minutes=round(away / 60)), {'offline': int(now - away)}))
    else:
        told.pop('offline', None)
    battery = read['battery']
    if battery is not None and battery >= settings['level'] + RECOVERED or not settings['battery']:
        told.pop('battery', None)
    elif battery is not None and battery < settings['level'] and 'battery' not in told:
        out.append((t('addon.kachel_watch.battery', name=name, level=round(battery)), {'battery': True}))
    if settings['update'] and read['outcome']:
        what, when = read['outcome']
        if what != 'installed' and told.get('update') != int(when) and now - when < FRESH:
            out.append((t(f'addon.kachel_watch.{what}', name=name), {'update': int(when)}))
    return out, told


async def send(manager, message):
    settings = manager.kachel_watch.settings
    await manager.ha.call(f"notify.{settings['phone']}", {'title': t('addon.kachel_watch.title'), 'message': message,
                                                          'data': {'tag': 'kachel-watch', 'group': 'kachel'}})


async def look(manager, now=None):
    """One round over all devices; how many messages went out."""
    keeper, now = manager.kachel_watch, now or time.time()
    settings, sent = keeper.settings, 0
    if not settings['on'] or not settings['phone']:
        return 0
    region = getattr(manager, 'region', None)
    if region is not None:
        REQUEST_LANGUAGE.set(region.language())  # nobody's editor asked: the house's language
    hour = datetime.fromtimestamp(now, getattr(manager.ha, 'time_zone', None) or timezone.utc).hour
    if settings['quiet'] and (hour >= NIGHT[0] or hour < NIGHT[1]):
        return 0
    before = json.dumps(keeper.told, sort_keys=True)
    say = []
    for key, name, screen in devices(manager):
        if key in settings['without']:
            keeper.told.pop(key, None)
            continue
        found, keeper.told[key] = news(settings, name, reading(manager, screen, now), keeper.told.get(key) or {}, now)
        say += [(key, text, change) for text, change in found]
    if say:
        # One message for all of it: when the Wi-Fi was away, every device was.
        try:
            await send(manager, '\n'.join(text for _, text, _ in say))
            sent = len(say)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - Home Assistant away, the phone gone: the next round tries again
            LOG.warning('Device watcher: the message could not be sent (%s)', type(error).__name__)
        else:
            LOG.info('Device watcher: %d said', sent)
            for key, _, change in say:
                kept = {**keeper.told[key], **change}
                keeper.told[key] = {k: v for k, v in kept.items() if v is not None}
    keeper.told = {k: v for k, v in keeper.told.items() if v}
    if json.dumps(keeper.told, sort_keys=True) != before:
        keeper.save()
    return sent


async def loop(manager):
    while True:
        await asyncio.sleep(EVERY)
        try:
            await look(manager)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - one bad round must not end the watch
            LOG.warning('Device watcher: a round failed (%s)', type(error).__name__)


def routes(app, manager):
    """GET/PUT /api/kachel/watch, and POST …/test: a message to the phone kept, now."""
    def view():
        return web.json_response({'settings': manager.kachel_watch.settings, 'phones': phones(manager),
                                  'devices': [[key, name] for key, name, _ in devices(manager)]})

    async def get(request):
        return view()

    async def put(request):
        try:
            manager.kachel_watch.put(await request.json())
        except ValueError as error:
            why = 'phone' if str(error) == 'phone' else 'settings'
            raise ValueError(t(f'addon.errors.kachel_watch.{why}')) from None
        return view()

    async def test(request):
        if not manager.kachel_watch.settings['phone']:
            raise ValueError(t('addon.errors.kachel_watch.phone'))
        try:
            await send(manager, t('addon.kachel_watch.test'))
        except Exception:  # noqa: BLE001
            raise ValueError(t('addon.errors.kachel_watch.away')) from None
        return web.json_response({'sent': True})

    app.router.add_get('/api/kachel/watch', get)
    app.router.add_put('/api/kachel/watch', put)
    app.router.add_post('/api/kachel/watch/test', test)
