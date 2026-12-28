"""Kachel Manager: backups of the Kachel devices, to put back on the same device or on another (wish of 2026-12-28).

A backup is one JSON file in FOLDER beside the add-on's other data (so Home Assistant's own backup holds them too):

    {"kachel_backup": 1, "made": <unix time>, "kind": "auto"|"hand"|"before"|"file", "devices": [{"name", "mac", "board", "parts": {…}}]}

`parts` of a device (PARTS), each there only when the device has it:
- `pages`     {layout, sourceGrid, positions}: the page document;
- `functions` kachel_functions' choice, `sources` kachel_sources' {sources, room}, `notices` the kinds sent to it;
- `saver`     the screensaver chosen in this app (screen_saver);
- `settings`  the rows of the device's own menu [{id, group, label, kind, on, value}] (kachel_settings), with `settings_at`.
              A device that does not answer keeps those of its last backup.

Kinds: `auto` once a night (from HOUR on, only when something changed), `hand`, `file` (read in), and `before`: what a
device had right before a restore. KEEP says how many of each stay.

Restoring (`restore`) goes the way the editor's saves go, so everything is checked as a save is; what does not fit is
left out and said. On another device (another MAC) the room, and the settings of ONE_DEVICE, stay the target's own.
NEVER is not set by any backup: ways into the device, its microphone, its update channel. They are named in the result.
Passwords, PINs, the guests' Wi-Fi and the doorbell service's key are in no backup.

A layout made for a grid the target cannot take is laid out anew by the page (web/src/model/pages.ts adaptGrid), which
sends it with the request (`layout`). Tested by tests/test_kachel_backup.py.
"""
import asyncio
import json
import logging
import re
import secrets
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import web

import atomic
import kachel_config
import kachel_functions
import kachel_keep
import kachel_notices
import kachel_settings
import kachel_sources
from i18n import t

LOG = logging.getLogger('kachel_manager')
VERSION = 1
FOLDER, CHOICE = 'kachel_backups', 'kachel_backup.json'
KEEP = {'auto': 14, 'hand': 20, 'before': 10, 'file': 10}
PARTS = ('pages', 'functions', 'sources', 'notices', 'saver', 'settings')
HOUR = 3
EVERY = 600
MAX_FILE = 8 * 1024 * 1024
MAX_DEVICES = 50
ID = re.compile(r'^\d{8}-\d{6}-(auto|hand|before|file)-[0-9a-f]{6}$')
# Rows no backup sets: they open a way in, listen, or decide which versions come.
NEVER = {'ssh', 'remoteapi', 'setuppage', 'screenweb', 'camweb', 'talkback', 'settingslock', 'mic', 'updates', 'demomode', 'dnd'}
# Groups that belong to one device: not taken to another.
ONE_DEVICE = {'network', 'device'}
# The device's page of this app's functions: they come back with `functions`.
OURS = {'auto'}
ROUNDS = 3             # a row may show only once another is on


def _zone(manager):
    return getattr(manager.ha, 'time_zone', None) or timezone.utc


def _refuse(why):
    return ValueError(t(f'addon.errors.kachel_backup.{why}'))


class Backups:
    def __init__(self, folder):
        self.folder, self.choice = Path(folder) / FOLDER, Path(folder) / CHOICE
        try:
            self.nightly = json.loads(self.choice.read_text(encoding='utf8')).get('nightly') is not False
        except (OSError, ValueError, AttributeError):
            self.nightly = True
        self.day = None         # the night already seen to
        self.job = None         # the restore running, or the last one's end
        self.task = None

    def turn(self, on):
        atomic.write_text(self.choice, json.dumps({'nightly': on}))
        self.nightly = on

    def _path(self, key):
        if not isinstance(key, str) or not ID.match(key):
            raise _refuse('gone')
        return self.folder / f'{key}.json'

    def ids(self):
        try:
            return sorted((p.stem for p in self.folder.glob('*.json') if ID.match(p.stem)), reverse=True)
        except OSError:
            return []

    def read(self, key):
        try:
            return check(json.loads(self._path(key).read_text(encoding='utf8')))
        except (OSError, ValueError):
            raise _refuse('gone') from None

    def all(self):
        """Every readable backup, the newest first: [(id, backup)]."""
        out = []
        for key in self.ids():
            try:
                out.append((key, self.read(key)))
            except ValueError:
                LOG.warning('Backup %s cannot be read', key)
        return out

    def write(self, backup, zone=timezone.utc):
        kind = backup['kind']
        key = f"{datetime.fromtimestamp(time.time(), zone):%Y%m%d-%H%M%S}-{kind}-{secrets.token_hex(3)}"
        atomic.write_text(self._path(key), json.dumps(backup, ensure_ascii=False))
        for old in [k for k in self.ids() if k.split('-')[2] == kind and k != key][KEEP[kind] - 1:]:
            self.drop(old)
        return key

    def drop(self, key):
        path = self._path(key)
        if not path.exists():
            raise _refuse('gone')
        path.unlink()


def check(data):
    """A backup as this module reads it; ValueError for anything else. What the parts hold is checked when restored."""
    if not isinstance(data, dict) or type(data.get('kachel_backup')) is not int:
        raise _refuse('file')
    if data['kachel_backup'] > VERSION:
        raise _refuse('newer')
    devices = data.get('devices')
    if not isinstance(devices, list) or not 0 < len(devices) <= MAX_DEVICES or not isinstance(data.get('made'), (int, float)):
        raise _refuse('file')
    out = []
    for device in devices:
        parts = device.get('parts') if isinstance(device, dict) else None
        if not isinstance(parts, dict) or not isinstance(device.get('name'), str):
            raise _refuse('file')
        shapes = {'notices': list, 'settings': list}
        kept = {part: parts[part] for part in PARTS if isinstance(parts.get(part), shapes.get(part, dict))}
        mac, board, at = device.get('mac'), device.get('board'), device.get('settings_at')
        out.append({'name': device['name'][:80], 'mac': mac if isinstance(mac, str) else None, 'board': board if isinstance(board, str) else None,
                    **({'settings_at': at} if isinstance(at, (int, float)) else {}), 'parts': kept})
    kind = data.get('kind')
    return {'kachel_backup': VERSION, 'made': data['made'], 'kind': kind if kind in KEEP else 'file', 'devices': out}


# ----- making one -----

async def of_device(manager, screen, last=None):
    """One device as it is now. `last` is its entry in an earlier backup, for a device that does not say its settings."""
    inbox, parts = screen['id'], {}
    record = manager.store.get(inbox)
    if isinstance(record, dict) and isinstance(record.get('layout'), dict) and record['layout'].get('pages'):
        parts['pages'] = {'layout': record['layout'], 'sourceGrid': record['sourceGrid'], 'positions': (record.get('workspace') or {}).get('positions') or {}}
    functions, sources = manager.kachel_functions.get(inbox), manager.kachel_sources.get(inbox)
    if functions:
        parts['functions'] = functions
    if sources.get('sources') or sources.get('room'):
        parts['sources'] = sources
    tablet = kachel_notices.tablet_of(manager, screen)
    if tablet in manager.kachel_notices.chosen:
        parts['notices'] = manager.kachel_notices.get(tablet)
    if screen.get('device_id') in manager.savers.choices:
        parts['saver'] = manager.savers.get(screen['device_id'])
    out = {'name': str(screen.get('name') or inbox)[:80], 'mac': kachel_keep.mac_of(manager, screen), 'board': screen.get('board') or None, 'parts': parts}
    rows = []
    try:
        rows = (await kachel_settings.read(manager, inbox))['rows']
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 - offline, or a version without them
        LOG.info('%s: settings not read for the backup (%s)', out['name'], type(error).__name__)
    if rows:
        parts['settings'] = [{key: row[key] for key in ('id', 'group', 'label', 'kind', 'on', 'value')} for row in rows if not row['here']]
        out['settings_at'] = int(time.time())
    elif last and last['parts'].get('settings'):
        parts['settings'], out['settings_at'] = last['parts']['settings'], last.get('settings_at', 0)
    return out


async def make(manager, kind, inboxes=None):
    """A backup of every device (or of `inboxes`), kept; its id. None for an `auto` that would be the one before again."""
    keeper = manager.kachel_backup
    screens = [s for s in kachel_config.all_devices(manager) if inboxes is None or s['id'] in inboxes]
    earlier = [backup for _, backup in keeper.all()]

    def last(screen):
        mac = kachel_keep.mac_of(manager, screen)
        return next((d for b in earlier for d in b['devices'] if mac and d['mac'] == mac and d['parts'].get('settings')), None)

    devices = [await of_device(manager, screen, last(screen)) for screen in screens]
    devices = [d for d in devices if d['parts']]
    if not devices:
        raise _refuse('nothing')
    if kind == 'auto':
        bare = lambda found: json.dumps([{k: v for k, v in d.items() if k != 'settings_at'} for d in found], sort_keys=True)
        before = next((b for b in earlier if b['kind'] == 'auto'), None)
        if before and bare(before['devices']) == bare(json.loads(json.dumps(devices))):
            return None
    return keeper.write({'kachel_backup': VERSION, 'made': int(time.time()), 'kind': kind, 'devices': devices}, _zone(manager))


async def night(manager, now=None):
    """The nightly backup when it is due."""
    keeper = manager.kachel_backup
    here = datetime.fromtimestamp(now or time.time(), _zone(manager))
    if not keeper.nightly or here.hour < HOUR or keeper.day == here.date() or not getattr(manager.ha, 'online', True):
        return None
    if any(k.startswith(f'{here:%Y%m%d}-') and k.split('-')[2] == 'auto' for k in keeper.ids()):
        keeper.day = here.date()  # made before this app started again
        return None
    if not kachel_config.all_devices(manager):
        return None  # Home Assistant has not said its devices yet
    made = await make(manager, 'auto')
    keeper.day = here.date()
    return made


async def loop(manager):
    while True:
        await asyncio.sleep(EVERY)
        try:
            await night(manager)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - the next round tries again
            LOG.warning('Nightly backup failed (%s)', type(error).__name__)


# ----- putting one back -----

def _known(manager):
    _, entities = manager.inventory()
    return {e['id'] for e in entities} | set(getattr(manager.ha, 'states', None) or {})


def without_gone(layout, known):
    """(layout, entities left out): tiles and top-bar items whose entity Home Assistant no longer has would refuse the
    whole save, so they stay out."""
    layout, gone = deepcopy(layout), []

    def stays(entity):
        # Only what looks like an entity of Home Assistant; the app's own (screen.…, page targets) stay.
        if not isinstance(entity, str) or '.' not in entity or entity in known or entity.split('.')[0] in ('screen', 'page', 'plugin'):
            return True
        gone.append(entity)
        return False

    for page in layout.get('pages') or ():
        if not isinstance(page, dict):
            continue
        for tile in page.get('tiles') or ():
            if isinstance(tile, dict) and isinstance(tile.get('children'), list):
                tile['children'] = [c for c in tile['children'] if stays((c.get('content') or {}).get('entityId'))]
        if isinstance(page.get('tiles'), list):
            page['tiles'] = [tile for tile in page['tiles'] if stays((tile.get('content') or {}).get('entityId'))]
        bar = page.get('topbar')
        for side in ('leading', 'trailing'):
            if isinstance(bar, dict) and isinstance(bar.get(side), list):
                bar[side] = [item for item in bar[side] if item.get('type') != 'entity' or stays(item.get('entity'))]
    return layout, list(dict.fromkeys(gone))


def grid_way(manager, inbox, grid):
    """How a layout made on `grid` gets onto a device: ('same', None), ('chosen', its adaptation) when the device takes that
    grid, or ('adapt', the device's grid): the page lays it out anew."""
    record = manager.store.get(inbox)
    now = manager.record_grid(inbox, record)
    here = {'columns': now.columns, 'rows': now.rows} if now else (record or {}).get('sourceGrid')
    if here is None:
        raise _refuse('no_grid')
    if here == grid:
        return 'same', here
    if record and record.get('sourceGrid') and manager.takes_grid(inbox, grid.get('columns'), grid.get('rows')) and manager.verified_grid(inbox) is not None:
        return 'chosen', here
    return 'adapt', here


async def _pages(manager, screen, part, layout, grid):
    inbox = screen['id']
    way, here = grid_way(manager, inbox, part['sourceGrid'])
    record = manager.store.get(inbox)
    if way == 'adapt':
        if not isinstance(layout, dict) or grid != here:
            raise _refuse('grid')
    else:
        layout = part['layout']
    layout, gone = without_gone(layout, _known(manager))
    data = {'format': 'pages-v2', 'layout': layout, 'revision': record['revision'] if record else None}
    ids = {page.get('id') for page in layout.get('pages') or () if isinstance(page, dict)}
    positions = {key: at for key, at in (part.get('positions') or {}).items() if key in ids}
    if positions:
        data['workspace'] = {'revision': ((record or {}).get('workspace') or {}).get('revision', ''), 'positions': positions}
    if way == 'chosen':
        data['adaptation'] = {'from': record['sourceGrid'], 'to': part['sourceGrid']}
    await manager.check_supported(inbox, data)
    manager.save(inbox, data)
    return {'ok': True, 'left': gone}


async def _functions(manager, screen, part, same):
    manager.kachel_functions.put(screen['id'], kachel_functions.clean(part))
    return {'ok': True, 'left': []}


async def _sources(manager, screen, part, same):
    """Each source by itself: one the target does not offer, or whose entity is gone, stays out."""
    inbox, states = screen['id'], getattr(manager.ha, 'states', None) or {}
    offered = (manager.kachel_sources.offered.get(inbox) or {}).get('sources') or []
    now, left = manager.kachel_sources.get(inbox), []
    choice = {'sources': {}, 'room': part.get('room') if same else now.get('room')}
    for key, entity in (part.get('sources') or {}).items():
        try:
            choice['sources'].update(kachel_sources.clean({'sources': {key: entity}}, offered, states)['sources'])
        except ValueError:
            left.append(str(key))
    manager.kachel_sources.put(inbox, kachel_sources.clean(choice, offered, states), kachel_keep.mac_of(manager, screen))
    return {'ok': True, 'left': left}


async def _notices(manager, screen, part, same):
    manager.kachel_notices.put(kachel_notices.tablet_of(manager, screen), part)
    return {'ok': True, 'left': []}


async def _saver(manager, screen, part, same):
    if not screen.get('device_id'):
        raise _refuse('target')
    manager.savers.set(screen['device_id'], part)
    return {'ok': True, 'left': []}


def _wish(row, saved):
    """What to send so that `row` becomes as `saved`: None when it is already, ValueError when it cannot."""
    if row['kind'] != saved.get('kind') or row['here']:
        raise ValueError
    if row['kind'] == 'switch':
        return None if row['on'] == (saved.get('on') is True) else 'on' if saved.get('on') is True else 'off'
    value = saved.get('value')
    if not isinstance(value, str) or not value:
        raise ValueError
    if row['value'] == value:
        return None
    if row['kind'] == 'choice':
        # By its words: another device, or a newer version, may have them in another order.
        return str(row['options'].index(value))
    return value[:80]


async def _settings(manager, screen, part, same):
    inbox = screen['id']
    wanted, by_hand = {}, []
    for saved in part:
        if not isinstance(saved, dict) or not isinstance(saved.get('id'), str) or saved.get('group') in OURS:
            continue
        if same or saved.get('group') not in ONE_DEVICE:
            wanted[saved['id']] = saved
    now = await kachel_settings.read(manager, inbox)
    if not now['rows']:
        raise _refuse('offline')
    left, tried, done = {}, set(), 0
    for _ in range(ROUNDS):
        again = False
        for key, saved in wanted.items():
            row = next((r for r in now['rows'] if r['id'] == key), None)
            label = str(saved.get('label') or key)[:80]
            if row is None:
                left[key] = label  # perhaps there once another one is on
                continue
            left.pop(key, None)
            try:
                value = _wish(row, saved)
            except ValueError:
                left[key] = label
                continue
            if value is None:
                continue
            if key in NEVER:
                if label not in by_hand:
                    by_hand.append(label)
                continue
            if key in tried:
                left[key] = label  # set, and still another: the device has its own reason
                continue
            tried.add(key)
            try:
                now, again = await kachel_settings.change(manager, inbox, key, value), True
                done += 1
            except ValueError:
                left[key] = label
        if not again:
            break
        now = await kachel_settings.read(manager, inbox)
    return {'ok': True, 'done': done, 'left': list(left.values()), 'by_hand': by_hand}


HOW = {'functions': _functions, 'sources': _sources, 'notices': _notices, 'saver': _saver, 'settings': _settings}


def target_of(manager, inbox):
    screen = next((s for s in kachel_config.all_devices(manager) if s['id'] == inbox), None)
    if screen is None:
        raise _refuse('target')
    return screen


def entry(backup, at):
    if type(at) is not int or not 0 <= at < len(backup['devices']):
        raise _refuse('gone')
    return backup['devices'][at]


def plan(manager, saved, screen):
    """What a restore would meet: the same device or another, the parts, and the grid the pages go onto."""
    mac = kachel_keep.mac_of(manager, screen)
    out = {'same': bool(mac) and mac == saved['mac'], 'parts': [p for p in PARTS if p in saved['parts']], 'why': {}}
    pages = saved['parts'].get('pages')
    if pages:
        try:
            way, grid = grid_way(manager, screen['id'], pages.get('sourceGrid'))
            limits = manager.ceilings(screen['id'])
            out['pages'] = {'way': way, 'grid': grid, 'most': {'pages': limits[0], 'barItems': limits[2]}, **({'layout': pages['layout'], 'sourceGrid': pages['sourceGrid']} if way == 'adapt' else {})}
        except (ValueError, KeyError) as error:
            out['why']['pages'] = str(error)
    if 'settings' in saved['parts'] and kachel_settings._action(manager, screen, kachel_settings.SET) is None:
        out['why']['settings'] = t('addon.errors.kachel_backup.offline')
    return out


async def restore(manager, saved, screen, parts, layout=None, grid=None, tell=lambda part: None):
    """Puts `parts` of `saved` on `screen`: {part: {ok, left, …} or {ok: False, error}}. One that fails stops no other."""
    same = plan(manager, saved, screen)['same']
    out = {}
    for part in PARTS:
        if part not in parts or part not in saved['parts']:
            continue
        tell(part)
        try:
            given = deepcopy(saved['parts'][part])
            out[part] = await (_pages(manager, screen, given, layout, grid) if part == 'pages' else HOW[part](manager, screen, given, same))
        except asyncio.CancelledError:
            raise
        except ValueError as error:
            out[part] = {'ok': False, 'error': str(error)}
        except Exception as error:  # noqa: BLE001 - said, and the next part goes on
            LOG.warning('%s: %s not restored (%s)', screen.get('name'), part, type(error).__name__)
            out[part] = {'ok': False, 'error': t('addon.errors.kachel_backup.failed')}
    manager.ha.changed.set()
    manager.notify()
    return out


async def run(manager, saved, screen, parts, layout, grid):
    """The restore as a job: first what the target has now is kept (`before`), then the parts."""
    keeper = manager.kachel_backup
    job = keeper.job = {'running': True, 'part': 'before', 'name': screen.get('name'), 'result': None, 'before': None}
    try:
        try:
            job['before'] = await make(manager, 'before', {screen['id']})
        except ValueError:
            if await _has_something(manager, screen):
                raise
        job['result'] = await restore(manager, saved, screen, parts, layout, grid, lambda part: job.update(part=part))
        LOG.info('%s: restored %s', screen.get('name'), ', '.join(p for p, r in job['result'].items() if r['ok']) or 'nothing')
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 - without the copy of before nothing is touched
        LOG.warning('%s: restore stopped (%s)', screen.get('name'), type(error).__name__)
        job['error'] = str(error) if isinstance(error, ValueError) else t('addon.errors.kachel_backup.failed')
    finally:
        job.update(running=False, part=None)


async def _has_something(manager, screen):
    return bool((await of_device(manager, screen))['parts'])


def routes(app, manager):
    """GET/POST/PUT /api/kachel/backups (list, make now, {nightly}), POST …/file (read one in), GET …/{id} (the file), DELETE …/{id},
    GET …/{id}/plan?device&target, POST …/{id}/restore {device, target, parts, layout?, grid?} and GET …/job."""
    keeper = manager.kachel_backup

    def view():
        rows = [{'id': key, 'made': b['made'], 'kind': b['kind'],
                 'devices': [{'name': d['name'], 'parts': [p for p in PARTS if p in d['parts']], 'settings_at': d.get('settings_at')} for d in b['devices']]}
                for key, b in keeper.all()]
        targets = [[s['id'], s.get('name') or s['id']] for s in kachel_config.all_devices(manager)]
        return web.json_response({'nightly': keeper.nightly, 'backups': rows, 'targets': targets, 'job': keeper.job})

    async def get(request):
        return view()

    async def job(request):
        return web.json_response(keeper.job or {'running': False})

    async def post(request):
        await make(manager, 'hand')
        return view()

    async def put(request):
        data = await request.json()
        if not isinstance(data, dict) or not isinstance(data.get('nightly'), bool):
            raise _refuse('failed')
        keeper.turn(data['nightly'])
        return view()

    async def read_in(request):
        # Larger than the app's other requests: every page of every device.
        raw = await request.clone(client_max_size=MAX_FILE).read()
        try:
            data = json.loads(raw)
        except ValueError:
            raise _refuse('file') from None
        keeper.write({**check(data), 'kind': 'file'}, _zone(manager))
        return view()

    async def download(request):
        backup = keeper.read(request.match_info['id'])
        day = datetime.fromtimestamp(backup['made'], _zone(manager))
        return web.Response(text=json.dumps(backup, ensure_ascii=False, indent=1), content_type='application/json',
                            headers={'Content-Disposition': f'attachment; filename="kachel-sicherung-{day:%Y-%m-%d-%H%M}.json"'})

    async def drop(request):
        keeper.drop(request.match_info['id'])
        return view()

    async def look(request):
        try:
            at = int(request.query.get('device', ''))
        except ValueError:
            raise _refuse('gone') from None
        saved = entry(keeper.read(request.match_info['id']), at)
        return web.json_response(plan(manager, saved, target_of(manager, request.query.get('target'))))

    async def put_back(request):
        data = await request.clone(client_max_size=MAX_FILE).json()
        if not isinstance(data, dict) or not isinstance(data.get('parts'), list) or not set(map(str, data['parts'])) & set(PARTS):
            raise _refuse('failed')
        if keeper.task and not keeper.task.done():
            raise _refuse('busy')
        saved, screen = entry(keeper.read(request.match_info['id']), data.get('device')), target_of(manager, data.get('target'))
        keeper.task = asyncio.create_task(run(manager, saved, screen, data['parts'], data.get('layout'), data.get('grid')))
        await asyncio.sleep(0)
        return web.json_response(keeper.job)

    app.router.add_get('/api/kachel/backups', get)
    app.router.add_post('/api/kachel/backups', post)
    app.router.add_put('/api/kachel/backups', put)
    app.router.add_get('/api/kachel/backups/job', job)
    app.router.add_post('/api/kachel/backups/file', read_in)
    app.router.add_get('/api/kachel/backups/{id}', download)
    app.router.add_delete('/api/kachel/backups/{id}', drop)
    app.router.add_get('/api/kachel/backups/{id}/plan', look)
    app.router.add_post('/api/kachel/backups/{id}/restore', put_back)
