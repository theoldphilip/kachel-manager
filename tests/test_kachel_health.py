"""Kachel Manager: a device's health and its endurance test (screen_manager/app/kachel_health.py, F1/F2 of 2026-11-28)."""
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager/app'))
import kachel_health as kh  # noqa: E402

NOW = 1_800_000_000.0
H = 3600


def iso(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


class Pure(unittest.TestCase):
    def test_outages(self):
        rows = [(NOW - 100 * H, 'x'), (NOW - 50 * H, 'unavailable'), (NOW - 49 * H, 'unavailable'), (NOW - 48 * H, 'x'),
                (NOW - 2 * H, 'unavailable')]
        self.assertEqual(kh.outages(rows), [(NOW - 50 * H, NOW - 48 * H), (NOW - 2 * H, None)])
        self.assertEqual(kh.outages([(NOW - 100 * H, 'unavailable'), (NOW - 90 * H, 'x')]), [(NOW - 100 * H, NOW - 90 * H)])

    def test_restarts(self):
        rows = [(1, 'a'), (2, 'unavailable'), (3, 'a'), (4, 'b'), (5, 'unknown'), (6, 'c')]
        self.assertEqual(kh.restarts(rows), 2)

    def test_test_version(self):
        self.assertTrue(kh.test_version('1.0.2-b1', 'stable'))
        self.assertTrue(kh.test_version('1.0.2', 'dev'))
        self.assertFalse(kh.test_version('1.0.2', 'stable'))
        self.assertFalse(kh.test_version(None, None))

    def test_ready_after_24_quiet_hours(self):
        values = {'last_boot': iso(NOW - 30 * H), 'version': '1.0.2-b1', 'channel': 'stable', 'battery': '52.0', 'wifi': '-63'}
        out = kh.summary(values, True, [(NOW - 29 * H, NOW - 28 * H)], 0, now=NOW)
        self.assertEqual((out['outages'], out['quiet_hours'], out['ready']), (1, 28.0, True))
        self.assertEqual((out['battery'], out['uptime'], out['offline']), (52.0, 30 * H, H))
        out = kh.summary(values, True, [(NOW - 3 * H, NOW - 2 * H)], 0, now=NOW)
        self.assertEqual((out['quiet_hours'], out['ready']), (2.0, False))

    def test_unknown_stays_unknown(self):
        out = kh.summary({'version': '1.0.2-b1'}, True, None, None, now=NOW)
        self.assertEqual((out['history'], out['outages'], out['quiet_hours'], out['ready'], out['uptime']), (False, None, None, False, None))
        out = kh.summary({'last_boot': iso(NOW - 30 * H), 'version': '1.0.2-b1'}, False, [], 0, now=NOW)
        self.assertEqual((out['online'], out['uptime'], out['quiet_hours'], out['ready']), (False, None, None, False))
        out = kh.summary({'last_boot': iso(NOW - 30 * H), 'version': '1.0.2-b1'}, True, [(NOW - H, None)], 0, now=NOW)
        self.assertEqual((out['quiet_hours'], out['ready']), (None, False))


class FromHomeAssistant(unittest.TestCase):
    def setUp(self):
        kh._kept.clear()

    def manager(self, changes=None, fail=False):
        class HA:
            devices = [{'id': 'tab', 'via_device_id': None}, {'id': 'sub', 'via_device_id': 'tab'}]
            registry = [
                {'entity_id': 'sensor.fire_last_boot', 'device_id': 'tab', 'platform': 'kachel', 'original_name': 'Last boot'},
                {'entity_id': 'sensor.fire_kachel_version', 'device_id': 'sub', 'platform': 'kachel', 'original_name': 'Kachel version'},
                {'entity_id': 'select.fire_update_channel', 'device_id': 'tab', 'platform': 'kachel', 'original_name': 'Update channel'},
                {'entity_id': 'sensor.fire_battery_level', 'device_id': 'tab', 'platform': 'kachel', 'original_name': 'Battery level'},
                {'entity_id': 'sensor.other_last_boot', 'device_id': 'other', 'platform': 'kachel', 'original_name': 'Last boot'},
            ]
            states = {'sensor.fire_last_boot': {'state': iso(NOW - 40 * H)}, 'sensor.fire_kachel_version': {'state': '1.0.2-b1'},
                      'select.fire_update_channel': {'state': 'stable'}, 'sensor.fire_battery_level': {'state': '80'}}
            asked = []

            async def state_changes(self, entity, hours):
                self.asked.append((entity, hours))
                if fail:
                    raise OSError('no recorder')
                return changes or []

        class Manager:
            ha = HA()

            def screen(self, inbox):
                return {'id': inbox, 'device_id': 'sub', 'online': True} if inbox == 'text.fire_kachel_inbox' else None
        return Manager()

    def test_reads_the_device_and_its_history(self):
        manager = self.manager([(NOW - 168 * H, iso(NOW - 200 * H)), (NOW - 60 * H, 'unavailable'), (NOW - 40 * H, iso(NOW - 40 * H))])
        out = asyncio.run(kh.health(manager, 'text.fire_kachel_inbox'))
        self.assertEqual(manager.ha.asked, [('sensor.fire_last_boot', 168)])
        self.assertEqual((out['version'], out['channel'], out['battery'], out['test']), ('1.0.2-b1', 'stable', 80.0, True))
        self.assertEqual((out['outages'], out['restarts']), (1, 1))
        asyncio.run(kh.health(manager, 'text.fire_kachel_inbox'))
        self.assertEqual(len(manager.ha.asked), 1, 'kept for a minute')

    def test_kachel_light_without_channel(self):
        manager = self.manager()
        manager.ha.registry = manager.ha.registry + [{'entity_id': 'sensor.fire_kachel_board', 'device_id': 'sub', 'platform': 'kachel',
                                                       'original_name': 'Kachel board'}]
        manager.ha.states = {**manager.ha.states, 'sensor.fire_kachel_board': {'state': 'light'}}
        out = asyncio.run(kh.health(manager, 'text.fire_kachel_inbox'))
        self.assertEqual((out['app'], out['channel'], out['test']), (True, None, True), 'a -b version is a test version still')

    def test_no_history_is_no_error(self):
        out = asyncio.run(kh.health(self.manager(fail=True), 'text.fire_kachel_inbox'))
        self.assertEqual((out['history'], out['outages'], out['version']), (False, None, '1.0.2-b1'))

    def test_unknown_device(self):
        with self.assertRaises(ValueError):
            asyncio.run(kh.health(self.manager(), 'text.nope'))


if __name__ == '__main__':
    unittest.main()
