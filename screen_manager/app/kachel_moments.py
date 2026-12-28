"""Kachel Manager: what a small screen in a room says by itself while somebody is there („Morgen und Raum“ under
Functions). Eight functions, each on or off by itself:

- `morning`  the day's overview, once a day for each person, when they come in;
- `leave`    „leave in 10 minutes“ before an appointment;
- `hints`    rain, bins, birthdays, a window left open, warnings, the car's charge, a night that used much more power;
- `weight`   the weight of whoever is recognised, with what it changed by since the last time (only with a sensor of theirs);
             a tap shows the last CURVE_DAYS days (`curve`, asked with `weight`);
- `air`      the room is damp after a shower: air it;
- `music`    a radio station starts by itself in the morning, for the people it is on for;
- `brush`    the tooth-brushing timer (runs on the device, set up here);
- `quiet`    the night: dark, and when somebody comes in a dim clock, nothing, or the whole screen (`show`; on the device
             too, set up here).

The device has no Home Assistant token and is told only what it shows. This app decides who is there, what is due and what
the room is like; the device draws, plays its gong and says what was tapped. Only a device whose hello has the feature
`moments` gets it, and only once it is set up here (`functions.moments`, `clean`):

    {"op":"moments","on":true,"here":true,"who":["…"],"since":…,"morning":{…},"leave":{…},"notes":[…],"air":{…},
     "music":{…},"brush":{…},"quiet":{…},"next":{…},"weight":{"name":"…","value":80.4,"change":-0.6,"way":"down","good":true,"unit":"kg"}}

at every change and at least every KEEPALIVE seconds. `"early":true` is with it while somebody recognised is up for an early
shift: the device then lifts its night, without a sound (`early_shift`). `next` {title, start, end, all_day} is the next
appointment of the calendars, whoever is there: the screensaver's cards show it (`next_up`). The device asks (kachel_ask) `moments` {do: "music_stop"|"air_start"|"weight"}.

Who is there: each person's watch names the room it is in (Bermuda's sensor.<watch>_area); it counts once it has stayed for
`dwell` seconds, and as gone after GONE seconds elsewhere. The overview and the radio wait for SURE seconds (`Presence.sure`). A motion sensor and a light may count too (`by`): they say
somebody, not who, and then everybody's appointments are shown. With watches as well, motion is what is there at once (the
night's light), the overview waits NAME_WAIT for a name, and a watch nobody moved with is not `sure`: it is next door.
"""
import asyncio
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import atomic

LOG = logging.getLogger('screen_manager')

FEATURE = 'moments'
POWER = 'moments_power'  # the device has words for the hint `power`
FILE = 'kachel_moments.json'
KEEPALIVE = 60
EVERY = 3              # seconds between two looks
GONE = 60              # a watch elsewhere this long has left
SURE = 45              # seconds in the room, together, within SURE_WITHIN: then the overview and the radio are for them
SURE_WITHIN = 120
MOTION_HOLD = 120      # a motion sensor falls silent while somebody stands still: this long after it they are still there
NAME_WAIT = 90         # seconds the overview waits for a watch to say who it is that moves: the sensor is quicker
BYTES = 3300           # one message of the session
EVENT_SECONDS = 300
NEXT_DAYS = 7          # how far ahead the next appointment may be
FORECAST_SECONDS = 900
TRAVEL_SECONDS = 600
LEAVE_AFTER = 15       # minutes „leave now“ stays
EARLY_BEFORE = 90      # minutes before an early shift's time to leave from which the night is lifted for them
EARLY_HOUR = 8         # a shift one leaves for before this hour is an early one
EARLY_HOLD = 90        # seconds what would wake the others stays off after it: the device's night is back by then
TRAVEL_AHEAD = 4 * 3600  # the way is looked up for appointments this near
AIR_ASKED = 90         # seconds after a start here before what the ventilation says of itself counts
AIR_DRIFT = 120        # seconds its own time may differ from the one counted here
AIR_AGAIN = 300        # seconds after a run before the next by itself, when the room is damp still
AIR_RUNS = 3           # runs of one damp spell after which none starts by itself any more
WEIGHT_DAYS = 90       # how far back the last time may be
WEIGHT_FLAT = 0.2      # a change less than this is none
WEIGHT_SECONDS = 1800
CURVE_DAYS = 30
NIGHT = (0, 5)         # the hours a night's power is counted in: everybody sleeps, nothing is cooked
NIGHT_DAYS = 14        # the nights before that say what is usual
NIGHT_LEAST = 5        # and how many of them there must be
NIGHT_MORE = 1.3       # so many times the usual at least, besides `power_above`
NIGHT_SECONDS = 1800
HUMID_MIN = 30         # samples (one a minute) before a normal level is known
HUMID_JUMP = 1800      # seconds within which a rise is a shower's, also from below the normal level
MAX_PEOPLE, MAX_LIST, MAX_SHIFTS = 4, 8, 6
BY = ('watch', 'motion', 'light')
MISSING = ('unknown', 'unavailable', '', None)

_ENTITY = re.compile(r'^[a-z_]+\.[a-z0-9_]+$')
_TIME = re.compile(r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
WARNINGS = re.compile(r'^(binary_sensor\.warning_[a-z0-9_]+_\d+|sensor\.[a-z0-9_]+_(current|advance)_warning_level)$')

# The settings of each function: {name: (kind, default, …)}. Everything has a default, so an older choice stays whole when
# a setting is added. Kinds: bool; int (low, high); number (low, high); time; text (longest); choice (values);
# entity (domains); entities (domains, most).
SETTINGS = {
    'morning': {'on': ('bool', True), 'from': ('time', '05:00'), 'to': ('time', '11:00'), 'minutes': ('int', 3, 1, 30),
                'early': ('bool', True), 'greet': ('bool', True)},
    'leave': {'on': ('bool', True), 'ahead': ('int', 30, 5, 120), 'bar': ('bool', True), 'soon': ('int', 10, 2, 60),
              'buffer': ('int', 5, 0, 60), 'gong': ('bool', True)},
    'hints': {'on': ('bool', True), 'rain': ('bool', True), 'bins': ('bool', True), 'birthday': ('bool', True),
              'window': ('bool', True), 'warning': ('bool', True), 'car': ('bool', True),
              'waste': ('entity', '', ('calendar',)), 'birthdays': ('entity', '', ('calendar',)),
              'windows': ('entities', [], ('binary_sensor',), MAX_LIST), 'window_minutes': ('int', 30, 5, 240),
              'window_below': ('number', 12, -20, 30), 'warnings': ('warnings', []), 'car_soc': ('entity', '', ('sensor',)),
              'power': ('bool', True), 'power_use': ('entity', '', ('sensor',)), 'power_above': ('number', 0.5, 0.1, 10),
              'power_devices': ('entities', [], ('sensor',), MAX_LIST)},
    'weight': {'on': ('bool', True), 'curve': ('bool', True)},
    'air': {'on': ('bool', True), 'humidity': ('entity', '', ('sensor',)), 'rise': ('int', 8, 3, 40),
            'button': ('entity', '', ('button', 'input_button', 'script', 'switch', 'fan')), 'minutes': ('int', 10, 1, 120),
            'remaining': ('entity', '', ('sensor',)), 'auto': ('bool', False)},
    'music': {'on': ('bool', True), 'player': ('entity', '', ('media_player',)), 'station': ('text', '', 120),
              'from': ('time', '06:00'), 'to': ('time', '10:00'), 'volume': ('int', 0, 0, 100), 'fade': ('int', 20, 0, 120),
              'empty': ('int', 30, 1, 240)},
    'brush': {'on': ('bool', True), 'minutes': ('choice', 3, (2, 3)), 'tones': ('bool', True)},
    'quiet': {'on': ('bool', True), 'show': ('choice', 'clock', ('clock', 'dark', 'tiles')), 'dark_after': ('int', 120, 10, 1800),
              'tiles': ('int', 30, 10, 600), 'level': ('int', 3, 1, 10), 'volume': ('int', 20, 0, 100)},
}


# ----- what is set up -----

def _refuse(what):
    raise ValueError(f'moments.{what}')


def _entity(value, domains):
    return isinstance(value, str) and len(value) <= 120 and _ENTITY.match(value) and value.split('.', 1)[0] in domains


def _setting(where, spec, value):
    kind, default = spec[0], spec[1]
    if value is None:
        return default
    if kind == 'bool':
        if not isinstance(value, bool):
            _refuse(where)
    elif kind in ('int', 'number'):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not spec[2] <= value <= spec[3]:
            _refuse(where)
        if kind == 'int':
            if value != int(value):
                _refuse(where)
            value = int(value)
    elif kind == 'time':
        if not isinstance(value, str) or not _TIME.match(value):
            _refuse(where)
    elif kind == 'text':
        if not isinstance(value, str) or len(value) > spec[2]:
            _refuse(where)
        value = value.strip()
    elif kind == 'choice':
        if isinstance(value, bool) or value not in spec[2]:
            _refuse(where)
    elif kind == 'entity':
        if value != '' and not _entity(value, spec[2]):
            _refuse(where)
    elif kind in ('entities', 'warnings'):
        most = spec[3] if kind == 'entities' else MAX_LIST
        fits = (lambda v: _entity(v, spec[2])) if kind == 'entities' else (lambda v: isinstance(v, str) and WARNINGS.match(v))
        if not isinstance(value, list) or len(value) > most or not all(fits(v) for v in value):
            _refuse(where)
        value = list(dict.fromkeys(value))
    return value


def _words(value, where, most=MAX_LIST):
    if value in (None, ''):
        return []
    if not isinstance(value, list) or len(value) > most or not all(isinstance(w, str) and len(w) <= 60 for w in value):
        _refuse(where)
    return list(dict.fromkeys(w.strip() for w in value if w.strip()))


def _person(value):
    if not isinstance(value, dict) or not isinstance(value.get('name'), str) or not value['name'].strip() or len(value['name']) > 30:
        _refuse('people')
    watch, home = value.get('watch') or '', value.get('person') or ''
    if watch and not _entity(watch, ('sensor', 'device_tracker', 'binary_sensor')):
        _refuse('people.watch')
    if home and not _entity(home, ('person', 'device_tracker')):
        _refuse('people.person')
    for name in ('weight', 'goal'):
        if value.get(name) and not _entity(value[name], ('sensor', 'input_number')):
            _refuse(f'people.{name}')
    if not isinstance(value.get('radio', False), bool):
        _refuse('people.radio')
    shifts = []
    given = value.get('shifts') or []
    if not isinstance(given, list) or len(given) > MAX_SHIFTS:
        _refuse('people.shifts')
    for shift in given:
        # An all-day entry („early shift“) with the time to leave in a helper of Home Assistant.
        if (not isinstance(shift, dict) or not isinstance(shift.get('word'), str) or not shift['word'].strip() or len(shift['word']) > 40
                or not _entity(shift.get('leave'), ('input_datetime',))
                or (shift.get('start') and not _entity(shift['start'], ('input_datetime',)))):
            _refuse('people.shifts')
        shifts.append({'word': shift['word'].strip(), 'leave': shift['leave'], 'start': shift.get('start') or ''})
    return {'name': value['name'].strip(), 'watch': watch, 'person': home, 'words': _words(value.get('words'), 'people.words'),
            'radio': value.get('radio', False), 'shifts': shifts, 'weight': value.get('weight') or '', 'goal': value.get('goal') or ''}


def clean(value):
    """functions.moments as kept, every setting written out; None when it is off. ValueError names what does not fit."""
    if value in (None, {}) or (isinstance(value, dict) and value.get('on') is False and len(value) == 1):
        return None
    if not isinstance(value, dict) or set(value) - {'on', 'people', 'rooms', 'dwell', 'by', 'motion', 'light', 'calendars', 'weather', *SETTINGS}:
        _refuse('settings')
    people = value.get('people') or []
    if not isinstance(people, list) or len(people) > MAX_PEOPLE:
        _refuse('people')
    by = value.get('by', ['watch'])
    if not isinstance(by, list) or any(b not in BY for b in by):
        _refuse('by')
    out = {'on': _setting('on', ('bool', True), value.get('on')), 'people': [_person(p) for p in people],
           'rooms': _words(value.get('rooms'), 'rooms', 4), 'dwell': _setting('dwell', ('int', 20, 0, 300), value.get('dwell')),
           'by': [b for b in BY if b in by],
           'motion': _setting('motion', ('entity', '', ('binary_sensor',)), value.get('motion')),
           'light': _setting('light', ('entity', '', ('light', 'switch')), value.get('light')),
           'calendars': _setting('calendars', ('entities', [], ('calendar',), 4), value.get('calendars')),
           'weather': _setting('weather', ('entity', '', ('weather',)), value.get('weather'))}
    if len({p['name'].casefold() for p in out['people']}) != len(out['people']):
        _refuse('people')
    for part, specs in SETTINGS.items():
        given = value.get(part) or {}
        if not isinstance(given, dict) or set(given) - set(specs):
            _refuse(part)
        out[part] = {name: _setting(f'{part}.{name}', spec, given.get(name)) for name, spec in specs.items()}
    for part in ('morning', 'music'):
        if out[part]['from'] >= out[part]['to']:
            _refuse(f'{part}.to')
    if out['leave']['soon'] > out['leave']['ahead']:
        _refuse('leave.soon')
    return out


def chosen(functions):
    """A device's settings as they are used: whole, also when they were kept before a setting was added; None when off."""
    try:
        choice = clean((functions or {}).get('moments'))
    except ValueError as error:
        LOG.warning('Moments: the kept settings do not fit (%s)', error)
        return None
    return choice if choice and choice['on'] else None


def watched(choice):
    """The entities that say something at once: the sync loop and the loop here wake when one changes."""
    if not choice:
        return set()
    out = {p[k] for p in choice['people'] for k in ('watch', 'person', 'weight', 'goal')} | {choice['motion'], choice['light'], choice['weather']}
    out |= {choice['air']['humidity'], choice['air']['remaining'], choice['hints']['car_soc'], choice['music']['player']}
    out |= {choice['hints']['power_use'], *choice['hints']['power_devices']} if choice['hints']['power'] else set()
    out |= set(choice['hints']['windows']) | set(choice['hints']['warnings'])
    out |= {s[k] for p in choice['people'] for s in p['shifts'] for k in ('leave', 'start')}
    return out - {''}


# ----- reading Home Assistant -----

def _state(states, entity):
    value = (states.get(entity) or {}).get('state') if entity else None
    return None if value in MISSING else value


def _number(states, entity):
    try:
        return float(_state(states, entity))
    except (TypeError, ValueError):
        return None


def _changed(states, entity):
    try:
        return datetime.fromisoformat(str((states.get(entity) or {}).get('last_changed')).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def _name(states, entity):
    return str(((states.get(entity) or {}).get('attributes') or {}).get('friendly_name') or entity)


def _clock(states, entity, day):
    """The time an input_datetime holds, on that day."""
    found = re.search(r'(\d{2}):(\d{2})(?::\d{2})?$', _state(states, entity) or '')
    return day.replace(hour=int(found.group(1)), minute=int(found.group(2)), second=0, microsecond=0) if found else None


def night_of(manager, screen):
    """Whether the device is in its night: its own switch „Night mode“ says so. False while it is not known."""
    import kachel_device
    states = getattr(manager.ha, 'states', {}) or {}
    ids = kachel_device.devices_of(manager, screen)
    for item in getattr(manager.ha, 'registry', None) or ():
        if (isinstance(item, dict) and item.get('device_id') in ids and str(item.get('entity_id', '')).startswith('switch.')
                and item.get('original_name') == 'Night mode'):
            return _state(states, item['entity_id']) == 'on'
    return False


# ----- who is there -----

class Presence:
    """Who is in the room, from one look to the next."""

    def __init__(self):
        self.people = {}      # name: {'since': when they came, 'seen': last look they were there}
        self.other = None     # since when somebody without a name is there
        self.moving = False   # the motion sensor sees somebody now
        self.moved = None     # when it last did
        self.blind = True     # there is no motion sensor, or it says nothing
        self.unnamed = None   # since when somebody is there, without a break
        self.stays = {}       # name: [[from, to, still there], …] their watch was in the room, the last times

    def stay(self, name, here, changed, now):
        """Notes how long the watch `name` has been in the room; `changed` is since when it is where it is now."""
        stays = self.stays.setdefault(name, [])
        if here:
            start = min(changed, now)
            if stays and stays[-1][2]:
                stays[-1][1] = now
            else:
                stays.append([start, now, True])
        elif stays and stays[-1][2]:
            # It left between two looks.
            stays[-1][1:] = [max(stays[-1][1], min(changed, now)), False]
        self.stays[name] = [s for s in stays if s[1] > now - 2 * max(SURE_WITHIN, GONE)]

    def sure(self, choice, now):
        """Who is certainly there. A watch in the next room may be taken for one in this for half a minute, which must not
        use up the day's greeting nor start the radio in an empty room."""
        if not self.blind and (self.moved is None or now - self.moved > SURE_WITHIN):
            return []
        need = max(SURE, choice['dwell'])
        begin = now - max(SURE_WITHIN, need)
        return [n for n in self.who(choice) if sum(max(0, to - max(at, begin)) for at, to, _ in self.stays.get(n, ())) >= need]

    def look(self, choice, states, now):
        rooms = {r.casefold() for r in choice['rooms']}
        names = {p['name'] for p in choice['people']}
        for gone in set(self.people) - names:
            del self.people[gone]
        for gone in set(self.stays) - names:
            del self.stays[gone]
        for person in choice['people']:
            state = _state(states, person['watch']) if 'watch' in choice['by'] else None
            here = state is not None and (state in ('on', 'home') or state.strip().casefold() in rooms)
            known = self.people.get(person['name'])
            since = _changed(states, person['watch']) or now
            self.stay(person['name'], here, since, now)
            if here:
                if known:
                    known['seen'] = now
                elif now - since >= choice['dwell']:
                    self.people[person['name']] = {'since': now, 'seen': now}
            elif known and now - known['seen'] >= GONE:
                del self.people[person['name']]
        sensor = _state(states, choice['motion']) if 'motion' in choice['by'] else None
        self.blind = sensor is None
        started = sensor == 'on' and not self.moving
        self.moving = sensor == 'on'
        if self.moving:
            self.moved = now
        lit = 'light' in choice['by'] and _state(states, choice['light']) == 'on'
        if started or lit and self.other is None:
            self.other = now       # moving again is as good as coming in: the night's light comes back
        elif not lit and not (sensor and self.moved is not None and now - self.moved < MOTION_HOLD):
            self.other = None
        self.unnamed = (self.unnamed or now) if self.other is not None else None

    def who(self, choice):
        return [p['name'] for p in choice['people'] if p['name'] in self.people]

    @property
    def here(self):
        return bool(self.people) or self.other is not None

    @property
    def since(self):
        """When the last to come came."""
        times = [p['since'] for p in self.people.values()] + ([self.other] if self.other else [])
        return max(times) if times else None


# ----- appointments -----

def _when(value, tz):
    text = value.get('dateTime') or value.get('date') if isinstance(value, dict) else value
    text = str(text or '')
    all_day = len(text) == 10
    at = datetime.fromisoformat(text.replace('Z', '+00:00'))
    return (at.astimezone(tz) if at.tzinfo else at.replace(tzinfo=tz)), all_day


def owners(choice, title):
    """The people an appointment is for: those it names, by name or by one of their words; nobody named is everybody's."""
    low = title.casefold()
    found = [p['name'] for p in choice['people']
             if any(re.search(rf'(?<!\w){re.escape(w.casefold())}(?!\w)', low)
                    for w in [p['name'], *p['words'], *(s['word'] for s in p['shifts'])])]
    return found or [p['name'] for p in choice['people']]


def appointments(choice, events, states, now, tz):
    """The day's appointments still to come: [{key, title, start, end, who, place, leave?}], the soonest first. An all-day
    entry counts only as somebody's shift with its time to leave."""
    out = []
    today = datetime.fromtimestamp(now, tz)
    for event in events:
        try:
            start, all_day = _when(event.get('start'), tz)
            end, _ = _when(event.get('end') or event.get('start'), tz)
        except (AttributeError, TypeError, ValueError):
            continue
        title = str(event.get('summary') or '').strip()
        if not title:
            continue
        who, leave, duty = owners(choice, title), None, False
        for person in choice['people']:
            shift = next((s for s in person['shifts'] if re.search(rf'(?<!\w){re.escape(s["word"].casefold())}(?!\w)', title.casefold())), None)
            if shift is None or not (start.date() <= today.date() and (end.date() > today.date() or not all_day)):
                continue
            leave = _clock(states, shift['leave'], today)
            begin = _clock(states, shift['start'], today) if shift['start'] else None
            if all_day:
                if leave is None:
                    continue
                start, end, all_day = begin or leave, (begin or leave) + timedelta(hours=1), False
            who, duty = [person['name']], True
            break
        if all_day or start.date() != today.date() or end.timestamp() <= now:
            continue
        out.append({'key': f'{start.isoformat()}|{title}', 'title': title, 'start': start.timestamp(), 'end': end.timestamp(),
                    'who': who, 'place': str(event.get('location') or '').replace('\n', ', ').strip(),
                    'leave': leave.timestamp() if leave else None, 'minutes': 0, 'shift': duty})
    return sorted(out, key=lambda a: a['start'])


def next_up(choice, events, states, now, tz):
    """The next appointment within NEXT_DAYS, or None: {title, start, end, all_day}. One that runs counts until its end, one
    from an earlier day does not. An all-day entry comes after the day's others; a shift has the time its helper says."""
    midnight = datetime.fromtimestamp(now, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    found = []
    for event in events:
        try:
            start, all_day = _when(event.get('start'), tz)
            end, _ = _when(event.get('end') or event.get('start'), tz)
        except (AttributeError, TypeError, ValueError):
            continue
        title = str(event.get('summary') or '').strip()
        if not title or start < midnight or start.timestamp() > now + NEXT_DAYS * 86400:
            continue
        if all_day:
            end = max(end, start + timedelta(days=1))
            shift = next((s for p in choice['people'] for s in p['shifts']
                          if re.search(rf'(?<!\w){re.escape(s["word"].casefold())}(?!\w)', title.casefold())), None)
            begin = shift and (_clock(states, shift['start'], start) or _clock(states, shift['leave'], start))
            if begin:
                start, end, all_day = begin, begin + timedelta(hours=1), False
        if end.timestamp() <= now:
            continue
        found.append((start.date(), all_day, start.timestamp(), title, end.timestamp()))
    if not found:
        return None
    _, all_day, start, title, end = min(found)
    return {'title': title[:60], 'start': int(start), 'end': int(end), 'all_day': all_day}


def leave_at(appointment, minutes, buffer):
    """When to leave: the start less the way and the buffer, down to five minutes."""
    at = appointment['start'] - (minutes + buffer) * 60
    return at - at % 300


def at_home(choice, appointment, states):
    """Whether one of the people it is for is at home; also when nobody's whereabouts are known."""
    known = [_state(states, p['person']) for p in choice['people'] if p['name'] in appointment['who'] and p['person']]
    known = [k for k in known if k is not None]
    return not known or 'home' in known


def leaving(choice, found, states, now):
    """The appointment to leave for soonest, from `ahead` minutes before until LEAVE_AFTER after; None for none."""
    settings = choice['leave']
    if not settings['on']:
        return None
    due = [a for a in found if a['leave'] is not None and a['leave'] - settings['ahead'] * 60 <= now < a['leave'] + LEAVE_AFTER * 60
           and at_home(choice, a, states)]
    if not due:
        return None
    a = min(due, key=lambda a: a['leave'])
    return {'key': a['key'][:80], 'title': a['title'][:60], 'who': _joined(choice, a['who']), 'start': int(a['start']), 'end': int(a['end']),
            'leave': int(a['leave']), 'minutes': a['minutes'], 'place': a['place'][:90], 'soon': settings['soon'],
            'bar': settings['bar'], 'gong': settings['gong'], 'until': int(a['leave'] + LEAVE_AFTER * 60)}


def _joined(choice, who):
    return '' if len(who) == len(choice['people']) and len(who) > 1 else ' & '.join(who)[:40]


# ----- hints -----

def hour_of(slot, tz):
    try:
        return _when(slot.get('datetime'), tz)[0]
    except (AttributeError, TypeError, ValueError):
        return None


def rain(hourly, now, tz):
    """{'at': hour} of the day's first rain still to come, {'now': True} while it rains, {} for a dry rest of the day."""
    today = datetime.fromtimestamp(now, tz)
    for slot in hourly or ():
        at = hour_of(slot, tz)
        if at is None or at.date() != today.date() or at.timestamp() + 3600 <= now:
            continue
        wet = (slot.get('precipitation') or 0) >= 0.1 or slot.get('condition') in ('rainy', 'pouring', 'lightning-rainy', 'snowy-rainy')
        if wet:
            return {'now': True} if at.timestamp() <= now else {'at': at.hour}
    return {}


def severity(states, entity):
    """(how bad 0–4, its headline) of a NINA slot or the DWD's level."""
    state = states.get(entity) or {}
    attrs = state.get('attributes') or {}
    if entity.startswith('binary_sensor.'):
        if state.get('state') != 'on':
            return 0, ''
        level = {'extreme': 4, 'severe': 3, 'moderate': 2}.get(str(attrs.get('severity') or '').casefold(), 1)
        return level, str(attrs.get('headline') or '')
    level = _number(states, entity) or 0
    return (int(level) if level > 0 else 0), str(attrs.get('warning_1_headline') or attrs.get('warning_1_name') or '')


def hints(choice, states, feeds, now, tz):
    """(what the overview says, what is said outside it too): [{key, kind, text}]. The texts are German or English on the
    device's side only for the fixed words: `kind` and the facts go out, never a sentence."""
    settings = choice['hints']
    if not settings['on']:
        return [], []
    out, notes = [], []
    today = datetime.fromtimestamp(now, tz).date()
    if settings['warning']:
        worst = max(((*severity(states, e), e) for e in settings['warnings']), default=(0, '', ''))
        if worst[0]:
            hint = {'key': f'warning:{worst[1]}'[:60], 'kind': 'warning', 'text': worst[1][:70]}
            out.append(hint)
            if worst[0] >= 3:
                notes.append(hint)
    if settings['window']:
        outside = ((states.get(choice['weather']) or {}).get('attributes') or {}).get('temperature')
        for entity in settings['windows']:
            since = _changed(states, entity)
            if (_state(states, entity) == 'on' and since is not None and now - since >= settings['window_minutes'] * 60
                    and isinstance(outside, (int, float)) and outside < settings['window_below']):
                hint = {'key': f'window:{entity}:{int(since)}'[:80], 'kind': 'window', 'text': _name(states, entity)[:40], 'value': round(outside)}
                out.append(hint)
                notes.append(hint)
    if settings['bins']:
        for event in feeds.get('waste') or ():
            try:
                day = _when(event.get('start'), tz)[0].date()
            except (AttributeError, TypeError, ValueError):
                continue
            away = (day - today).days
            if away in (0, 1):
                out.append({'key': f'bins:{day}', 'kind': 'bins', 'text': str(event.get('summary') or '')[:40], 'value': away})
    if settings['birthday']:
        for event in feeds.get('birthdays') or ():
            try:
                if _when(event.get('start'), tz)[0].date() == today:
                    out.append({'key': f'birthday:{event.get("summary")}'[:60], 'kind': 'birthday', 'text': str(event.get('summary') or '')[:40]})
            except (AttributeError, TypeError, ValueError):
                continue
    soc = _number(states, settings['car_soc']) if settings['car'] else None
    if soc is not None:
        out.append({'key': 'car', 'kind': 'car', 'text': '', 'value': round(soc)})
    much = feeds.get('night')
    if much:
        out.append({'key': f'power:{today}', 'kind': 'power', 'text': much['who'][:40], 'value': round(much['used'] * 10),
                    'usual': round(much['usual'] * 10)})
    return out[:6], notes[:2]


# ----- the night's power -----

def per_night(hours, tz):
    """{day: kWh used in NIGHT} of the hours [(stamp, kWh)]; only nights with every hour."""
    nights = {}
    for stamp, used in hours or ():
        at = datetime.fromtimestamp(stamp, tz)
        if NIGHT[0] <= at.hour < NIGHT[1]:
            nights.setdefault(at.date(), {})[at.hour] = used
    return {day: sum(used.values()) for day, used in nights.items() if len(used) == NIGHT[1] - NIGHT[0]}


def usual_night(nights, today):
    before = sorted(used for day, used in nights.items() if 0 < (today - day).days <= NIGHT_DAYS)
    if len(before) < NIGHT_LEAST:
        return None
    half = len(before) // 2
    return before[half] if len(before) % 2 else (before[half - 1] + before[half]) / 2


def much_power(whole, devices, above, today):
    """{used, usual, who} when the night just over used much more than nights do, else None. `whole` and each of `devices`
    {name: …} are per_night(); `who` is the device that explains at least half of it, or ''."""
    used, usual = whole.get(today), usual_night(whole, today)
    if used is None or usual is None or used - usual < above or used < usual * NIGHT_MORE:
        return None
    more = {name: nights[today] - (usual_night(nights, today) or 0) for name, nights in devices.items() if today in nights}
    who = max(more, key=more.get, default='')
    return {'used': used, 'usual': usual, 'who': who if who and more[who] >= (used - usual) / 2 else ''}


async def night_power(manager, choice, states, now, tz):
    """What much_power says of last night, from Home Assistant's hourly statistics (they are kept for good). A sensor counts
    kWh (or Wh) or says watts; one of another unit is left out."""
    settings = choice['hints']
    midnight = datetime.fromtimestamp(now, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    entities = [settings['power_use'], *(e for e in settings['power_devices'] if e != settings['power_use'])]
    found = await manager.ha.request('recorder/statistics_during_period', start_time=(midnight - timedelta(days=NIGHT_DAYS)).isoformat(),
                                     statistic_ids=entities, period='hour', types=['change', 'mean'], units={'energy': 'kWh', 'power': 'W'})

    def nights(entity):
        unit, hours = str(((states.get(entity) or {}).get('attributes') or {}).get('unit_of_measurement') or ''), []
        for row in (found or {}).get(entity) or ():
            at = row.get('start')
            used = row.get('mean') / 1000 if unit in ('W', 'kW', 'MW') and isinstance(row.get('mean'), (int, float)) else row.get('change') if unit.endswith('Wh') else None
            if isinstance(at, (int, float)) and isinstance(used, (int, float)) and used >= 0:
                hours.append((at / 1000 if at > 1e11 else at, used))
        return per_night(hours, tz)

    return much_power(nights(entities[0]), {_name(states, e): nights(e) for e in entities[1:]}, settings['power_above'], midnight.date())


# ----- the room's air -----

class Air:
    """How damp the room is against what is normal for it: the middle of the last day's readings."""

    def __init__(self, normal=None):
        self.samples, self.normal = [], normal
        self.wet_since, self.until, self.ended = None, 0, 0
        self.runs = 0                                 # of this damp spell, whoever started them
        self.key, self.total, self.asked = '', 0, 0   # of the run: what its card is known by, its length, when started here

    def run(self, seconds, now):
        self.key, self.total, self.until = str(int(self.wet_since or now)), int(seconds), now + seconds
        self.runs += 1

    def due(self, now):
        """Whether a run may start by itself: the spell's first at once, each further one once the last has had AIR_AGAIN to work."""
        if self.wet_since is None or self.runs >= AIR_RUNS:
            return False
        return now >= self.until if not self.runs else now >= max(self.until, self.ended) + AIR_AGAIN

    def follow(self, left, now):
        """`left`: the minutes the ventilation itself says it still runs, None when it does not say. It then counts and not
        the time set here, wherever the run was started."""
        if left is None or now - self.asked < AIR_ASKED:   # just started here: what it says is still from before
            return
        if left <= 0:
            if self.until:
                if self.until - now > AIR_DRIFT:           # stopped by hand: no more by itself for this spell
                    self.runs = AIR_RUNS
                self.until, self.ended = 0, min(self.until, now)
        elif abs(self.until - (now + left * 60)) > AIR_DRIFT:   # whole minutes, read late: only what is far off
            if now < self.until:
                self.until = now + left * 60
            else:
                self.run(left * 60, now)

    def look(self, settings, value, now):
        if value is None:
            return
        if not self.samples or now - self.samples[-1][0] >= 60:
            self.samples = [s for s in self.samples if now - s[0] < 86400] + [(now, value)]
            if len(self.samples) >= HUMID_MIN:
                values = sorted(v for _, v in self.samples)
                fresh = values[len(values) // 2]
                # A day not yet whole may be mostly the shower's: what was normal before holds until there are six hours.
                if self.normal is None or len(self.samples) >= 360:
                    self.normal = fresh
        if self.normal is None:
            return
        # A sensor that reports every half an hour may miss the top of a shower, and an aired room starts from far below: a
        # rise as large within HUMID_JUMP counts as well, once it is half of it above normal.
        low = min((v for t, v in self.samples if now - t <= HUMID_JUMP), default=value)
        damp = value >= self.normal + settings['rise'] or (value >= low + settings['rise'] and value >= self.normal + settings['rise'] / 2)
        if self.wet_since is None and damp:
            self.wet_since, self.runs = now, 0
        elif self.wet_since is not None and value <= self.normal + max(2, settings['rise'] * 0.3):
            self.wet_since = None

    def view(self, settings, value, now):
        """What the device shows, or None: the room damp, or the ventilation's run."""
        if not settings['on'] or value is None or self.normal is None:
            return None
        running = now < self.until
        if self.wet_since is None and not running:
            return None
        return {'key': self.key if running else str(int(self.wet_since)), 'state': 'running' if running else 'wet', 'value': round(value),
                'normal': round(self.normal), 'can': bool(settings['button']), 'total': self.total if running else settings['minutes'] * 60,
                **({'until': int(self.until)} if running else {})}


# ----- one device -----

class Device:
    def __init__(self, kept):
        self.presence = Presence()
        self.air = Air(kept.get('normal'))
        self.done = dict(kept.get('done') or {})   # {"morning:<name>"|"music": "YYYY-MM-DD"}
        self.overview = None                       # {'id', 'at', 'until', 'who'}
        self.music = None                          # {'task', 'since', 'played', 'before'}
        self.empty_since = None
        self.early, self.held = [], 0              # who is up for an early shift, and until when the others are let sleep
        self.told = None                           # (session, body, when)

    def kept(self):
        return {'done': self.done, **({'normal': self.air.normal} if self.air.normal is not None else {})}


def _within(settings, now, tz):
    clock = datetime.fromtimestamp(now, tz).strftime('%H:%M')
    return settings['from'] <= clock < settings['to']


class Moments:
    """Every device's moments: what was shown today, kept in FILE, and what was read for them."""

    def __init__(self, folder):
        self.path = Path(folder) / FILE
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            data = {}
        self.file = data if isinstance(data, dict) else {}
        self.devices, self.feeds, self.saved = {}, {}, json.dumps(self.file, sort_keys=True)

    def device(self, inbox):
        if inbox not in self.devices:
            kept = self.file.get(inbox)
            self.devices[inbox] = Device(kept if isinstance(kept, dict) else {})
        return self.devices[inbox]

    def save(self):
        self.file.update({inbox: device.kept() for inbox, device in self.devices.items()})
        # Only a day's mark or a normal level that moved a whole point is worth a write.
        body = json.dumps({k: {**v, **({'normal': round(v['normal'])} if v.get('normal') is not None else {})} for k, v in self.file.items()}, sort_keys=True)
        if body != self.saved:
            self.saved = body
            atomic.write_text(self.path, body)

    async def feed(self, key, seconds, fetch):
        """What `fetch` read within the last `seconds`; what there was before while it fails."""
        at, value = self.feeds.get(key, (None, None))
        if at is not None and time.monotonic() - at < seconds:
            return value
        try:
            value = await fetch()
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - Home Assistant away: the next turn after `seconds`
            LOG.info('Moments: %s could not be read (%s)', key[0], type(error).__name__)
        self.feeds[key] = (time.monotonic(), value)
        return value


async def read(manager, keeper, inbox, choice, now, tz):
    """The calendars and the forecast: {events, waste, birthdays, daily, hourly}."""
    midnight = datetime.fromtimestamp(now, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    day = midnight.date().isoformat()

    async def calendars(entities, days):
        found = await manager.ha.events(entities, midnight, midnight + timedelta(days=days))
        return [e for entity in entities for e in found.get(entity) or () if isinstance(e, dict)]

    async def forecast(kind):
        answer = await manager.ha.call_answer('weather', 'get_forecasts', {'entity_id': choice['weather'], 'type': kind})
        return ((answer or {}).get(choice['weather']) or {}).get('forecast') or []

    out = {}
    if choice['calendars']:
        out['events'] = await keeper.feed(('events', day, *choice['calendars']), EVENT_SECONDS, lambda: calendars(choice['calendars'], NEXT_DAYS + 1))
    for name, on in (('waste', 'bins'), ('birthdays', 'birthday')):
        entity = choice['hints'][name]
        if entity and choice['hints']['on'] and choice['hints'][on]:
            out[name] = await keeper.feed((name, day, entity), EVENT_SECONDS, lambda entity=entity: calendars([entity], 2))
    settings = choice['hints']
    if settings['on'] and settings['power'] and settings['power_use'] and datetime.fromtimestamp(now, tz).hour >= NIGHT[1]:
        # The night's hours are in the statistics a few minutes after the last of them.
        out['night'] = await keeper.feed(('night', day, settings['power_use'], settings['power_above'], *settings['power_devices']), NIGHT_SECONDS,
                                         lambda: night_power(manager, choice, getattr(manager.ha, 'states', {}) or {}, now, tz))
    if choice['weather']:
        for kind in ('daily', 'hourly'):
            out[kind] = await keeper.feed(('forecast', choice['weather'], kind), FORECAST_SECONDS, lambda kind=kind: forecast(kind))
    return out


def last_time(hours, value, now, tz):
    """What the scales said the last time before the day `value` was weighed, from the sensor's hours [(stamp, lowest, highest)],
    the oldest first. An hour of one reading says it exactly; in one of several somebody weighed. Other readings of the same day
    do not count: who steps on twice wants to know about the day before. None without an earlier one."""
    at = len(hours)
    while at and hours[at - 1][1] == hours[at - 1][2] and abs(hours[at - 1][1] - value) < 0.005:
        at -= 1
    weighed = now  # not among the hours yet
    if at < len(hours):
        weighed = hours[at - 1 if at and hours[at - 1][1] != hours[at - 1][2] else at][0]
    day = datetime.fromtimestamp(weighed, tz).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return next((low for stamp, low, high in reversed(hours[:at]) if low == high and stamp < day), None)


def weighed(choice, who, states):
    """The first of those there who has a sensor for their weight, or None."""
    if not choice['weight']['on']:
        return None
    return next((p for p in choice['people'] if p['name'] in who and p['weight'] and _number(states, p['weight'])), None)


async def weight_hours(manager, keeper, entity, now, tz):
    """The sensor's hours of the last WEIGHT_DAYS days: [(stamp, lowest, highest)], the oldest first."""
    start = datetime.fromtimestamp(now, tz).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=WEIGHT_DAYS)

    async def hours():
        # The hours are kept for good, unlike the readings themselves, which the recorder forgets after ten days.
        found = await manager.ha.request('recorder/statistics_during_period', start_time=start.isoformat(), statistic_ids=[entity],
                                         period='hour', types=['min', 'max'])
        out = []
        for row in (found or {}).get(entity) or ():
            at, low, high = row.get('start'), row.get('min'), row.get('max')
            if all(isinstance(n, (int, float)) for n in (at, low, high)):
                out.append((at / 1000 if at > 1e11 else at, low, high))
        return sorted(out)

    return await keeper.feed(('weight', entity, start.date().isoformat()), WEIGHT_SECONDS, hours) or []


def _unit(states, entity):
    return str(((states.get(entity) or {}).get('attributes') or {}).get('unit_of_measurement') or 'kg')[:4]


async def weight_view(manager, keeper, choice, who, states, now, tz):
    """The weight of the first of those there who has a sensor for it, and what it changed by since the last time; None without one."""
    person = weighed(choice, who, states)
    if person is None:
        return None
    entity, value, goal = person['weight'], _number(states, person['weight']), _number(states, person['goal'])
    out = {'name': person['name'], 'value': round(value, 1), 'unit': _unit(states, entity)}
    if choice['weight']['curve']:
        out['curve'] = True  # a tap may ask for it
    before = last_time(await weight_hours(manager, keeper, entity, now, tz), value, now, tz)
    if before is None:
        return out
    change = value - before
    out['change'] = round(change, 1)
    out['way'] = 'flat' if abs(out['change']) < WEIGHT_FLAT else 'up' if change > 0 else 'down'
    if goal and out['way'] != 'flat':
        out['good'] = abs(value - goal) < abs(before - goal)
    return out


def curve(hours, value, now, tz):
    """[[days ago, weight]] of the weighings of the last CURVE_DAYS days, the oldest first, each day's last. The sensor says
    its last weight every hour, so only a new one is a weighing; an hour of several says somebody weighed, and the next one
    what came of it. `value`, when the hours do not have it yet, was weighed just now."""
    today, days, last, stepped = datetime.fromtimestamp(now, tz).date(), {}, None, None
    for stamp, low, high in hours:
        day = datetime.fromtimestamp(stamp, tz).date()
        if low != high:
            stepped = day
            continue
        if stepped or last is None or abs(low - last) >= 0.005:
            days[(today - (stepped or day)).days] = round(low, 1)
        last, stepped = low, None
    if stepped or last is None or abs(value - last) >= 0.005:
        days[(today - (stepped or today)).days] = round(value, 1)
    return [[ago, days[ago]] for ago in sorted(days, reverse=True) if 0 <= ago < CURVE_DAYS]


async def weight_curve(manager, keeper, inbox, choice, now):
    """The answer to the device's `weight`: the curve of whoever's weight it shows, and of nobody else. Kept nowhere."""
    states, tz = getattr(manager.ha, 'states', {}) or {}, getattr(manager.ha, 'time_zone', None) or timezone.utc
    person = weighed(choice, keeper.device(inbox).presence.who(choice), states)
    if person is None or not choice['weight']['curve']:
        raise ValueError('off')
    value, goal = _number(states, person['weight']), _number(states, person['goal'])
    return {'name': person['name'], 'unit': _unit(states, person['weight']), 'days': CURVE_DAYS,
            'points': curve(await weight_hours(manager, keeper, person['weight'], now, tz), value, now, tz),
            **({'goal': round(goal, 1)} if goal else {})}


async def with_ways(manager, keeper, inbox, choice, found, now):
    """The appointments with their time to leave, the way looked up for those near (kachel_check.travel, kept there)."""
    import kachel_check
    for a in found:
        if a['leave'] is not None or not a['place'] or a['start'] - now > TRAVEL_AHEAD or a['start'] < now - 3600:
            continue
        # One that finds no way is not asked for again at every look.
        way = await keeper.feed(('way', a['place']), TRAVEL_SECONDS, lambda place=a['place'][:200]: kachel_check.travel(
            manager, inbox, manager.screen(inbox), {'to': place})) or {}
        if isinstance(way.get('minutes'), int) and way['minutes'] > 0:
            a['minutes'] = way['minutes']
            a['leave'] = leave_at(a, way['minutes'], choice['leave']['buffer'])
    return found


def weather_view(choice, states, feeds, now, tz):
    state = states.get(choice['weather']) or {}
    attrs = state.get('attributes') or {}
    if _state(states, choice['weather']) is None:
        return None
    today = datetime.fromtimestamp(now, tz).date()
    day = next((d for d in feeds.get('daily') or () if (at := hour_of(d, tz)) is not None and at.date() == today), {})
    out = {'condition': state['state'], 'temp': attrs.get('temperature'), 'high': day.get('temperature'), 'low': day.get('templow')}
    if choice['hints']['on'] and choice['hints']['rain'] and feeds.get('hourly'):
        out['rain'] = rain(feeds['hourly'], now, tz)
    return {k: v for k, v in out.items() if v is not None}


def rows(choice, found, who, now):
    """A line for each person: their next appointment."""
    out = []
    for name in who:
        a = next((a for a in found if name in a['who'] and a['end'] > now), None)
        out.append({'name': name, 'at': [p['name'] for p in choice['people']].index(name),
                    **({'start': int(a['start']), 'title': a['title'][:50], **({'leave': int(a['leave'])} if a['leave'] else {})} if a else {})})
    return out


def greeted(device, choice):
    """Who the overview greets by name: those it is for who were recognized while it was up, never somebody only guessed."""
    view = device.overview
    there = set(device.presence.who(choice)) | set(view.get('greet') or ())
    view['greet'] = [n for n in view['who'] if n in there]
    return view['greet']


def early_shift(device, choice, found, now, tz, night):
    """Who is there and up for an early shift. It begins only in the night or before the overview's hours. The device lifts
    its night for it and then says it has none, so what began stays until they have gone or the shift's time is over."""
    who = []
    if choice['morning']['on'] and choice['morning']['early']:
        there = set(device.presence.who(choice))
        who = [n for a in found if a['shift'] and a['leave'] is not None
               and datetime.fromtimestamp(a['leave'], tz).hour < EARLY_HOUR
               and a['leave'] - EARLY_BEFORE * 60 <= now < a['leave'] + LEAVE_AFTER * 60
               for n in a['who'] if n in there]
        before = datetime.fromtimestamp(now, tz).strftime('%H:%M') < choice['morning']['from']
        if not (night or device.early or before):
            who = []
    device.early = who
    if who:
        device.held = now + EARLY_HOLD
    return who


def overview_due(device, choice, now, tz, night):
    """Whose overview is due: those who came and have not had today's; everybody's once when it is not known who came."""
    settings = choice['morning']
    if not settings['on'] or night or not _within(settings, now, tz) or not device.presence.here:
        return []
    day = datetime.fromtimestamp(now, tz).date().isoformat()
    if device.presence.who(choice):
        return [n for n in device.presence.sure(choice, now) if device.done.get(f'morning:{n}') != day]
    if 'watch' in choice['by'] and not device.presence.blind and any(p['watch'] for p in choice['people']):
        # Somebody moves: their watch says who, a little later. Only one who stays without a name gets everybody's.
        presence = device.presence
        if now - presence.unnamed < NAME_WAIT or now - (presence.moved or 0) > MOTION_HOLD / 4:
            return []
    everybody = [p['name'] for p in choice['people']]
    return everybody if all(device.done.get(f'morning:{n}') != day for n in everybody) and device.done.get('morning') != day else []


def music_due(device, choice, now, tz, night):
    settings = choice['music']
    day = datetime.fromtimestamp(now, tz).date().isoformat()
    radio = {p['name'] for p in choice['people'] if p['radio']}
    return bool(settings['on'] and settings['player'] and settings['station'] and not night and _within(settings, now, tz)
                and device.done.get('music') != day and radio & set(device.presence.sure(choice, now)))


async def look(manager, keeper, inbox, choice, now, night):
    """One look at a device's room: what it is told, and what starts by itself."""
    device = keeper.device(inbox)
    states = getattr(manager.ha, 'states', {}) or {}
    tz = getattr(manager.ha, 'time_zone', None) or timezone.utc
    day = datetime.fromtimestamp(now, tz).date().isoformat()
    device.presence.look(choice, states, now)
    here = device.presence.here
    device.empty_since = None if here else (device.empty_since or now)

    feeds = await read(manager, keeper, inbox, choice, now, tz)
    found = await with_ways(manager, keeper, inbox, choice, appointments(choice, feeds.get('events') or (), states, now, tz), now)
    said, notes = hints(choice, states, feeds, now, tz)

    early = early_shift(device, choice, found, now, tz, night)
    asleep = night or now < device.held         # nothing that would wake the others, nor their overview
    if early:
        sure = device.presence.sure(choice, now)
        due = [n for n in early if n in sure and device.done.get(f'morning:{n}') != day]
    else:
        due = overview_due(device, choice, now, tz, asleep)
    night = asleep and not early                # what is only shown
    if due:
        shown = device.overview['who'] if device.overview and now < device.overview['until'] else []
        who = [p['name'] for p in choice['people'] if p['name'] in {*shown, *due}]
        device.overview = {'id': f'{day}:{int(now)}', 'at': int(now), 'until': int(now + choice['morning']['minutes'] * 60), 'who': who}
        known = device.presence.who(choice)
        for name in due:
            # Nobody known: with a motion sensor each still has their own to come, with their name.
            if known or device.presence.blind:
                device.done[f'morning:{name}'] = day
        if not known:
            device.done['morning'] = day
        LOG.info('%s: the morning overview comes up', inbox)
    elif not choice['people'] and choice['morning']['on'] and here and not night and _within(choice['morning'], now, tz) and device.done.get('morning') != day:
        device.done['morning'] = day
        device.overview = {'id': f'{day}:{int(now)}', 'at': int(now), 'until': int(now + choice['morning']['minutes'] * 60), 'who': []}

    out = {'on': True, 'here': here, 'who': device.presence.who(choice), 'brush': choice['brush'], 'quiet': choice['quiet']}
    if early:
        out['early'] = True
    coming = next_up(choice, feeds.get('events') or (), states, now, tz)
    if coming:
        out['next'] = coming
    if device.presence.since:
        out['since'] = int(device.presence.since)
    if device.overview and now < device.overview['until'] and choice['morning']['on']:
        out['morning'] = {'id': device.overview['id'], 'at': device.overview['at'], 'until': device.overview['until'],
                          'rows': rows(choice, found, device.overview['who'], now), 'hints': said}
        if choice['morning']['greet'] and (names := greeted(device, choice)):
            out['morning']['greet'] = names
            for name in names:
                device.done[f'morning:{name}'] = day
        weather = weather_view(choice, states, feeds, now, tz)
        if weather:
            out['morning']['weather'] = weather
    going = leaving(choice, found, states, now)
    if going:
        out['leave'] = going
    if notes and not night:
        out['notes'] = notes

    humidity = _number(states, choice['air']['humidity'])
    if choice['air']['on'] and choice['air']['humidity']:
        device.air.look(choice['air'], humidity, now)
        device.air.follow(_number(states, choice['air']['remaining']), now)
        auto = choice['air']['auto'] and choice['air']['button'] and not asleep
        if auto and device.air.due(now):
            await air_start(manager, keeper, inbox, choice, now)
        air = device.air.view(choice['air'], humidity, now)
        # Between two runs by itself nothing is asked: the next one comes anyway.
        between = auto and 0 < device.air.runs < AIR_RUNS and now >= device.air.until
        if air and not night and not between:
            out['air'] = air

    if music_due(device, choice, now, tz, asleep):
        device.done['music'] = day
        if _state(states, choice['music']['player']) == 'playing':
            LOG.info('%s: the radio does not start by itself, something plays', inbox)
        else:
            music_start(manager, device, inbox, choice, now)
    if device.music:
        music_watch(manager, device, inbox, choice, states, now, night)
    if device.music:
        out['music'] = {'on': True, 'name': choice['music']['station'][:40]}
    if out['who'] and not night:
        weight = await weight_view(manager, keeper, choice, out['who'], states, now, tz)
        if weight:
            out['weight'] = weight
    out['set'] = {f'{part}.{name}': choice[part][name] for part, name in offered(choice)}
    keeper.save()
    return out


# ----- what the device can set itself -----

def offered(choice):
    """The settings a device shows as its own (its page „Automatik“, and the night's among the screen's), as (part, name):
    only of what is set up here. Sensors, calendars, people and stations stay here alone."""
    out = []
    if choice['air']['on'] and choice['air']['humidity'] and choice['air']['button']:
        out.append(('air', 'auto'))
    out.append(('morning', 'on'))
    if any(p['watch'] for p in choice['people']):
        out.append(('morning', 'greet'))
    if any(p['weight'] for p in choice['people']):
        out.append(('weight', 'on'))
    if choice['calendars']:
        out.append(('leave', 'on'))
    if choice['brush']['on']:
        out += [('brush', 'minutes'), ('brush', 'tones')]
    if choice['music']['player'] and choice['music']['station']:
        out += [('music', 'on'), ('music', 'empty')]
    return out + [('quiet', 'on'), ('quiet', 'show')]


def set_by_device(manager, inbox, choice, key, value):
    """One of them set at the device: the same setting as here, checked the same way."""
    part, _, name = key.partition('.') if isinstance(key, str) else ('', '', '')
    if (part, name) not in offered(choice):
        raise ValueError('not_set')
    if value is None:
        raise ValueError('value')
    functions = manager.kachel_functions.get(inbox)
    functions['moments'] = clean({**choice, part: {**choice[part], name: value}})
    manager.kachel_functions.put(inbox, functions)
    LOG.info('%s: %s set to %s at the device', inbox, key, value)


# ----- what is done -----

async def air_start(manager, keeper, inbox, choice, now):
    settings, device = choice['air'], keeper.device(inbox)
    if not settings['button']:
        raise ValueError('not_set')
    domain = settings['button'].split('.', 1)[0]
    service = {'button': 'press', 'input_button': 'press'}.get(domain, 'turn_on')
    try:
        await manager.ha.call_service(domain, service, {'entity_id': settings['button']})
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 - the device says it did not start
        device.air.runs = AIR_RUNS                    # not tried again by itself
        LOG.warning('%s: the ventilation did not start (%s)', inbox, error)
        raise ValueError('failed') from None
    device.air.asked = now
    device.air.run(settings['minutes'] * 60, now)
    LOG.info('%s: ventilation started', inbox)


def music_start(manager, device, inbox, choice, now):
    states = getattr(manager.ha, 'states', {}) or {}
    level = ((states.get(choice['music']['player']) or {}).get('attributes') or {}).get('volume_level')
    device.music = {'since': now, 'played': False, 'before': level if isinstance(level, (int, float)) else None}
    device.music['task'] = asyncio.ensure_future(_music(manager, device, inbox, dict(choice['music'])))


async def _music(manager, device, inbox, settings):
    """Starts the station quietly and brings it up; the volume always ends where it belongs."""
    player, mine = settings['player'], device.music
    call = manager.ha.call_service
    target = settings['volume'] / 100 if settings['volume'] else (mine['before'] if mine['before'] else 0.3)
    steps = settings['fade'] // 2
    try:
        if steps:
            await call('media_player', 'volume_set', {'entity_id': player, 'volume_level': round(min(target, 0.03), 2)})
        await call('music_assistant', 'play_media', {'entity_id': player, 'media_id': settings['station'], 'media_type': 'radio'})
        LOG.info('%s: the morning radio starts', inbox)
        for step in range(1, steps):
            await asyncio.sleep(2)
            await call('media_player', 'volume_set', {'entity_id': player, 'volume_level': round(max(0.03, target * step / steps), 2)})
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 - Music Assistant away, no such station
        LOG.warning('%s: the morning radio did not start (%s)', inbox, error)
        if device.music is mine:
            device.music = None
    finally:
        if steps or settings['volume']:
            # Also when it was stopped half way up: never leave the player nearly silent.
            asyncio.ensure_future(_volume(manager, player, target))


async def _volume(manager, player, level):
    try:
        await manager.ha.call_service('media_player', 'volume_set', {'entity_id': player, 'volume_level': round(level, 2)})
    except Exception as error:  # noqa: BLE001
        LOG.warning('Moments: the volume of %s was not put back (%s)', player, error)


def music_watch(manager, device, inbox, choice, states, now, night):
    """Our radio: over when somebody stopped it, stopped when the room has been empty for long."""
    mine, state = device.music, _state(states, choice['music']['player'])
    if state == 'playing':
        mine['played'] = True
    elif mine['played'] or now - mine['since'] > 60:
        LOG.info('%s: the morning radio is over (%s)', inbox, state)
        _drop(device)
        return
    if device.empty_since and now - device.empty_since >= choice['music']['empty'] * 60:
        LOG.info('%s: nobody there, the morning radio stops', inbox)
        _drop(device)
        asyncio.ensure_future(_stop(manager, choice['music']['player']))


def _drop(device):
    task = (device.music or {}).get('task')
    device.music = None
    if task is not None and not task.done():
        task.cancel()


async def _stop(manager, player):
    try:
        await manager.ha.call_service('media_player', 'media_stop', {'entity_id': player})
    except Exception as error:  # noqa: BLE001
        LOG.warning('Moments: %s was not stopped (%s)', player, error)
        raise ValueError('failed') from None


async def act(manager, inbox, screen, args):
    """The device's keys (kachel_ask `moments`)."""
    keeper = getattr(manager, 'kachel_moments', None)
    choice = chosen(manager.kachel_functions.get(inbox))
    if keeper is None or not choice:
        raise ValueError('off')
    what = args.get('do')
    if what == 'music_stop':
        _drop(keeper.device(inbox))
        await _stop(manager, choice['music']['player'])
    elif what == 'air_start':
        if not choice['air']['on']:
            raise ValueError('off')
        await air_start(manager, keeper, inbox, choice, time.time())
    elif what == 'set':
        set_by_device(manager, inbox, choice, args.get('key'), args.get('value'))
    elif what == 'weight':
        return await weight_curve(manager, keeper, inbox, choice, time.time())
    else:
        raise ValueError('do')
    manager.ha.changed.set()
    await sync(manager, inbox)
    return {'done': True}


# ----- telling the device -----

def fitting(body):
    """The message small enough for the session: the least needed goes first."""
    def size():
        return len(json.dumps(body, ensure_ascii=False).encode())
    while size() > BYTES and body.get('morning', {}).get('hints'):
        body['morning']['hints'].pop()
    if size() > BYTES:
        body.pop('notes', None)
    return body


async def sync(manager, inbox):
    sender = manager.page_senders.get(inbox)
    keeper = getattr(manager, 'kachel_moments', None)
    if keeper is None or sender is None or not sender.session or not sender.confirmed or FEATURE not in (sender.features or ()):
        return False
    choice = chosen(manager.kachel_functions.get(inbox))
    device = keeper.device(inbox)
    if choice:
        body = fitting(await look(manager, keeper, inbox, choice, time.time(), night_of(manager, manager.screen(inbox))))
        if POWER not in sender.features and body.get('morning'):
            body['morning'] = {**body['morning'], 'hints': [h for h in body['morning'].get('hints') or [] if h['kind'] != 'power']}
    else:
        if device.music:
            _drop(device)
        body = {'on': False}
    text = json.dumps(body, sort_keys=True)
    told = device.told
    if told and told[0] == sender.session and told[1] == text and time.monotonic() - told[2] < KEEPALIVE:
        return False
    if await sender.auxiliary({'op': 'moments', 'now': int(time.time()), **body}, session=sender.session, revision=sender.confirmed):
        device.told = (sender.session, text, time.monotonic())
        return True
    return False


async def loop(manager):
    import kachel_sources
    while True:
        for inbox in list(manager.page_senders):
            try:
                await sync(manager, inbox)
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - the next turn tries again
                (LOG.debug if kachel_sources.passing(error) else LOG.warning)('%s: moments not delivered (%s)', inbox, error)
        await asyncio.sleep(EVERY)
