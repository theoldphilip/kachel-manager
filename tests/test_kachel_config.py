"""Kachel Manager 0.3.32: a tablet's fields read and set over the event kachel_config (screen_manager/app/kachel_config.py)."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager/app'))
import kachel_config as kc  # noqa: E402
import kachel_functions  # noqa: E402
import kachel_notices  # noqa: E402
import kachel_sources  # noqa: E402

INBOX = 'text.wz_kachel_inbox'
OFFERED = {'kind': 'tiles', 'extras': ['leave', 'window_open', 'photo_frame', 'guest_wifi'],
           'sources': [{'key': 'garage', 'name': {'de': 'Garage', 'en': 'Garage'}, 'domains': ['cover'], 'device_class': [], 'required': False},
                       {'key': 'shopping', 'name': {'de': 'Einkauf', 'en': 'Shopping'}, 'domains': ['todo'], 'device_class': [], 'required': True}]}


class Event:
    def __init__(self):
        self.set_count = 0

    def set(self):
        self.set_count += 1


class HA:
    def __init__(self):
        self.states = {e: {'state': 'on', 'attributes': {}} for e in (
            'cover.garage', 'todo.einkauf', 'binary_sensor.flur', 'event.klingel', 'sensor.abfall', 'media_player.tv', 'light.flur')}
        self.devices = [{'id': 'wz', 'via_device_id': None}]
        self.changed = Event()
        self.published, self.fired = [], []

    async def set_state(self, entity, state, attributes):
        self.published.append((entity, state, attributes))

    async def fire(self, event, data):
        self.fired.append((event, data))


class Manager:
    def __init__(self, folder):
        self.ha = HA()
        self.kachel_functions = kachel_functions.Functions(folder)
        self.kachel_sources = kachel_sources.Sources(folder)
        self.kachel_sources.offered[INBOX] = OFFERED
        self.kachel_notices = kachel_notices.Choices(folder)

    def screens(self):
        return [{'id': INBOX, 'name': 'Wohnzimmer', 'node': 'wz', 'device_id': 'wz'}]


class Config(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.manager = Manager(tmp.name)
        for patch in (mock.patch.object(kc.kachel_bare, 'bare', lambda manager, screens=None: []),
                      mock.patch.object(kc.kachel_keep, 'mac_of', lambda manager, screen: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, **body):
        return asyncio.run(kc.handle(self.manager, body))

    def test_lists_the_devices_and_answers_on_a_sensor_and_an_event(self):
        out = self.ask(action='get', request_id='r1')
        self.assertEqual(out['devices'], [{'device': INBOX, 'name': 'Wohnzimmer', 'node': 'wz'}])
        entity, state, attributes = self.manager.ha.published[-1]
        self.assertEqual((entity, state, attributes['ok']), ('sensor.kachel_manager_config', 'r1', True))
        self.assertEqual(self.manager.ha.fired[-1][0], 'kachel_config_result')

    def test_gets_every_field_with_what_it_takes_and_no_secret(self):
        fields = self.ask(action='get', device='wohnzimmer')['fields']
        self.assertEqual(fields['source.shopping'], {'value': None, 'kind': 'entity', 'domains': ['todo'], 'required': True, 'name': 'Einkauf'})
        self.assertEqual(fields['extras.leave.gong'], {'value': True, 'kind': 'bool'})
        self.assertEqual(fields['extra_values.window_open.minutes']['value'], 30)
        self.assertIn('photo_folder', fields)
        self.assertIn('sent.doorbell', fields)
        # The idea's switch is a field, its network and password are not (only in the editor).
        self.assertEqual([key for key in fields if 'wifi' in key or 'password' in key or 'ssid' in key], ['extras.guest_wifi'])

    def test_sets_a_key_as_the_editor_would_and_logs_it(self):
        with self.assertLogs('kachel_manager', 'INFO') as log:
            out = self.ask(action='set', device=INBOX, key='source.shopping', value='todo.einkauf')
        self.assertEqual(out, {**out, 'ok': True, 'value': 'todo.einkauf'})
        self.assertEqual(self.manager.kachel_sources.get(INBOX)['sources'], {'shopping': 'todo.einkauf'})
        self.assertIn('gesetzt über HA-Aktion', log.output[0])
        self.assertEqual(self.manager.ha.changed.set_count, 1)
        self.ask(action='set', device='wz', key='source.shopping', value='')
        self.assertEqual(self.manager.kachel_sources.get(INBOX)['sources'], {})

    def test_refuses_what_the_editor_would_refuse(self):
        for key, value in (('source.garage', 'light.flur'), ('source.garage', 'cover.unknown'), ('source.nothing', 'cover.garage'),
                           ('extra_values.window_open.minutes', 999), ('notices.doorbell', 'light.flur'), ('guest_wifi.password', 'x'),
                           ('extras.leave', 'vielleicht'), ('page_turn.ways', ['jump'])):
            out = self.ask(action='set', device=INBOX, key=key, value=value)
            self.assertFalse(out['ok'], key)
            self.assertTrue(out['error'], key)
        self.assertEqual(self.manager.kachel_functions.get(INBOX), {})
        self.assertFalse(self.ask(action='set', device='Küche', key='room', value='x')['ok'])

    def test_sets_the_football_club_and_keeps_the_rest(self):
        self.assertNotIn('football_team', self.ask(action='get', device='wz')['fields'])
        with mock.patch.dict(self.manager.kachel_sources.offered, {INBOX: {**OFFERED, 'extras': ['football']}}):
            self.manager.kachel_functions.put(INBOX, {'notices': {'missed': True}})
            club = {'id': 12, 'name': 'FC Beispiel'}
            out = self.ask(action='set', device='wz', key='football_team', value=club)
            self.assertEqual((out['ok'], out['value']), (True, club))
            for wrong in ('FC Beispiel', {'id': '12', 'name': 'FC Beispiel'}, {'id': 12}, {'id': 0, 'name': 'x'}):
                self.assertFalse(self.ask(action='set', device='wz', key='football_team', value=wrong)['ok'], wrong)
            self.assertEqual(self.manager.kachel_functions.get(INBOX)['football_team'], club)
            self.assertTrue(self.manager.kachel_functions.get(INBOX)['notices']['missed'])
            self.assertEqual(self.ask(action='set', device='wz', key='football_team', value={})['value'], {})
            self.assertNotIn('football_team', self.manager.kachel_functions.get(INBOX))

    def test_sets_functions_and_keeps_the_rest(self):
        self.manager.kachel_functions.put(INBOX, {'page_turn': {'ways': ['swipe']}, 'notices': {'missed': True}})
        for key, value in (('extras.leave.gong', False), ('extras.window_open', 'aus'), ('extra_values.window_open.minutes', '45'),
                           ('notices.doorbell', 'event.klingel'), ('presence.entities', 'binary_sensor.flur'), ('check.extra', ['media_player.tv']),
                           ('sent.doorbell', True)):
            self.assertTrue(self.ask(action='set', device=INBOX, key=key, value=value)['ok'], key)
        self.assertEqual(self.manager.kachel_functions.get(INBOX), {
            'page_turn': {'ways': ['swipe']}, 'notices': {'doorbell': 'event.klingel', 'missed': True},
            'presence': {'entities': ['binary_sensor.flur']}, 'check': {'extra': ['media_player.tv']},
            'extras': {'leave': {'gong': False}, 'window_open': {'on': False}}, 'extra_values': {'window_open': {'minutes': 45}}})
        self.assertEqual(self.manager.kachel_notices.get('wz'), ['doorbell'])
        self.assertTrue(self.ask(action='set', device=INBOX, key='extras.window_open', value=True)['ok'])
        self.assertNotIn('window_open', self.manager.kachel_functions.get(INBOX)['extras'])


if __name__ == '__main__':
    unittest.main()
