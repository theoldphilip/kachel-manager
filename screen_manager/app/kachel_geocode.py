"""Kachel Manager: addresses as coordinates, for the way's time (kachel_check.travel).

Waze's own address search fails (zentrale 2026-12-15: "Neustadt", "Muster-Allee-Strasse 2, 12345 Neustadt" – nothing; from
coordinates to coordinates it finds its routes), so an address is looked up once and the coordinates go to Waze.

Philip chose OpenStreetMap (2026-12-15): Photon (photon.komoot.io), no key. Its rules are kept: at most one request a
second (SPACING), a User-Agent of its own without anything personal ("kachel-manager/<version>"). Only the address goes
there – what the device asks travel for, never a title or a note – and nothing of where home is.

A found address stays in FILE beside the add-on's other data (an address does not move), so each is looked up once; the
oldest go past MAX_KEPT. Not found is kept MISS_SECONDS (a day) in memory only, so a typo is not asked again every minute;
a failing service (no answer, an error) is not kept at all.
"""
import asyncio
import json
import re
import time
from pathlib import Path

import aiohttp

import atomic

FILE = 'kachel_geocode.json'
MAX_KEPT = 500
MISS_SECONDS = 24 * 3600
PHOTON = 'https://photon.komoot.io/api/'
SPACING = 1.0
TIMEOUT = 10


def user_agent():
    """kachel-manager/<version>, the version from the add-on's CHANGELOG beside the app (Dockerfile: /app/CHANGELOG.md)."""
    for path in (Path(__file__).resolve().parent / 'CHANGELOG.md', Path(__file__).resolve().parents[1] / 'CHANGELOG.md'):
        try:
            found = re.search(r'^## Kachel Manager (\d+\.\d+\.\d+)', path.read_text(encoding='utf8'), re.M)
        except OSError:
            continue
        if found:
            return f'kachel-manager/{found.group(1)}'
    return 'kachel-manager'


_gate = asyncio.Lock()
_last = [-SPACING]


async def photon(manager, address, session_factory=None, clock=time.monotonic, sleep=asyncio.sleep):
    """The address at Photon: (lat, lon) of its best match, None when it knows none; raises when it does not answer."""
    async with _gate:
        wait = _last[0] + SPACING - clock()
        if wait > 0:
            await sleep(wait)
        _last[0] = clock()
        factory = session_factory or (lambda: aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT),
                                                                    headers={'User-Agent': user_agent()}))
        async with factory() as session:
            async with session.get(PHOTON, params={'q': address, 'limit': '1', 'lang': 'de'}, allow_redirects=False) as response:
                response.raise_for_status()
                data = await response.json(content_type=None)
    features = data.get('features') if isinstance(data, dict) else None
    point = ((features or [{}])[0].get('geometry') or {}).get('coordinates') if features else None
    if not isinstance(point, list) or len(point) < 2:
        return None
    return float(point[1]), float(point[0])


# name: async lookup(manager, address) → (lat, lon) or None.
LOOKUPS = {'photon': photon}
DEFAULT = 'photon'


def key(address):
    """The address as kept: case and spaces do not make another one."""
    return ' '.join(str(address or '').split()).casefold()


def valid(lat, lon):
    return (isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and not isinstance(lat, bool)
            and not isinstance(lon, bool) and -90 <= lat <= 90 and -180 <= lon <= 180)


class Geocode:
    """The addresses found, kept in FILE; `lookup` the service's name in LOOKUPS (None: none, only what is kept)."""

    def __init__(self, folder, lookup=DEFAULT):
        self.path = Path(folder) / FILE
        self.lookup = lookup
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            data = {}
        self.kept = {k: v for k, v in data.items() if isinstance(v, dict) and valid(v.get('lat'), v.get('lon'))} if isinstance(data, dict) else {}
        self.missed = {}

    def known(self, address):
        hit = self.kept.get(key(address))
        return (hit['lat'], hit['lon']) if hit else None

    async def coords(self, manager, address):
        """The address's (lat, lon): kept, or looked up by the chosen service and then kept; None when none is chosen
        or it found nothing. A failing service raises, as Waze does, so travel logs it."""
        k = key(address)
        if not k:
            return None
        hit = self.known(k)
        if hit:
            return hit
        find = LOOKUPS.get(self.lookup) if self.lookup else None
        if find is None or time.monotonic() - self.missed.get(k, -MISS_SECONDS) < MISS_SECONDS:
            return None
        found = await find(manager, address)
        if not found or not valid(*found):
            self.missed[k] = time.monotonic()
            return None
        self.keep(k, found)
        return found[0], found[1]

    def keep(self, k, found):
        self.kept[k] = {'lat': found[0], 'lon': found[1], 'by': self.lookup, 'at': int(time.time())}
        while len(self.kept) > MAX_KEPT:
            self.kept.pop(min(self.kept, key=lambda item: self.kept[item].get('at', 0)))
        atomic.write_text(self.path, json.dumps(self.kept, ensure_ascii=False))
