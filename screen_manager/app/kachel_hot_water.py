"""Kachel Manager: a NIBE heat pump's "more hot water" tile (Philip, 2026-12-23, format agreed with echo-app).

The tile holds the pump's register 40698 (Home Assistant's nibe_heatpump, a `number`: the hours to make more hot water
for). Whether it runs and how long it still does live in two other registers of the same pump, which a Kachel device
cannot read itself. They travel in the tile's extras: `hw` = {"status": "1" | "0" | "unavailable" | …, "minutes": 37}.
`status` is always there and always a text; `minutes` is left out while the pump does not say it.

Only read here. The registers are told by their number, never by an entity's name.

Home Assistant gives the register the range -128 to 127, and a Kachel device draws a slider on any number with a range:
one swipe across the tile would write anything in it to the pump. Only 0, 1 and 2 may ever be sent (Philip), so the tile
goes out without its range and without controls (`fixed`), and the device has nothing to slide or to step.
"""
import math

PLATFORM = 'nibe_heatpump'
HOURS, STATUS, MINUTES = '40698', '31079', '40226'
GONE = ('unavailable', 'unknown')


def _register(item):
    """The register an entry of nibe_heatpump stands for (its unique_id ends with it), or None for any other entry."""
    if not isinstance(item, dict) or item.get('platform') != PLATFORM:
        return None
    return str(item.get('unique_id') or item.get('entity_id') or '').replace('_', '-').rsplit('-', 1)[-1]


def related(entity, device):
    """{'status': entity, 'minutes': entity} of the pump whose "more hot water" is `entity`, as far as they are there and
    enabled; None when `entity` is something else. `device`: the registry entries of its device."""
    if not entity.startswith('number.'):
        return None
    if not any(item.get('entity_id') == entity and _register(item) == HOURS for item in device or ()):
        return None
    roles = {STATUS: 'status', MINUTES: 'minutes'}
    return {roles[_register(item)]: item['entity_id'] for item in device
            if _register(item) in roles and not item.get('disabled_by')}


def _whole(value):
    """A register's state as a whole number ("37.0" is 37), or None."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if math.isfinite(number) and number == int(number) else None


def block(entity, device, states):
    """The `hw` extra of the tile `entity`, or None when it is not a pump's "more hot water"."""
    found = related(entity, device)
    if found is None:
        return None
    said = (states.get(found.get('status')) or {}).get('state')
    number = _whole(said)
    out = {'status': str(number) if number is not None else said[:32] if isinstance(said, str) and said else GONE[0]}
    minutes = _whole((states.get(found.get('minutes')) or {}).get('state'))
    if minutes is not None and minutes >= 0:
        out['minutes'] = minutes
    return out


def fixed(message):
    """Take the range and the controls out of the tile's state message, so no slider and no steps are drawn for it."""
    for key in ('min', 'max', 'step'):
        message.get('a', {}).pop(key, None)
    for key in ('controls', 'inline'):
        message.get('o', {}).pop(key, None)
