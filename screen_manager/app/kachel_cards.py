"""Kachel Manager: four more cards for a device's screensaver (wish of 2026-12-27): the bins, a weather warning, what is still
open in the evening, and whether the car's charge does for the day's ways.

The device asks `cards` {} (kachel_ask) while its screensaver is up or about to be, and is told only what there is to show:

    {"bins":{"day":1799650800,"names":["Papier"],"next":{"day":…,"names":["Gelber Sack"]}},
     "warning":{"key":"…","title":"Sturmböen","before":true,"severe":true,"kind":"wind","from":…,"until":…},
     "house":{"open":[{"name":"Fenster Esszimmer","kind":"opening","since":…}],"more":0,"outside":3},
     "trip":{"soc":78,"range":310,"km":42,"enough":true,"least":false},
     "seconds":60}

Each is an idea of its own (kachel_extras: card_bins, card_warning, card_house, card_trip), on or off by itself, for the whole
of it here and for its card at the device. Nothing is set up twice: the sources are those already chosen for the device –
the bins' calendar and the warnings of its notices or of „Morgen und Raum“, the windows of that, of its source `window_open`
and of the good-night check, the car of „Energie und Auto“, the calendars of „Morgen und Raum“ or of its own calendar tiles.
"""
import asyncio
import logging
import re
import time
from datetime import datetime, timedelta, timezone

LOG = logging.getLogger('screen_manager')

SECONDS = 60
EVENT_SECONDS = 300
WAY_SECONDS = 1800
BIN_DAYS = 15
MORNING = '10:00'       # until when a collection of today is worth a word
TRIP_UNTIL = '12:00'
OPEN_COUNT = 3
MAX_WAYS = 6
IDEAS = ('card_bins', 'card_warning', 'card_house', 'card_trip')
# The recycling yard's opening days stand in the same calendars and are no collection.
_YARD = re.compile(r'wertstoffhof|recyclinghof|geöffnet|geoeffnet', re.I)
_BEFORE = re.compile(r'^(?:amtliche[rs]?\s+)?(unwetter|wetter)?warnung\s+vor\s+', re.I)
# The first that is in a warning's words names its picture.
KINDS = (('storm', ('gewitter', 'thunder', 'blitz')), ('wind', ('sturm', 'böen', 'orkan', 'wind', 'storm', 'gale')),
         ('ice', ('glätte', 'glatteis', 'schnee', 'frost', 'eis', 'snow', 'ice')), ('rain', ('regen', 'hochwasser', 'flut', 'rain', 'flood')),
         ('heat', ('hitze', 'uv', 'heat')), ('fog', ('nebel', 'fog')))


def _of(functions, *path):
    for name in path:
        functions = functions.get(name) if isinstance(functions, dict) else None
    return functions


def _clock(now, tz):
    return datetime.fromtimestamp(now, tz).strftime('%H:%M')


class Feeds:
    """What was read, kept for a while; what there was before while reading fails."""

    def __init__(self):
        self.kept = {}

    async def get(self, key, seconds, fetch):
        at, value = self.kept.get(key, (None, None))
        if at is not None and time.monotonic() - at < seconds:
            return value
        try:
            value = await fetch()
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - Home Assistant away, no way to a place: the next turn after `seconds`
            LOG.info('Cards: %s could not be read (%s)', key[0], type(error).__name__)
        self.kept = {k: v for k, v in self.kept.items() if time.monotonic() - v[0] < 86400}
        self.kept[key] = (time.monotonic(), value)
        return value


# ----- where it comes from -----

def bin_calendar(functions, moments):
    for entity in (_of(functions, 'notices', 'waste'), _of(moments, 'hints', 'waste')):
        if isinstance(entity, str) and entity.startswith('calendar.'):
            return entity
    return None


def warning_sources(functions, moments):
    chosen = _of(functions, 'notices', 'weather') or []
    chosen = [chosen] if isinstance(chosen, str) else list(chosen)
    chosen += _of(moments, 'hints', 'warnings') or []
    return [e for e in dict.fromkeys(chosen) if not e.startswith('weather.')]


def calendars(manager, inbox, moments):
    chosen = _of(moments, 'calendars')
    if chosen:
        return list(chosen)
    import kachel_ask
    return sorted(e for e in kachel_ask.entities_of(manager, inbox) if e.startswith('calendar.'))[:4]


# ----- the cards -----

def bins(events, now, tz, at):
    """The next collection from `at` the evening before until MORNING of its day, and the one after it."""
    from kachel_moments import _when
    today, clock = datetime.fromtimestamp(now, tz).date(), _clock(now, tz)
    days = {}
    for event in events or ():
        try:
            day = _when(event.get('start'), tz)[0].date()
        except (AttributeError, TypeError, ValueError):
            continue
        name = ' '.join(str(event.get('summary') or '').split())[:40]
        if name and not _YARD.search(name) and day >= today and name not in days.setdefault(day, []):
            days[day].append(name)
    coming = [d for d in sorted(days) if days[d] and not (d == today and clock >= MORNING)]
    if not coming or coming[0] > today + timedelta(days=1) or (coming[0] > today and clock < at):
        return None

    def said(day):
        return {'day': int(datetime(day.year, day.month, day.day, tzinfo=tz).timestamp()), 'names': days[day][:3]}
    return {**said(coming[0]), **({'next': said(coming[1])} if len(coming) > 1 else {})}


def _time(value, tz):
    from kachel_moments import _when
    try:
        return int(_when(value, tz)[0].timestamp()) if value else None
    except (AttributeError, TypeError, ValueError):
        return None


def warning(states, entities, now, tz, least):
    """The worst warning that holds, of at least the level `least` (1 to 4); one that is over counts no more."""
    from kachel_moments import severity
    found = []
    for entity in entities:
        level, headline = severity(states, entity)
        headline = ' '.join(headline.split())
        if level < least or not headline:
            continue
        attrs = (states.get(entity) or {}).get('attributes') or {}
        begin = _time(attrs.get('start') or attrs.get('warning_1_start'), tz)
        end = _time(attrs.get('expires') or attrs.get('warning_1_end'), tz)
        if end is not None and end <= now:
            continue
        found.append((level, -(begin or 0), headline, begin, end))
    if not found:
        return None
    level, _, headline, begin, end = max(found, key=lambda f: f[:3])
    title = _BEFORE.sub('', headline)
    # „Amtliche WARNUNG vor STURMBÖEN“: the capitals shout and take more room than they need.
    if title.upper() == title:
        title = ' '.join(w[:1] + w[1:].lower() if len(w) > 2 else w.lower() for w in title.split())
    low = headline.casefold()
    kind = next((kind for kind, words in KINDS if any(re.search(rf'(?<!\w){w}' if len(w) < 4 else w, low) for w in words)), 'other')
    return {'key': f'{headline}|{begin or ""}'[:100], 'title': title[:80], 'before': title != headline, 'severe': level >= 3, 'kind': kind,
            **({'from': begin} if begin else {}), **({'until': end} if end else {})}


def house(manager, inbox, functions, moments, now, tz, at, minutes):
    """What is open or unlocked from `at` on, longer than `minutes`; None before, and when all is well."""
    import kachel_ask
    import kachel_check
    from kachel_moments import _changed, _name, _number, _state
    if _clock(now, tz) < at:
        return None
    states = getattr(manager.ha, 'states', {}) or {}
    names = {i['entity']: (i['name'], i['kind']) for i in kachel_check.items(manager, inbox) if i['kind'] in ('opening', 'lock')
             or i['kind'] == 'cover' and _of(states.get(i['entity']), 'attributes', 'device_class') in ('garage', 'door', 'gate')}
    source = kachel_ask.chosen(manager, inbox, 'window_open', ('binary_sensor',))
    for entity in [*(_of(moments, 'hints', 'windows') or ()), *([source] if source else ())]:
        names.setdefault(entity, (_name(states, entity), 'opening'))
    found = []
    for entity, (name, kind) in names.items():
        state, since = _state(states, entity), _changed(states, entity)
        # A sensor over several windows says nothing the others do not.
        if state is None or kachel_check.ok_of(kind, state) or isinstance(_of(states.get(entity), 'attributes', 'entity_id'), list) and len(names) > 1:
            continue
        if since is not None and now - since < minutes * 60:
            continue
        found.append({'name': name[:40], 'kind': kind, **({'since': int(since)} if since else {})})
    if not found:
        return None
    found.sort(key=lambda f: f.get('since', 0))
    weather = _of(moments, 'weather') or next((e for e in sorted(kachel_ask.entities_of(manager, inbox)) if e.startswith('weather.')), None)
    outside = _of(states.get(weather), 'attributes', 'temperature') if weather else None
    if isinstance(outside, bool) or not isinstance(outside, (int, float)):
        outside = None
    return {'open': found[:OPEN_COUNT], 'more': max(0, len(found) - OPEN_COUNT), **({'outside': round(outside)} if outside is not None else {})}


def places(events, now, tz):
    """Where the day's appointments still to come are, in their order."""
    from kachel_moments import _when
    today, out = datetime.fromtimestamp(now, tz).date(), []
    for event in events or ():
        try:
            start, all_day = _when(event.get('start'), tz)
        except (AttributeError, TypeError, ValueError):
            continue
        place = ' '.join(str(event.get('location') or '').replace('\n', ', ').split())
        # A call has its link there.
        if place and '://' not in place and not all_day and start.date() == today and start.timestamp() > now:
            out.append((start, place[:200]))
    return [place for _, place in sorted(out)][:MAX_WAYS]


async def trip(manager, inbox, feeds, functions, moments, now, tz, reserve):
    """The day's ways, each there and back again, against how far the car still goes; None without a way or a range."""
    import kachel_check
    import kachel_energy
    car = (kachel_energy.chosen(functions) or {}).get('car') or {}
    states = getattr(manager.ha, 'states', {}) or {}
    distance = kachel_energy._number(states, car.get('range'), kachel_energy.KM) if car.get('on') else None
    sources = calendars(manager, inbox, moments)
    if distance is None or not sources or _clock(now, tz) >= TRIP_UNTIL:
        return None
    where = places(await _events(manager, feeds, sources, now, tz, 1), now, tz)
    ways = [await feeds.get(('way', place), WAY_SECONDS, lambda place=place: kachel_check.travel(manager, inbox, manager.screen(inbox), {'to': place}))
            for place in where]
    known = [w['distance'] for w in ways if isinstance(w, dict) and w.get('distance')]
    if not known:
        return None
    km = round(2 * sum(known))
    soc = kachel_energy._percent(states, car.get('soc'))
    return {**({'soc': soc} if soc is not None else {}), 'range': round(distance), 'km': km, 'enough': distance >= km + reserve, 'least': len(known) < len(ways)}


async def _events(manager, feeds, entities, now, tz, days):
    midnight = datetime.fromtimestamp(now, tz).replace(hour=0, minute=0, second=0, microsecond=0)

    async def fetch():
        found = await manager.ha.events(entities, midnight, midnight + timedelta(days=days))
        return [e for entity in entities for e in found.get(entity) or () if isinstance(e, dict)]
    return await feeds.get(('calendars', midnight.date().isoformat(), days, *entities), EVENT_SECONDS, fetch)


def values(functions, idea):
    import kachel_extras
    kept = _of(functions, 'extra_values', idea) or {}
    return {name: kept.get(name, spec[1]) for name, spec in kachel_extras.VALUES[idea].items()}


async def cards(manager, inbox, screen, args, now=None):
    """The ask."""
    import kachel_extras
    import kachel_ideas
    import kachel_moments
    now = time.time() if now is None else now
    functions = kachel_ideas._functions(manager, inbox)
    moments = kachel_moments.chosen(functions)
    on = {idea: v['on'] for idea, v in kachel_extras.full(functions.get('extras'), list(IDEAS)).items()}
    if not any(on.values()):
        raise ValueError('no_source')
    tz = getattr(manager.ha, 'time_zone', None) or timezone.utc
    if getattr(manager, 'kachel_cards', None) is None:
        manager.kachel_cards = Feeds()
    feeds, states, out = manager.kachel_cards, getattr(manager.ha, 'states', {}) or {}, {}
    if on['card_bins'] and (calendar := bin_calendar(functions, moments)):
        out['bins'] = bins(await _events(manager, feeds, [calendar], now, tz, BIN_DAYS), now, tz, values(functions, 'card_bins')['at'])
    if on['card_warning']:
        out['warning'] = warning(states, warning_sources(functions, moments), now, tz, values(functions, 'card_warning')['level'])
    if on['card_house']:
        set_ = values(functions, 'card_house')
        out['house'] = house(manager, inbox, functions, moments, now, tz, set_['at'], set_['minutes'])
    if on['card_trip']:
        out['trip'] = await trip(manager, inbox, feeds, functions, moments, now, tz, values(functions, 'card_trip')['reserve'])
    return {**{k: v for k, v in out.items() if v}, 'seconds': SECONDS}
