"""Kachel Manager: the good-night check and the way's time for a Kachel tablet (W6 P5, asks of kachel_ask, agreed with
wohnzimmer-app 2026-12-14).

`check` – what is still on or open before the night, read from the device's own pages as its old template read them
(echod display/tessera_check.go) and from what is set up under Functions → check (`functions.check.extra`: screens
and appliances the pages lack):

    args {}                         → data {items:[{entity, name, state, kind, ok, changed}], actions:[kind, …]}
    args {action: kind | "all"}     → the action done for that kind's items that are not ok, then the list as above

`kind` is light (on is not ok), cover (not closed), lock (not locked), opening (a door or window open), media (a screen
or player on), appliance (its state only, always ok; `changed` the epoch seconds of its last change).
Actions: lights off, covers closed, lock locked, media off. Openings have none (nobody closes a window from the sofa).

`travel` – args {to: "address"} → data {minutes, distance, route, home:{lat, lon}} through Waze
(waze_travel_time.get_travel_times, from zone.home), kept TRAVEL_SECONDS per destination.
Waze often finds no address given as text (zentrale 2026-12-15: "Muster-Allee-Straße 2, Neustadt" failed, coordinates
worked), so: from zone.home's coordinates always, to the address's coordinates (kachel_geocode, OpenStreetMap); when
that fails, the text as before: the address as given, then made plain (street and town, no country, no
"D"), then that without ß and umlauts; then Google (google_travel_time.get_travel_times) when Home Assistant has it set up. Nothing found is the error
`no_route`, and the log says what failed.
"""
import logging
import re
import time
from datetime import datetime

import kachel_functions
import kachel_geocode

KINDS = ('light', 'cover', 'lock', 'opening', 'media', 'appliance')
ACTS = {'light': ('light', 'turn_off'), 'cover': ('cover', 'close_cover'), 'lock': ('lock', 'lock'), 'media': ('media_player', 'turn_off')}
OPENING_CLASSES = ('door', 'window', 'opening', 'garage_door')
GONE = ('unavailable', 'unknown', '')
TRAVEL_SECONDS = 600
MAX_ITEMS = 60
LOG = logging.getLogger('screen_manager')
# Parts of an address that only name the country: "D", "DE", "Deutschland", "Germany" …
POINT = re.compile(r'^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$')
COUNTRY = re.compile(r'^(d|de|deu|ger|germany|deutschland|a|at|österreich|austria|ch|schweiz|nl|niederlande)$', re.I)


def kind_of(entity, attrs, extra=False):
    domain = entity.split('.', 1)[0]
    if domain == 'light':
        return 'light'
    if domain == 'cover':
        return 'cover'
    if domain == 'lock':
        return 'lock'
    if domain == 'binary_sensor' and (attrs.get('device_class') in OPENING_CLASSES or isinstance(attrs.get('entity_id'), list)):
        return 'opening'
    if domain == 'media_player' and extra:
        return 'media'
    if domain == 'sensor' and extra:
        return 'appliance'
    return None


def ok_of(kind, state):
    return {'light': state != 'on', 'cover': state == 'closed', 'lock': state == 'locked', 'opening': state != 'on',
            'media': state in ('off', 'standby'), 'appliance': True}[kind]


def items(manager, inbox):
    states = getattr(manager.ha, 'states', {}) or {}
    layout = (getattr(manager, 'layouts', None) or {}).get(inbox) or {}
    chosen = (manager.kachel_functions.get(inbox) or {}).get('check') or {} if getattr(manager, 'kachel_functions', None) else {}
    names, order = {}, []
    for tile in layout.get('tiles') or ():
        entity = tile.get('entity') if isinstance(tile, dict) else None
        if isinstance(entity, str) and entity not in names:
            names[entity] = tile.get('name') or ''
            order.append((entity, False))
    for entity in chosen.get('extra') or ():
        if entity not in names:
            names[entity] = ''
            order.append((entity, True))
    out, locks = [], 0
    for entity, extra in order:
        state = states.get(entity) or {}
        attrs = state.get('attributes') or {}
        kind = kind_of(entity, attrs, extra)
        value = str(state.get('state') or '')
        if kind is None or value in GONE:
            continue
        if kind == 'lock':
            locks += 1
            if locks > 1 and not extra:
                continue
        item = {'entity': entity, 'name': names[entity] or str(attrs.get('friendly_name') or entity), 'state': value,
                'kind': kind, 'ok': ok_of(kind, value)}
        if kind == 'appliance':
            try:
                item['changed'] = int(datetime.fromisoformat(state.get('last_changed')).timestamp())
            except (TypeError, ValueError):
                item['changed'] = 0
        out.append(item)
    return out[:MAX_ITEMS]


def view(list_):
    return {'items': list_, 'actions': sorted({i['kind'] for i in list_ if not i['ok'] and i['kind'] in ACTS})}


async def check(manager, inbox, screen, args):
    action = args.get('action')
    found = items(manager, inbox)
    if action not in (None, ''):
        if action != 'all' and action not in ACTS:
            raise ValueError('action')
        for kind in (ACTS if action == 'all' else (action,)):
            todo = [i['entity'] for i in found if i['kind'] == kind and not i['ok']]
            if todo:
                domain, service = ACTS[kind]
                await manager.ha.call_service(domain, service, {'entity_id': todo})
        found = items(manager, inbox)
    return view(found)


def home(manager):
    attrs = ((getattr(manager.ha, 'states', {}) or {}).get('zone.home') or {}).get('attributes') or {}
    lat, lon = attrs.get('latitude'), attrs.get('longitude')
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        raise ValueError('no_home')
    return {'lat': lat, 'lon': lon}


def plain(address):
    """The address made plain for Waze: street and town only – no country (", D", ", Deutschland"), no "D-" before the
    postcode, no parts after the town. None when that is the address as it was."""
    parts = [p.strip() for p in address.split(',') if p.strip() and not COUNTRY.match(p.strip())]
    parts = [re.sub(r'^(?:D|DE)\s*-\s*(?=\d{5})', '', p) for p in parts]
    town = next((p for p in parts if re.search(r'\b\d{5}\b', p)), parts[-1] if parts else None)
    kept = parts[:1] + ([town] if town and town != parts[0] else []) if parts else []
    text = ', '.join(kept)
    return text if text and text != address else None


def spelled(address):
    """The address without ß and umlauts (Straße → Strasse), a last try for Waze's search; None when it has none."""
    text = address
    for a, b in (('ß', 'ss'), ('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue'), ('Ä', 'Ae'), ('Ö', 'Oe'), ('Ü', 'Ue')):
        text = text.replace(a, b)
    return text if text != address else None


async def waze(manager, origin, destination):
    answer = await manager.ha.call_answer('waze_travel_time', 'get_travel_times', {
        'origin': origin, 'destination': destination, 'region': 'eu', 'units': 'metric', 'vehicle_type': 'car', 'realtime': True})
    routes = (answer or {}).get('routes') if isinstance(answer, dict) else None
    best = min((r for r in routes or () if isinstance(r, dict) and isinstance(r.get('duration'), (int, float))),
               key=lambda r: r['duration'], default=None)
    if best is None:
        return None
    return {'minutes': int(round(best['duration'])), 'distance': round(float(best.get('distance') or 0), 1),
            'route': str(best.get('name') or '')[:80]}


async def google(manager, origin, destination):
    """Google's way (google_travel_time.get_travel_times, Home Assistant 2025.x): only when Home Assistant offers the
    action and has an entry of the integration. Its durations are seconds, its distances metres."""
    services = getattr(manager.ha, 'services', None) or {}
    if 'get_travel_times' not in (services.get('google_travel_time') or {}) or not hasattr(manager.ha, 'request'):
        return None
    entries = [e for e in await manager.ha.request('config_entries/get', domain='google_travel_time') or []
               if isinstance(e, dict) and e.get('state') in (None, 'loaded')]
    if not entries:
        return None
    answer = await manager.ha.call_answer('google_travel_time', 'get_travel_times', {
        'config_entry_id': entries[0]['entry_id'], 'origin': origin, 'destination': destination, 'mode': 'driving', 'units': 'metric'})
    routes = (answer or {}).get('routes') if isinstance(answer, dict) else None
    best = min((r for r in routes or () if isinstance(r, dict) and isinstance(r.get('duration'), (int, float)) and r['duration'] > 0),
               key=lambda r: r['duration'], default=None)
    if best is None:
        return None
    return {'minutes': int(round(best['duration'] / 60)), 'distance': round(float(best.get('distance_meters') or 0) / 1000, 1), 'route': ''}


async def travel(manager, inbox, screen, args):
    to = args.get('to')
    if not isinstance(to, str) or not to.strip() or len(to) > 200:
        raise ValueError('to')
    to = to.strip()
    where = home(manager)
    kept = manager.__dict__.setdefault('kachel_travel', {})
    hit = kept.get(to)
    if hit and time.monotonic() - hit[0] < TRAVEL_SECONDS:
        return hit[1]
    origin = f"{where['lat']},{where['lon']}"
    # Coordinates already ("52.500000,13.400000": the living room's tablet finds the address itself, wohnzimmer-app
    # 2026-12-15): straight to Waze, never to a search; then Google, which takes them too.
    point = POINT.match(to)
    if point and kachel_geocode.valid(float(point.group(1)), float(point.group(2))):
        return await route(manager, inbox, to, where, origin, [('waze', to), ('google', to)], [])
    # The address as coordinates first (kachel_geocode, OpenStreetMap's Photon): Waze's own search fails (2026-12-15).
    geo = getattr(manager, 'kachel_geocode', None)
    failed, found = [], None
    if geo is not None:
        try:
            spot = await geo.coords(manager, to)
            if spot:
                found = await waze(manager, origin, f'{spot[0]},{spot[1]}')
                if not found:
                    failed.append(f'waze "{spot[0]},{spot[1]}": no route')
        except Exception as error:  # noqa: BLE001 - the lookup or Waze failed
            failed.append(f'coordinates of "{to}": {error or type(error).__name__}')
    simple = plain(to) or to
    tries = [('waze', to)] + ([('waze', simple)] if simple != to else []) + ([('waze', spelled(simple))] if spelled(simple) else [])
    tries.append(('google', to))
    return await route(manager, inbox, to, where, origin, [] if found else tries, failed, found)


async def route(manager, inbox, to, where, origin, tries, failed, found=None):
    """The first way found of `tries` (way, destination), kept TRAVEL_SECONDS; none: `no_route`, and the log says why."""
    for way, destination in tries:
        try:
            found = await (waze if way == 'waze' else google)(manager, origin, destination)
        except Exception as error:  # noqa: BLE001 - Waze or Google not set up, no answer, Home Assistant away
            failed.append(f'{way} "{destination}": {error or type(error).__name__}')
            continue
        if found:
            break
        if way == 'waze' or getattr(manager.ha, 'services', {}).get('google_travel_time'):
            failed.append(f'{way} "{destination}": no route')
    if not found:
        LOG.warning('%s: no way to "%s" (%s)', inbox, to, '; '.join(failed) or 'nothing to ask')
        raise ValueError('no_route')
    data = {**found, 'home': where}
    kept = manager.__dict__.setdefault('kachel_travel', {})
    kept[to] = (time.monotonic(), data)
    for old in [k for k, v in kept.items() if time.monotonic() - v[0] >= TRAVEL_SECONDS]:
        kept.pop(old, None)
    return data


def clean(value):
    """functions.check as kept: {extra: [entity, …]}, screens and appliances the pages lack; ValueError for a wrong one."""
    if value in (None, {}):
        return None
    extra = value.get('extra') if isinstance(value, dict) else None
    if not isinstance(extra, list) or len(extra) > 12 or not all(kachel_functions._entity(e, ('media_player', 'sensor', 'light', 'cover', 'lock', 'binary_sensor')) for e in extra):
        raise ValueError('check')
    extra = list(dict.fromkeys(extra))
    return {'extra': extra} if extra else None
