"""Kachel Manager: the tablet's extras, each idea on or off on its own (Philip, 2026-12-15: "every new idea can be turned
off by itself"), under Functions → Extras. Formats agreed with wohnzimmer-app.

IDEAS is the list: one entry per idea, its sub-points beside it. A new idea is one more entry (and its two texts in the
translations, editor.kachel_functions.extras.<key>). Everything is on unless turned off: stored are only what is off,
`functions.extras` = {idea: {"on": false} | {sub: false, …}}; the tablet gets every idea written out (`full`), a sub-point
of an idea that is off as off too.
"""
import math
import re

# (idea, its sub-points). A1 the morning's overview, A2 "leaving soon" with its gong and the car's climate set by itself.
IDEAS = (
    ('morning', ()),
    ('leave', ('gong', 'car_climate')),
    # The ideas' build (Philip 2026-12-15 20:14, formats agreed with wohnzimmer-app for 4.0.1-b13): A3 the shopping list,
    # A4 the bins the evening before, A5 birthdays, A6 the guests' Wi-Fi, B2 a window open too long, B3 the front door's
    # camera, B4 welcome back, B5 rain soon, C1 the traffic light tile, C2 the charge plan, C4 the month's review, D1 photos.
    ('shopping', ()),
    ('bins_eve', ()),
    ('birthdays', ()),
    ('guest_wifi', ()),
    ('window_open', ()),
    ('door_cam', ()),
    ('welcome_back', ()),
    ('rain_soon', ()),
    ('pv_light', ()),
    ('charge_plan', ()),
    ('month_review', ()),
    ('photo_frame', ()),
    # B7 (Philip 2026-12-16 "Ja"): the parcels' briefing – a note at the doorbell when a parcel is due today, the evening's list.
    ('parcel_brief', ('doorbell', 'evening')),
    # A football club's match on the screensaver (Philip 2026-12-23, kachel_football); nothing without a club.
    ('football', ()),
    # Headlines on the screensaver (wish of 2026-12-27, kachel_news), with their pictures or without.
    ('news', ('pictures',)),
    # Four more cards on the screensaver (wish of 2026-12-27, kachel_cards): the bins, a weather warning, what is still open
    # in the evening, the car's charge against the day's ways.
    ('card_bins', ()),
    ('card_warning', ()),
    ('card_house', ()),
    ('card_trip', ()),
    # Two pills in the kitchen tablet's top bar (wish of 2026-12-27): whether the house is ready for the night, and that the
    # bathroom is taken (its source bath_busy), never by whom.
    ('good_night', ()),
    ('bath_busy', ()),
)
SUBS = dict(IDEAS)

# The values of an idea (functions.extra_values, {idea: {name: value}}): each (kind, default, low, high). Kept and sent
# are only values set and not the default; the tablet takes its default for one that is missing.
VALUES = {
    'bins_eve': {'at': ('time', '19:00', '15:00', '22:00')},
    'parcel_brief': {'at': ('time', '18:00', '12:00', '22:00')},
    'window_open': {'minutes': ('int', 30, 5, 240), 'below': ('number', 12, -20, 30)},
    'card_bins': {'at': ('time', '17:00', '12:00', '22:00')},
    'card_warning': {'level': ('int', 2, 1, 4)},
    'card_house': {'at': ('time', '20:00', '15:00', '23:00'), 'minutes': ('int', 10, 0, 240)},
    'card_trip': {'reserve': ('int', 30, 0, 200)},
    'good_night': {'from': ('time', '22:30', '18:00', '23:59'), 'to': ('time', '06:00', '00:00', '12:00')},
    'pv_light': {'green_w': ('int', 1500, 0, 20000), 'yellow_w': ('int', 300, 0, 20000), 'cheap': ('number', 0.20, 0, 1)},
}
_TIME = re.compile(r'^([01][0-9]|2[0-3]):[0-5][0-9]$')


def clean(value):
    """functions.extras as kept: only what is off, {idea: {"on": False}} or {idea: {sub: False}}; None when all is on.
    ValueError for an idea or a sub-point not in IDEAS, or a value that is not true or false."""
    if value in (None, {}):
        return None
    if not isinstance(value, dict):
        raise ValueError('extras')
    out = {}
    for idea, parts in value.items():
        if idea not in SUBS or not isinstance(parts, dict):
            raise ValueError('extras')
        off = {}
        for part, on in parts.items():
            if (part != 'on' and part not in SUBS[idea]) or not isinstance(on, bool):
                raise ValueError('extras')
            if not on:
                off[part] = False
        if off.get('on') is False:
            off = {'on': False}
        if off:
            out[idea] = off
    return out or None


def offered(hello):
    """The ideas a device's hello lists (`extras`, with the feature word "extras"), as far as IDEAS knows them, in its order."""
    listed = hello.get('extras') if isinstance(hello, dict) else None
    return [idea for idea, _ in IDEAS if isinstance(listed, list) and idea in listed]


def full(kept, ideas=None):
    """The ideas written out for the tablet, `ideas` those it offered (all when None): {idea: {"on": bool, sub: bool, …}};
    a sub-point of an idea that is off is off."""
    kept = kept or {}
    out = {}
    for idea, subs in IDEAS:
        if ideas is not None and idea not in ideas:
            continue
        mine = kept.get(idea) or {}
        on = mine.get('on', True) is not False
        out[idea] = {'on': on, **{sub: on and mine.get(sub, True) is not False for sub in subs}}
    return out


def _value(spec, value):
    kind, _, low, high = spec
    if kind == 'time':
        if not isinstance(value, str) or not _TIME.match(value) or not low <= value <= high:
            raise ValueError('extra_values')
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError('extra_values')
    if kind == 'int':
        if value != int(value):
            raise ValueError('extra_values')
        return int(value)
    return round(float(value), 3)


def clean_values(value):
    """functions.extra_values as kept: {idea: {name: value}} for values set and not the default; None for none.
    ValueError for an idea or a name not in VALUES, or a value out of its kind or range."""
    if value in (None, {}):
        return None
    if not isinstance(value, dict):
        raise ValueError('extra_values')
    out = {}
    for idea, values in value.items():
        if idea not in VALUES or not isinstance(values, dict):
            raise ValueError('extra_values')
        kept = {}
        for name, given in values.items():
            if name not in VALUES[idea]:
                raise ValueError('extra_values')
            if given in (None, ''):
                continue
            given = _value(VALUES[idea][name], given)
            if given != VALUES[idea][name][1]:
                kept[name] = given
        if kept:
            out[idea] = kept
    return out or None


def values_for(kept, ideas=None):
    """The values as the tablet gets them: only those of the ideas it offered (all when None)."""
    return {idea: dict(v) for idea, v in (kept or {}).items() if idea in VALUES and (ideas is None or idea in ideas)}
