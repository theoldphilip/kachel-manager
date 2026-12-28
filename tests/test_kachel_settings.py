"""Kachel Manager: every setting of a Kachel device, as it says them itself (screen_manager/app/kachel_settings.py)."""
import asyncio
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_settings  # noqa: E402

INBOX = 'text.fire_test_kachel_inbox'


class Device:
    def __init__(self, services=('fire_test_settings', 'fire_test_settings_set')):
        self.services = {'esphome': {name: {} for name in services}}
        self.night, self.calls, self.fails = False, [], None

    async def call_answer(self, domain, service, data):
        self.calls.append((service, data))
        if self.fails:
            raise self.fails
        if service.endswith('_set'):
            self.night = data['value'] == 'on'
        return {'response': {'v': 1, 'rev': 'x', 'groups': [{'id': 'night', 'label': 'Nacht', 'icon': 'x'}], 'rows': [
            {'id': 'night', 'group': 'night', 'section': 'Ruhe', 'label': 'Nachtmodus', 'kind': 'switch', 'on': self.night, 'current': -1},
            {'id': 'size', 'group': 'night', 'label': 'Größe', 'kind': 'choice', 'value': '110%', 'options': ['100%', '110%'], 'current': 1.0},
            {'id': '', 'group': 'night', 'label': 'Ohne Namen', 'kind': 'step', 'value': '3'},
            {'id': 'wifi', 'group': 'night', 'label': 'WLAN', 'kind': 'choice', 'here': True, 'options': None, 'current': 7},
            {'id': 'x', 'group': 'unknown', 'label': 'x', 'kind': 'switch'}, {'id': 'y', 'group': 'night', 'label': 'y', 'kind': 'new'}, None]}}


class Manager:
    def __init__(self, ha):
        self.ha = ha

    def screen(self, inbox):
        return {'id': INBOX, 'node': 'fire-test'} if inbox == INBOX else None


def run(coro):
    return asyncio.run(coro)


class Settings(unittest.TestCase):
    def test_read(self):
        out = run(kachel_settings.read(Manager(Device()), INBOX))
        self.assertTrue(out['available'])
        self.assertEqual([r['id'] for r in out['rows']], ['night', 'size', '', 'wifi'])
        self.assertEqual(out['rows'][1]['current'], 1)
        self.assertEqual([r['here'] for r in out['rows']], [False, False, True, True])
        self.assertEqual((out['rows'][3]['options'], out['rows'][3]['current']), ([], -1))

    def test_an_older_device_does_not_say_them(self):
        device = Device(('fire_test_log',))
        self.assertFalse(run(kachel_settings.read(Manager(device), INBOX))['available'])
        self.assertEqual(device.calls, [])
        with self.assertRaises(ValueError):
            run(kachel_settings.change(Manager(device), INBOX, 'night', 'on'))

    def test_a_change_is_the_devices_and_wakes_who_looks(self):
        async def go():
            device, wake = Device(), asyncio.Event()
            kachel_settings._lookers.add(wake)
            try:
                out = await kachel_settings.change(Manager(device), INBOX, 'night', 'on')
            finally:
                kachel_settings._lookers.discard(wake)
            return device, wake.is_set(), out
        device, woken, out = run(go())
        self.assertEqual(device.calls, [('fire_test_settings_set', {'id': 'night', 'value': 'on'})])
        self.assertTrue(woken and out['rows'][0]['on'])

    def test_what_is_refused(self):
        manager = Manager(Device())
        for row, value in ((None, 'on'), ('', 'on'), ('night', True), ('night', ''), ('n' * 81, 'on')):
            with self.assertRaises(ValueError):
                run(kachel_settings.change(manager, INBOX, row, value))
        self.assertEqual(manager.ha.calls, [])
        with self.assertRaises(ValueError):
            run(kachel_settings.read(manager, 'text.other'))
        manager.ha.fails = RuntimeError('wifi: settings: only at the device')
        with self.assertRaises(ValueError) as here:
            run(kachel_settings.change(manager, INBOX, 'wifi', '0'))
        manager.ha.fails = RuntimeError('boom')
        with self.assertRaises(ValueError) as other:
            run(kachel_settings.change(manager, INBOX, 'night', 'on'))
        self.assertNotEqual(str(here.exception), str(other.exception))


if __name__ == '__main__':
    unittest.main()
