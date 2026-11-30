"""Kachel Manager: a Kachel device's version and device name (screen_manager/app/kachel_board.py), shown in place of
Tessera's firmware number and ESP32 board."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_board  # noqa: E402


def item(entity, name, device='fire', platform='kachel'):
    return {'entity_id': entity, 'original_name': name, 'device_id': device, 'platform': platform}


class HA:
    def __init__(self, registry, states):
        self.registry, self.states = registry, states
        self.devices = [{'id': 'fire'}, {'id': 'seiten', 'via_device_id': 'fire'}, {'id': 'other'}]


class Manager:
    def __init__(self, ha):
        self.ha = ha


SCREEN = {'id': 'text.philiponfire_seiten_kachel_inbox', 'device_id': 'seiten'}


class Info(unittest.TestCase):
    def test_the_fire(self):
        ha = HA([item('sensor.philiponfire_kachel_version', 'Kachel version'),
                 item('sensor.philiponfire_kachel_board', 'Kachel board'),
                 item('sensor.other_kachel_board', 'Kachel board', 'other'),
                 item('sensor.philiponfire_battery_level', 'Battery level'),
                 item('select.philiponfire_theme_mode', 'Theme mode')],
                {'sensor.philiponfire_kachel_version': {'state': '0.0.9-dev5'},
                 'sensor.philiponfire_kachel_board': {'state': 'fire8'},
                 'sensor.other_kachel_board': {'state': 'a12s'},
                 'sensor.philiponfire_battery_level': {'state': '64.0'},
                 'select.philiponfire_theme_mode': {'state': 'Dark'}})
        self.assertEqual(kachel_board.info(Manager(ha), SCREEN),
                         {'version': '0.0.9-dev5', 'board': 'fire8', 'device': 'Amazon Fire HD 8 Plus', 'battery': 64, 'theme': 'Dark'})

    def test_the_update_entity_and_an_unknown_board(self):
        ha = HA([item('update.x_firmware', 'Firmware', platform='esphome'), item('sensor.x_kachel_board', 'Kachel board')],
                {'update.x_firmware': {'state': 'off', 'attributes': {'installed_version': '3.1.0'}},
                 'sensor.x_kachel_board': {'state': 'newboard'}})
        self.assertEqual(kachel_board.info(Manager(ha), SCREEN), {'version': '3.1.0', 'board': 'newboard', 'device': 'newboard', 'battery': None, 'theme': None})

    def test_kachel_light_is_an_app(self):
        # fire-app, 2026-11-30: board light is kacheld as an Android app on a Galaxy Tab A11.
        ha = HA([item('sensor.light_kachel_board', 'Kachel board'), item('sensor.light_kachel_version', 'Kachel version')],
                {'sensor.light_kachel_board': {'state': 'light'}, 'sensor.light_kachel_version': {'state': '0.1.0-b1'}})
        info = kachel_board.info(Manager(ha), SCREEN)
        self.assertEqual((info['device'], info['app'], info['version']), ('Kachel light', True, '0.1.0-b1'))
        fire = HA([item('sensor.f_kachel_board', 'Kachel board')], {'sensor.f_kachel_board': {'state': 'fire8'}})
        self.assertNotIn('app', kachel_board.info(Manager(fire), SCREEN), 'Fire, Laufband and the living room stay as they were')

    def test_nothing_known(self):
        ha = HA([item('sensor.x_kachel_version', 'Kachel version')], {'sensor.x_kachel_version': {'state': 'unavailable'}})
        self.assertIsNone(kachel_board.info(Manager(ha), SCREEN))
        self.assertIsNone(kachel_board.info(Manager(ha), {'id': 'x'}))


if __name__ == '__main__':
    unittest.main()
