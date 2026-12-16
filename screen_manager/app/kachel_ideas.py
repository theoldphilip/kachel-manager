"""Kachel Manager: what a Kachel tablet asks for its ideas (the ideas' build 0.3.30, Philip 2026-12-15 20:14; formats agreed
with wohnzimmer-app for 4.0.1-b13, postfach …-ideen-formate.md and …-ideen-formate-antwort.md). Each is a `screen_ask`
(kachel_ask) answered in the device's session:

- `events` {source, from:"YYYY-MM-DD", days:1..7} → {events:[{summary, start, end, all_day}], more?}: the events of the
  calendar chosen for one of the device's sources (A5 birthdays), start/end a date for an all-day event, else ISO time;
- `guest_wifi` {} → {ssid, password, security, hidden} (A6): the guests' Wi-Fi, kept here for the whole house
  (GuestWifi, FILE), never logged and never in the editor's answers; errors `not_set` and `off`;
- `month_review` {month:"YYYY-MM"} → {month, consumption_kwh, self_share_pct, car_kwh, saved_eur} (C4): from Home
  Assistant's Energy settings as `x.energy_day` (energy_day), the car's from the source `car_energy`; `not_ready` for a
  month that is not over;
- `photos` {count:1..10, room:"WxH"} → {photos:[{url}], seconds} (D1): links to photos of the folder chosen in Functions
  (`photo_folder`, through saver_photos), each fetched and made a JPEG only when the device loads it; `no_source`, `wait`.
"""
import asyncio
import hashlib
import io
import json
import logging
import random
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from aiohttp import web

import atomic
from i18n import t

LOG = logging.getLogger('screen_manager')

ANSWER_BYTES = 3400
MAX_EVENTS = 40
SUMMARY = 80
_DAY = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_MONTH = re.compile(r'^(\d{4})-(\d{2})$')


def _tz(manager):
    return getattr(manager.ha, 'time_zone', None) or timezone.utc


def _chosen(manager, inbox, key, domains):
    import kachel_ask
    return kachel_ask.chosen(manager, inbox, key, domains)


def _functions(manager, inbox):
    keeper = getattr(manager, 'kachel_functions', None)
    return keeper.get(inbox) if keeper is not None else {}


def idea_on(manager, inbox, idea):
    """Whether an idea is on for this device (kachel_extras: on unless turned off)."""
    return ((_functions(manager, inbox).get('extras') or {}).get(idea) or {}).get('on', True) is not False


# ----- A5: a calendar's events -----

def _when(value, tz):
    """(sort key, text, all-day) of an event's start or end as Home Assistant's calendar.get_events gives it."""
    text = value.get('date') or value.get('dateTime') if isinstance(value, dict) else value
    text = str(text or '')
    if _DAY.match(text):
        return datetime.fromisoformat(text).replace(tzinfo=tz), text, True
    at = datetime.fromisoformat(text.replace('Z', '+00:00'))
    at = at.astimezone(tz) if at.tzinfo else at.replace(tzinfo=tz)
    return at, at.isoformat(timespec='minutes'), False


_STATUS = re.compile(r'^\s*status\s*:\s*([A-Za-z_]{1,32})\s*$', re.I | re.M)


def _status(description):
    """B7 (format with wohnzimmer-app, 2026-12-16): the parcel calendars' "Status: delivered|out_for_delivery|in_transit…" line
    of an event's description, in small letters; "" without one. The rest of the description stays here."""
    found = _STATUS.search(description) if isinstance(description, str) else None
    return found.group(1).lower() if found else ''


async def events(manager, inbox, args):
    # B7 (0.3.33): `source` may be a list (the parcels' calendars parcel_cal, parcel_cal_2, …): the events of each chosen
    # one together, each row with its source's key; a key without a calendar is left out, none at all is `source`.
    keys = args.get('source')
    keys = keys if isinstance(keys, list) else [keys]
    if not keys or len(keys) > 8:
        raise ValueError('source')
    chosen = {}
    for key in keys:
        entity = _chosen(manager, inbox, key, ('calendar',)) if isinstance(key, str) else None
        if entity is not None:
            chosen.setdefault(entity, key)
    if not chosen:
        raise ValueError('source')
    tz = _tz(manager)
    first = args.get('from')
    if first in (None, ''):
        day = datetime.now(tz).date()
    elif isinstance(first, str) and _DAY.match(first):
        try:
            day = date.fromisoformat(first)
        except ValueError:
            raise ValueError('from') from None
    else:
        raise ValueError('from')
    days = args.get('days', 1)
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 7:
        raise ValueError('days')
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    try:
        found_by = await manager.ha.events(list(chosen), start, start + timedelta(days=days))
    except Exception:  # noqa: BLE001 - Home Assistant away, a calendar that does not answer
        raise ValueError('entity') from None
    rows = []
    for event, key in [(event, key) for entity, key in chosen.items() for event in (found_by.get(entity) or [])]:
        if not isinstance(event, dict):
            continue
        try:
            begin, begin_text, all_day = _when(event.get('start'), tz)
            _, end_text, _ = _when(event.get('end') or event.get('start'), tz)
        except (TypeError, ValueError):
            continue
        summary = str(event.get('summary') or '').strip()
        rows.append((begin, {'summary': summary[:SUMMARY], 'start': begin_text, 'end': end_text, 'all_day': all_day, 'source': key,
                             'status': _status(event.get('description'))}))
    rows.sort(key=lambda row: row[0])
    out = [row for _, row in rows]
    more = len(out) > MAX_EVENTS
    out = out[:MAX_EVENTS]
    while out and len(json.dumps(out, ensure_ascii=False).encode()) > ANSWER_BYTES:
        out.pop()
        more = True
    return {'events': out, **({'more': True} if more else {})}


# ----- A6: the guests' Wi-Fi -----

FILE = 'kachel_guest_wifi.json'
SECURITY = ('WPA', 'WEP', 'nopass')


class GuestWifi:
    """The guests' Wi-Fi of the house: {ssid, password, security, hidden}, kept in FILE (the add-on's own folder, in its
    backup), never logged."""

    def __init__(self, folder):
        self.path = Path(folder) / FILE
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            data = {}
        self.data = data if isinstance(data, dict) and isinstance(data.get('ssid'), str) else {}

    def view(self):
        """What the editor sees: everything but the password, and whether one is kept."""
        return {'ssid': self.data.get('ssid', ''), 'security': self.data.get('security', 'WPA'),
                'hidden': bool(self.data.get('hidden')), 'password_set': bool(self.data.get('password'))}

    def put(self, body):
        """The editor's choice: `password` None or missing keeps the one kept; an empty `ssid` forgets everything."""
        refused = t('addon.errors.kachel_functions.request')
        if not isinstance(body, dict):
            raise ValueError(refused)
        ssid = body.get('ssid')
        if ssid in (None, ''):
            self.data = {}
        else:
            security = body.get('security', 'WPA')
            password = body.get('password')
            if (not isinstance(ssid, str) or len(ssid.encode()) > 32 or security not in SECURITY
                    or (password is not None and (not isinstance(password, str) or len(password) > 63))
                    or not isinstance(body.get('hidden', False), bool)):
                raise ValueError(refused)
            password = self.data.get('password', '') if password is None else password
            if security == 'nopass':
                password = ''
            elif security == 'WPA' and password and len(password) < 8:
                raise ValueError(refused)
            self.data = {'ssid': ssid, 'password': password, 'security': security, 'hidden': body.get('hidden', False)}
        atomic.write_text(self.path, json.dumps(self.data, ensure_ascii=False))
        LOG.info('Guest Wi-Fi %s', 'set' if self.data else 'cleared')
        return self.view()


def guest_wifi(manager, inbox):
    if not idea_on(manager, inbox, 'guest_wifi'):
        raise ValueError('off')
    keeper = getattr(manager, 'kachel_guest_wifi', None)
    data = keeper.data if keeper is not None else {}
    if not data.get('ssid') or (data.get('security') != 'nopass' and not data.get('password')):
        raise ValueError('not_set')
    return {'ssid': data['ssid'], 'password': data.get('password', ''), 'security': data.get('security', 'WPA'),
            'hidden': bool(data.get('hidden'))}


# ----- C4: the month's review -----

MONTH_SECONDS = 6 * 3600
_months = {}


def _price(manager, prefs):
    """€/kWh of the grid in the Energy settings: its fixed price, else its price entity's state now; None for none."""
    states = getattr(manager.ha, 'states', {}) or {}
    for source in (prefs or {}).get('energy_sources') or ():
        if not isinstance(source, dict) or source.get('type') != 'grid':
            continue
        flows = [source] + [f for f in source.get('flow_from') or () if isinstance(f, dict)]
        for flow in flows:
            if isinstance(flow.get('number_energy_price'), (int, float)) and flow['number_energy_price'] > 0:
                return float(flow['number_energy_price'])
            entity = flow.get('entity_energy_price')
            if isinstance(entity, str):
                try:
                    value = float((states.get(entity) or {}).get('state'))
                except (TypeError, ValueError):
                    continue
                if value > 0:
                    return value
    return None


def review(sums, car, price):
    """The review from the month's kWh by kind (energy_day.stat_ids' kinds), the car's kWh and the price."""
    if not sums:
        home = share = saved = None
    else:
        home = max(0.0, sums['solar'] + sums['grid_in'] + sums['battery_out'] - sums['grid_out'] - sums['battery_in'])
        share = round(max(0.0, min(100.0, (1 - sums['grid_in'] / home) * 100)), 1) if home > 0 else None
        own = max(0.0, sums['solar'] - sums['grid_out'])
        saved = round(own * price, 2) if price is not None and sums['solar'] > 0 else None
        home = round(home, 1)
    return {'consumption_kwh': home, 'self_share_pct': share, 'car_kwh': None if car is None else round(car, 1),
            'saved_eur': saved}


async def month_review(manager, inbox, args):
    import energy_day
    tz = _tz(manager)
    now = datetime.now(tz)
    month = args.get('month')
    if month in (None, ''):
        last = now.replace(day=1) - timedelta(days=1)
        year, number = last.year, last.month
    else:
        found = _MONTH.match(month) if isinstance(month, str) else None
        if not found or not 1 <= int(found.group(2)) <= 12:
            raise ValueError('month')
        year, number = int(found.group(1)), int(found.group(2))
    start = datetime(year, number, 1, tzinfo=tz)
    end = datetime(year + (number == 12), number % 12 + 1, 1, tzinfo=tz)
    if end > now:
        raise ValueError('not_ready')
    car_entity = _chosen(manager, inbox, 'car_energy', ('sensor',))
    key = (year, number, car_entity)
    kept = _months.get(key)
    if kept and time.monotonic() - kept[0] < MONTH_SECONDS:
        return kept[1]
    prefs = manager.energy_prefs() if hasattr(manager, 'energy_prefs') else {}
    if not prefs:
        try:
            prefs = await manager.ha.request('energy/get_prefs')
        except Exception:  # noqa: BLE001 - no Energy settings
            prefs = {}
    ids = energy_day.stat_ids(prefs)
    every = sorted({i for kind in ids.values() for i in kind} | ({car_entity} if car_entity else set()))
    stats = {}
    if every:
        try:
            result = await manager.ha.request('recorder/statistics_during_period', start_time=start.isoformat(),
                                              end_time=end.isoformat(), statistic_ids=every, period='month',
                                              types=['change'], units={'energy': 'kWh'})
        except Exception:  # noqa: BLE001 - the recorder away
            raise ValueError('statistics') from None
        stats = result if isinstance(result, dict) else {}
    has_energy = any(ids[kind] for kind in ids)
    sums = {kind: sum(energy_day.change_of(stats.get(i)) for i in ids[kind]) for kind in ids} if has_energy else None
    car = energy_day.change_of(stats.get(car_entity)) if car_entity and stats.get(car_entity) else None
    out = {'month': f'{year:04d}-{number:02d}', **review(sums, car, _price(manager, prefs))}
    _months[key] = (time.monotonic(), out)
    return out


# ----- D1: the photo frame -----

PHOTO_SECONDS = 1800
MAX_COUNT = 10
_decks = {}


def _deck(inbox, source, photos, rng=random):
    """The next photo of this device's walk through the folder: shuffled, every photo once before any repeats."""
    deck = _decks.get(inbox)
    if deck is None or deck['source'] != source or deck['at'] >= len(deck['ids']) or set(deck['ids']) - set(photos):
        ids = list(photos)
        rng.shuffle(ids)
        deck = _decks[inbox] = {'source': source, 'ids': ids, 'at': 0}
    picked = deck['ids'][deck['at']]
    deck['at'] += 1
    return picked


def jpeg(raw, box):
    """A photo made a JPEG that fits `box`, turned as its camera meant it."""
    import saver_photos
    from PIL import Image, ImageOps
    saver_photos.heif()
    with Image.open(io.BytesIO(raw)) as image:
        if image.width * image.height > saver_photos.pixel_limit(image):
            raise ValueError('photo too large')
        image.draft('RGB', box)
        picture = ImageOps.exif_transpose(image).convert('RGB')
    picture.thumbnail(box)
    out = io.BytesIO()
    picture.save(out, 'JPEG', quality=85)
    return out.getvalue()


def _loader(photos, content_id, box):
    """What a link to one photo does on its load: fetch it through Home Assistant and make it a JPEG, once."""
    made = {}

    async def load():
        if 'body' not in made:
            import saver_photos
            try:
                resolved = await photos.request('media_source/resolve_media', media_content_id=content_id)
                address = (resolved or {}).get('url')
                if not isinstance(address, str) or not address:
                    return None
                raw = await asyncio.wait_for(photos.fetch(address), saver_photos.FETCH_SECONDS)
                if not raw or len(raw) > saver_photos.MAX_PHOTO_BYTES:
                    return None
                body = await asyncio.to_thread(jpeg, raw, box)
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - a photo that cannot be had: the device shows the next
                # What went wrong, never which photo.
                LOG.info('Photo frame: a photo was passed over (%s)', type(error).__name__)
                return None
            made['body'] = body
            made['tag'] = f'"{hashlib.sha1(body).hexdigest()[:16]}"'
        return made['tag'], made['body']
    return load


async def photos(manager, inbox, screen, args, box):
    source = _functions(manager, inbox).get('photo_folder')
    keeper = getattr(manager, 'photos', None)
    if not source or keeper is None or not idea_on(manager, inbox, 'photo_frame'):
        raise ValueError('no_source')
    count = args.get('count', 1)
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_COUNT:
        raise ValueError('count')
    folder = keeper.folder(source)
    if not folder.photos:
        raise ValueError('no_source' if folder.read_at or (folder.failed_at and not folder.task) else 'wait')
    base = await manager.link_base(screen)
    if not base:
        raise ValueError('no_address')
    import picture_question as pq
    side = min(1.0, pq.MAX_SIDE / max(box))
    box = (max(16, int(box[0] * side)), max(16, int(box[1] * side)))
    out = []
    for _ in range(min(count, len(folder.photos))):
        token = manager.links.add(recipe=_loader(keeper, _deck(inbox, source, folder.photos), box), suffix='jpg',
                                  lifetime=PHOTO_SECONDS)
        out.append({'url': f'{base}/camera/{token}.jpg'})
    # 0.3.36: through Home Assistant for a Kachel device (kachel_proxy), this app has no port on the LAN.
    import kachel_proxy
    for photo, url in zip(out, await kachel_proxy.public(manager, screen, [p['url'] for p in out], PHOTO_SECONDS)):
        photo['url'] = url
    return {'photos': out, 'seconds': PHOTO_SECONDS}


# ----- routes -----

def routes(app, manager):
    async def get(request):
        return web.json_response(manager.kachel_guest_wifi.view())

    async def put(request):
        return web.json_response(manager.kachel_guest_wifi.put(await request.json()))

    app.router.add_get('/api/kachel/guest_wifi', get)
    app.router.add_put('/api/kachel/guest_wifi', put)
