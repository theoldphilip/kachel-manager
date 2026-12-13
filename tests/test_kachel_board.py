"""Kachel Manager: a Kachel device's version and device name (screen_manager/app/kachel_board.py), shown in place of
Tessera's firmware number and ESP32 board."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_board  # noqa: E402
import core  # noqa: E402


def item(entity, name, device='fire', platform='kachel'):
    return {'entity_id': entity, 'original_name': name, 'device_id': device, 'platform': platform}


class HA:
    def __init__(self, registry, states):
        self.registry, self.states = registry, states
        self.devices = [{'id': 'fire'}, {'id': 'seiten', 'via_device_id': 'fire'}, {'id': 'other'}]


class Manager:
    def __init__(self, ha):
        self.ha = ha


SCREEN = {'id': 'text.beispielfire_seiten_kachel_inbox', 'device_id': 'seiten'}


class Info(unittest.TestCase):
    def test_the_fire(self):
        ha = HA([item('sensor.beispielfire_kachel_version', 'Kachel version'),
                 item('sensor.beispielfire_kachel_board', 'Kachel board'),
                 item('sensor.other_kachel_board', 'Kachel board', 'other'),
                 item('sensor.beispielfire_battery_level', 'Battery level'),
                 item('select.beispielfire_theme_mode', 'Theme mode')],
                {'sensor.beispielfire_kachel_version': {'state': '0.0.9-dev5'},
                 'sensor.beispielfire_kachel_board': {'state': 'fire8'},
                 'sensor.other_kachel_board': {'state': 'a12s'},
                 'sensor.beispielfire_battery_level': {'state': '64.0'},
                 'select.beispielfire_theme_mode': {'state': 'Dark'}})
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


class TheLivingRoomAsBase(unittest.TestCase):
    """Spur W5 (2026-12-14): the living room's T510 on the common base, board gta3xl, 1920x1200 lying down."""

    def test_the_board_and_its_device(self):
        ha = HA([item('sensor.k_kachel_board', 'Kachel board')], {'sensor.k_kachel_board': {'state': 'gta3xl'}})
        info = kachel_board.info(Manager(ha), SCREEN)
        self.assertEqual((info['board'], info['device']), ('gta3xl', 'Samsung Galaxy Tab A 10.1'))
        self.assertNotIn('app', info, 'a base tablet, not the Android app')

    def test_its_shape_is_what_its_kacheld_reports(self):
        # echod tessera/board_gta3xl.go: gridForSize(1920, 1200) = "1920x1200 4x3 standard".
        self.assertEqual(kachel_board.shape_of_board('gta3xl'), core.parse_shape('1920x1200 4x3 standard'))
        self.assertEqual(kachel_board.shape_of_board('fire8'), core.parse_shape('1280x800 4x3 standard'))
        self.assertEqual(kachel_board.shape_of_board('a12s'), core.parse_shape('1600x720 4x2'))
        self.assertIsNone(kachel_board.shape_of_board('light'), 'an Android tablet reports its own')
        self.assertIsNone(kachel_board.shape_of_board(None))

    def test_the_board_from_the_model_home_assistant_keeps(self):
        self.assertEqual(kachel_board.board_of_model('Galaxy Tab A 10.1 (SM-T510) – Kachel'), 'gta3xl')
        self.assertEqual(kachel_board.board_of_model('Fire HD 8 Plus (2022) – Kachel'), 'fire8')
        self.assertEqual(kachel_board.board_of_model('Galaxy A12 (SM-A127F) – Kachel'), 'a12s')
        self.assertEqual(kachel_board.board_of_model('Kachel light (SM-X130)'), 'light')
        self.assertIsNone(kachel_board.board_of_model('ESP32-S3-4848S040'))
        self.assertIsNone(kachel_board.board_of_model(None))
        ha = HA([], {})
        ha.devices = [{'id': 'fire', 'model': 'Galaxy Tab A 10.1 (SM-T510) – Kachel'}, {'id': 'seiten', 'via_device_id': 'fire'}]
        self.assertEqual(kachel_board.board(Manager(ha), SCREEN), 'gta3xl', 'offline: the sensor says nothing, the model does')

    def test_an_offline_tablet_is_drawn_as_its_board(self):
        registry = [{'entity_id': 'text.k_inbox', 'platform': 'kachel', 'original_name': 'Kachel inbox', 'device_id': 'seiten'},
                    {'entity_id': 'sensor.k_layout', 'platform': 'kachel', 'original_name': 'Screen layout', 'device_id': 'seiten'}]
        devices = [{'id': 'tab', 'name': 'Kachel 516371', 'model': 'Galaxy Tab A 10.1 (SM-T510) – Kachel'},
                   {'id': 'seiten', 'name': 'Seiten', 'via_device_id': 'tab'}]
        away = core.discover_screens(registry, {'text.k_inbox': {'state': 'unavailable'}, 'sensor.k_layout': {'state': 'unavailable'}}, devices, [])[0]
        self.assertEqual(away['shape'], {'width': 1920, 'height': 1200, 'columns': 4, 'rows': 3, 'look': 'standard'})
        self.assertEqual(core.shape_of(away)['width'], 1920, 'not the smallest screen there is')
        # What the tablet reports wins: a grid chosen on the tablet.
        here = core.discover_screens(registry, {'text.k_inbox': {'state': 'Ready'}, 'sensor.k_layout': {'state': '1920x1200 5x3'}}, devices, [])[0]
        self.assertEqual((here['shape']['columns'], here['shape']['rows']), (5, 3))
        # A screen that is no Kachel tablet keeps the old way (nothing, then its board's or the smallest).
        esp = [{'id': 'tab', 'name': 'ESP', 'model': 'ESP32-S3-4848S040'}, {'id': 'seiten', 'name': 'S', 'via_device_id': 'tab'}]
        self.assertIsNone(core.discover_screens(registry, {}, esp, [])[0]['shape'])


if __name__ == '__main__':
    unittest.main()
