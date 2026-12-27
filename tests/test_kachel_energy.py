"""Kachel Manager: solar power and the car on the screensaver (kachel_energy.py). Sensors and values are made up."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager' / 'app'))

import kachel_config as kc  # noqa: E402
import kachel_energy as ke  # noqa: E402
import kachel_functions as kf  # noqa: E402
import kachel_sources as ks  # noqa: E402

BOX = 'text.bad'
NOW = 1799650800.0
SETUP = {'solar': {'now': 'sensor.dach', 'today': 'sensor.heute', 'house': 'sensor.haus', 'battery': 'sensor.speicher', 'peak': 5},
         'car': {'soc': 'sensor.auto', 'range': 'sensor.weit', 'plugged': 'binary_sensor.kabel', 'charging': 'binary_sensor.laedt',
                 'power': 'sensor.ladeleistung', 'limit': 'sensor.ziel', 'remaining': 'sensor.rest'}}


def says(value, unit=None, at=NOW):
    return {'state': str(value), 'attributes': {'unit_of_measurement': unit} if unit else {}, 'last_updated': datetime.fromtimestamp(at, timezone.utc).isoformat()}


def house():
    return {'sensor.dach': says(2.44, 'kW'), 'sensor.heute': says(8512, 'Wh'), 'sensor.haus': says(618.4, 'W'), 'sensor.speicher': says('74.0', '%'),
            'sensor.auto': says(62, '%'), 'sensor.weit': says(240.2, 'km'), 'binary_sensor.kabel': says('on'), 'binary_sensor.laedt': says('on'),
            'sensor.ladeleistung': says(7.21, 'kW'), 'sensor.ziel': says(80), 'sensor.rest': says(5700, 's')}


class Sender:
    def __init__(self, features=('energy',)):
        self.session, self.confirmed, self.features, self.sent = 's1', 'r1', features, []

    async def auxiliary(self, body, session, revision):
        self.sent.append(body)
        return True


class Settings(unittest.TestCase):
    def test_kept_whole_and_cleaning_again_changes_nothing(self):
        kept = kf.clean({'energy': SETUP})['energy']
        self.assertEqual(kept['solar'], {'on': True, **SETUP['solar']})
        self.assertEqual(ke.clean(kept), kept)
        self.assertEqual(ke.clean({'car': {'soc': 'sensor.auto'}})['solar']['peak'], ke.PEAK)
        self.assertIsNone(ke.clean({}))
        self.assertIsNone(ke.clean({'solar': {'on': True}, 'car': {}}))
        self.assertIsNone(kf.clean({'energy': {}}).get('energy'))

    def test_what_does_not_fit_is_refused(self):
        for bad in ('x', {'wind': {}}, {'solar': [1]}, {'solar': {'now': 'light.a'}}, {'solar': {'now': 'sensor.A b'}}, {'solar': {'on': 1}}, {'car': {'peak': 3}},
                    {'solar': {'peak': 0}}, {'solar': {'peak': True}}, {'solar': {'peak': '5'}}, {'car': {'plugged': 'sensor.a'}}, {'car': {'other': 'sensor.a'}}):
            with self.assertRaises(ValueError, msg=bad):
                kf.clean({'energy': bad})

    def test_a_card_needs_its_first_sensor_and_its_switch(self):
        self.assertIsNone(ke.chosen({'energy': {'solar': {'today': 'sensor.heute'}}}))
        self.assertIsNone(ke.chosen({'energy': {'solar': {'on': False, 'now': 'sensor.dach'}}}))
        self.assertIsNone(ke.chosen({'energy': {'solar': 'x'}}))
        off = ke.chosen({'energy': {**SETUP, 'car': {**SETUP['car'], 'on': False}}})
        self.assertNotIn('car', ke.message(off, house(), NOW))
        self.assertEqual(ke.watched(off), {'sensor.dach', 'sensor.heute', 'sensor.haus', 'sensor.speicher'})

    def test_a_device_says_that_it_has_them(self):
        self.assertTrue(ks.hello({'features': ['energy']})['energy'])
        self.assertNotIn('energy', ks.hello({'features': ['radio']}))


class Message(unittest.TestCase):
    def setUp(self):
        self.choice, self.states = ke.clean(SETUP), house()

    def told(self):
        return ke.message(self.choice, self.states, NOW)

    def test_in_the_units_of_the_card(self):
        self.assertEqual(self.told(), {'on': True, 'solar': {'now': 2400, 'today': 8.5, 'house': 620, 'battery': 74, 'peak': 5000},
                                       'car': {'soc': 62, 'range': 240, 'plugged': True, 'charging': True, 'power': 7200, 'limit': 80, 'done': int(NOW) + 5700}})

    def test_not_charging_says_nothing_of_the_charging(self):
        self.states |= {'binary_sensor.laedt': says('off'), 'binary_sensor.kabel': says('off')}
        self.assertEqual(self.told()['car'], {'soc': 62, 'range': 240, 'plugged': False, 'charging': False})

    def test_what_is_not_known_is_left_out(self):
        self.states |= {'sensor.heute': says('unavailable'), 'sensor.haus': says('nan', 'W'), 'sensor.speicher': says(5, '%'), 'binary_sensor.kabel': says('unknown'),
                        'binary_sensor.laedt': says('unavailable'), 'sensor.weit': says(150, 'mi')}
        out = self.told()
        self.assertEqual(out['solar'], {'now': 2400, 'battery': 5, 'peak': 5000})
        self.assertEqual(out['car'], {'soc': 62, 'range': 241, 'charging': False})
        self.states |= {'sensor.dach': says('unavailable'), 'sensor.auto': says('unknown')}
        self.assertEqual(self.told(), {'on': True})
        self.states['sensor.dach'] = says(20, '°C')
        self.assertEqual(self.told(), {'on': True})

    def test_a_meter_below_nothing_at_night_says_nothing(self):
        self.states['sensor.dach'] = says(-21.6, 'W')
        self.assertEqual(self.told()['solar']['now'], 0)

    def test_a_charge_that_should_be_over_has_no_time(self):
        self.states['sensor.rest'] = says(60, 's', NOW - 600)
        self.assertNotIn('done', self.told()['car'])
        self.states['sensor.rest'] = says(0, 's')
        self.assertNotIn('done', self.told()['car'])
        self.states['sensor.rest'] = says(1.5, 'h', NOW - 1800)
        self.assertEqual(self.told()['car']['done'], int(NOW) + 3600)


class Session(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.functions = kf.Functions(folder.name)
        self.functions.put(BOX, kf.clean({'energy': SETUP}))
        self.sender = Sender()
        self.m = SimpleNamespace(ha=SimpleNamespace(states=house()), kachel_functions=self.functions, page_senders={BOX: self.sender})

    async def test_told_at_a_change_not_too_often_and_again_after_a_minute(self):
        self.assertTrue(await ke.sync(self.m, BOX, NOW))
        self.assertEqual(self.sender.sent[0]['op'], 'energy')
        self.assertFalse(await ke.sync(self.m, BOX, NOW + 3))
        self.m.ha.states['sensor.dach'] = says(3.0, 'kW')
        self.assertFalse(await ke.sync(self.m, BOX, NOW + 6))
        self.assertTrue(await ke.sync(self.m, BOX, NOW + 10))
        self.assertEqual(self.sender.sent[-1]['solar']['now'], 3000)
        self.assertFalse(await ke.sync(self.m, BOX, NOW + 69))
        self.assertTrue(await ke.sync(self.m, BOX, NOW + 70))
        self.sender.session = 's2'
        self.assertTrue(await ke.sync(self.m, BOX, NOW + 71))

    async def test_turned_off_is_said_once_and_at_once(self):
        await ke.sync(self.m, BOX, NOW)
        self.functions.put(BOX, {})
        self.assertTrue(await ke.sync(self.m, BOX, NOW + 1))
        self.assertEqual(self.sender.sent[-1], {'op': 'energy', 'on': False})
        self.assertFalse(await ke.sync(self.m, BOX, NOW + 500))

    async def test_only_a_device_that_has_the_cards(self):
        self.m.page_senders[BOX] = Sender(('radio',))
        self.assertFalse(await ke.sync(self.m, BOX, NOW))

    async def test_never_sent_with_the_functions_but_watched(self):
        self.assertIn('sensor.dach', self.functions.watched())
        self.assertNotIn('sensor.dach', json.dumps(self.sender.sent))

    async def test_set_over_the_action_only_with_sensors_there_are(self):
        self.m.kachel_sources = SimpleNamespace(offered={BOX: {'energy': True}})
        with mock.patch.object(kc, 'fields', return_value={'energy': {}}):
            kc.apply(self.m, {'id': BOX}, 'energy', {'solar': {'now': 'sensor.dach'}})
            self.assertEqual(self.functions.get(BOX)['energy']['solar']['now'], 'sensor.dach')
            for bad in ({'solar': {'now': 'sensor.fehlt'}}, {'solar': {'now': 'light.dach'}}, 'x'):
                with self.assertRaises(kc.Refused, msg=bad):
                    kc.apply(self.m, {'id': BOX}, 'energy', bad)
            kc.apply(self.m, {'id': BOX}, 'energy', {})
        self.assertNotIn('energy', self.functions.get(BOX))


if __name__ == '__main__':
    unittest.main()
