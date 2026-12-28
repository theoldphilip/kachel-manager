"""Kachel Manager: the device watcher (screen_manager/app/kachel_watch.py) – what it tells a phone, once and not at night.
Every name here is made up."""
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager/app'))
import kachel_watch as kw  # noqa: E402

NOON = datetime(2026, 1, 5, 12, tzinfo=timezone.utc).timestamp()
MIN = 60


def iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.sent, self.fail = folder.name, [], False
        self.found = {'flur': {'last_boot': 'sensor.flur_boot', 'battery': 'sensor.flur_akku', 'outcome': 'event.flur_update'},
                      'bad': {'last_boot': 'sensor.bad_boot'}}

        async def call(action, data):
            if self.fail:
                raise ConnectionError('away')
            self.sent.append((action, data))
        self.ha = SimpleNamespace(states={}, services={'notify': {'mobile_app_test_handy': {}, 'notify': {}, 'alexa_media': {}}}, time_zone=timezone.utc, call=call)
        self.m = SimpleNamespace(ha=self.ha, region=SimpleNamespace(language=lambda: 'de'), kachel_watch=kw.Watch(self.folder))
        for name, what in (('devices', lambda m: [('t1', 'Flur', 'flur'), ('t2', 'Bad', 'bad')]),):
            patch = mock.patch.object(kw, name, what)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(kw.kachel_health, 'found', lambda m, screen: self.found[screen])
        patch.start()
        self.addCleanup(patch.stop)
        self.m.kachel_watch.put({'on': True, 'phone': 'mobile_app_test_handy'})
        self.boot('flur', NOON - 5000)
        self.boot('bad', NOON - 5000)

    def boot(self, name, since, state='2026-01-01T00:00:00+00:00'):
        self.ha.states[f'sensor.{name}_boot'] = {'state': state, 'last_changed': iso(since)}

    async def look(self, now):
        n = len(self.sent)
        await kw.look(self.m, now)
        return [data['message'] for _, data in self.sent[n:]]


class TheWatcher(Base):
    async def test_away_once_and_back_once(self):
        self.assertEqual(await self.look(NOON), [])
        self.boot('flur', NOON, 'unavailable')
        self.assertEqual(await self.look(NOON + 29 * MIN), [])
        self.assertEqual(await self.look(NOON + 31 * MIN), ['Flur ist seit 31 Minuten nicht erreichbar.'])
        self.assertEqual(self.sent[0][0], 'notify.mobile_app_test_handy')
        self.assertEqual(await self.look(NOON + 90 * MIN), [])
        self.m.kachel_watch = kw.Watch(self.folder)              # this app restarted
        self.assertEqual(await self.look(NOON + 91 * MIN), [])
        self.boot('flur', NOON + 92 * MIN)
        self.assertEqual(await self.look(NOON + 93 * MIN), ['Flur ist wieder da.'])
        self.assertEqual(await self.look(NOON + 94 * MIN), [])
        self.assertEqual(self.m.kachel_watch.told, {})

    async def test_a_short_absence_says_nothing(self):
        self.boot('flur', NOON, 'unavailable')
        await self.look(NOON + 10 * MIN)
        self.boot('flur', NOON + 12 * MIN)
        self.assertEqual(await self.look(NOON + 13 * MIN), [])

    async def test_all_away_is_one_message(self):
        for name in ('flur', 'bad'):
            self.boot(name, NOON, 'unavailable')
        self.assertEqual(await self.look(NOON + 30 * MIN), ['Flur ist seit 30 Minuten nicht erreichbar.\nBad ist seit 30 Minuten nicht erreichbar.'])

    async def test_battery_once_until_it_recovered(self):
        said = []
        for i, level in enumerate((25, 19.6, 18, 22, 19, 30, 19, 'unknown', 18)):
            self.ha.states['sensor.flur_akku'] = {'state': str(level)}
            said.append(len(await self.look(NOON + i * MIN)))
        self.assertEqual(said, [0, 1, 0, 0, 0, 0, 1, 0, 0])
        self.assertIn('Akku nur noch 20 %', self.sent[0][1]['message'])

    async def test_an_update_that_failed_is_told_once_and_an_old_one_never(self):
        def outcome(what, when):
            self.ha.states['event.flur_update'] = {'state': iso(when), 'attributes': {'event_type': what}}
        outcome('failed', NOON - 3 * 86400)
        self.assertEqual(await self.look(NOON), [])
        outcome('installed', NOON)
        self.assertEqual(await self.look(NOON), [])
        outcome('rolled_back', NOON + MIN)
        self.assertEqual(await self.look(NOON + 2 * MIN), ['Flur: Das Update hat nicht geklappt. Die vorige Version läuft wieder.'])
        self.assertEqual(await self.look(NOON + 3 * MIN), [])
        outcome('failed', NOON + 9 * MIN)
        self.assertEqual(await self.look(NOON + 10 * MIN), ['Flur: Das Update hat nicht geklappt.'])

    async def test_nothing_at_night_but_what_still_holds_in_the_morning(self):
        night = NOON + 11 * 3600
        self.boot('flur', night, 'unavailable')
        self.boot('bad', night, 'unavailable')
        self.assertEqual(await self.look(night + 3600), [])
        self.boot('bad', night + 2 * 3600)
        self.assertEqual(await self.look(night + 8 * 3600), ['Flur ist seit 480 Minuten nicht erreichbar.'])
        self.m.kachel_watch.put({**self.m.kachel_watch.settings, 'quiet': False})
        self.boot('bad', night, 'unavailable')
        self.assertEqual(len(await self.look(night + 3600)), 1)

    async def test_a_message_not_sent_is_tried_again(self):
        self.boot('flur', NOON, 'unavailable')
        self.fail = True
        with self.assertLogs('kachel_manager', 'WARNING'):
            self.assertEqual(await self.look(NOON + 40 * MIN), [])
        self.fail = False
        self.assertEqual(len(await self.look(NOON + 41 * MIN)), 1)

    async def test_each_part_and_each_device_can_be_left_out(self):
        self.boot('flur', NOON, 'unavailable')
        settings = self.m.kachel_watch.settings
        for change in ({'on': False}, {'offline': False}, {'without': ['t1']}):
            self.m.kachel_watch.put({**settings, **change})
            self.assertEqual(await self.look(NOON + 40 * MIN), [], change)
        self.m.kachel_watch.put(settings)
        self.assertEqual(len(await self.look(NOON + 40 * MIN)), 1)

    def test_the_settings(self):
        self.assertFalse(kw.Watch(tempfile.mkdtemp()).settings['on'], 'off until somebody wants it')
        for bad in (None, {'x': 1}, {'on': True}, {'phone': 'notify'}, {'phone': 'mobile_app_a.b'}, {'minutes': 1}, {'minutes': True},
                    {'level': 99}, {'offline': 1}, {'without': 'x'}, {'without': [1]}):
            with self.assertRaises(ValueError):
                kw.clean(bad)
        self.assertEqual(kw.phones(self.m), [['mobile_app_test_handy', 'test handy']])


if __name__ == '__main__':
    unittest.main()
