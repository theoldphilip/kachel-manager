"""Kachel Manager: the one PIN of the settings lock and of "Switch to Android", and Kachel light's Android mode
(screen_manager/app/kachel_device.py, fire-app basis-light-android 2026-11-30, Philip: one PIN for both, F1–F4): the PIN
goes to the device's action once and nowhere else, Android mode can only be ended from here."""
import asyncio
import io
import logging
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_device  # noqa: E402
from test_kachel_device import HA, Manager, item  # noqa: E402

INBOX = 'text.wohnzimmer_kachel_inbox'


class Refused(Exception):
    pass


class LightHA(HA):
    """Kachel light with fire-app's entities and its PIN action, which answers there."""
    def __init__(self, light=True, answer=None, refuse=None):
        super().__init__()
        self.services = {'esphome': {'wohnzimmer_settings_lock_pin': {}, 'wohnzimmer_screen_message': {}}}
        self.responses = {'esphome.wohnzimmer_settings_lock_pin'} if light else set()
        self.answer, self.refuse, self.answered = answer, refuse, []
        if light:
            self.registry += [item('sensor.wohnzimmer_kachel_board', 'Kachel board'),
                              item('binary_sensor.wohnzimmer_pin_set', 'PIN set'),
                              item('switch.wohnzimmer_android_mode', 'Android mode'),
                              item('number.wohnzimmer_android_return', 'Android return'),
                              item('sensor.wohnzimmer_kiosk', 'Kiosk')]
            self.states.update({'sensor.wohnzimmer_kachel_board': {'state': 'light'},
                                'binary_sensor.wohnzimmer_pin_set': {'state': 'off'},
                                'switch.wohnzimmer_android_mode': {'state': 'on'},
                                'number.wohnzimmer_android_return': {'state': '5.0', 'attributes': {'min': 0, 'max': 240, 'step': 1}},
                                'sensor.wohnzimmer_kiosk': {'state': 'android'}})

    async def call_answer(self, domain, service, data):
        self.answered.append((domain, service, data))
        if self.refuse:
            raise Refused(self.refuse)
        return self.answer

    async def call_service(self, domain, service, data):
        if self.refuse:
            raise Refused(self.refuse)
        await super().call_service(domain, service, data)


class NodeManager(Manager):
    def screen(self, inbox):
        found = super().screen(inbox)
        return {**found, 'node': 'wohnzimmer'} if found else None


def sections(ha):
    return {s['section']: {r['key']: r for r in s['rows']} for s in kachel_device.device_for(NodeManager(ha), INBOX)}


class TheRows(unittest.TestCase):
    def test_kachel_light_shows_the_pin_by_its_sensor_and_the_android_section(self):
        found = sections(LightHA())
        pin = found['screen']['pin']
        self.assertEqual((pin['kind'], pin['value'], pin['locks'], pin['entity']), ('pin', False, False, None))
        self.assertNotIn('pin_set', found['screen'])  # said by the PIN row, not twice
        android = found['android']
        self.assertEqual(android['android_mode']['only_off'], True)
        self.assertEqual((android['android_minutes']['kind'], android['android_minutes']['value'], android['android_minutes']['max']),
                         ('number', 5.0, 240))
        self.assertEqual(android['kiosk']['value'], 'android')

    def test_elsewhere_the_lock_is_the_pin_and_setting_one_locks(self):
        found = sections(LightHA(light=False))
        self.assertEqual((found['screen']['pin']['value'], found['screen']['pin']['locks']), (False, True))
        self.assertNotIn('android', found)

    def test_no_pin_row_without_the_action(self):
        ha = LightHA()
        ha.services = {'esphome': {}}
        self.assertNotIn('pin', sections(ha)['screen'])


class ThePin(unittest.TestCase):
    def setPin(self, ha, pin):
        return asyncio.run(kachel_device.set_pin(NodeManager(ha), INBOX, pin))

    def test_goes_to_the_action_once_and_its_answer_is_shown(self):
        ha = LightHA(answer={'pin_set': True})
        self.assertEqual(self.setPin(ha, '4711'), {'ok': True, 'pin_set': True})
        self.assertEqual(ha.answered, [('esphome', 'wohnzimmer_settings_lock_pin', {'pin': '4711'})])
        self.assertEqual(ha.calls, [])

    def test_a_device_that_does_not_answer_gets_a_plain_call_and_empty_clears(self):
        ha = LightHA(light=False)
        self.assertEqual(self.setPin(ha, ''), {'ok': True, 'pin_set': None})
        self.assertEqual(ha.calls, [('esphome', 'wohnzimmer_settings_lock_pin', {'pin': ''})])

    def test_only_4_to_8_digits_reach_the_device(self):
        for wrong in ('123', '123456789', '12a4', ' 1234', 1234, None):
            ha = LightHA(answer={'pin_set': True})
            with self.assertRaises(ValueError):
                self.setPin(ha, wrong)
            self.assertEqual(ha.answered, [])

    def test_the_device_s_refusal_is_said_without_the_pin_and_nothing_is_logged_or_kept(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logging.getLogger().addHandler(handler)
        logging.getLogger().setLevel(logging.DEBUG)
        try:
            ha = LightHA(refuse='settings_lock_pin: the device has no API encryption key; set one first (pin 918273)')
            with self.assertRaises(ValueError) as caught:
                self.setPin(ha, '918273')
        finally:
            logging.getLogger().removeHandler(handler)
        self.assertIn('API encryption key', str(caught.exception))
        self.assertNotIn('918273', str(caught.exception))
        self.assertNotIn('918273', stream.getvalue())
        self.assertNotIn('918273', Path(kachel_device.__file__).read_text())


class AndroidMode(unittest.TestCase):
    def change(self, ha, entity, value):
        return asyncio.run(kachel_device.change(NodeManager(ha), INBOX, entity, value))

    def test_is_only_ended_from_here_and_its_return_time_set(self):
        ha = LightHA()
        self.change(ha, 'switch.wohnzimmer_android_mode', False)
        self.change(ha, 'number.wohnzimmer_android_return', 0)
        self.assertEqual(ha.calls, [('switch', 'turn_off', {'entity_id': 'switch.wohnzimmer_android_mode'}),
                                    ('number', 'set_value', {'entity_id': 'number.wohnzimmer_android_return', 'value': 0})])
        for value in (True, 'on', 1):
            with self.assertRaises(ValueError):
                self.change(ha, 'switch.wohnzimmer_android_mode', value)
        with self.assertRaises(ValueError):
            self.change(ha, 'sensor.wohnzimmer_kiosk', 'kachel')
        with self.assertRaises(ValueError):
            self.change(ha, 'binary_sensor.wohnzimmer_pin_set', True)
        self.assertEqual(len(ha.calls), 2)


if __name__ == '__main__':
    unittest.main()
