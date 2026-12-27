"""Kachel Manager: solar power and the electric car for a device's screensaver („Energie und Auto“ under Functions): two cards
the device draws itself.

Kept per device in functions.energy (`clean`), nothing found by itself: {solar: {on, now, today, house, battery, peak}, car: {on,
soc, range, plugged, charging, power, limit, remaining}}: entities, and `peak`, the kilowatts at which the ring is full. A card
needs its first entity (`now`, `soc`); any other left out leaves its line out. Only a device whose hello has the feature
`energy` is told, after each hello, at a change (not more often than CALM seconds) and every KEEPALIVE seconds, for the device
forgets after 150 what it was told: a power of an hour ago is not „now“.

    {"op":"energy","on":true,"solar":{"now":2400,"today":8.5,"house":620,"battery":74,"peak":12000},
     "car":{"soc":62,"range":240,"plugged":true,"charging":true,"power":7200,"limit":80,"done":1799650800}}

Watts, kilowatt-hours, per cent, kilometres and a time, whatever the sensors count in. What is not known is left out.
"""
import asyncio
import json
import logging
import math
import re
import time
from datetime import datetime

LOG = logging.getLogger('screen_manager')

FEATURE = 'energy'
KEEPALIVE = 60
EVERY = 3
CALM = 10
MISSING = ('unknown', 'unavailable', '', None)
SENSOR, BINARY = ('sensor', 'number', 'input_number'), ('binary_sensor', 'input_boolean', 'switch')
PARTS = {'solar': {'now': SENSOR, 'today': SENSOR, 'house': SENSOR, 'battery': SENSOR},
         'car': {'soc': SENSOR, 'range': SENSOR, 'plugged': BINARY, 'charging': BINARY, 'power': SENSOR, 'limit': SENSOR + ('select',),
                 'remaining': SENSOR}}
NEEDED = {'solar': 'now', 'car': 'soc'}
PEAK = 10.0   # kilowatts, where nothing is said

WATTS = {'w': 1, 'kw': 1000, 'mw': 1000000}
KWH = {'wh': 0.001, 'kwh': 1, 'mwh': 1000}
KM = {'km': 1, 'mi': 1.609344, 'm': 0.001}
SECONDS = {'s': 1, 'min': 60, 'h': 3600, 'd': 86400}
_ENTITY = re.compile(r'^[a-z_]+\.[a-z0-9_]+$')


def _refuse(what):
    raise ValueError(f'energy.{what}')


def clean(value):
    """The settings whole; None for none; ValueError for what does not fit."""
    if value in (None, {}):
        return None
    if not isinstance(value, dict) or set(value) - set(PARTS):
        _refuse('settings')
    out = {}
    for part, entities in PARTS.items():
        given = value.get(part) or {}
        if not isinstance(given, dict) or set(given) - set(entities) - {'on', 'peak'} or 'peak' in given and part != 'solar':
            _refuse(part)
        on = given.get('on', True)
        if not isinstance(on, bool):
            _refuse(f'{part}.on')
        out[part] = {'on': on}
        for name, domains in entities.items():
            entity = given.get(name) or ''
            if entity and (not isinstance(entity, str) or len(entity) > 120 or not _ENTITY.match(entity) or entity.split('.')[0] not in domains):
                _refuse(f'{part}.{name}')
            out[part][name] = entity
    peak = (value.get('solar') or {}).get('peak', PEAK)
    if isinstance(peak, bool) or not isinstance(peak, (int, float)) or not 0.1 <= peak <= 1000:
        _refuse('solar.peak')
    out['solar']['peak'] = float(peak)
    return out if any(out[part][name] for part in PARTS for name in PARTS[part]) else None


def chosen(functions):
    """A device's settings while there is a card to show, else None."""
    try:
        choice = clean((functions or {}).get('energy'))
    except ValueError as error:
        LOG.warning('Energy: the kept settings do not fit (%s)', error)
        return None
    return choice if choice and any(choice[part]['on'] and choice[part][NEEDED[part]] for part in PARTS) else None


def watched(choice):
    return {choice[part][name] for part in PARTS for name in PARTS[part] if choice[part]['on'] and choice[part][name]} if choice else set()


def _number(states, entity, units=None):
    """What a sensor says, in the first unit of `units`; None while it says nothing or counts in something else."""
    state = (states.get(entity) or {}) if entity else {}
    if state.get('state') in MISSING:
        return None
    try:
        value = float(state['state'])
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    if units:
        unit = str((state.get('attributes') or {}).get('unit_of_measurement') or '').strip().lower()
        if unit and unit not in units:
            return None
        value *= units.get(unit, 1)
    return value


def _percent(states, entity):
    value = _number(states, entity)
    return None if value is None else round(min(max(value, 0), 100))


def _watts(states, entity):
    """To ten watts, from a kilowatt on to a hundred: what the card shows, so that it is not told anew for less."""
    value = _number(states, entity, WATTS)
    return None if value is None else int(round(max(value, 0), -2 if value >= 1000 else -1))


def _is_on(states, entity):
    state = (states.get(entity) or {}).get('state') if entity else None
    return None if state in MISSING else state == 'on'


def _done(states, entity, now):
    """When the car is charged: its time left, counted from when it was said, to the minute."""
    left = _number(states, entity, SECONDS)
    if left is None or left <= 0 or left > 7 * 86400:
        return None
    try:
        said = datetime.fromisoformat(str(states[entity].get('last_updated') or states[entity].get('last_changed')).replace('Z', '+00:00')).timestamp()
    except ValueError:
        said = now
    done = min(said, now) + left
    return int(round(done / 60) * 60) if done > now else None


def message(choice, states, now):
    if not choice:
        return {'on': False}
    out = {'on': True}
    solar, car = choice['solar'], choice['car']
    if solar['on'] and (power := _watts(states, solar['now'])) is not None:
        today = _number(states, solar['today'], KWH)
        out['solar'] = {'now': power, 'today': None if today is None else round(max(today, 0), 1), 'house': _watts(states, solar['house']),
                        'battery': _percent(states, solar['battery']), 'peak': int(solar['peak'] * 1000)}
    if car['on'] and (soc := _percent(states, car['soc'])) is not None:
        distance = _number(states, car['range'], KM)
        charging = _is_on(states, car['charging'])
        out['car'] = {'soc': soc, 'range': None if distance is None else round(max(distance, 0)), 'charging': bool(charging),
                      # One that charges is plugged in, whatever the other sensor still says.
                      'plugged': True if charging else _is_on(states, car['plugged'])}
        if charging:
            out['car'] |= {'power': _watts(states, car['power']), 'limit': _percent(states, car['limit']), 'done': _done(states, car['remaining'], now)}
    for part in PARTS:
        if part in out:
            out[part] = {name: value for name, value in out[part].items() if value is not None}
    return out


def _told(manager):
    if getattr(manager, 'kachel_energy', None) is None:
        manager.kachel_energy = {}
    return manager.kachel_energy


async def sync(manager, inbox, now=None):
    """Tells the device its cards: True when something went out."""
    now = time.time() if now is None else now
    sender = manager.page_senders.get(inbox)
    if sender is None or not sender.session or not sender.confirmed or FEATURE not in (sender.features or ()):
        return False
    choice = chosen(manager.kachel_functions.get(inbox))
    body = message(choice, getattr(manager.ha, 'states', None) or {}, now)
    said, told = json.dumps(body, sort_keys=True), _told(manager)
    session, before, at = told.get(inbox, (None, None, 0.0))
    if session == sender.session:
        if said == before and (not choice or now - at < KEEPALIVE):
            return False
        # Set up or turned off goes at once, a power that moves only so often.
        if said != before and choice and json.loads(before).keys() == body.keys() and now - at < CALM:
            return False
    if not await sender.auxiliary({'op': 'energy', **body}, session=sender.session, revision=sender.confirmed):
        return False
    told[inbox] = (sender.session, said, now)
    return True


async def loop(manager):
    import kachel_sources
    while True:
        for inbox in list(manager.page_senders):
            try:
                await sync(manager, inbox)
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - the next turn tries again
                (LOG.debug if kachel_sources.passing(error) else LOG.warning)('%s: energy cards not delivered (%s)', inbox, error)
        await asyncio.sleep(EVERY)
