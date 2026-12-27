"""Kachel Manager: a Kachel device asks, this app answers (W6, agreed with wohnzimmer-app 2026-12-14,
postfach …-p2-p6-absprache.md, …-p3-p6-formate-bestaetigt.md, …-p2-kamera-live.md).

The device has no Home Assistant token. Where it needs something it cannot follow through its states, it fires the event
`screen_ask` (esphome.screen_ask, or kachel.screen_ask read as its twin) with {id, what, args} – `args` an object or its
JSON text, as an ESPHome event carries only text – and this app answers in the device's session:

    {"op":"answer","id":…,"what":…,"ok":true,"data":{…}}   or   {"op":"answer","id":…,"what":…,"ok":false,"error":"…"}

What it may ask (ASKS), each a handler `async (manager, inbox, screen, args) -> data`, ValueError(word) for a refusal:
- `live` {entity, room:"WxH"} → {url, seconds}: a camera's stream on the camera port (`/camera/<token>.mjpeg`, live_stream,
  multipart JPEG), for the full view of a camera or a ring; without `entity` the camera of the last notice
  (kachel_notify with a camera), so a ring's card opens it live;
- `picture` {entity, room:"WxH"} → {url, seconds}: a link to the camera's (or a player's cover's) picture as it is at
  each load (`.jpg`, picture_links), so the device loads the same link again every few seconds while it shows it.
An entity may be asked for when it is on one of the device's own pages, or a camera of a recent ring or notice
(Manager.alert_cameras): never any other.
`check` and `travel` (P5) are kachel_check's; `football` is kachel_football's; `news` is kachel_news's; `cards` is kachel_cards's; `faces`, `face_name` and `face_drop` (who rang?) are kachel_faces's;
`moments` is kachel_moments's, `radio` kachel_radio's.
"""
import asyncio
import json
import logging
import re
import time

import live_stream
import kachel_proxy
import picture_links
import picture_question as pq
from picture_service import Recipe

LOG = logging.getLogger('screen_manager')

EVENT = 'esphome.screen_ask'
_ID = re.compile(r'^[A-Za-z0-9_.:-]{1,40}$')
_WHAT = re.compile(r'^[a-z_]{1,24}$')
STILL_SIDE = pq.MAX_SIDE


def args_of(body):
    value = body.get('args')
    if isinstance(value, str):
        try:
            value = json.loads(value) if value.strip() else {}
        except ValueError:
            return None
    return value if isinstance(value, dict) else ({} if value is None else None)


def entities_of(manager, inbox):
    layout = (getattr(manager, 'layouts', None) or {}).get(inbox) or {}
    out = set()
    for tile in layout.get('tiles') or ():
        if isinstance(tile, dict) and isinstance(tile.get('entity'), str):
            out.add(tile['entity'])
    return out


CAMERA_DOMAINS = ('camera', 'image')


def own_cameras(manager, inbox):
    """0.3.34 (T510 16.12.: "picture refused (entity)" at the doorbell): cameras that are this device's own without being on
    its pages: one chosen for any of its sources (door_cam …), and those on the same Home Assistant device as the doorbell
    it watches itself (functions.notices.doorbell, e.g. event.doorbird_doorbell → camera.doorbird_live)."""
    out = set()
    keeper = getattr(manager, 'kachel_sources', None)
    if keeper is not None:
        out |= {e for e in keeper.get(inbox)['sources'].values() if isinstance(e, str) and e.split('.', 1)[0] in CAMERA_DOMAINS}
    functions = getattr(manager, 'kachel_functions', None)
    bell = ((functions.get(inbox) if functions is not None else {}).get('notices') or {}).get('doorbell')
    if isinstance(bell, str):
        items = [i for i in getattr(manager.ha, 'registry', None) or () if isinstance(i, dict) and isinstance(i.get('entity_id'), str)]
        device = next((i.get('device_id') for i in items if i['entity_id'] == bell and i.get('device_id')), None)
        if device:
            out |= {i['entity_id'] for i in items if i.get('device_id') == device and i['entity_id'].split('.', 1)[0] in CAMERA_DOMAINS}
    return out


def may_show(manager, inbox, entity):
    if entity in entities_of(manager, inbox) or entity in own_cameras(manager, inbox):
        return True
    seen = (getattr(manager, 'alert_cameras', None) or {}).get(entity)
    return seen is not None and time.monotonic() - seen <= picture_links.STILL_SECONDS


def room(args, default=(1280, 800)):
    text = args.get('room')
    if text in (None, ''):
        return default
    found = live_stream.room_of(str(text))
    if found is None:
        raise ValueError('room')
    return found


def chosen(manager, inbox, key, domains):
    """The entity chosen for a source the device offered (kachel_sources), when it is of one of `domains`: else None."""
    keeper = getattr(manager, 'kachel_sources', None)
    if not isinstance(key, str) or keeper is None:
        return None
    offered = {s.get('key') for s in (keeper.offered.get(inbox) or {}).get('sources') or [] if isinstance(s, dict)}
    entity = keeper.get(inbox)['sources'].get(key) if key in offered else None
    return entity if isinstance(entity, str) and entity.split('.', 1)[0] in domains else None


# 0.3.35 (T510 16.12.: "kachel manager picture: 404 Not Found"): the Kachel Manager has no port on the LAN (config.yaml),
# so a link on the camera port (link_base, :8098) reaches Tessera's, which knows no token of ours. A camera's still and
# stream come from Home Assistant itself instead, through the Kachel integration's `kachel.camera_link` (as kachel_notices
# does since 0.8.0): a random, time-limited address under /api/kachel/camera/<token>/, no token on the device.
HA_PICTURE_SECONDS = 300
HA_STREAM_SECONDS = 600
CONFIRM_WAIT = 10.0    # an ask waits this long for its session (0.3.39)
CONFIRM_STEP = 0.25


async def ha_link(manager, entity, seconds):
    """{picture, stream} of `entity` from kachel.camera_link, or None when Home Assistant cannot give one."""
    call = getattr(manager.ha, 'call_answer', None) if getattr(manager, 'ha', None) is not None else None
    if call is None:
        return None
    try:
        answer = await call('kachel', 'camera_link', {'entity_id': entity, 'seconds': seconds})
    except Exception as error:  # noqa: BLE001 - integration before 0.8.0, camera away
        LOG.warning('kachel_ask: no camera link for %s from Home Assistant (%s)', entity, error)
        return None
    return answer if isinstance(answer, dict) else None


async def live(manager, inbox, screen, args):
    # B3 (0.3.30): `source` names a camera chosen as one of the device's sources, the front door's on a tap.
    if args.get('source') is not None:
        entity = chosen(manager, inbox, args.get('source'), ('camera',))
        if entity is None:
            raise ValueError('source')
        # The device may name the camera too (wohnzimmer-app, its camera way): then it must be the source's own.
        if args.get('entity') not in (None, '', entity):
            raise ValueError('entity')
    else:
        entity = args.get('entity') or getattr(manager, 'kachel_last_camera', None)
        if not pq.valid_entity(entity, ('camera',)) or not may_show(manager, inbox, entity):
            raise ValueError('entity')
    box = room(args)
    sound = bool((manager.caps_of_screen(screen) or {}).get('speaker')) if hasattr(manager, 'caps_of_screen') else False
    # 0.3.36 (T510 16.12. hung at "Verbinde mit Haustür…"): camera_link's stream is Home Assistant's still stream – a
    # Doorbird gives a new picture about every 23 s there, and its parts are cut at "--frameboundary" while the head names
    # that as the boundary (a strict reader finds no part). Our own live stream (the camera's video, boundary "frame") goes
    # through kachel.picture_link instead, wherever the integration offers it.
    if kachel_proxy.is_kachel(screen) and kachel_proxy.offered(manager):
        token = manager.live.link(entity, box, sound=sound, screen=inbox)
        own = f'{kachel_proxy.address()}/camera/{token}.mjpeg'
        url = await kachel_proxy.one(manager, screen, own, live_stream.LINK_SECONDS)
        if url != own:
            return {'url': url, 'seconds': live_stream.LINK_SECONDS}
    found = await ha_link(manager, entity, HA_STREAM_SECONDS)
    if found and isinstance(found.get('stream'), str):
        return {'url': found['stream'], 'seconds': HA_STREAM_SECONDS}
    base = await manager.link_base(screen)
    if not base:
        raise ValueError('no_address')
    token = manager.live.link(entity, box, sound=sound, screen=inbox)
    url = await kachel_proxy.one(manager, screen, f'{base}/camera/{token}.mjpeg', live_stream.LINK_SECONDS)
    return {'url': url, 'seconds': live_stream.LINK_SECONDS}


async def picture(manager, inbox, screen, args):
    # 0.3.34: `source` as with `live` (the door's camera chosen for door_cam); a named entity must then be the source's own.
    if args.get('source') is not None:
        entity = chosen(manager, inbox, args.get('source'), CAMERA_DOMAINS)
        if entity is None:
            raise ValueError('source')
        if args.get('entity') not in (None, '', entity):
            raise ValueError('entity')
    else:
        entity = args.get('entity')
        if not pq.valid_entity(entity, pq.CAMERA_DOMAINS + pq.COVER_DOMAINS) or not may_show(manager, inbox, entity):
            raise ValueError('entity')
    w, h = room(args)
    if entity.startswith('camera.'):
        found = await ha_link(manager, entity, HA_PICTURE_SECONDS)
        if found and isinstance(found.get('picture'), str):
            return {'url': found['picture'], 'seconds': HA_PICTURE_SECONDS}
    scale = min(1.0, STILL_SIDE / max(w, h))
    box = (max(16, int(w * scale)), max(16, int(h * scale)))
    base = await manager.link_base(screen)
    if not base:
        raise ValueError('no_address')
    kind = 'cover' if entity.startswith('media_player.') else 'camera'
    question = pq.Question(pq.Owner('alert'), (pq.Source(kind, entity),), box, (pq.Place(0, 0, *box, fit='cover'),),
                           formats=('jpeg',))
    token = manager.links.add(recipe=Recipe(inbox, question), suffix='jpg')
    url = await kachel_proxy.one(manager, screen, f'{base}/camera/{token}.jpg', picture_links.LINK_SECONDS)
    return {'url': url, 'seconds': picture_links.LINK_SECONDS}


async def _check(manager, inbox, screen, args):
    import kachel_check
    return await kachel_check.check(manager, inbox, screen, args)


async def _travel(manager, inbox, screen, args):
    import kachel_check
    return await kachel_check.travel(manager, inbox, screen, args)


# `todo` (wohnzimmer-app 2026-12-15): the open items of a to-do list the device offered as a source and
# Philip chose for it, never any other list. args {source} → data {items: [{uid, summary}]}, in the list's order, the
# last TODO_LAST; errors "source" (none chosen, or not a to-do list) and "entity" (Home Assistant has no items).
TODO_LAST = 31
TODO_BYTES = 3400


async def _todo(manager, inbox, screen, args):
    key = args.get('source')
    keeper = getattr(manager, 'kachel_sources', None)
    if not isinstance(key, str) or keeper is None:
        raise ValueError('source')
    offered = {s.get('key') for s in (keeper.offered.get(inbox) or {}).get('sources') or [] if isinstance(s, dict)}
    entity = keeper.get(inbox)['sources'].get(key) if key in offered else None
    if not isinstance(entity, str) or not entity.startswith('todo.'):
        raise ValueError('source')
    todos = getattr(manager, 'todos', None)
    items = todos.of(entity) if todos is not None else None
    if items is None:
        try:
            answer = await manager.ha.request('todo/item/list', entity_id=entity)
        except Exception:  # noqa: BLE001 - Home Assistant away, no such list
            raise ValueError('entity') from None
        if not isinstance(answer, dict) or not isinstance(answer.get('items'), list):
            raise ValueError('entity')
        items = answer['items']
    rows = [{'uid': str(i.get('uid') or '')[:64], 'summary': str(i.get('summary') or '')[:120]}
            for i in items if isinstance(i, dict) and i.get('status', 'needs_action') == 'needs_action'][-TODO_LAST:]
    # The answer is one message of the session: the oldest go first when the lines are long.
    while rows and len(json.dumps(rows, ensure_ascii=False).encode()) > TODO_BYTES:
        rows.pop(0)
    return {'items': rows}


async def _events(manager, inbox, screen, args):
    import kachel_ideas
    return await kachel_ideas.events(manager, inbox, args)


async def _guest_wifi(manager, inbox, screen, args):
    import kachel_ideas
    return kachel_ideas.guest_wifi(manager, inbox)


async def _month_review(manager, inbox, screen, args):
    import kachel_ideas
    return await kachel_ideas.month_review(manager, inbox, args)


async def _photos(manager, inbox, screen, args):
    import kachel_ideas
    return await kachel_ideas.photos(manager, inbox, screen, args, room(args))


async def _football(manager, inbox, screen, args):
    import kachel_football
    return await kachel_football.football(manager, inbox, screen, args)


async def _news(manager, inbox, screen, args):
    import kachel_news
    return await kachel_news.news(manager, inbox, screen, args)


async def _cards(manager, inbox, screen, args):
    import kachel_cards
    return await kachel_cards.cards(manager, inbox, screen, args)


async def _faces(manager, inbox, screen, args):
    import kachel_faces
    return await kachel_faces.faces(manager, inbox, screen, args)


async def _face_name(manager, inbox, screen, args):
    import kachel_faces
    return await kachel_faces.face_name(manager, inbox, screen, args)


async def _face_drop(manager, inbox, screen, args):
    import kachel_faces
    return await kachel_faces.face_drop(manager, inbox, screen, args)


async def _moments(manager, inbox, screen, args):
    import kachel_moments
    return await kachel_moments.act(manager, inbox, screen, args)


async def _radio(manager, inbox, screen, args):
    import kachel_radio
    return await kachel_radio.act(manager, inbox, screen, args)


ASKS = {'live': live, 'picture': picture, 'check': _check, 'travel': _travel, 'todo': _todo, 'events': _events,
        'guest_wifi': _guest_wifi, 'month_review': _month_review, 'photos': _photos, 'football': _football, 'news': _news, 'cards': _cards,
        'faces': _faces, 'face_name': _face_name, 'face_drop': _face_drop, 'moments': _moments, 'radio': _radio}


async def answer(manager, body):
    """Answer one ask; True when the answer went out."""
    if not isinstance(body, dict):
        return False
    ask_id, what = str(body.get('id') or ''), str(body.get('what') or '')
    if not _ID.match(ask_id) or not _WHAT.match(what):
        LOG.info('An ask without a usable id or what was ignored')
        return False
    import kachel_sources
    inbox = kachel_sources.screen_of_device(manager, body.get('device_id'))
    if inbox is None:
        LOG.info('An ask came from a device this app does not know (%s)', body.get('device_id'))
        return False
    # 0.3.39 (T510 17.12. 10:13:22, live refused): an ask that comes as the session is made again (a new hello, the pages
    # on their way) waits up to CONFIRM_WAIT for it, instead of going unanswered while the device waits.
    waited = 0.0
    while True:
        sender = manager.page_senders.get(inbox)
        if sender is not None and sender.session and sender.confirmed:
            break
        if waited >= CONFIRM_WAIT:
            LOG.info('%s: asked %s before its session was confirmed (waited %.0f s)', inbox, what, waited)
            return False
        await asyncio.sleep(CONFIRM_STEP)
        waited += CONFIRM_STEP
    args = args_of(body)
    message = {'op': 'answer', 'id': ask_id, 'what': what}
    handler = ASKS.get(what)
    if handler is None or args is None:
        message.update(ok=False, error='unknown' if handler is None else 'args')
    else:
        try:
            message.update(ok=True, data=await handler(manager, inbox, manager.screen(inbox), args))
        except ValueError as error:
            message.update(ok=False, error=str(error) or 'refused')
    if not message['ok']:
        LOG.info('%s: ask %s refused (%s)', sender.name or inbox, what, message['error'])
    return bool(await sender.auxiliary(message, session=sender.session, revision=sender.confirmed))


async def loop(manager):
    """The devices' asks (HA client's kachel_ask_events): each on its own, so a slow one does not hold the next."""
    queue = manager.ha.kachel_ask_events
    while True:
        body = await queue.get()
        task = asyncio.ensure_future(_one(manager, body))
        task.add_done_callback(lambda _: None)


async def _one(manager, body):
    try:
        await answer(manager, body)
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 - one failed ask must not stop the next
        LOG.warning('An ask could not be answered (%s)', error)
