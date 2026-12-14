"""Kachel Manager: a session of the release before is dropped (T510, 2026-12-14).

19:24 the add-on greeted the T510 on 4.0.0-b3 (no `functions` in its hello). 19:25:30 the T510 restarted into 4.0.0-b4;
its inbox was unavailable for 0.12 s and then said "Ready for tile configuration". The sync loop never saw it offline,
"Screen firmware" stayed 0.60.0, and a screen without pages is only greeted while no session is held: the add-on kept the
b3 session and its words for good, so no empty pages (P0), no functions. Now the inbox's word drops it, and the Kachel
version is part of what makes the device the one its session was learned from.
"""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
sys.path.insert(0, str(ROOT / 'tests'))
import core  # noqa: E402
import kachel_sources as ks  # noqa: E402
import page_capabilities  # noqa: E402


class Device:
    """The T510's hello: b3 without `functions`, b4 with it."""

    def __init__(self):
        self.release, self.hellos = '4.0.0-b3', 0

    async def __call__(self, message):
        self.hellos += 1
        session = f'{self.hellos:016x}'
        features = ['pictures'] + (['functions', 'media', 'players'] if self.release == '4.0.0-b4' else [])
        return {'protocol': 2, 'request': message.get('request'), 'session': session, 'status': 'Session:' + session,
                'features': features}


class TheT510On14December(unittest.TestCase):
    def manager(self, folder):
        import importlib
        test_tile_events = importlib.import_module('test_tile_events')
        from manager_fixtures import with_screen_grid
        from server import Manager
        return Manager(with_screen_grid(test_tile_events.fake_ha()), Path(folder) / 'screens.json')

    def test_the_b3_session_is_dropped_when_the_b4_inbox_says_ready(self):
        import page_delivery
        with tempfile.TemporaryDirectory() as folder:
            m = self.manager(folder)
            inbox = 'text.d1_tiles'
            screen = {**m.screen(inbox), 'name': 'Wohnzimmer Display Seiten'}
            self.assertNotIn(inbox, m.layouts, 'no pages yet')
            device = Device()
            sender = page_delivery.Sender(device, screen['name'])
            m.page_senders[inbox] = sender
            asyncio.run(sender.probe(empty=True))                              # 19:24, b3
            self.assertNotIn('functions', sender.features)
            self.assertFalse(m.fresh_again(inbox, {**screen, 'status': 'Session:' + sender.session}, sender))
            self.assertFalse(ks.give_pages(m, inbox), 'b3 asks for no functions')
            device.release = '4.0.0-b4'                                        # 19:25:30, restarted in 0.12 s
            self.assertTrue(m.fresh_again(inbox, {**screen, 'status': 'Ready for tile configuration'}, sender))
            self.assertIsNone(sender.protocol, 'the b3 session is gone')
            asyncio.run(sender.probe(empty=True))                              # the next turn greets b4
            self.assertIn('functions', sender.features)
            self.assertTrue(ks.give_pages(m, inbox), 'P0: empty pages, the session gets confirmed, functions go out')

    def test_never_a_loop_of_hellos_while_the_word_stays(self):
        with tempfile.TemporaryDirectory() as folder:
            m = self.manager(folder)
            inbox = 'text.d1_tiles'

            class Sender:
                protocol = 2
                dropped = 0

                def disconnected(self):
                    self.dropped += 1
            sender = Sender()
            ready = {**m.screen(inbox), 'status': 'Ready for tile configuration'}
            for _ in range(5):
                self.assertFalse(m.fresh_again(inbox, ready, sender), 'it never showed the session')
            self.assertEqual(sender.dropped, 0)
            self.assertFalse(m.fresh_again(inbox, ready, None))

    def test_the_kachel_version_belongs_to_the_device(self):
        b3 = {'device_id': 'seiten', 'firmware_known': '0.60.0', 'node': 'wohnzimmer-display', 'board': 'unknown',
              'kachel_version': '4.0.0-b3'}
        b4 = {**b3, 'kachel_version': '4.0.0-b4'}
        self.assertNotEqual(page_capabilities.identity(b3), page_capabilities.identity(b4))
        self.assertNotIn('kachel_version', page_capabilities.identity({**b3, 'kachel_version': None}), 'a screen that says none')

    def test_the_kachel_version_is_read_from_its_sensor(self):
        registry = [{'entity_id': 'text.w_inbox', 'platform': 'kachel', 'original_name': 'Kachel inbox', 'device_id': 'seiten'},
                    {'entity_id': 'sensor.w_kachel_version', 'platform': 'kachel', 'original_name': 'Kachel version', 'device_id': 'seiten'}]
        devices = [{'id': 'seiten', 'name': 'Wohnzimmer Display Seiten'}]
        states = {'text.w_inbox': {'state': 'Ready for tile configuration'}, 'sensor.w_kachel_version': {'state': '4.0.0-b4'}}
        self.assertEqual(core.discover_screens(registry, states, devices, [])[0]['kachel_version'], '4.0.0-b4')
        states['sensor.w_kachel_version'] = {'state': 'unavailable'}
        self.assertIsNone(core.discover_screens(registry, states, devices, [])[0]['kachel_version'])
        # The manager's cached screens see it too: it is one of the entries that describe a screen.
        self.assertIn(registry[1], core.screen_items(registry))


if __name__ == '__main__':
    unittest.main()
