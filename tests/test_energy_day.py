"""Kachel Manager: the day's energy for a Kachel tablet's energy tile (energy_day, W6 P6), and no forecast day already gone."""
import asyncio
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import core  # noqa: E402
import energy_day as ed  # noqa: E402

TZ = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 15, 14, 0, tzinfo=TZ)
PREFS = {'energy_sources': [
    {'type': 'solar', 'stat_energy_from': 'sensor.pv_energy', 'config_entry_solar_forecast': ['fc1']},
    {'type': 'grid', 'flow_from': [{'stat_energy_from': 'sensor.grid_in'}], 'flow_to': [{'stat_energy_to': 'sensor.grid_out'}]},
    {'type': 'grid', 'stat_energy_from': 'sensor.grid_in2', 'stat_energy_to': None},
    {'type': 'battery', 'stat_energy_from': 'sensor.bat_out', 'stat_energy_to': 'sensor.bat_in'}]}
STATS = {'sensor.pv_energy': [{'change': 6.2}], 'sensor.grid_in': [{'change': 3.0}], 'sensor.grid_in2': [{'change': 0.5}],
         'sensor.grid_out': [{'change': 2.0}], 'sensor.bat_out': [{'change': 1.5}], 'sensor.bat_in': [{'change': 2.5}]}
FORECAST = {'fc1': {'wh_hours': {'2026-12-15T10:00:00+01:00': 800, '2026-12-15T11:00:00+01:00': 1200,
                                 '2026-12-16T11:00:00+01:00': 3000, '2026-12-14T11:00:00+01:00': 999}}}


class HA:
    def __init__(self):
        self.asked = []

    async def request(self, kind, **kw):
        self.asked.append((kind, kw))
        return STATS if kind == 'recorder/statistics_during_period' else FORECAST


class EnergyDay(unittest.TestCase):
    def test_ids_of_the_energy_settings_old_and_new(self):
        self.assertEqual(ed.stat_ids(PREFS), {'solar': ['sensor.pv_energy'], 'grid_in': ['sensor.grid_in', 'sensor.grid_in2'],
                                              'grid_out': ['sensor.grid_out'], 'battery_in': ['sensor.bat_in'], 'battery_out': ['sensor.bat_out']})

    def test_the_day_so_far_and_the_forecast(self):
        ha = HA()
        block = asyncio.run(ed.read(ha, PREFS, NOW))
        self.assertEqual(block, {'solar': 6.2, 'grid_in': 3.5, 'grid_out': 2.0, 'battery_in': 2.5, 'battery_out': 1.5, 'home': 6.7,
                                 'unit': 'kWh', 'forecast_today': 2.0, 'forecast_tomorrow': 3.0})
        kind, kw = ha.asked[0]
        self.assertEqual(kw['period'], 'day')
        self.assertEqual(kw['units'], {'energy': 'kWh'})
        self.assertEqual(kw['start_time'], '2026-12-15T00:00:00+01:00')

    def test_nothing_set_up(self):
        block = asyncio.run(ed.read(HA(), {}, NOW))
        self.assertEqual(block['home'], 0.0)
        self.assertIsNone(block['forecast_today'])


class GoneDays(unittest.TestCase):
    def test_a_kachel_tablet_gets_no_day_already_gone(self):
        forecast = [{'datetime': '2026-12-14T00:00:00+01:00', 'condition': 'rainy', 'temperature': 5},
                    {'datetime': '2026-12-15T00:00:00+01:00', 'condition': 'sunny', 'temperature': 6}]
        tile = {'entity': 'weather.home'}
        self.assertEqual(len(core.extras(tile, {}, forecast=forecast, tz=TZ)['days']), 2, 'as before for every other screen')
        days = core.extras(tile, {}, forecast=forecast, tz=TZ, gone_before=date(2026, 12, 15))['days']
        self.assertEqual([d['c'] for d in days], ['sunny'])


if __name__ == '__main__':
    unittest.main()
