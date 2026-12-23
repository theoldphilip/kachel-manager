"""Kachel Manager: whether a heat pump makes more hot water, and how long, travel with its tile (kachel_hot_water.py).
The registry entries have the shape of Home Assistant's nibe_heatpump; ids and names are made up."""
from manager_fixtures import with_screen_grid
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_hot_water as water  # noqa: E402

HAS_AIOHTTP = importlib.util.find_spec('aiohttp') is not None
HOURS, STATUS, MINUTES = 'number.pump_hours', 'sensor.pump_status', 'number.pump_minutes'


def pump(name='pump', device='d-pump'):
    """(states, registry entries) of one pump that makes more hot water for another 37 minutes."""
    ids = {f'number.{name}_hours': ('40698', '1.0'), f'sensor.{name}_status': ('31079', '1'),
           f'number.{name}_minutes': ('40226', '37.0'), f'sensor.{name}_top': ('30009', '51.2')}
    return ({eid: {'state': state, 'attributes': {}} for eid, (_, state) in ids.items()},
            [{'entity_id': eid, 'platform': 'nibe_heatpump', 'device_id': device, 'unique_id': f'{device}-{register}'}
             for eid, (register, _) in ids.items()])


class Block(unittest.TestCase):
    def setUp(self):
        self.states, self.device = pump()

    def said(self, **states):
        for name, state in states.items():
            self.states[{'status': STATUS, 'minutes': MINUTES}[name]] = {'state': state}
        return water.block(HOURS, self.device, self.states)

    def test_running_and_off(self):
        self.assertEqual(self.said(), {'status': '1', 'minutes': 37})
        self.assertEqual(self.said(status='0', minutes='0.0'), {'status': '0', 'minutes': 0})
        # Ended, but the pump still runs on: both as the pump says them.
        self.assertEqual(self.said(status='1.0', minutes='0'), {'status': '1', 'minutes': 0})

    def test_a_pump_that_does_not_answer(self):
        self.assertEqual(self.said(status='unavailable', minutes='unavailable'), {'status': 'unavailable'})
        self.assertEqual(self.said(status='unknown', minutes='12'), {'status': 'unknown', 'minutes': 12})
        for odd in ('nan', 'inf', '-3', '1.5', '', None):
            self.assertEqual(self.said(status='1', minutes=odd), {'status': '1'}, odd)
        self.assertEqual(self.said(status='Running'), {'status': 'Running'}, 'never taken for running or off')

    def test_missing_or_disabled_registers(self):
        self.device[1]['disabled_by'] = 'user'
        self.assertEqual(self.said(), {'status': 'unavailable', 'minutes': 37})
        self.assertEqual(water.block(HOURS, self.device[:1], self.states), {'status': 'unavailable'})
        self.assertEqual(water.block(HOURS, self.device, {}), {'status': 'unavailable'})

    def test_only_that_register_of_that_integration(self):
        self.assertIsNone(water.block(MINUTES, self.device, self.states))
        self.assertIsNone(water.block(STATUS, self.device, self.states))
        self.assertIsNone(water.block(HOURS, [], self.states))
        for item in self.device:
            item['platform'] = 'mqtt'
        self.assertIsNone(water.block(HOURS, self.device, self.states))

    def test_the_registers_are_told_without_a_unique_id_too(self):
        device = [{'entity_id': f'{domain}.x_{register}', 'platform': 'nibe_heatpump'}
                  for domain, register in (('number', '40698'), ('sensor', '31079'))]
        self.assertEqual(water.block('number.x_40698', device, {'sensor.x_31079': {'state': '0'}}), {'status': '0'})


@unittest.skipUnless(HAS_AIOHTTP, 'Run using .venv-portal/bin/python for server tests')
class Sync(unittest.IsolatedAsyncioTestCase):
    async def test_the_tile_carries_it_and_a_change_wakes_the_sync(self):
        import test_scaling
        from server import Manager
        states, device = pump()
        others, other = pump('second', 'd-second')
        others['sensor.second_status']['state'] = '0'
        with tempfile.TemporaryDirectory() as tmp:
            ha = test_scaling.fake_ha(firmware='0.2.50')
            ha.registry = ha.registry + device + other + [{'entity_id': 'number.plain', 'platform': 'demo', 'device_id': 'd3'}]
            ha.states.update({**states, **others, 'number.plain': {'state': '4', 'attributes': {}}})
            m = Manager(with_screen_grid(ha), Path(tmp) / 'screens.json')
            m.save('text.screen', {'title': 'Bath', 'tiles': [{'entity': HOURS, 'name': ''}, {'entity': 'number.plain', 'name': ''}]})
            self.assertTrue({HOURS, STATUS, MINUTES} <= m.watched_entities())
            self.assertFalse({'sensor.second_status', 'sensor.pump_top'} & m.watched_entities())
            tiles = m.layouts['text.screen']['tiles']
            first = await m.tile_message(0, tiles[0])
            self.assertEqual((first['state'], first['x']['hw']), ('1.0', {'status': '1', 'minutes': 37}))
            # Home Assistant's range is -128 to 127: no slider and no steps may reach the pump from this tile.
            wide = {'min': -128, 'max': 127, 'step': 1, 'mode': 'box'}
            for eid in (HOURS, 'number.plain'):
                ha.states[eid] = {**ha.states[eid], 'attributes': wide}
            slider = {**tiles[0], 'options': {'controls': 'slider', 'inline': 'slider', 'tap': 'none'}}
            for tile in (tiles[0], slider):
                sent = await m.tile_message(0, tile)
                self.assertEqual((sent['a'], sent['x']['hw']['status']), ({}, '1'))
                self.assertFalse({'controls', 'inline'} & set(sent.get('o') or {}))
            self.assertEqual((await m.tile_message(0, slider))['o']['tap'], 'none')
            self.assertEqual((await m.tile_message(1, tiles[1]))['a'], {'min': -128, 'max': 127, 'step': 1}, 'others keep theirs')
            first = await m.tile_message(0, tiles[0])
            ha.states[MINUTES] = {'state': '36', 'attributes': {}}
            self.assertNotEqual(await m.tile_message(0, tiles[0]), first, 'a minute less is a new message')
            self.assertNotIn('hw', (await m.tile_message(1, tiles[1])).get('x', {}))
            self.assertEqual(m.related_entities({'entity': 'number.plain'}), ())


if __name__ == '__main__':
    unittest.main()
