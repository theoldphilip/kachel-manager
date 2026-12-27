"""Kachel Manager 0.3.32: a tablet's fields read and set from Home Assistant, without the editor (Philip 2026-12-16: "noch
besser, du bekommst auch eine Möglichkeit, die zu füllen"; order postfach …-zentrale-an-kachel-manager-addon-entity-ids-und-setzen).

Whoever may fire events in Home Assistant (an admin, an automation, the zentrale over HA's MCP) asks with the event
`kachel_config` {action: "get"|"set", device, key, value, request_id}; no token of this add-on is needed. The answer goes to
the state `sensor.kachel_manager_config` (state = request_id or the time, attributes = the answer) and the event
`kachel_config_result`. `get` without a device lists the devices; with one it lists every field with its value and what it
takes. `set` checks the value as the editor's save does (the same `clean`s), keeps it as the editor's save does and the sync
loop sends it to the tablet. Secrets are not fields: the guests' Wi-Fi is set only in the editor. Each change is logged.

Fields (keys):
  source.<key>                  entity of a key the tablet offers (domains/device_class of the offer)
  room                          the room the tablet says (text, "" = the device's area)
  presence.entities / .rooms    lists
  page_turn.ways, assist.ways   lists of the known ways; assist.pipeline text
  notices.<doorbell|post|parcels|waste>  entity; notices.weather list; notices.missed bool
  check.extra                   list of entities
  extras.<idea>, extras.<idea>.<sub>     bool (only ideas the tablet offers)
  extra_values.<idea>.<name>    number or "HH:MM"
  photo_folder                  media-source id
  football_team                 object {id, name}, a club of GET /api/kachel/football/teams; {} for none
  moments                       object, the settings of kachel_moments (`clean`) as a whole; {} turns it off
  radio                         object, the settings of kachel_radio (`clean`) as a whole; {} turns it off
  energy                        object, the settings of kachel_energy (`clean`) as a whole; {} turns it off
  sent.<doorbell|mailbox|parcel|other>   bool: Home Assistant's kachel_notify reaches this tablet
"""
import asyncio
import logging
import time
from copy import deepcopy

import kachel_bare
import kachel_energy
import kachel_extras
import kachel_football
import kachel_functions
import kachel_keep
import kachel_moments
import kachel_notices
import kachel_sources

LOG = logging.getLogger('kachel_manager')
EVENT = 'kachel_config'
RESULT_EVENT = 'kachel_config_result'
RESULT_ENTITY = 'sensor.kachel_manager_config'
NOTICE_KINDS = tuple(kachel_functions.NOTICES)
LISTS = {'presence.entities', 'presence.rooms', 'page_turn.ways', 'assist.ways', 'notices.weather', 'check.extra'}


class Refused(ValueError):
    """A request this module does not take; its text goes back in the answer."""


def all_devices(manager):
    screens = [s for s in manager.screens() if isinstance(s, dict)]
    return [*screens, *kachel_bare.bare(manager, screens)]


def find(manager, device):
    """The device asked for: its inbox (or kachel:<id>), its name or its node, case left aside."""
    if not isinstance(device, str) or not device.strip():
        raise Refused('device missing')
    wanted = device.strip().lower()
    for screen in all_devices(manager):
        names = (screen.get('id'), screen.get('name'), screen.get('node'))
        if any(isinstance(n, str) and n.lower() == wanted for n in names):
            return screen
    raise Refused(f'no device {device!r}')


def _offered(manager, inbox):
    return (manager.kachel_sources.offered.get(inbox) or {}).get('sources') or []


def _ideas(manager, inbox):
    return list((manager.kachel_sources.offered.get(inbox) or {}).get('extras') or [])


def fields(manager, screen):
    """Every field of one device: {key: {value, kind, …what it takes}}."""
    inbox = screen['id']
    out = {}
    chosen = manager.kachel_sources.get(inbox)
    for source in _offered(manager, inbox):
        out[f"source.{source['key']}"] = {'value': chosen['sources'].get(source['key']), 'kind': 'entity', 'domains': source.get('domains') or [],
                                          **({'device_class': source['device_class']} if source.get('device_class') else {}),
                                          **({'required': True} if source.get('required') else {}),
                                          'name': (source.get('name') or {}).get('de') or source['key']}
    if _offered(manager, inbox):
        out['room'] = {'value': chosen.get('room') or '', 'kind': 'text'}
    functions = manager.kachel_functions.get(inbox)
    presence = functions.get('presence') or {}
    out['presence.entities'] = {'value': presence.get('entities') or [], 'kind': 'entities', 'domains': list(kachel_functions.PRESENCE_DOMAINS),
                                'max': kachel_functions.MAX_PRESENCE}
    out['presence.rooms'] = {'value': presence.get('rooms') or [], 'kind': 'texts', 'max': kachel_functions.MAX_ROOMS}
    out['page_turn.ways'] = {'value': (functions.get('page_turn') or {}).get('ways') or [], 'kind': 'choices', 'options': list(kachel_functions.PAGE_WAYS)}
    out['assist.ways'] = {'value': (functions.get('assist') or {}).get('ways') or [], 'kind': 'choices', 'options': list(kachel_functions.ASSIST_WAYS)}
    out['assist.pipeline'] = {'value': (functions.get('assist') or {}).get('pipeline') or '', 'kind': 'text'}
    notices = functions.get('notices') or {}
    for kind in NOTICE_KINDS:
        out[f'notices.{kind}'] = {'value': notices.get(kind), 'kind': 'entity', 'domains': list(kachel_functions.NOTICES[kind])}
    weather = notices.get('weather')
    out['notices.weather'] = {'value': weather if isinstance(weather, list) else [weather] if weather else [], 'kind': 'entities',
                              'max': kachel_functions.MAX_WARNINGS, 'pattern': kachel_functions.WARNINGS.pattern}
    out['notices.missed'] = {'value': bool(notices.get('missed')), 'kind': 'bool'}
    out['check.extra'] = {'value': (functions.get('check') or {}).get('extra') or [], 'kind': 'entities',
                          'domains': ['media_player', 'sensor', 'light', 'cover', 'lock', 'binary_sensor'], 'max': 12}
    ideas = _ideas(manager, inbox)
    full = kachel_extras.full(functions.get('extras'), ideas)
    values = functions.get('extra_values') or {}
    for idea in ideas:
        out[f'extras.{idea}'] = {'value': full[idea]['on'], 'kind': 'bool'}
        for sub in kachel_extras.SUBS.get(idea, ()):
            out[f'extras.{idea}.{sub}'] = {'value': full[idea][sub], 'kind': 'bool'}
        for name, (kind, default, low, high) in (kachel_extras.VALUES.get(idea) or {}).items():
            out[f'extra_values.{idea}.{name}'] = {'value': (values.get(idea) or {}).get(name, default), 'kind': kind,
                                                  'default': default, 'min': low, 'max': high}
    if (manager.kachel_sources.offered.get(inbox) or {}).get('moments'):
        out['moments'] = {'value': functions.get('moments') or {}, 'kind': 'object'}
    if (manager.kachel_sources.offered.get(inbox) or {}).get('radio'):
        out['radio'] = {'value': functions.get('radio') or {}, 'kind': 'object'}
    if (manager.kachel_sources.offered.get(inbox) or {}).get('energy'):
        out['energy'] = {'value': functions.get('energy') or {}, 'kind': 'object'}
    if 'football' in ideas:
        out['football_team'] = {'value': functions.get('football_team') or {}, 'kind': 'object'}
    if 'photo_frame' in ideas:
        out['photo_folder'] = {'value': functions.get('photo_folder') or '', 'kind': 'text', 'starts': 'media-source://'}
    tablet = kachel_notices.tablet_of(manager, screen)
    if tablet:
        kinds = manager.kachel_notices.get(tablet)
        for kind in kachel_notices.KINDS:
            out[f'sent.{kind}'] = {'value': kind in kinds, 'kind': 'bool'}
    return out


def _exists(manager, entity):
    states = getattr(manager.ha, 'states', None) or {}
    if states and entity not in states:
        raise Refused(f'{entity} is not in Home Assistant')


def _moments(value):
    try:
        return kachel_moments.clean(value)
    except ValueError as error:
        raise Refused(f'{error} does not fit') from None


def _entities(value, single=False):
    """An entity or a list of them as given (a list, or text with commas); [] for none."""
    if value in (None, '', []):
        return []
    if isinstance(value, str):
        value = [v.strip() for v in value.split(',') if v.strip()]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value) or (single and len(value) > 1):
        raise Refused('value must be an entity id' if single else 'value must be a list')
    return value


def _bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in ('true', 'on', 'yes', 'an', 'ja', '1', 'false', 'off', 'no', 'aus', 'nein', '0'):
        return value.lower() in ('true', 'on', 'yes', 'an', 'ja', '1')
    if value in (0, 1):
        return bool(value)
    raise Refused('value must be true or false')


def apply(manager, screen, key, value):
    """Sets one field as the editor's save would; Refused (with why) for a key or value it does not take."""
    inbox = screen['id']
    if not isinstance(key, str) or not key:
        raise Refused('key missing')
    known = fields(manager, screen)
    if key not in known:
        raise Refused(f'no field {key!r} on this device')
    head, _, rest = key.partition('.')
    if head in ('source', 'room'):
        choice = manager.kachel_sources.get(inbox)
        if head == 'source':
            entity = _entities(value, single=True)
            if entity:
                _exists(manager, entity[0])
                choice['sources'][rest] = entity[0]
            else:
                choice['sources'].pop(rest, None)
        else:
            choice['room'] = value if isinstance(value, str) else None
        try:
            cleaned = kachel_sources.clean(choice, _offered(manager, inbox), getattr(manager.ha, 'states', {}) or {})
        except ValueError:
            raise Refused(f'{value!r} does not fit {key}') from None
        manager.kachel_sources.put(inbox, cleaned, kachel_keep.mac_of(manager, screen))
        return
    if head == 'sent':
        tablet = kachel_notices.tablet_of(manager, screen)
        kinds = set(manager.kachel_notices.get(tablet))
        (kinds.add if _bool(value) else kinds.discard)(rest)
        manager.kachel_notices.put(tablet, sorted(kinds))
        return
    functions = deepcopy(manager.kachel_functions.get(inbox))
    if key in LISTS:
        given = _entities(value) if key not in ('presence.rooms',) else (value if isinstance(value, list) else [v.strip() for v in str(value or '').split(',') if v.strip()])
        if known[key]['kind'] == 'entities':
            for entity in given:
                _exists(manager, entity)
        part, name = key.split('.')
        if key == 'notices.weather':
            functions.setdefault('notices', {})['weather'] = given
        else:
            functions.setdefault(part, {})[name] = given
        if part == 'presence' and not (functions['presence'].get('entities')):
            functions.pop('presence')
        elif part in ('page_turn', 'check') and not given:
            functions.pop(part)
    elif key == 'assist.pipeline':
        functions.setdefault('assist', {'ways': []})['pipeline'] = str(value or '')
    elif head == 'notices':
        if rest == 'missed':
            functions.setdefault('notices', {})['missed'] = _bool(value)
        else:
            entity = _entities(value, single=True)
            if entity:
                _exists(manager, entity[0])
            functions.setdefault('notices', {})[rest] = entity[0] if entity else None
    elif head == 'extras':
        idea, _, sub = rest.partition('.')
        mine = functions.setdefault('extras', {}).setdefault(idea, {})
        on = _bool(value)
        if sub:
            mine[sub] = on
        elif on:
            mine.pop('on', None)
        else:
            mine['on'] = False
    elif head == 'extra_values':
        idea, _, name = rest.partition('.')
        if isinstance(value, str) and known[key]['kind'] != 'time':
            try:
                value = float(value.replace(',', '.'))
            except ValueError:
                raise Refused('value must be a number') from None
        functions.setdefault('extra_values', {}).setdefault(idea, {})[name] = value
    elif key == 'moments':
        if not isinstance(value, dict):
            raise Refused('value must be an object')
        for entity in sorted(kachel_moments.watched(_moments(value))):
            _exists(manager, entity)
        functions['moments'] = value
    elif key == 'radio':
        if not isinstance(value, dict):
            raise Refused('value must be an object')
        if value.get('player'):
            _exists(manager, value['player'])
        functions['radio'] = value
    elif key == 'energy':
        if not isinstance(value, dict):
            raise Refused('value must be an object')
        try:
            for entity in sorted(kachel_energy.watched(kachel_energy.clean(value))):
                _exists(manager, entity)
        except ValueError as error:
            raise Refused(f'{error} does not fit') from None
        functions['energy'] = value
    elif key == 'football_team':
        try:
            functions['football_team'] = kachel_football.clean_team(value)
        except ValueError:
            raise Refused('value must be {id, name} of a club, or {} for none') from None
    elif key == 'photo_folder':
        functions['photo_folder'] = value or ''
    else:
        raise Refused(f'no field {key!r} on this device')
    try:
        cleaned = kachel_functions.clean(functions)
    except ValueError:
        raise Refused(f'{value!r} does not fit {key}') from None
    manager.kachel_functions.put(inbox, cleaned)


def answer(manager, body):
    """The answer to one request: {ok, action, device?, devices?|fields?|key/value?, error?}."""
    action = body.get('action') or 'get'
    try:
        if action == 'get' and not body.get('device'):
            return {'ok': True, 'action': 'get', 'devices': [{'device': s.get('id'), 'name': s.get('name'), 'node': s.get('node')}
                                                             for s in all_devices(manager)]}
        screen = find(manager, body.get('device'))
        if action == 'get':
            return {'ok': True, 'action': 'get', 'device': screen['id'], 'name': screen.get('name'), 'fields': fields(manager, screen)}
        if action != 'set':
            raise Refused(f'no action {action!r}')
        key = body.get('key')
        apply(manager, screen, key, body.get('value'))
        now = fields(manager, screen).get(key, {}).get('value')
        LOG.info('%s: %s = %r gesetzt über HA-Aktion (kachel_config)', screen.get('name') or screen['id'], key, now)
        manager.ha.changed.set()
        return {'ok': True, 'action': 'set', 'device': screen['id'], 'key': key, 'value': now}
    except Refused as error:
        LOG.warning('kachel_config %s refused: %s', action, error)
        return {'ok': False, 'action': action, 'error': str(error)}


async def handle(manager, body):
    body = body if isinstance(body, dict) else {}
    out = answer(manager, body)
    request_id = body.get('request_id')
    if isinstance(request_id, (str, int)) and str(request_id).strip():
        out['request_id'] = str(request_id)[:64]
    out['at'] = time.strftime('%Y-%m-%dT%H:%M:%S')
    await manager.ha.set_state(RESULT_ENTITY, out.get('request_id') or out['at'],
                               {**out, 'friendly_name': 'Kachel Manager: Antwort auf kachel_config', 'icon': 'mdi:tune'})
    await manager.ha.fire(RESULT_EVENT, out)
    return out


async def loop(manager):
    """The requests (HA client's kachel_config_events): one at a time."""
    queue = manager.ha.kachel_config_events
    while True:
        body = await queue.get()
        try:
            await handle(manager, body)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - one failed request must not stop the next
            LOG.warning('kachel_config could not be answered (%s)', error)
