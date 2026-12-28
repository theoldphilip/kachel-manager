"""Kachel Manager: "Wer klingelt?" – the name of who rang, typed at the doorbell's card (Philip 2026-12-22 „Ja schritt 3 go“;
plan PLAN-wer-klingelt.md, stage 2, and postfach …-wer-klingelt-stufe2.md of the Kachel-Zentrale).

A small service in the house finds the faces of a ring and compares them with the people it knows. It keeps the ones it is
not sure of as "open". This module stands between it and the tablets: a tablet asks (screen_ask, kachel_ask) and never
gets the service's address or key.

The service, every call with `Authorization: Bearer <key>`: GET /offen → [{id, zeit, vorschlag, wert, x}], GET
/offen/<id>.jpg, POST /offen/<id> {"name"}, DELETE /offen/<id>, GET /personen → [{name, bilder}]; errors 400, 401, 404.

The asks:
- `faces` {age: seconds since the card came up} → {faces: [{id, url, guess?}], names: [...], seconds}: the open faces of
  that ring from the left, never an older ring's, each with a link to its cut-out (loaded when the device does), and the
  people known. A service that does not answer, or refuses, is an empty answer: the card never waits for it. `off` without
  an address and key;
- `face_name` {id, name} → {name}; `name` (not a name), `gone` (named elsewhere or over), `away`;
- `face_drop` {id} → {}; `gone`, `away`.
Only a face this app offered that very device may be named or dropped.

The editor's page "Wer war das?" (1.0.27, wish of 2026-12-28: from the phone too, and after the doorbell's card was put away)
has every face still open, not only the last ring's: the service keeps one nobody named for seven days. Its pictures go
through this app as well, to nobody but the editor's page, and are never kept.

Above them the page has who rang ("Wer war da?", wish of 2026-12-28): GET /klingeln → {an, klingeln: [{zeit, personen:
[{name, sicher} | {id}]}]}, kept by the service alone for seven days and only while it is turned on (PUT /klingeln {an};
turned off it forgets them). A service from before says 404: the page then does not offer it. This app keeps nothing of it.

An automation may ask whether a face waits (1.0.28, wish of 2026-12-28: a message on the phone after the doorbell): the event
`kachel_faces_check` {seconds, request_id} is answered with `kachel_faces_open` {request_id, ok, new, waiting}: how many
open faces are at most that many seconds old, and how many wait in all. Numbers only, and only when asked.

A name does nothing else: no event, no service, no state in Home Assistant. Names, ids and pictures are never logged, nor
are the address and the key. FILE holds both, readable by this app alone; the editor is told whether a key is kept, not
which.
"""
import asyncio
import hashlib
import ipaddress
import json
import logging
import re
import time
import unicodedata
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

from aiohttp import ClientSession, ClientTimeout, web
from yarl import URL

import atomic
from i18n import t

LOG = logging.getLogger('screen_manager')

FILE = 'kachel_faces.json'
TIMEOUT = 3.0          # a call, all of it; the device waits 15 s for an answer
CONNECT = 1.5
MAX_JSON = 256 << 10
MAX_PICTURE = 4 << 20
SIDE = 480             # a cut-out is never larger on the device
FACE_SECONDS = 300     # a link's life after its last load
SLACK = 20             # a face counts to a ring from this long before the card came up: the picture is taken first
MAX_AGE = 900
MAX_FACES = 6
OFFERED_SECONDS = 1800  # how long after it was offered a face may still be named
ANSWER_BYTES = 3400
CHECK_EVENT = 'kachel_faces_check'
OPEN_EVENT = 'kachel_faces_open'
CHECK_SECONDS = 120    # "new" without a time asked for
MAX_RINGS = 200
MAX_OPEN = 60          # the most the editor's page shows, the newest first

_ID = re.compile(r'[0-9A-Za-z][0-9A-Za-z_-]{0,63}')
_NAME = re.compile(r"[^\W_][\w .'-]{0,39}")
_KEY = re.compile(r'[\x21-\x7e]{8,256}')
_HOST = re.compile(r'[A-Za-z0-9]([A-Za-z0-9._-]{0,251}[A-Za-z0-9])?')


class Away(Exception):
    """The service did not give a usable answer; `why` is a word for the log and the editor (away, key)."""

    def __init__(self, why):
        super().__init__(why)
        self.why = why


def face_id(value):
    return value if isinstance(value, str) and _ID.fullmatch(value) else None


def person(value):
    """A name as the service takes it (letters, digits, space, point, hyphen, apostrophe; 1 to 40), or None."""
    if not isinstance(value, str) or len(value) > 200:
        return None
    value = unicodedata.normalize('NFC', ' '.join(value.split()))
    return value if _NAME.fullmatch(value) else None


def base_of(value):
    """`http(s)://host[:port]` of what was typed, or None. An address written as numbers must be one of the house: the
    key and the faces have no business outside it."""
    if not isinstance(value, str) or len(value) > 300:
        return None
    value = value.strip()
    if '://' not in value:
        value = 'http://' + value
    try:
        parts = urlsplit(value)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if parts.scheme not in ('http', 'https') or not host or parts.path not in ('', '/') or parts.query or parts.fragment or '@' in parts.netloc:
        return None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if not _HOST.fullmatch(host):
            return None
    else:
        if not (ip.is_private or ip.is_loopback or ip.is_link_local) or ip.is_unspecified:
            return None
        host = f'[{host}]' if ip.version == 6 else host
    return f'{parts.scheme}://{host}' + (f':{port}' if port else '')


class Faces:
    """The service's address and key, and what was offered to whom."""

    def __init__(self, folder, session_factory=ClientSession, clock=time.monotonic):
        self.path = Path(folder) / FILE
        self.factory, self.clock = session_factory, clock
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            data = {}
        ok = isinstance(data, dict) and base_of(data.get('address')) and isinstance(data.get('key'), str) and _KEY.fullmatch(data['key'])
        self.data = {'address': base_of(data['address']), 'key': data['key']} if ok else {}
        self.offered = {}   # {(inbox, id): when last offered}
        self.links = {}     # {(inbox, id): (token, url, when made)}
        self.said = None    # what the log heard last, so an absence is one line and not one per ask

    @property
    def on(self):
        return bool(self.data)

    # ----- the editor -----

    def view(self):
        return {'address': self.data.get('address', ''), 'key_set': self.on}

    def put(self, body):
        """The editor's choice: an empty address forgets both. A missing or empty key keeps the one kept, but only at the
        same address: it is never sent to another one than it was typed for."""
        if not isinstance(body, dict):
            raise ValueError(t('addon.errors.kachel_faces.address'))
        if body.get('address') in (None, ''):
            data = {}
        else:
            base, key = base_of(body['address']), body.get('key')
            if base is None:
                raise ValueError(t('addon.errors.kachel_faces.address'))
            if key in (None, ''):
                if base != self.data.get('address'):
                    raise ValueError(t('addon.errors.kachel_faces.key_again'))
                key = self.data['key']
            key = key.strip() if isinstance(key, str) else ''
            if not _KEY.fullmatch(key):
                raise ValueError(t('addon.errors.kachel_faces.key'))
            data = {'address': base, 'key': key}
        atomic.write_text(self.path, json.dumps(data))
        self.data, self.said = data, None
        self.offered.clear()
        self.links.clear()
        LOG.info('Who rings: the service was %s', 'set up' if data else 'taken out')
        return self.view()

    async def check(self):
        """'ok', 'key' (refused) or 'away' for the editor; '' when nothing is set up."""
        if not self.on:
            return ''
        try:
            await self.names()
        except Away as error:
            return error.why
        return 'ok'

    # ----- the service -----

    async def call(self, method, path, body=None, limit=MAX_JSON):
        """(status, bytes, headers) of one call. Never follows a redirect, so the key goes nowhere else."""
        if not self.on:
            raise Away('away')
        try:
            async with self.factory(timeout=ClientTimeout(total=TIMEOUT, connect=CONNECT)) as session:
                async with session.request(method, URL(self.data['address'] + path, encoded=True), json=body, allow_redirects=False,
                                           headers={'Authorization': 'Bearer ' + self.data['key']}) as response:
                    raw = bytearray()
                    async for part in response.content.iter_chunked(64 << 10):
                        raw += part
                        if len(raw) > limit:
                            raise ValueError('too large')
                    status, headers = response.status, response.headers
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - off, asleep, slow, another program there: all the same to the card
            self.say('away', type(error).__name__)
            raise Away('away') from None
        if status == 401:
            self.say('key', status)
            raise Away('key')
        if status not in (200, 400, 404):
            self.say('away', status)
            raise Away('away')
        if self.said:
            LOG.info('Who rings: the service answers again')
            self.said = None
        return status, bytes(raw), headers

    def say(self, why, detail):
        if self.said != why:
            self.said = why
            LOG.warning('Who rings: %s (%s)', 'the service refuses the key' if why == 'key' else 'the service does not answer', detail)

    async def rows(self, path):
        """A list the service gives, and its own time (its clock dates the faces)."""
        status, raw, headers = await self.call('GET', path)
        try:
            data = json.loads(raw) if status == 200 else None
        except ValueError:
            data = None
        if not isinstance(data, list):
            self.say('away', 'answer')
            raise Away('away')
        now = _clock(headers)
        return [row for row in data if isinstance(row, dict)], now

    async def names(self):
        rows, _ = await self.rows('/personen')
        return [name for name in (person(row.get('name')) for row in rows) if name]

    async def open(self, age):
        """The open faces of the ring `age` seconds ago: [(id, guess or None)], from the left."""
        rows, now = await self.rows('/offen')
        found = []
        for row in rows:
            ident, at, x = face_id(row.get('id')), row.get('zeit'), row.get('x')
            if ident is None or not _number(at) or at < now - age - SLACK:
                continue
            found.append((x if _number(x) else 0, ident, person(row.get('vorschlag'))))
        found.sort(key=lambda face: face[:2])
        return [(ident, guess) for _, ident, guess in found[:MAX_FACES]]

    async def waiting(self):
        """Every open face for the editor's page, the newest first: [{id, at (this app's clock), guess?}]."""
        rows, now = await self.rows('/offen')
        behind, found = time.time() - now, []
        for row in rows:
            ident, at, x = face_id(row.get('id')), row.get('zeit'), row.get('x')
            if ident is None or not _number(at):
                continue
            guess = person(row.get('vorschlag'))
            found.append((-at, x if _number(x) else 0, {'id': ident, 'at': int(at + behind), **({'guess': guess} if guess else {})}))
        found.sort(key=lambda face: face[:2])
        return [face for *_, face in found[:MAX_OPEN]]

    async def rings(self):
        """Who rang, the newest first: {can, on, rings: [{at (this app's clock), people: [{name, sure} | {}]}]}."""
        status, raw, headers = await self.call('GET', '/klingeln')
        if status == 404:
            return {'can': False, 'on': False, 'rings': []}
        try:
            data = json.loads(raw) if status == 200 else None
        except ValueError:
            data = None
        if not isinstance(data, dict) or not isinstance(data.get('klingeln'), list):
            self.say('away', 'answer')
            raise Away('away')
        behind, found = time.time() - _clock(headers), []
        for row in data['klingeln'][:MAX_RINGS]:
            if not isinstance(row, dict) or not _number(row.get('zeit')):
                continue
            people = []
            for one in (row.get('personen') if isinstance(row.get('personen'), list) else [])[:MAX_FACES]:
                name = person(one.get('name')) if isinstance(one, dict) else None
                people.append({'name': name, 'sure': one.get('sicher') is True} if name else {})
            found.append({'at': int(row['zeit'] + behind), 'people': people})
        found.sort(key=lambda ring: -ring['at'])
        return {'can': True, 'on': data.get('an') is True, 'rings': found}

    async def keep_rings(self, on):
        status, _, _ = await self.call('PUT', '/klingeln', {'an': on})
        if status != 200:
            raise Away('away')

    # ----- what a device was offered -----

    def offer(self, inbox, ident):
        now = self.clock()
        self.offered = {k: at for k, at in self.offered.items() if now - at <= OFFERED_SECONDS}
        self.offered[inbox, ident] = now

    def was_offered(self, inbox, ident):
        at = self.offered.get((inbox, ident))
        return at is not None and self.clock() - at <= OFFERED_SECONDS

    def forget(self, manager, ident):
        """A face named, dropped or gone: no device is offered it any more, and its links end."""
        for key in [k for k in self.offered if k[1] == ident]:
            del self.offered[key]
        for key in [k for k in self.links if k[1] == ident]:
            token = self.links.pop(key)[0]
            manager.links.links.pop(token, None)

    async def link(self, manager, inbox, screen, base, ident):
        """The address the device loads the cut-out from: one link per face, however often the device asks."""
        import kachel_proxy
        now = self.clock()
        self.links = {k: v for k, v in self.links.items() if now - v[2] < FACE_SECONDS}
        kept = self.links.get((inbox, ident))
        if kept and kept[0] in manager.links and now - kept[2] < FACE_SECONDS / 2:
            return kept[1]
        token = manager.links.add(recipe=self.loader(inbox, ident), suffix='jpg', lifetime=FACE_SECONDS)
        url = await kachel_proxy.one(manager, screen, f'{base}/camera/{token}.jpg', FACE_SECONDS)
        self.links[inbox, ident] = (token, url, now)
        return url

    def loader(self, inbox, ident):
        async def load():
            from kachel_ideas import jpeg
            if not self.was_offered(inbox, ident):
                return None
            try:
                status, raw, _ = await self.call('GET', f'/offen/{quote(ident, safe="")}.jpg', limit=MAX_PICTURE)
                body = await asyncio.to_thread(jpeg, raw, (SIDE, SIDE)) if status == 200 else None
            except Away:
                return None
            except Exception as error:  # noqa: BLE001 - not a picture
                LOG.info('Who rings: a cut-out could not be read (%s)', type(error).__name__)
                return None
            return (f'"{hashlib.sha1(body).hexdigest()[:16]}"', body) if body else None
        return load


def _clock(headers):
    """The service's own time, as it dated its answer."""
    try:
        return parsedate_to_datetime(headers.get('Date', '')).timestamp()
    except (TypeError, ValueError):
        return time.time()


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _keeper(manager):
    keeper = getattr(manager, 'kachel_faces', None)
    if keeper is None or not keeper.on:
        raise ValueError('off')
    return keeper


async def faces(manager, inbox, screen, args):
    keeper, age = _keeper(manager), args.get('age')
    if not _number(age) or not 0 <= age <= MAX_AGE:
        raise ValueError('age')
    empty = {'faces': [], 'names': [], 'seconds': FACE_SECONDS}
    try:
        found = await keeper.open(age)
    except Away:
        return empty
    if not found:
        return empty
    base = await manager.link_base(screen)
    if not base:
        raise ValueError('no_address')
    try:
        names = await keeper.names()
    except Away:
        names = []  # the face can still be named by hand
    rows = []
    for ident, guess in found:
        keeper.offer(inbox, ident)
        rows.append({'id': ident, 'url': await keeper.link(manager, inbox, screen, base, ident), **({'guess': guess} if guess else {})})
    out = {'faces': rows, 'names': names, 'seconds': FACE_SECONDS}
    while names and len(json.dumps(out, ensure_ascii=False).encode()) > ANSWER_BYTES:
        names.pop()
        out['more'] = True
    return out


async def _decide(manager, inbox, args, method, body=None):
    keeper, ident = _keeper(manager), face_id(args.get('id'))
    if ident is None or not keeper.was_offered(inbox, ident):
        raise ValueError('gone')
    return await _tell(manager, keeper, ident, method, body)


async def _tell(manager, keeper, ident, method, body=None):
    try:
        status, raw, _ = await keeper.call(method, f'/offen/{quote(ident, safe="")}', body)
    except Away:
        raise ValueError('away') from None
    if status == 400:
        raise ValueError('name' if body else 'away')
    keeper.forget(manager, ident)
    if status == 404:
        raise ValueError('gone')
    return raw


async def face_name(manager, inbox, screen, args):
    _keeper(manager)
    name = person(args.get('name'))
    if name is None:
        raise ValueError('name')
    return {'name': _kept(await _decide(manager, inbox, args, 'POST', {'name': name}), name)}


def _kept(raw, name):
    # The service keeps a known person's own spelling ("anna" goes to "Anna").
    try:
        kept = person(json.loads(raw).get('name'))
    except (ValueError, AttributeError):
        kept = None
    return kept or name


async def face_drop(manager, inbox, screen, args):
    await _decide(manager, inbox, args, 'DELETE')
    return {}


# ----- Home Assistant asks -----

async def count(manager, body):
    """The answer to CHECK_EVENT: numbers, never who, which or a picture."""
    body = body if isinstance(body, dict) else {}
    seconds, keeper = body.get('seconds'), getattr(manager, 'kachel_faces', None)
    seconds = min(max(seconds, 1), MAX_AGE) if _number(seconds) and seconds == seconds else CHECK_SECONDS
    out = {'ok': False, 'new': 0, 'waiting': 0}
    if isinstance(body.get('request_id'), (str, int)):
        out['request_id'] = str(body['request_id'])[:64]
    if keeper is not None and keeper.on:
        try:
            found = await keeper.waiting()
        except Away:
            found = None
        if found is not None:
            since = time.time() - seconds
            out.update(ok=True, new=sum(face['at'] >= since for face in found), waiting=len(found))
    await manager.ha.fire(OPEN_EVENT, out)
    return out


async def loop(manager):
    """The questions (HA client's kachel_faces_events), one at a time."""
    queue = manager.ha.kachel_faces_events
    while True:
        body = await queue.get()
        try:
            await count(manager, body)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - one failed answer must not stop the next
            LOG.warning('Who rings: a question could not be answered (%s)', type(error).__name__)


# ----- the editor's routes -----

def routes(app, manager):
    async def get(request):
        return web.json_response(manager.kachel_faces.view())

    async def put(request):
        view = manager.kachel_faces.put(await request.json())
        return web.json_response({**view, 'check': await manager.kachel_faces.check()})

    async def check(request):
        return web.json_response({**manager.kachel_faces.view(), 'check': await manager.kachel_faces.check()})

    def said(error):
        """What went wrong, in the editor's language."""
        why = str(error)
        return ValueError(t('addon.errors.kachel_faces.' + (why if why in ('name', 'gone') else 'away')))

    async def waiting(request):
        """Every face nobody has named, and the people known. `why` instead of them when the service does not answer."""
        keeper = manager.kachel_faces
        if not keeper.on:
            return web.json_response({'on': False, 'faces': [], 'names': []})
        try:
            found = await keeper.waiting()
            names = await keeper.names() if found else []
        except Away as error:
            return web.json_response({'on': True, 'faces': [], 'names': [], 'why': error.why})
        return web.json_response({'on': True, 'faces': found, 'names': names})

    async def rings(request):
        """Who rang; PUT {on} has the service keep that, or stop and forget it."""
        keeper = manager.kachel_faces
        try:
            if request.method == 'PUT':
                body = await request.json()
                if not isinstance(body, dict) or not isinstance(body.get('on'), bool):
                    raise ValueError(t('addon.errors.kachel_faces.away'))
                if not keeper.on:
                    raise Away('away')
                await keeper.keep_rings(body['on'])
            if not keeper.on:
                return web.json_response({'can': False, 'on': False, 'rings': []})
            return web.json_response(await keeper.rings())
        except Away as error:
            if request.method == 'PUT':
                raise said(error) from None
            return web.json_response({'can': False, 'on': False, 'rings': [], 'why': error.why})

    async def picture(request):
        from kachel_ideas import jpeg
        ident, body = face_id(request.match_info['id']), None
        if ident is not None:
            try:
                status, raw, _ = await manager.kachel_faces.call('GET', f'/offen/{quote(ident, safe="")}.jpg', limit=MAX_PICTURE)
                body = await asyncio.to_thread(jpeg, raw, (SIDE, SIDE)) if status == 200 else None
            except Away:
                pass
            except Exception as error:  # noqa: BLE001 - not a picture
                LOG.info('Who rings: a cut-out could not be read (%s)', type(error).__name__)
        if not body:
            raise web.HTTPNotFound()
        return web.Response(body=body, content_type='image/jpeg', headers={'Cache-Control': 'no-store'})

    async def decide(request):
        """A name for the face (POST {name}), or it is not remembered (DELETE)."""
        ident, name = face_id(request.match_info['id']), None
        try:
            if ident is None:
                raise ValueError('gone')
            if request.method == 'POST':
                body = await request.json()
                name = person(body.get('name') if isinstance(body, dict) else None)
                if name is None:
                    raise ValueError('name')
            raw = await _tell(manager, _keeper(manager), ident, request.method, {'name': name} if name else None)
        except ValueError as error:
            raise said(error) from None
        return web.json_response({'name': _kept(raw, name)} if name else {})

    app.router.add_get('/api/kachel/faces/rings', rings)
    app.router.add_put('/api/kachel/faces/rings', rings)
    app.router.add_get('/api/kachel/faces/open', waiting)
    app.router.add_get('/api/kachel/faces/open/{id}.jpg', picture)
    app.router.add_post('/api/kachel/faces/open/{id}', decide)
    app.router.add_delete('/api/kachel/faces/open/{id}', decide)
    app.router.add_get('/api/kachel/faces', get)
    app.router.add_put('/api/kachel/faces', put)
    app.router.add_post('/api/kachel/faces/check', check)
