"""Kachel Manager: the tablet's extras, each idea on or off on its own (Philip, 2026-12-15: "every new idea can be turned
off by itself"), under Functions → Extras. Formats agreed with wohnzimmer-app.

IDEAS is the list: one entry per idea, its sub-points beside it. A new idea is one more entry (and its two texts in the
translations, editor.kachel_functions.extras.<key>). Everything is on unless turned off: stored are only what is off,
`functions.extras` = {idea: {"on": false} | {sub: false, …}}; the tablet gets every idea written out (`full`), a sub-point
of an idea that is off as off too.
"""

# (idea, its sub-points). A1 the morning's overview, A2 "leaving soon" with its gong and the car's climate set by itself.
IDEAS = (
    ('morning', ()),
    ('leave', ('gong', 'car_climate')),
)
SUBS = dict(IDEAS)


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
