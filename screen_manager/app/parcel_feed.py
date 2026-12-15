"""Kachel Manager: a parcel sensor's parcels for a Kachel device's parcel page (W6 P2, agreed with wohnzimmer-app
2026-12-14, postfach …-p3-p6-formate-bestaetigt.md).

The tile of a sensor whose attribute `parcels` is a list (the Parcel Aggregator's `sensor.<name>_incoming_parcels`)
carries `x.parcels`: per parcel {carrier, barcode, status, text, item, sender, from, to, pickup, done}, those on the way
first, then those its twin `…_delivered_parcels` says came within KEEP_HOURS, with status "delivered" and `done` the time
they came. As the tablet's own template did (echod display/tessera_parcels.go, parcelTemplate), which needed a token:
- `text` is the order status of the parcel's own sensor (the sensor whose attribute `barcode` is the parcel's and that has
  `raw`), else the parcel's `raw_status`;
- `item` is the first of that sensor's `raw.items` (or `raw.contents`);
- `from`/`to` are `planned_from`/`planned_to` as given (RFC 3339) or "".
At most MAX parcels, and as many as fit BUDGET bytes (a state message is 4096 bytes at most).
"""
import json
from datetime import datetime, timedelta

MAX = 20
# Room for the list in the tile's state message, which stays under 4096 bytes (page_delivery.MAX_MESSAGE) with its name,
# entity, state and attributes, as the calendar's (calendar_feed.BUDGET): parcels that do not fit are left out, the latest
# first, and long texts are cut before that.
BUDGET = 2600
KEEP_HOURS = 24
INCOMING, DELIVERED = '_incoming_parcels', '_delivered_parcels'
FEATURE = 'functions'  # only a Kachel tablet (its hello names `functions`) draws the parcel page


def wanted(entity, attributes):
    return isinstance(entity, str) and entity.startswith('sensor.') and isinstance((attributes or {}).get('parcels'), list)


def _text(value, limit=200):
    return value[:limit] if isinstance(value, str) else ''


def _raw_by_barcode(states):
    out = {}
    for entity, state in (states or {}).items():
        if not entity.startswith('sensor.'):
            continue
        attrs = (state or {}).get('attributes') or {}
        code, raw = attrs.get('barcode'), attrs.get('raw')
        if isinstance(code, str) and code and isinstance(raw, dict) and code not in out:
            out[code] = raw
    return out


def _item(raw):
    items = raw.get('items')
    if not isinstance(items, list) or not items:
        items = raw.get('contents') if isinstance(raw.get('contents'), list) else []
    first = items[0] if items else ''
    if isinstance(first, dict):
        first = first.get('name') or first.get('title') or ''
    return _text(str(first) if first not in (None, '') else '')


def _when(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        at = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return at if at.tzinfo else None


def parcels(entity, states, now):
    """The list for `entity`'s tile, `now` an aware datetime."""
    attrs = ((states or {}).get(entity) or {}).get('attributes') or {}
    raws = _raw_by_barcode(states)
    out = []
    for p in attrs.get('parcels') or ():
        if not isinstance(p, dict):
            continue
        code = str(p.get('barcode') or '')
        raw = raws.get(code, {})
        out.append({'carrier': _text(str(p.get('carrier') or ''), 40), 'barcode': _text(code, 60),
                    'status': _text(str(p.get('status') or ''), 40),
                    'text': _text(raw.get('order_status') or p.get('raw_status') or ''), 'item': _item(raw),
                    'sender': _text(p.get('sender'), 80), 'from': _text(p.get('planned_from'), 40),
                    'to': _text(p.get('planned_to'), 40), 'pickup': p.get('pickup') is True})
    if entity.endswith(INCOMING):
        came = ((states or {}).get(entity[:-len(INCOMING)] + DELIVERED) or {}).get('attributes') or {}
        for p in came.get('parcels') or ():
            at = _when(p.get('delivered_at')) if isinstance(p, dict) else None
            if at is None or not (now - at < timedelta(hours=KEEP_HOURS) and now >= at - timedelta(hours=1)):
                continue
            code = str(p.get('barcode') or '')
            raw = raws.get(code, {})
            out.append({'carrier': _text(str(p.get('carrier') or ''), 40), 'barcode': _text(code, 60), 'status': 'delivered',
                        'text': _text(p.get('raw_status')), 'item': _item(raw), 'sender': _text(p.get('sender'), 80),
                        'from': '', 'to': '', 'pickup': False, 'done': at.isoformat()})
    return fit(out[:MAX])


def size(items):
    return len(json.dumps(items, ensure_ascii=False, separators=(',', ':')).encode())


def fit(items):
    """The list within BUDGET: texts cut to a short line first, then parcels left out from the end."""
    if size(items) <= BUDGET:
        return items
    items = [{**p, 'text': p['text'][:60], 'item': p['item'][:40], 'sender': p['sender'][:30]} for p in items]
    while items and size(items) > BUDGET:
        items.pop()
    return items
