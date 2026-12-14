"""Kachel Manager: the day's energy for a Kachel tablet's energy tile (W6 P6, agreed with wohnzimmer-app 2026-12-14).

The energy tile (`screen.energy`) of a Kachel tablet carries `x.energy_day`:

    {solar, grid_in, grid_out, battery_in, battery_out, home, unit:"kWh", forecast_today, forecast_tomorrow}

the kWh of today so far, from midnight, by Home Assistant's Energy settings: the energy statistics of each source
(`stat_energy_from`/`stat_energy_to`, a grid's `flow_from`/`flow_to` on older Home Assistants) read as their change of
the day (recorder/statistics_during_period, period day, in kWh), `home` what the house used (what came in less what went
out), and the solar forecast of today and tomorrow in kWh (energy/solar_forecast of the solar sources' forecast entries),
None where there is none. It replaces the tablet's own reading of 13 fixed sensors (echod tessera_energy_fetch.go).
"""
from datetime import datetime, timedelta

FEATURE = 'functions'  # a Kachel tablet
SECONDS = 300


def stat_ids(prefs):
    """{solar, grid_in, grid_out, battery_in, battery_out: [statistic ids]} of the Energy settings."""
    out = {k: [] for k in ('solar', 'grid_in', 'grid_out', 'battery_in', 'battery_out')}

    def add(kind, value):
        if isinstance(value, str) and value and value not in out[kind]:
            out[kind].append(value)

    for source in (prefs or {}).get('energy_sources') or ():
        if not isinstance(source, dict):
            continue
        kind = source.get('type')
        if kind == 'solar':
            add('solar', source.get('stat_energy_from'))
        elif kind == 'grid':
            add('grid_in', source.get('stat_energy_from'))
            add('grid_out', source.get('stat_energy_to'))
            for flow in source.get('flow_from') or ():
                add('grid_in', (flow or {}).get('stat_energy_from'))
            for flow in source.get('flow_to') or ():
                add('grid_out', (flow or {}).get('stat_energy_to'))
        elif kind == 'battery':
            add('battery_out', source.get('stat_energy_from'))
            add('battery_in', source.get('stat_energy_to'))
    return out


def forecast_entries(prefs):
    out = []
    for source in (prefs or {}).get('energy_sources') or ():
        if isinstance(source, dict) and source.get('type') == 'solar':
            out += [e for e in source.get('config_entry_solar_forecast') or () if isinstance(e, str) and e not in out]
    return out


def change_of(rows):
    total = 0.0
    for row in rows or ():
        value = row.get('change') if isinstance(row, dict) else None
        if isinstance(value, (int, float)):
            total += value
    return total


def forecast_kwh(answer, entries, day):
    """kWh the forecast of `entries` gives for the local date `day` (energy/solar_forecast: {entry: {wh_hours: {iso: Wh}}})."""
    if not isinstance(answer, dict) or not entries:
        return None
    wh, any_ = 0.0, False
    for entry in entries:
        hours = ((answer.get(entry) or {}).get('wh_hours')) if isinstance(answer.get(entry), dict) else None
        for moment, value in (hours or {}).items():
            try:
                at = datetime.fromisoformat(str(moment).replace('Z', '+00:00'))
            except ValueError:
                continue
            if at.tzinfo is not None and at.astimezone(day.tzinfo).date() == day.date() and isinstance(value, (int, float)):
                wh += value
                any_ = True
    return round(wh / 1000, 2) if any_ else None


def compose(ids, stats, forecast, entries, now):
    """The block from the day's statistics (`stats`, {id: rows}) and the forecast answer; `now` aware, local."""
    out = {kind: round(sum(change_of((stats or {}).get(i)) for i in ids[kind]), 2) for kind in ids}
    out['home'] = round(max(0.0, out['solar'] + out['grid_in'] + out['battery_out'] - out['grid_out'] - out['battery_in']), 2)
    out['unit'] = 'kWh'
    out['forecast_today'] = forecast_kwh(forecast, entries, now)
    out['forecast_tomorrow'] = forecast_kwh(forecast, entries, now + timedelta(days=1))
    return out


async def read(ha, prefs, now):
    """The block now, through Home Assistant: one statistics request, one forecast request."""
    ids = stat_ids(prefs)
    every = sorted({i for kind in ids.values() for i in kind})
    stats = {}
    if every:
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        result = await ha.request('recorder/statistics_during_period', start_time=midnight.isoformat(), statistic_ids=every,
                                  period='day', types=['change'], units={'energy': 'kWh'})
        stats = result if isinstance(result, dict) else {}
    entries = forecast_entries(prefs)
    forecast = None
    if entries:
        try:
            forecast = await ha.request('energy/solar_forecast')
        except Exception:  # noqa: BLE001 - no forecast integration: None
            forecast = None
    return compose(ids, stats, forecast, entries, now)
