"""Kachel Manager: what is set up for a Kachel device, its functions (fire-app, protocol of 2026-11-19, `functions` v2).

The tablet shows a setting only when its function is set up here (Philip's rule from the walk through the settings):
the presence sensor that turns the screen off, the ways to turn pages, the voice assistant, the kinds of notices. This
module keeps each screen's choice (FILE, by inbox), checks it (`clean`), and the sync loop hands it to the screen in its
session (`sync`): once after every hello, then whenever it changes. What is missing is off; an empty message turns
everything off. Only a screen whose hello lists the word `functions` gets it.

Presence: the tablet does not ask Home Assistant. While presence is set up, the screen hears {"op":"presence","present"}
after its hello, at every change of the sensors, and at least every KEEPALIVE seconds (it counts 90 s of silence as
"unknown" and keeps the screen on).

Routes: GET/PUT /api/screens/{inbox}/kachel/functions.
"""
import json
import logging
import re
import time
from copy import deepcopy
from pathlib import Path

from aiohttp import web

import atomic
from i18n import t

LOG = logging.getLogger('screen_manager')

FILE = 'kachel_functions.json'
FEATURE = 'functions'
KEEPALIVE = 60
PAGE_WAYS = ('swipe', 'buttons', 'remote')
ASSIST_WAYS = ('tap_clock', 'wake_word')
# A notice's source: the domains its entity may be of.
NOTICES = {'doorbell': ('event', 'binary_sensor'), 'post': ('sensor', 'binary_sensor', 'calendar'),
           'parcels': ('sensor', 'calendar'), 'waste': ('calendar', 'sensor'), 'weather': ('weather', 'binary_sensor', 'sensor')}
# Weather warnings (W6, 2026-12-14: the living room took them from NINA): a weather entity, a NINA slot of Home Assistant's
# NINA integration (binary_sensor.warning_<place>_<n>, "NINA Warnungen n") or the DWD's warning level
# (sensor.<region>_current_warning_level, its advance one) – as the tablet's warning tile reads them
# (echod display/tessera_warnings.go). One goes as an entity, several (up to MAX_WARNINGS) as a list.
WARNINGS = re.compile(r'^(weather\.[a-z0-9_]+|binary_sensor\.warning_[a-z0-9_]+_\d+|sensor\.[a-z0-9_]+_(current|advance)_warning_level)$')
MAX_WARNINGS = 5
MAX_PRESENCE = 4
# What may say someone is near (Philip, test 0.0.9-dev7): motion, occupancy and presence sensors, people, trackers.
PRESENCE_DOMAINS = ('binary_sensor', 'person', 'device_tracker', 'sensor')
# Rooms (W6 M4, 2026-12-14): a sensor whose state is the room a person or tag is in – Bermuda's sensor.<device>_area, a
# watch's room sensor – says someone is near when it names one of the rooms chosen (`presence.rooms`). The tablet takes
# only yes or no (the `presence` message), so it needs nothing for it.
MAX_ROOMS = 4
NEAR, AWAY = ('on', 'home'), ('off', 'not_home')


def _entity(value, domains):
    return isinstance(value, str) and len(value) <= 120 and '.' in value and value.split('.', 1)[0] in domains


def clean(data):
    """The functions as the tablet takes them, from what the editor sent; ValueError for what is not one of them."""
    refused = t('addon.errors.kachel_functions.request')
    if not isinstance(data, dict):
        raise ValueError(refused)
    out = {}
    presence = data.get('presence')
    if presence:
        entities = presence.get('entities') if isinstance(presence, dict) else None
        if not isinstance(entities, list) or not entities or len(entities) > MAX_PRESENCE \
                or not all(_entity(e, PRESENCE_DOMAINS) for e in entities):
            raise ValueError(refused)
        rooms = presence.get('rooms') or []
        if not isinstance(rooms, list) or len(rooms) > MAX_ROOMS \
                or not all(isinstance(r, str) and r.strip() and len(r) <= 60 for r in rooms):
            raise ValueError(refused)
        rooms = list(dict.fromkeys(r.strip() for r in rooms))
        if any(e.split('.', 1)[0] == 'sensor' for e in entities) and not rooms:
            raise ValueError(refused)
        out['presence'] = {'entities': list(dict.fromkeys(entities))}
        if rooms:
            out['presence']['rooms'] = rooms
    turn = data.get('page_turn')
    if turn:
        ways = turn.get('ways') if isinstance(turn, dict) else None
        if not isinstance(ways, list) or not ways or any(way not in PAGE_WAYS for way in ways):
            raise ValueError(refused)
        out['page_turn'] = {'ways': [way for way in PAGE_WAYS if way in ways]}
    assist = data.get('assist')
    if assist:
        ways = assist.get('ways') if isinstance(assist, dict) else None
        if not isinstance(ways, list) or any(way not in ASSIST_WAYS for way in ways):
            raise ValueError(refused)
        out['assist'] = {'ways': [way for way in ASSIST_WAYS if way in ways]}
        pipeline = assist.get('pipeline')
        if isinstance(pipeline, str) and pipeline.strip():
            out['assist']['pipeline'] = pipeline.strip()[:80]
    notices = data.get('notices')
    if notices:
        if not isinstance(notices, dict):
            raise ValueError(refused)
        kept = {}
        for kind, value in notices.items():
            if kind == 'missed':
                if value is True:
                    kept['missed'] = True
            elif kind == 'weather':
                values = value if isinstance(value, list) else [] if value in (None, '') else [value]
                if not values:
                    continue
                if not all(isinstance(v, str) and len(v) <= 120 and WARNINGS.match(v) for v in values):
                    raise ValueError(refused)
                values = list(dict.fromkeys(values))
                if len(values) > MAX_WARNINGS:
                    raise ValueError(refused)
                kept[kind] = values[0] if len(values) == 1 else values
            elif kind in NOTICES:
                if value in (None, ''):
                    continue
                if not _entity(value, NOTICES[kind]):
                    raise ValueError(refused)
                kept[kind] = value
            else:
                raise ValueError(refused)
        if kept:
            out['notices'] = kept
    # W6 P5: what the good-night check looks at beside the device's pages (kachel_check).
    if data.get('check') not in (None, {}):
        import kachel_check
        try:
            check = kachel_check.clean(data.get('check'))
        except ValueError:
            raise ValueError(refused) from None
        if check:
            out['check'] = check
    # Each extra on or off by itself (kachel_extras, Philip 2026-12-15): kept are only those turned off.
    if data.get('extras') not in (None, {}):
        import kachel_extras
        try:
            extras = kachel_extras.clean(data.get('extras'))
        except ValueError:
            raise ValueError(refused) from None
        if extras:
            out['extras'] = extras
    # The values of the ideas (kachel_extras.VALUES: the bins' time, a window's minutes, the traffic light's thresholds).
    if data.get('extra_values') not in (None, {}):
        import kachel_extras
        try:
            values = kachel_extras.clean_values(data.get('extra_values'))
        except ValueError:
            raise ValueError(refused) from None
        if values:
            out['extra_values'] = values
    # D1: the folder of Home Assistant's media the photo frame walks (a media source id). It stays here: the tablet asks
    # for photos (kachel_ask `photos`) and never sees the folder.
    folder = data.get('photo_folder')
    if folder not in (None, ''):
        if not isinstance(folder, str) or len(folder) > 400 or not folder.startswith('media-source://'):
            raise ValueError(refused)
        out['photo_folder'] = folder
    # The football club whose match the screensaver shows; it stays here too (kachel_ask `football`).
    if data.get('football_team') not in (None, '', {}):
        import kachel_football
        try:
            out['football_team'] = kachel_football.clean_team(data['football_team'])
        except ValueError:
            raise ValueError(refused) from None
    # What the screen says by itself while somebody is in its room (kachel_moments): only who and what is set up stays here.
    if data.get('moments') not in (None, {}):
        import kachel_moments
        try:
            moments = kachel_moments.clean(data['moments'])
        except ValueError as error:
            raise ValueError(f'{refused} ({error})') from None
        if moments:
            out['moments'] = moments
    # The device's radio page (kachel_radio); it is told in a message of its own.
    if data.get('radio') not in (None, {}):
        import kachel_radio
        try:
            out['radio'] = kachel_radio.clean(data['radio'])
        except ValueError as error:
            raise ValueError(f'{refused} ({error})') from None
    # Solar power and the car on its screensaver (kachel_energy), told in a message of its own as well.
    if data.get('energy') not in (None, {}):
        import kachel_energy
        try:
            energy = kachel_energy.clean(data['energy'])
        except ValueError as error:
            raise ValueError(f'{refused} ({error})') from None
        if energy:
            out['energy'] = energy
    return out


class Functions:
    """Each screen's functions, kept in FILE beside the add-on's other data, and what was last told to each screen."""

    def __init__(self, folder):
        self.path = Path(folder) / FILE
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            data = {}
        self.chosen = {inbox: value for inbox, value in data.items() if isinstance(value, dict)} if isinstance(data, dict) else {}
        # inbox: (session, json of the functions) the screen confirmed, and (session, present, when) of the presence.
        self.told, self.presence = {}, {}

    def get(self, inbox):
        return deepcopy(self.chosen.get(inbox, {}))

    def put(self, inbox, functions):
        self.chosen[inbox] = functions
        atomic.write_text(self.path, json.dumps(self.chosen, ensure_ascii=False))
        self.told.pop(inbox, None)
        self.presence.pop(inbox, None)

    def renamed(self, old, new):
        if old in self.chosen and new not in self.chosen:
            self.chosen[new] = self.chosen.pop(old)
            atomic.write_text(self.path, json.dumps(self.chosen, ensure_ascii=False))

    def watched(self):
        """The presence sensors of every screen: the sync loop wakes when one changes."""
        import kachel_energy
        import kachel_moments
        import kachel_radio
        return ({e for value in self.chosen.values() for e in (value.get('presence') or {}).get('entities', ())}
                | {choice['player'] for choice in map(kachel_radio.chosen, self.chosen.values()) if choice}
                | {e for value in self.chosen.values() for e in kachel_energy.watched(kachel_energy.chosen(value))}
                | {e for value in self.chosen.values() for e in kachel_moments.watched(kachel_moments.chosen(value))})


def present(functions, states):
    """Whether someone is near: a sensor on, a person or tracker at home or a room sensor in one of the rooms chosen;
    None while none of them says."""
    states_now = []
    presence = functions.get('presence') or {}
    rooms = {r.casefold() for r in presence.get('rooms', ())}
    for entity in presence.get('entities', ()):
        state = (states.get(entity) or {}).get('state')
        if entity.split('.', 1)[0] == 'sensor':
            if isinstance(state, str) and state not in ('unknown', 'unavailable', ''):
                states_now.append(state.strip().casefold() in rooms)
            continue
        if state in NEAR or state in AWAY:
            states_now.append(state in NEAR)
        elif entity.split('.', 1)[0] in ('person', 'device_tracker') and isinstance(state, str) and state not in ('unknown', 'unavailable', ''):
            states_now.append(False)   # in another zone: not here
    return any(states_now) if states_now else None


LOW_BATTERY = 15


def battery_low(functions, registry, states):
    """Whether a battery on the same Home Assistant device as one of the presence sensors runs low (fire-app and
    laufband-app, 2026-11-24): a battery binary sensor that is on, or a battery level below LOW_BATTERY %. None when none
    of their devices has a battery that says."""
    entities = set((functions.get('presence') or {}).get('entities', ()))
    items = [item for item in registry or () if isinstance(item, dict) and isinstance(item.get('entity_id'), str)]
    devices = {item.get('device_id') for item in items if item['entity_id'] in entities and item.get('device_id')}
    said = []
    for item in items:
        if item.get('device_id') not in devices:
            continue
        state = states.get(item['entity_id']) or {}
        if (state.get('attributes') or {}).get('device_class') != 'battery':
            continue
        domain = item['entity_id'].split('.', 1)[0]
        if domain == 'binary_sensor' and state.get('state') in ('on', 'off'):
            said.append(state['state'] == 'on')
        elif domain == 'sensor':
            try:
                said.append(float(state.get('state')) < LOW_BATTERY)
            except (TypeError, ValueError):
                pass
    return any(said) if said else None


def with_names(functions, states, extras=None):
    """The functions as they go to the tablet: the presence sensors with their names as Home Assistant shows them
    (`presence.names`, in the order of `entities`), so the tablet says which sensor steers (fire-app, test 0.0.9-dev9);
    `extras` the ideas the tablet offered, each written out on or off (kachel_extras.full), none when it offered none."""
    import kachel_extras
    kept, values = functions.get('extras'), functions.get('extra_values')
    functions = {k: v for k, v in functions.items() if k not in ('extras', 'extra_values', 'photo_folder', 'football_team', 'moments', 'radio', 'energy')}
    if extras:
        functions['extras'] = kachel_extras.full(kept, extras)
        sent = kachel_extras.values_for(values, extras)
        if sent:
            functions['extra_values'] = sent
    return _names(functions, states)


def _names(functions, states):
    presence = functions.get('presence')
    if not presence:
        return functions
    names = [str(((states.get(e) or {}).get('attributes') or {}).get('friendly_name') or e) for e in presence.get('entities', ())]
    return {**functions, 'presence': {**presence, 'names': names}}


def going(manager, functions, sender):
    """The functions as they go to this device: names of the presence sensors, and the extras its hello offered."""
    import kachel_extras
    offered = kachel_extras.offered(getattr(sender, 'kachel', None)) if 'extras' in (getattr(sender, 'features', None) or ()) else None
    return with_names(functions, getattr(manager.ha, 'states', {}) or {}, offered)


async def sync(manager, inbox):
    """Hand a screen its functions and its presence in its session: True when something went out."""
    sender = manager.page_senders.get(inbox)
    keeper = getattr(manager, 'kachel_functions', None)
    if keeper is None or sender is None or not sender.session or not sender.confirmed or FEATURE not in (sender.features or ()):
        return False
    functions = keeper.get(inbox)
    outgoing = going(manager, functions, sender)
    body = json.dumps(outgoing, sort_keys=True)
    went = False
    if keeper.told.get(inbox) != (sender.session, body):
        if await sender.auxiliary({'op': 'functions', **outgoing}, session=sender.session, revision=sender.confirmed):
            keeper.told[inbox] = (sender.session, body)
            LOG.info('%s: functions set up: %s', sender.name or inbox, ', '.join(sorted(functions)) or 'none')
            went = True
    if functions.get('presence'):
        states = getattr(manager.ha, 'states', {}) or {}
        now = present(functions, states)
        # Kachel Manager: and whether the presence sensor's battery runs low (a Spezialanzeige warns).
        low = battery_low(functions, getattr(manager.ha, 'registry', None), states)
        last = keeper.presence.get(inbox)
        if now is not None and (last is None or last[0] != sender.session or last[1] != (now, low) or time.monotonic() - last[2] > KEEPALIVE):
            body = {'op': 'presence', 'present': now, **({} if low is None else {'battery_low': low})}
            if await sender.auxiliary(body, session=sender.session, revision=sender.confirmed):
                keeper.presence[inbox] = (sender.session, (now, low), time.monotonic())
                went = True
    return went


def assistant_of(manager, screen):
    """The Kachel integration's choice of assistant for this tablet (kachel-verbindung 0.4.0, `select.<device>_assistant`,
    translation key `pipeline`): {entity, value, options}, or None before the tablet offers the voice assistant."""
    import kachel_device
    ids = kachel_device.devices_of(manager, screen)
    states = getattr(manager.ha, 'states', {}) or {}
    for item in getattr(manager.ha, 'registry', None) or []:
        if (isinstance(item, dict) and item.get('device_id') in ids and item.get('platform') == 'kachel'
                and str(item.get('entity_id', '')).startswith('select.') and item.get('translation_key') == 'pipeline'):
            state = states.get(item['entity_id']) or {}
            options = [o for o in (state.get('attributes') or {}).get('options') or [] if isinstance(o, str)]
            return {'entity': item['entity_id'], 'value': state.get('state'), 'options': options[:50]}
    return None


def view(manager, inbox):
    screen = manager.screen(inbox)
    if screen is None:
        raise ValueError(t('addon.errors.not_paired'))
    sender = manager.page_senders.get(inbox)
    can = FEATURE in (getattr(sender, 'features', None) or ())
    told = manager.kachel_functions.told.get(inbox)
    current = json.dumps(going(manager, manager.kachel_functions.get(inbox), sender), sort_keys=True)
    return {'functions': manager.kachel_functions.get(inbox), 'supported': can,
            # A device that is only away (an update, a restart) is not one that cannot take functions (0.1.18).
            'online': bool(sender and getattr(sender, 'session', None)),
            'delivered': bool(told and told[1] == current and sender and told[0] == sender.session),
            'assistant': assistant_of(manager, screen)}


def routes(app, manager):
    async def get(request):
        return web.json_response(view(manager, request.match_info['inbox']))

    async def put(request):
        inbox = request.match_info['inbox']
        if manager.screen(inbox) is None:
            raise ValueError(t('addon.errors.not_paired'))
        data = await request.json()
        chosen = data.pop('assistant', None) if isinstance(data, dict) else None
        manager.kachel_functions.put(inbox, clean(data))
        # The assistant is the integration's own select (assistant_of): set there, as its own row in Home Assistant does.
        if isinstance(chosen, str) and chosen:
            select = assistant_of(manager, manager.screen(inbox))
            if not select or chosen not in select['options']:
                raise ValueError(t('addon.errors.kachel_functions.request'))
            if chosen != select['value']:
                await manager.ha.call_service('select', 'select_option', {'entity_id': select['entity'], 'option': chosen})
        manager.ha.changed.set()
        return web.json_response(view(manager, inbox))

    app.router.add_get('/api/screens/{inbox}/kachel/functions', get)
    app.router.add_put('/api/screens/{inbox}/kachel/functions', put)
