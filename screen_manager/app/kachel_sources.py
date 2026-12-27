"""Kachel Manager: the sources of a Spezialanzeige (a device with its own display for one task, such as the treadmill's),
agreed with fire-app and laufband-app on 2026-11-24 (SCHRITTE A1).

A Spezialanzeige shows no pages of tiles. Instead its task needs a few things of Home Assistant (the room's temperature,
the light, the power meter …). The device says which in its hello: `kind` ("special", or "tiles" for a tablet with
pages), the word `sources` among its features, and its `sources`, each {key, name {de, en}, domains, device_class,
required}. Here a person picks an entity for each (the editor's tab Sources), and the room's name, which is the area of
the device in Home Assistant unless one is typed.

The device has no Home Assistant token, so this app does the rest in the device's session, as it does for the presence
(kachel_functions):
- {"op":"sources","sources":{key: entity},"names":{key: name},"room": "..."} once after every hello and on every change;
  a source that is not set up is missing (its button is then hidden), `room` is always there ("" for none);
- {"op":"source_state","key","state","unit"} for each source set up, after the hello, on a change and at least every
  KEEPALIVE seconds (the device counts 90 s of silence as unknown);
- a button of the device fires the event `screen_source` {key, action} (esphome.screen_source, or kachel.screen_source
  read as its twin), and this app performs the action that fits the entity: only for a source set up on that device.

A Spezialanzeige draws no pages, but everything this app sends in a session goes under the revision of pages the
device confirmed (page_delivery.Sender.confirmed): without pages there was none, and neither functions nor sources ever
went out (Laufband test 0.3.20-k2, 2026-11-25). So a Spezialanzeige without pages is given an empty page document once
(`give_pages`, fire-app: "leere Seiten passen"); its delivery confirms the session like any other.
A tablet with pages (kind "tiles") that has none yet waits the same way for its functions: since W6 P0 (Philip 2026-12-14,
the living room's T510) every device whose hello names `functions` gets the empty page document too.

The choice is kept per inbox in FILE, together with what the device last offered, so the editor shows the tab while the
device is away, and by the device's MAC address: a device that comes back under a new inbox (a factory reset, a move from
ESPHome to the Kachel integration) gets its sources again, as its pages (kachel_keep). Routes: GET/PUT /api/screens/{inbox}/kachel/sources.
"""
import asyncio
import json
import logging
import math
import re
import time
from copy import deepcopy
from pathlib import Path

from aiohttp import web

import atomic
import kachel_device
import kachel_keep
from i18n import t

LOG = logging.getLogger('screen_manager')

FILE = 'kachel_sources.json'
FEATURE = 'sources'
SPECIAL = 'special'
EVENT = 'esphome.screen_source'
KEEPALIVE = 60
# 32 since the ideas' build (0.3.30): the living room's T510 offers more than 16 (before, the rest were left out).
MAX_SOURCES = 32
# The sources message is one message of the session (page_delivery's limit 4096): names are cut, then left out.
SOURCES_BYTES = 3600
NAME_SHORT = 24
MAX_ROOM = 60
_KEY = re.compile(r'^[a-z0-9_]{1,32}$')
# What a button of the device does with the entity of its source, by the entity's domain.
ACTIONS = {'switch': 'toggle', 'light': 'toggle', 'fan': 'toggle', 'input_boolean': 'toggle', 'script': 'turn_on',
           'scene': 'turn_on', 'button': 'press', 'input_button': 'press', 'cover': 'toggle', 'lock': None,
           'climate': 'toggle', 'media_player': 'toggle'}
PRESSES = ('toggle', 'press')
# W6 P4 (agreed with wohnzimmer-app 2026-12-14): a button may also say what to do. Per action the service of each domain it
# fits; `select` takes `value`, which must be one of the entity's options.
VERBS = {
    'turn_on': {d: 'turn_on' for d in ('switch', 'light', 'fan', 'input_boolean', 'climate', 'media_player', 'script', 'scene', 'siren', 'humidifier')},
    'turn_off': {d: 'turn_off' for d in ('switch', 'light', 'fan', 'input_boolean', 'climate', 'media_player', 'siren', 'humidifier')},
    'open': {'cover': 'open_cover', 'valve': 'open_valve', 'lock': 'open'},
    'close': {'cover': 'close_cover', 'valve': 'close_valve'},
    'stop': {'cover': 'stop_cover', 'valve': 'stop_valve'},
    'lock': {'lock': 'lock'},
    'unlock': {'lock': 'unlock'},
    'select': {'select': 'select_option', 'input_select': 'select_option'},
    # A climate's target temperature (wohnzimmer-app 2026-12-15, the car's pre-conditioning): `value` a number as text,
    # within the entity's min_temp and max_temp. The device sends it before turn_on; loop() does one button after another.
    'temperature': {'climate': 'set_temperature'},
    # The ideas' build (0.3.30). A3 the shopping list: `add_item` with the item's text as `value`, `complete` with its uid.
    'add_item': {'todo': 'add_item'},
    'complete': {'todo': 'update_item'},
    # C2 the charge plan, on the vehicle select of an evcc loadpoint (integration evcc_intg, its state the vehicle's id):
    # `plan` with value "YYYY-MM-DDTHH:MM|soc" (local time, within PLAN_DAYS, soc 5–100), `plan_clear` without one.
    'plan': {'select': 'set_vehicle_plan'},
    'plan_clear': {'select': 'del_vehicle_plan'},
}
EVCC = 'evcc_intg'
PLAN_DAYS = 7
_PLAN = re.compile(r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})\|(\d{1,3})$')
# What `source_state` carries in `a`, by domain, where the entity has it.
STATE_ATTRS = {'cover': ('current_position',), 'valve': ('current_position',), 'select': ('options',), 'input_select': ('options',),
               'climate': ('current_temperature', 'temperature', 'hvac_action'), 'device_tracker': ('zone', 'source_type'),
               'lock': ('changed_by',)}


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) and value.strip() else None


def hello(answer):
    """{kind, sources} of a device's hello: what it is and the sources it asks for (as many as MAX_SOURCES, each checked);
    an unreadable entry is left out, never the hello."""
    answer = answer if isinstance(answer, dict) else {}
    kind = SPECIAL if answer.get('kind') == SPECIAL else 'tiles'
    offered, seen = [], set()
    for item in answer.get('sources') if isinstance(answer.get('sources'), list) else []:
        if not isinstance(item, dict) or not isinstance(item.get('key'), str) or not _KEY.match(item['key']) or item['key'] in seen:
            continue
        domains = [d for d in item.get('domains') or [] if isinstance(d, str) and re.fullmatch(r'[a-z_]{1,32}', d)]
        if not domains:
            continue
        classes = [c for c in item.get('device_class') or [] if isinstance(c, str) and re.fullmatch(r'[a-z_]{1,32}', c)]
        names = item.get('name') if isinstance(item.get('name'), dict) else {}
        name = {lang: _text(text, 40) for lang, text in names.items() if lang in ('de', 'en') and _text(text, 40)}
        seen.add(item['key'])
        offered.append({'key': item['key'], 'name': name, 'domains': domains, 'device_class': classes,
                        'required': item.get('required') is True})
        if len(offered) == MAX_SOURCES:
            break
    out = {'kind': kind, 'sources': offered}
    # The extras it has (kachel_extras, wohnzimmer-app 4.0.1-b7): only when its hello lists them.
    if isinstance(answer.get('extras'), list):
        out['extras'] = [e for e in answer['extras'] if isinstance(e, str) and _KEY.match(e)][:20]
    # Whether it has the moments of a room (kachel_moments).
    if isinstance(answer.get('features'), list) and 'moments' in answer['features']:
        out['moments'] = True
    # Whether it has a radio page (kachel_radio).
    if isinstance(answer.get('features'), list) and 'radio' in answer['features']:
        out['radio'] = True
    # Whether its screensaver has the cards for solar power and the car (kachel_energy).
    if isinstance(answer.get('features'), list) and 'energy' in answer['features']:
        out['energy'] = True
    return out


def fits(source, entity, states):
    """Whether an entity may be a source's: one of its domains and, when it names device classes, one of those."""
    if not isinstance(entity, str) or '.' not in entity or len(entity) > 120:
        return False
    if entity.split('.', 1)[0] not in source['domains']:
        return False
    if source.get('device_class'):
        return ((states.get(entity) or {}).get('attributes') or {}).get('device_class') in source['device_class']
    return True


def clean(data, offered, states):
    """The choice as the device takes it, from what the editor sent: {sources, room}. ValueError for a key the device did
    not offer or an entity that does not fit it."""
    refused = t('addon.errors.kachel_sources.request')
    if not isinstance(data, dict):
        raise ValueError(refused)
    by_key = {source['key']: source for source in offered}
    chosen = {}
    sources = data.get('sources') or {}
    if not isinstance(sources, dict):
        raise ValueError(refused)
    for key, entity in sources.items():
        if entity in (None, ''):
            continue
        if key not in by_key or not fits(by_key[key], entity, states):
            raise ValueError(refused)
        chosen[key] = entity
    room = data.get('room')
    if room is not None and not isinstance(room, str):
        raise ValueError(refused)
    return {'sources': chosen, 'room': _text(room, MAX_ROOM)}


class Sources:
    """Each device's choice and what it last offered, kept in FILE, and what was last told to each device."""

    def __init__(self, folder):
        self.path = Path(folder) / FILE
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        self.chosen = {k: v for k, v in (data.get('chosen') or {}).items() if isinstance(v, dict)}
        self.offered = {k: v for k, v in (data.get('offered') or {}).items() if isinstance(v, dict)}
        self.by_mac = {k: v for k, v in (data.get('by_mac') or {}).items() if isinstance(v, dict)}
        # inbox: (session, json of the sources message) and inbox: {key: (session, state, unit, when)}.
        self.told, self.values = {}, {}
        # The Spezialanzeigen given empty pages this run (give_pages).
        self.paged = set()

    def save(self):
        atomic.write_text(self.path, json.dumps({'chosen': self.chosen, 'offered': self.offered, 'by_mac': self.by_mac}, ensure_ascii=False))

    def get(self, inbox):
        return deepcopy(self.chosen.get(inbox) or {'sources': {}, 'room': None})

    def put(self, inbox, choice, mac=None):
        self.chosen[inbox] = choice
        if mac:
            self.by_mac[mac] = choice
        self.save()
        self.told.pop(inbox, None)
        self.values.pop(inbox, None)

    def heard(self, inbox, said):
        """What a device's hello offered: kept when it is new."""
        if said and self.offered.get(inbox) != said:
            self.offered[inbox] = said
            self.save()

    def restore(self, inbox, mac):
        """A device back under a new inbox gets the sources kept for its MAC, when it has none of its own."""
        if mac and inbox not in self.chosen and mac in self.by_mac:
            self.chosen[inbox] = deepcopy(self.by_mac[mac])
            self.save()
            LOG.info('%s is back: it got the sources it had', inbox)
            return True
        return False

    def kind(self, inbox):
        return (self.offered.get(inbox) or {}).get('kind') or 'tiles'

    def renamed(self, old, new):
        changed = False
        for store in (self.chosen, self.offered):
            if old in store and new not in store:
                store[new] = store.pop(old)
                changed = True
        if changed:
            self.save()

    def watched(self):
        """The entities of every source set up: the sync loop wakes when one changes."""
        return {e for value in self.chosen.values() for e in (value.get('sources') or {}).values()}


def area_name(manager, screen):
    """The name of the area the device is in, in Home Assistant: its tablet's area first, then its inbox's own; None."""
    devices = {d.get('id'): d for d in getattr(manager.ha, 'devices', None) or [] if isinstance(d, dict)}
    own = devices.get((screen or {}).get('device_id')) or {}
    top = devices.get(own.get('via_device_id')) or {}
    areas = {a.get('area_id'): a.get('name') for a in getattr(manager.ha, 'areas', None) or [] if isinstance(a, dict)}
    for device in (top, own):
        name = areas.get(device.get('area_id'))
        if isinstance(name, str) and name:
            return name
    return None


def message(manager, inbox, screen):
    """The sources message as it goes to the device: only keys it offers, the names as Home Assistant shows them."""
    keeper = manager.kachel_sources
    choice = keeper.get(inbox)
    offered = {s['key'] for s in (keeper.offered.get(inbox) or {}).get('sources') or []}
    states = getattr(manager.ha, 'states', {}) or {}
    sources = {k: e for k, e in sorted(choice['sources'].items()) if k in offered}
    names = {k: str(((states.get(e) or {}).get('attributes') or {}).get('friendly_name') or e) for k, e in sources.items()}
    room = choice.get('room') or area_name(manager, screen) or ''
    out = {'op': 'sources', 'sources': sources, 'names': names, 'room': room}
    if len(json.dumps(out, ensure_ascii=False).encode()) > SOURCES_BYTES:
        out['names'] = {k: n if len(n) <= NAME_SHORT else n[:NAME_SHORT - 1] + '…' for k, n in names.items()}
        if len(json.dumps(out, ensure_ascii=False).encode()) > SOURCES_BYTES:
            out.pop('names')
    return out


def value_of(entity, states):
    """(state, unit) of a source's entity as the device shows it: 'unavailable' for one Home Assistant does not have."""
    state = states.get(entity) or {}
    unit = (state.get('attributes') or {}).get('unit_of_measurement')
    return str(state.get('state') or 'unavailable'), unit if isinstance(unit, str) else ''


def extras_of(manager, entity, states):
    """What a source's `source_state` carries beside its state (W6 P4): `a`, the attributes STATE_ATTRS names for its
    domain, and for a to-do list `x.todo`, its items as a to-do tile gets them (todo_feed.card). {} for neither."""
    out = {}
    attrs = (states.get(entity) or {}).get('attributes') or {}
    picked = {k: attrs[k] for k in STATE_ATTRS.get(entity.split('.', 1)[0], ()) if k in attrs}
    if picked:
        out['a'] = picked
    plan = plan_of(manager, entity, states)
    if plan is not None:
        out['x'] = {'plan': plan}
    todos = getattr(manager, 'todos', None)
    if entity.startswith('todo.') and todos is not None:
        import todo_feed
        from datetime import datetime, timezone
        tz = getattr(manager.ha, 'time_zone', None) or timezone.utc
        numbers = getattr(todos, 'numbers', None)
        out['x'] = {'todo': todo_feed.card({'entity': entity, 'options': {}}, todos.of(entity), numbers.of(entity) if numbers else {},
                                           attrs.get('supported_features') or 0, tz, datetime.now(tz))}
    return out


def is_evcc_vehicle(manager, entity):
    """Whether an entity is the vehicle select of an evcc loadpoint (C2): a select of the integration evcc_intg."""
    platform = getattr(manager.ha, 'platform_of', None)
    return (isinstance(entity, str) and entity.startswith('select.') and callable(platform) and platform(entity) == EVCC)


def plan_of(manager, entity, states):
    """C2: the plan of an evcc vehicle select, "YYYY-MM-DDTHH:MM|soc" in local time or "" for none, from its loadpoint's
    sensors `<loadpoint>_effective_plan_time` and `_soc` (select.evcc_wallbox_vehicle_name → sensor.evcc_wallbox_…);
    None when it is no such select or the time sensor is missing (turned off in Home Assistant): the plan is not known."""
    if not entity.startswith('select.') or not entity.endswith('_vehicle_name') or not is_evcc_vehicle(manager, entity):
        return None
    stem = 'sensor.' + entity[len('select.'):-len('_vehicle_name')]
    when = (states.get(stem + '_effective_plan_time') or {}).get('state')
    soc = (states.get(stem + '_effective_plan_soc') or {}).get('state')
    if when is None:
        return None
    try:
        from datetime import datetime, timezone
        at = datetime.fromisoformat(str(when).replace('Z', '+00:00'))
        percent = int(float(soc))
    except (TypeError, ValueError):
        return ''
    if percent <= 0:
        return ''
    tz = getattr(manager.ha, 'time_zone', None) or timezone.utc
    at = at.astimezone(tz) if at.tzinfo else at
    return f"{at.strftime('%Y-%m-%dT%H:%M')}|{percent}"


def plan_data(manager, entity, value):
    """The data of evcc_intg.set_vehicle_plan for a `plan` button, or None for a value that is no plan."""
    from datetime import datetime, timedelta, timezone
    found = _PLAN.match(value) if isinstance(value, str) else None
    if not found:
        return None
    tz = getattr(manager.ha, 'time_zone', None) or timezone.utc
    try:
        at = datetime.strptime(found.group(1), '%Y-%m-%dT%H:%M').replace(tzinfo=tz)
    except ValueError:
        return None
    soc = int(found.group(2))
    now = datetime.now(tz)
    if not 5 <= soc <= 100 or not now < at <= now + timedelta(days=PLAN_DAYS):
        return None
    vehicle = ((getattr(manager.ha, 'states', {}) or {}).get(entity) or {}).get('state')
    if not isinstance(vehicle, str) or not vehicle or vehicle in ('unknown', 'unavailable'):
        return None
    return {'vehicle': vehicle, 'startdate': at.strftime('%Y-%m-%d %H:%M:00'), 'soc': soc}


def passing(error):
    """Whether a failed delivery is one the next turn of the sync loop mends by itself: the device asked for a resend, its
    acknowledgment did not match a session that just turned over, or the error says nothing (a dropped answer)."""
    text = str(error or '')
    return not text.strip() or 'Resend needed' in text or 'acknowledgment' in text


def give_pages(manager, inbox):
    """An empty page document for a Spezialanzeige that has none, once per run of the app: its delivery confirms the
    session the functions and sources go in. True when one was saved."""
    keeper, store = getattr(manager, 'kachel_sources', None), getattr(manager, 'store', None)
    if keeper is None or store is None or inbox in keeper.paged:
        return False
    # A Spezialanzeige, or a Kachel tablet waiting for its functions (W6 P0): an ESP32 screen says neither.
    import kachel_functions
    features = getattr((getattr(manager, 'page_senders', None) or {}).get(inbox), 'features', None) or ()
    if keeper.kind(inbox) != SPECIAL and kachel_functions.FEATURE not in features:
        return False
    keeper.paged.add(inbox)
    if store.get(inbox) is not None:
        return False
    screen = manager.screen(inbox) or {}
    try:
        manager.save(inbox, {'title': screen.get('name') or '', 'tiles': []})
    except Exception as error:  # noqa: BLE001 - the device then stays without a session, and the log says why
        LOG.warning('%s: no empty pages for the Kachel device (%s)', screen.get('name') or inbox, error)
        return False
    LOG.info('%s: Kachel device without pages, empty pages given so its session is confirmed', screen.get('name') or inbox)
    return True


async def sync(manager, inbox):
    """Hand a device its sources and their values in its session: True when something went out."""
    keeper = getattr(manager, 'kachel_sources', None)
    sender = manager.page_senders.get(inbox)
    if keeper is None or sender is None:
        return False
    keeper.heard(inbox, getattr(sender, 'kachel', None))
    keeper.restore(inbox, kachel_keep.mac_of(manager, manager.screen(inbox)))
    give_pages(manager, inbox)
    if not sender.session or not sender.confirmed or FEATURE not in (sender.features or ()):
        return False
    outgoing = message(manager, inbox, manager.screen(inbox))
    body = json.dumps(outgoing, sort_keys=True, ensure_ascii=False)
    went = False
    if keeper.told.get(inbox) != (sender.session, body):
        if await sender.auxiliary(outgoing, session=sender.session, revision=sender.confirmed):
            keeper.told[inbox] = (sender.session, body)
            LOG.info('%s: sources set up: %s', sender.name or inbox, ', '.join(outgoing['sources']) or 'none')
            went = True
    states = getattr(manager.ha, 'states', {}) or {}
    last = keeper.values.setdefault(inbox, {})
    for key, entity in outgoing['sources'].items():
        state, unit = value_of(entity, states)
        more = extras_of(manager, entity, states)
        said = json.dumps(more, sort_keys=True, ensure_ascii=False, default=str)
        before = last.get(key)
        if before and before[:3] == (sender.session, state, unit) and before[4:5] == (said,) and time.monotonic() - before[3] <= KEEPALIVE:
            continue
        if await sender.auxiliary({'op': 'source_state', 'key': key, 'state': state, 'unit': unit, **more},
                                  session=sender.session, revision=sender.confirmed):
            last[key] = (sender.session, state, unit, time.monotonic(), said)
            went = True
    return went


def screen_of_device(manager, device_id):
    """The inbox of the screen a device belongs to (its inbox's device, its tablet or another sub-device), or None."""
    if not device_id:
        return None
    for screen in manager.screens():
        if device_id in kachel_device.devices_of(manager, screen):
            return screen.get('id')
    return None


async def press(manager, body):
    """A button of a device: perform the action of the entity set up for its source. True when one was performed.
    `toggle`/`press` do what fits the entity's domain (ACTIONS); the other VERBS say the action themselves."""
    if not isinstance(body, dict) or (body.get('action') not in PRESSES and body.get('action') not in VERBS):
        return False
    inbox = screen_of_device(manager, body.get('device_id'))
    if inbox is None:
        LOG.info('A source button came from a device this app does not know (%s)', body.get('device_id'))
        return False
    entity = manager.kachel_sources.get(inbox)['sources'].get(body.get('key'))
    if not entity:
        LOG.info('%s: its button %s has no source set up', inbox, body.get('key'))
        return False
    domain = entity.split('.', 1)[0]
    action = body['action']
    service = ACTIONS.get(domain) if action in PRESSES else VERBS[action].get(domain)
    if service is None:
        LOG.warning('%s: no action fits %s for its button %s (%s)', inbox, entity, body.get('key'), action)
        return False
    data = {'entity_id': entity}
    if action in ('add_item', 'complete'):
        text = body.get('value')
        if not isinstance(text, str) or not text.strip() or len(text) > 255:
            LOG.warning('%s: no item for %s (button %s)', inbox, entity, body.get('key'))
            return False
        data['item'] = text.strip()
        if action == 'complete':
            data['status'] = 'completed'
        await manager.ha.call_service('todo', service, data)
        # What went on the list is the family's: the log says only that something did.
        LOG.info('%s: button %s → todo.%s %s', inbox, body.get('key'), service, entity)
        return True
    if action in ('plan', 'plan_clear'):
        if not is_evcc_vehicle(manager, entity):
            LOG.warning('%s: %s is no vehicle of evcc (button %s)', inbox, entity, body.get('key'))
            return False
        if action == 'plan':
            data = plan_data(manager, entity, body.get('value'))
            if data is None:
                LOG.warning('%s: %r is no charge plan (button %s)', inbox, body.get('value'), body.get('key'))
                return False
        else:
            vehicle = ((getattr(manager.ha, 'states', {}) or {}).get(entity) or {}).get('state')
            if not isinstance(vehicle, str) or not vehicle or vehicle in ('unknown', 'unavailable'):
                return False
            data = {'vehicle': vehicle}
        await manager.ha.call_service(EVCC, service, data)
        LOG.info('%s: button %s → %s.%s %s', inbox, body.get('key'), EVCC, service, data.get('vehicle'))
        return True
    if action == 'select':
        options = (((getattr(manager.ha, 'states', {}) or {}).get(entity) or {}).get('attributes') or {}).get('options') or []
        if not isinstance(body.get('value'), str) or body['value'] not in options:
            LOG.warning('%s: %r is no option of %s (button %s)', inbox, body.get('value'), entity, body.get('key'))
            return False
        data['option'] = body['value']
    if action == 'temperature':
        attrs = (((getattr(manager.ha, 'states', {}) or {}).get(entity) or {}).get('attributes') or {})
        try:
            value = float(body.get('value'))
        except (TypeError, ValueError):
            value = math.nan
        low, high = attrs.get('min_temp'), attrs.get('max_temp')
        if not math.isfinite(value) or (isinstance(low, (int, float)) and value < low) or (isinstance(high, (int, float)) and value > high):
            LOG.warning('%s: %r is no temperature for %s (button %s)', inbox, body.get('value'), entity, body.get('key'))
            return False
        data['temperature'] = value
    await manager.ha.call_service(domain, service, data)
    LOG.info('%s: button %s → %s.%s %s', inbox, body.get('key'), domain, service, entity)
    return True


async def loop(manager):
    """The devices' source buttons (HA client's kachel_source_events): one at a time."""
    queue = manager.ha.kachel_source_events
    while True:
        body = await queue.get()
        try:
            await press(manager, body)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - one failed button must not stop the next
            LOG.warning('A source button could not be performed (%s)', error)


# What likely fits a source whose device asks for no device class (Home Assistant has none for a pulse): entities with one
# of these units, or one of these words in their id or name, come first in the editor's list (laufband-app, 2026-11-25).
LIKELY = {'heart_rate': ({'bpm', 'beats/min', 'schläge/min', '1/min'}, ('heart', 'puls', 'pulse', 'herz'))}


def likely(source, entity, state):
    """Whether an entity looks like what a source without a device class means (LIKELY)."""
    units, words = LIKELY.get(source['key'], (set(), ()))
    attributes = (state or {}).get('attributes') or {}
    unit = str(attributes.get('unit_of_measurement') or '').strip().lower()
    text = f"{entity} {attributes.get('friendly_name') or ''}".lower()
    return unit in units or any(word in text for word in words)


def _words(source):
    """The words a source is named by (its key and its names), lower case and at least four letters long: an entity with
    one of them in its id or name likely fits (the Trainings-App's sources, 2026-11-26)."""
    text = ' '.join([source['key'].replace('_', ' '), *source.get('name', {}).values()]).lower()
    return {word for word in re.split(r'[^a-zäöüß0-9]+', text) if len(word) >= 4} - {'trainings', 'sensor', 'quelle'}


def score(source, entity, state):
    """How likely an entity is what a source means: LIKELY first, then one point for each word of the source's name."""
    attributes = (state or {}).get('attributes') or {}
    text = f"{entity} {attributes.get('friendly_name') or ''}".lower()
    return (10 if likely(source, entity, state) else 0) + sum(word in text for word in _words(source))


def choices(offered, states, limit=1000, chosen=None):
    """{key: [[entity, name], ...]} the entities that fit each source, the likely ones first (`score`), then by name:
    what the editor offers. An entity already chosen is always among them. Before 0.1.18 the list was cut at 300 by name
    alone, and in a large Home Assistant the Trainings-App's "Gym …" sensors were never offered."""
    out = {}
    for source in offered:
        found = []
        for e, s in states.items():
            if isinstance(s, dict) and fits(source, e, states):
                name = str((s.get('attributes') or {}).get('friendly_name') or e)
                found.append((-score(source, e, s), name.lower(), e, name))
        found.sort()
        picked = found[:limit]
        mine = (chosen or {}).get(source['key'])
        if mine and all(item[2] != mine for item in picked):
            picked += [item for item in found if item[2] == mine]
        out[source['key']] = [[entity, name] for _, _, entity, name in picked]
    return out


def view(manager, inbox):
    screen = manager.screen(inbox)
    if screen is None:
        raise ValueError(t('addon.errors.not_paired'))
    keeper = manager.kachel_sources
    sender = manager.page_senders.get(inbox)
    offered = keeper.offered.get(inbox) or {'kind': 'tiles', 'sources': []}
    told = keeper.told.get(inbox)
    current = json.dumps(message(manager, inbox, screen), sort_keys=True, ensure_ascii=False)
    return {'kind': offered.get('kind'), 'offered': offered.get('sources') or [], **keeper.get(inbox),
            'area': area_name(manager, screen),
            'choices': choices(offered.get('sources') or [], getattr(manager.ha, 'states', {}) or {},
                               chosen=keeper.get(inbox)['sources']),
            # Kachel Manager 0.1.18: a device that is only away is not one that cannot take sources (the editor's hint).
            'online': bool(sender and sender.session),
            'supported': FEATURE in (getattr(sender, 'features', None) or ()),
            'delivered': bool(told and sender and told[0] == sender.session and told[1] == current)}


def routes(app, manager):
    async def get(request):
        return web.json_response(view(manager, request.match_info['inbox']))

    async def put(request):
        inbox = request.match_info['inbox']
        if manager.screen(inbox) is None:
            raise ValueError(t('addon.errors.not_paired'))
        offered = (manager.kachel_sources.offered.get(inbox) or {}).get('sources') or []
        manager.kachel_sources.put(inbox, clean(await request.json(), offered, getattr(manager.ha, 'states', {}) or {}),
                                   kachel_keep.mac_of(manager, manager.screen(inbox)))
        manager.ha.changed.set()
        return web.json_response(view(manager, inbox))

    app.router.add_get('/api/screens/{inbox}/kachel/sources', get)
    app.router.add_put('/api/screens/{inbox}/kachel/sources', put)
