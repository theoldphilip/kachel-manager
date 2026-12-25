"""Kachel Manager: the radio page of a small screen („Radio-Seite“ under Functions): a second page the device draws itself,
with stations of Music Assistant.

Kept per device in functions.radio (`clean`): on, `look` (tiles, dial, list), the Music Assistant player it plays on, up to
MAX stations [{uri, name, sub}] in their order (the first four are the dial's keys), `titles` (show the song) and `sleep`
(offer to stop after a time). Only a device whose hello has the feature `radio` is told, after each hello and at every
change:

    {"op":"radio","on":true,"look":"tiles","titles":true,"sleep":true,"stations":[{"id":"…","name":"…","sub":"…"}],"playing":"<id>"}

The device never sees an address: a station's id is made from it (`station_id`). It asks (kachel_ask) `radio` {do: "play",
id}; the volume, the stop and the switching off are its own. The device may choose another look than `look` for itself.

Routes: GET /api/kachel/radio/players → {players: [[entity, name]]}; GET /api/kachel/radio/stations?player=…&q=… →
{stations: [{uri, name}]}, the search of Music Assistant, or its own radio library without `q`.
"""
import asyncio
import hashlib
import json
import logging
import time

from aiohttp import web

LOG = logging.getLogger('screen_manager')

FEATURE = 'radio'
PLATFORM = 'music_assistant'
LOOKS = ('tiles', 'dial', 'list')
MAX = 12
EVERY = 2          # seconds between two looks
STARTING = 20      # seconds after a start here in which the player may still say nothing
SEARCH = 25
SEARCH_SECONDS = 20


def _refuse(what):
    raise ValueError(f'radio.{what}')


def _text(value, what, most, needed=False):
    value = '' if value is None else value
    if not isinstance(value, str) or len(value.strip()) > most or needed and not value.strip():
        _refuse(what)
    return value.strip()


def clean(value):
    """The settings whole, each at its default where nothing is said; None for none; ValueError for what does not fit."""
    if value in (None, {}):
        return None
    if not isinstance(value, dict) or set(value) - {'on', 'look', 'player', 'stations', 'titles', 'sleep'}:
        _refuse('settings')
    out = {'look': value.get('look', LOOKS[0]), 'player': _text(value.get('player'), 'player', 120), 'stations': []}
    if out['look'] not in LOOKS:
        _refuse('look')
    if out['player'] and not out['player'].startswith('media_player.'):
        _refuse('player')
    for name in ('on', 'titles', 'sleep'):
        out[name] = value.get(name, True)
        if not isinstance(out[name], bool):
            _refuse(name)
    stations = value.get('stations') or []
    if not isinstance(stations, list) or len(stations) > MAX:
        _refuse('stations')
    for station in stations:
        if not isinstance(station, dict) or set(station) - {'uri', 'name', 'sub'}:
            _refuse('stations')
        out['stations'].append({'uri': _text(station.get('uri'), 'stations', 500, True), 'name': _text(station.get('name'), 'stations', 40, True),
                                'sub': _text(station.get('sub'), 'stations', 30)})
    if len({s['uri'] for s in out['stations']}) != len(out['stations']):
        _refuse('stations')
    return out


def chosen(functions):
    """A device's settings while there is something to show, else None."""
    try:
        choice = clean((functions or {}).get('radio'))
    except ValueError as error:
        LOG.warning('Radio: the kept settings do not fit (%s)', error)
        return None
    return choice if choice and choice['on'] and choice['player'] and choice['stations'] else None


def station_id(station):
    return hashlib.sha256(station['uri'].encode()).hexdigest()[:10]


class Radio:
    """What was told to each device, and the station started last from it."""

    def __init__(self):
        self.told, self.started = {}, {}


def keeper(manager):
    if getattr(manager, 'kachel_radio', None) is None:
        manager.kachel_radio = Radio()
    return manager.kachel_radio


def playing(manager, inbox, choice, now):
    """The id of the station that plays, '' for none: the player names the address or the station; where it names neither,
    the one started here stays the one until the player stops."""
    kept = keeper(manager)
    state = (getattr(manager.ha, 'states', None) or {}).get(choice['player']) or {}
    started, at = kept.started.get(inbox, ('', 0.0))
    if state.get('state') != 'playing':
        if started and now - at > STARTING:
            kept.started.pop(inbox, None)
        return ''
    said = state.get('attributes') or {}
    names = {str(said.get(key) or '').strip().casefold() for key in ('media_album_name', 'media_channel', 'media_title')} - {''}
    for station in choice['stations']:
        if station['uri'] == said.get('media_content_id'):
            return station_id(station)
    for station in choice['stations']:
        if station['name'].casefold() in names:
            return station_id(station)
    # Something of an address nobody here knows: a library's station plays under its provider's.
    return started if any(station_id(s) == started for s in choice['stations']) else ''


def message(manager, inbox, choice, now):
    if not choice:
        return {'on': False}
    stations = [{'id': station_id(s), 'name': s['name'], **({'sub': s['sub']} if s['sub'] else {})} for s in choice['stations']]
    return {'on': True, 'look': choice['look'], 'titles': choice['titles'], 'sleep': choice['sleep'], 'stations': stations,
            'playing': playing(manager, inbox, choice, now)}


async def sync(manager, inbox):
    """Tells the device its radio page: True when something went out."""
    sender = manager.page_senders.get(inbox)
    if sender is None or not sender.session or not sender.confirmed or FEATURE not in (sender.features or ()):
        return False
    body = message(manager, inbox, chosen(manager.kachel_functions.get(inbox)), time.time())
    said, kept = (sender.session, json.dumps(body, sort_keys=True)), keeper(manager)
    if kept.told.get(inbox) == said:
        return False
    if not await sender.auxiliary({'op': 'radio', **body}, session=sender.session, revision=sender.confirmed):
        return False
    kept.told[inbox] = said
    return True


async def act(manager, inbox, screen, args):
    """The device's ask."""
    choice = chosen(manager.kachel_functions.get(inbox))
    if not choice:
        raise ValueError('off')
    if args.get('do') != 'play':
        raise ValueError('do')
    station = next((s for s in choice['stations'] if station_id(s) == args.get('id')), None)
    if station is None:
        raise ValueError('id')
    kept, before = keeper(manager), keeper(manager).started.get(inbox)
    kept.started[inbox] = (station_id(station), time.time())
    try:
        await manager.ha.call_service(PLATFORM, 'play_media', {'entity_id': choice['player'], 'media_id': station['uri'],
                                                               'media_type': 'radio', 'enqueue': 'replace'})
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 - Music Assistant away, no such station: the device says it did not start
        LOG.warning('%s: the radio did not start (%s)', inbox, error)
        if before:
            kept.started[inbox] = before
        else:
            kept.started.pop(inbox, None)
        raise ValueError('failed') from None
    LOG.info('%s: a station starts from the radio page', inbox)
    return {'done': True}


async def loop(manager):
    import kachel_sources
    while True:
        for inbox in list(manager.page_senders):
            try:
                await sync(manager, inbox)
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - the next turn tries again
                (LOG.debug if kachel_sources.passing(error) else LOG.warning)('%s: radio page not delivered (%s)', inbox, error)
        await asyncio.sleep(EVERY)


# ----- choosing -----

def players(manager):
    """Music Assistant's players, [entity, name] by name."""
    states = getattr(manager.ha, 'states', None) or {}
    found = [i['entity_id'] for i in getattr(manager.ha, 'registry', None) or ()
             if isinstance(i, dict) and i.get('platform') == PLATFORM and str(i.get('entity_id', '')).startswith('media_player.')]
    return sorted(([e, str(((states.get(e) or {}).get('attributes') or {}).get('friendly_name') or e)] for e in found if e in states),
                  key=lambda p: p[1].casefold())


async def stations(manager, player, query):
    """Stations for the editor; ValueError where Music Assistant does not answer."""
    entry = next((i.get('config_entry_id') for i in getattr(manager.ha, 'registry', None) or ()
                  if isinstance(i, dict) and i.get('entity_id') == player and i.get('platform') == PLATFORM), None)
    if not entry:
        raise ValueError('player')
    if query:
        call = ('search', {'config_entry_id': entry, 'name': query, 'media_type': ['radio'], 'limit': SEARCH})
    else:
        call = ('get_library', {'config_entry_id': entry, 'media_type': 'radio', 'limit': 100, 'order_by': 'name'})
    try:
        answer = await asyncio.wait_for(manager.ha.call_answer(PLATFORM, *call), SEARCH_SECONDS)
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 - Music Assistant away
        LOG.warning('Radio: no stations from Music Assistant (%s)', type(error).__name__)
        raise ValueError('failed') from None
    answer = answer if isinstance(answer, dict) else {}
    out, seen = [], set()
    for item in answer.get('radio' if query else 'items') or ():
        uri, name = (item.get('uri'), item.get('name')) if isinstance(item, dict) else (None, None)
        if not isinstance(uri, str) or not isinstance(name, str) or not name.strip() or len(uri) > 500 or uri in seen:
            continue
        seen.add(uri)
        out.append({'uri': uri, 'name': ' '.join(name.split())[:80]})
    return out


def routes(app, manager):
    async def get_players(request):
        return web.json_response({'players': players(manager)})

    async def get_stations(request):
        try:
            found = await stations(manager, request.query.get('player', ''), request.query.get('q', '').strip()[:80])
        except ValueError:
            return web.json_response({'stations': [], 'failed': True})
        return web.json_response({'stations': found})

    app.router.add_get('/api/kachel/radio/players', get_players)
    app.router.add_get('/api/kachel/radio/stations', get_stations)
