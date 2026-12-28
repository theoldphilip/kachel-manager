"""Kachel Manager: what a small screen says by itself while somebody is in its room (kachel_moments.py). All names, places
and values here are made up."""
import asyncio
import copy
import json
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager' / 'app'))

import kachel_ask as ka  # noqa: E402
import kachel_functions as kf  # noqa: E402
import kachel_moments as km  # noqa: E402
import kachel_sources as ks  # noqa: E402

TZ = timezone(timedelta(hours=1))
BOX = 'text.bad'
DAY = datetime(2027, 1, 11, tzinfo=TZ)
SETUP = {'people': [{'name': 'Anna', 'watch': 'sensor.uhr_anna_area', 'person': 'person.anna', 'radio': True},
                    {'name': 'Ben', 'watch': 'sensor.uhr_ben_area', 'person': 'person.ben', 'words': ['Chor'],
                     'shifts': [{'word': 'Frühschicht', 'leave': 'input_datetime.ab', 'start': 'input_datetime.beginn'}]}],
         'rooms': ['Bad'], 'calendars': ['calendar.familie'], 'weather': 'weather.ort',
         'hints': {'waste': 'calendar.tonnen', 'birthdays': 'calendar.geburtstage', 'windows': ['binary_sensor.fenster'],
                   'warnings': ['binary_sensor.warning_ort_1'], 'car_soc': 'sensor.auto_soc'},
         'air': {'humidity': 'sensor.feuchte', 'button': 'button.stosslueften'},
         'music': {'player': 'media_player.echo', 'station': 'Radio Beispiel', 'fade': 4}}


def at(hour, minute=0):
    return DAY.replace(hour=hour, minute=minute).timestamp()


def iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


class HA:
    def __init__(self):
        self.time_zone, self.registry, self.calls = TZ, [], []
        self.states = {'sensor.uhr_anna_area': {'state': 'Flur'}, 'sensor.uhr_ben_area': {'state': 'Flur'},
                       'person.anna': {'state': 'home'}, 'person.ben': {'state': 'home'},
                       'weather.ort': {'state': 'rainy', 'attributes': {'temperature': 3.4}},
                       'sensor.auto_soc': {'state': '64.2'}, 'sensor.feuchte': {'state': '54'},
                       'media_player.echo': {'state': 'idle', 'attributes': {'volume_level': 0.4}}}
        self.calendar = {}
        self.changed = asyncio.Event()
        self.fails = set()

    async def events(self, entities, start, end):
        return {e: self.calendar.get(e, []) for e in entities}

    async def call_answer(self, domain, service, data):
        rows = [{'datetime': iso(at(0)), 'temperature': 11, 'templow': 8}] if data['type'] == 'daily' else \
            [{'datetime': iso(at(h)), 'precipitation': 0.4 if h >= 14 else 0, 'condition': 'cloudy'} for h in range(24)]
        return {data['entity_id']: {'forecast': rows}}

    async def call_service(self, domain, service, data):
        if (domain, service) in self.fails:
            raise RuntimeError('away')
        self.calls.append((domain, service, data))


class Manager:
    def __init__(self, folder):
        self.ha = HA()
        self.kachel_functions = kf.Functions(folder)
        self.kachel_moments = km.Moments(folder)
        self.page_senders = {}

    def screen(self, inbox):
        return {'id': inbox}


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.m = Manager(self.folder)
        self.choice = km.clean(SETUP)
        self.travel = mock.patch('kachel_check.travel', new=mock.AsyncMock(return_value={'minutes': 20}))
        self.travel.start()
        self.addCleanup(self.travel.stop)

    def goes(self, person, room, stamp):
        self.m.ha.states[f'sensor.uhr_{person}_area'] = {'state': room, 'last_changed': iso(stamp)}

    async def look(self, now, night=False):
        return await km.look(self.m, self.m.kachel_moments, BOX, self.choice, now, night)


class Settings(unittest.TestCase):
    def test_every_setting_is_written_out_and_cleaning_again_changes_nothing(self):
        kept = km.clean(SETUP)
        self.assertEqual(kept['dwell'], 20)
        self.assertEqual(kept['by'], ['watch'])
        self.assertEqual(kept['brush'], {'on': True, 'minutes': 3, 'tones': True})
        self.assertFalse(kept['air']['auto'])
        self.assertEqual(km.clean(kept), kept)
        self.assertIsNone(km.clean({}))

    def test_what_does_not_fit_is_refused(self):
        for bad in ({'x': 1}, {'people': [{'name': ''}]}, {'people': [{'name': 'A', 'watch': 'light.a'}]}, {'dwell': 301}, {'by': ['camera']},
                    {'music': {'from': '10:00', 'to': '06:00'}}, {'brush': {'minutes': 4}}, {'quiet': {'show': 'tv'}}, {'dwell': True},
                    {'people': [{'name': 'A'}, {'name': 'a'}]}, {'air': {'button': 'lock.door'}}, {'leave': {'soon': 60, 'ahead': 30}},
                    {'hints': {'warnings': ['sensor.temperatur']}}, {'morning': {'later': 1}}):
            with self.assertRaises(ValueError, msg=bad):
                km.clean(bad)

    def test_the_night_may_light_the_whole_screen(self):
        self.assertEqual(km.clean({'on': True})['quiet']['show'], 'clock')
        for show in ('clock', 'dark', 'tiles'):
            self.assertEqual(km.clean({'on': True, 'quiet': {'show': show}})['quiet']['show'], show)

    def test_kept_with_the_functions_watched_and_never_sent_with_them(self):
        kept = kf.clean({'moments': SETUP})
        self.assertIn('moments', kept)
        self.assertNotIn('moments', kf.with_names(kept, {}))
        with tempfile.TemporaryDirectory() as folder:
            keeper = kf.Functions(folder)
            keeper.put(BOX, kept)
            self.assertLessEqual({'sensor.uhr_anna_area', 'sensor.feuchte', 'media_player.echo', 'input_datetime.ab'}, keeper.watched())
        with self.assertRaises(ValueError):
            kf.clean({'moments': {'x': 1}})

    def test_settings_kept_before_a_new_one_was_added_still_work(self):
        self.assertEqual(km.chosen({'moments': {'on': True, 'people': [], 'rooms': []}})['quiet']['tiles'], 30)
        self.assertIsNone(km.chosen({'moments': {'on': False, 'people': []}}))
        self.assertIsNone(km.chosen({}))
        with self.assertLogs('screen_manager', 'WARNING'):
            self.assertIsNone(km.chosen({'moments': {'dwell': 'x'}}))

    def test_a_device_says_that_it_has_them(self):
        self.assertTrue(ks.hello({'features': ['functions', 'moments']})['moments'])
        self.assertNotIn('moments', ks.hello({'features': ['functions']}))


class Greeting(Base):
    async def comes(self, person, hour, minute):
        self.goes(person, 'Bad', at(hour, minute) - 50)
        return await self.look(at(hour, minute))

    async def test_the_overview_greets_who_was_recognized(self):
        self.assertEqual((await self.comes('anna', 6, 30))['morning']['greet'], ['Anna'])
        both = (await self.comes('ben', 6, 31))['morning']
        self.assertEqual(both['greet'], ['Anna', 'Ben'])
        self.goes('anna', 'Küche', at(6, 31))    # gone again: the overview stays as it is
        self.assertEqual((await self.look(at(6, 32)))['morning']['greet'], ['Anna', 'Ben'])

    async def test_nobody_is_greeted_when_it_is_off(self):
        self.choice['morning']['greet'] = False
        self.assertNotIn('greet', (await self.comes('anna', 6, 30))['morning'])


class EarlyShift(Base):
    """Ben leaves at 05:45 for his shift; the device's night is until six."""
    def setUp(self):
        super().setUp()
        self.m.ha.states |= {'input_datetime.ab': {'state': '05:45:00'}, 'input_datetime.beginn': {'state': '06:30:00'}}
        self.m.ha.calendar['calendar.familie'] = [{'summary': 'Ben Frühschicht', 'start': {'date': '2027-01-11'}, 'end': {'date': '2027-01-12'}}]

    async def comes(self, person, hour, minute, night=True):
        self.goes(person, 'Bad', at(hour, minute) - 50)
        return await self.look(at(hour, minute), night)

    async def test_the_night_is_lifted_for_who_has_the_shift(self):
        said = await self.comes('ben', 4, 20)
        self.assertTrue(said['early'])
        self.assertEqual([r['name'] for r in said['morning']['rows']], ['Ben'])
        self.assertEqual(said['morning']['rows'][0]['leave'], int(at(5, 45)))
        # The device lifted its night and says so: it goes on, and the overview comes once.
        again = await self.look(at(5, 20), night=False)
        self.assertTrue(again['early'])
        self.assertNotIn('morning', again)
        self.assertEqual(again['leave']['leave'], int(at(5, 45)))

    async def test_not_for_somebody_else_nor_too_soon_nor_after(self):
        said = await self.comes('anna', 4, 20)
        self.assertNotIn('early', said)
        self.assertNotIn('morning', said)
        self.assertNotIn('early', await self.comes('ben', 3, 40))
        self.assertTrue((await self.look(at(4, 16), night=True))['early'])
        self.assertNotIn('early', await self.look(at(6, 0), night=True))

    async def test_no_late_shift_no_other_day_and_only_when_on(self):
        self.m.ha.states['input_datetime.ab'] = {'state': '12:30:00'}
        self.assertNotIn('early', await self.comes('ben', 11, 30, night=False))
        self.m.ha.states['input_datetime.ab'] = {'state': '05:45:00'}
        self.choice['morning']['early'] = False
        self.assertNotIn('early', await self.look(at(4, 20), night=True))
        self.choice['morning']['early'] = True
        self.m.kachel_moments.feeds.clear()
        self.m.ha.calendar.clear()
        self.assertNotIn('early', await self.look(at(4, 20), night=True))

    async def test_a_shift_left_for_in_the_day_changes_nothing(self):
        self.m.ha.states['input_datetime.ab'] = {'state': '07:30:00'}
        said = await self.comes('ben', 6, 30, night=False)
        self.assertNotIn('early', said)
        self.assertIn('morning', said)

    async def test_nothing_wakes_the_others(self):
        self.choice['music'] |= {'from': '04:00'}
        self.choice['air']['auto'] = True
        device = self.m.kachel_moments.device(BOX)
        device.air.normal, device.air.wet_since = 54, at(4, 10)
        self.m.ha.states['sensor.feuchte'] = {'state': '75'}
        self.goes('anna', 'Bad', at(4, 0))
        said = await self.comes('ben', 4, 20)
        self.assertEqual([r['name'] for r in said['morning']['rows']], ['Ben'])
        self.assertEqual(said['air']['state'], 'wet')
        await self.look(at(4, 21), night=False)
        # He goes; the device still says „no night“ for a moment.
        self.goes('ben', 'Flur', at(4, 21))
        gone = await self.look(at(4, 22), night=False)
        self.assertNotIn('early', gone)
        self.assertNotIn('air', gone)
        self.assertIsNone(device.music)
        self.assertEqual(self.m.ha.calls, [])
        self.assertNotEqual(device.done.get('morning:Anna'), '2027-01-11')


class WhoIsThere(Base):
    async def test_a_watch_counts_once_it_stayed_and_goes_after_a_minute(self):
        self.goes('anna', 'Bad', at(12))
        self.assertFalse((await self.look(at(12) + 19))['here'])
        self.assertEqual((await self.look(at(12) + 20))['who'], ['Anna'])
        self.goes('anna', 'Flur', at(12) + 40)
        await self.look(at(12) + 41)
        self.assertEqual((await self.look(at(12) + 70))['who'], ['Anna'])   # a reading that jumps for a moment
        self.assertFalse((await self.look(at(12) + 81))['here'])

    async def test_a_watch_that_only_passes_by_does_not_count(self):
        for minute in range(5):
            self.goes('ben', 'Bad', at(12, minute))
            self.assertFalse((await self.look(at(12, minute) + 10))['here'])
            self.goes('ben', 'Flur', at(12, minute) + 12)
            self.assertFalse((await self.look(at(12, minute) + 30))['here'])

    async def test_motion_and_light_count_only_when_chosen_and_say_nobodys_name(self):
        self.m.ha.states['binary_sensor.bewegung'] = {'state': 'on'}
        self.choice = km.clean({**SETUP, 'motion': 'binary_sensor.bewegung'})
        self.assertFalse((await self.look(at(12)))['here'])
        self.choice = km.clean({**SETUP, 'motion': 'binary_sensor.bewegung', 'by': ['motion']})
        out = await self.look(at(12))
        self.assertTrue(out['here'])
        self.assertEqual(out['who'], [])


class CertainlyThere(Base):
    async def moves(self, person, *steps, until):
        """The watch is in `room` from each (second, room) on; a look every three seconds."""
        out, start = [], at(7)
        for second in range(0, until + 1, 3):
            for when, room in steps:
                if when <= second < when + 3:
                    self.goes(person, room, start + when)
            out.append(await self.look(start + second))
        return out

    async def test_half_a_minute_neither_greets_nor_plays_and_leaves_the_day_open(self):
        out = await self.moves('anna', (0, 'Bad'), (27, 'Flur'), until=240)
        self.assertTrue(any(o['here'] for o in out))         # the night's light still comes after `dwell`
        self.assertFalse(any('morning' in o or 'music' in o for o in out))
        self.goes('anna', 'Bad', at(8))
        self.assertNotIn('morning', await self.look(at(8) + 44))
        out = await self.look(at(8) + 45)
        self.assertEqual(out['morning']['greet'], ['Anna'])
        self.assertIn('music', out)

    async def test_a_reading_that_jumps_counts_together(self):
        out = await self.moves('anna', (0, 'Bad'), (24, 'Flur'), (36, 'Bad'), until=66)
        first = next(i for i, o in enumerate(out) if 'morning' in o) * 3
        self.assertEqual(first, 57)                          # 24 seconds and 21

    async def test_what_is_long_ago_does_not_count(self):
        out = await self.moves('anna', (0, 'Bad'), (30, 'Flur'), (150, 'Bad'), (180, 'Flur'), until=240)
        self.assertFalse(any('morning' in o for o in out))

    async def test_a_longer_dwell_holds_for_it_too(self):
        self.choice = km.clean({**SETUP, 'dwell': 180})
        self.goes('anna', 'Bad', at(7))
        self.assertNotIn('morning', await self.look(at(7) + 179))
        self.assertIn('morning', await self.look(at(7) + 180))


class SomebodyMoves(Base):
    """A motion sensor beside the watches: quick, but it does not know who."""

    def setUp(self):
        super().setUp()
        self.choice = km.clean({**SETUP, 'motion': 'binary_sensor.bewegung', 'by': ['watch', 'motion']})
        self.moves('off')

    def moves(self, state):
        self.m.ha.states['binary_sensor.bewegung'] = {'state': state}

    async def test_there_at_once_and_still_while_standing_still(self):
        self.assertFalse((await self.look(at(12)))['here'])
        self.moves('on')
        self.assertEqual((await self.look(at(12) + 3))['since'], int(at(12) + 3))
        self.moves('off')
        self.assertTrue((await self.look(at(12) + 90))['here'])
        self.moves('on')
        self.assertEqual((await self.look(at(12) + 100))['since'], int(at(12) + 100))    # the night's light once more
        self.moves('off')
        self.assertTrue((await self.look(at(12) + 219))['here'])
        self.assertFalse((await self.look(at(12) + 221))['here'])
        self.moves('unavailable')
        self.assertFalse((await self.look(at(12) + 230))['here'])

    async def test_the_overview_waits_for_the_watch_and_greets_by_name(self):
        self.moves('on')
        self.assertNotIn('morning', await self.look(at(7)))
        self.goes('anna', 'Bad', at(7) + 50)
        self.assertNotIn('morning', await self.look(at(7) + 80))
        out = await self.look(at(7) + 95)
        self.assertEqual((out['morning']['greet'], [r['name'] for r in out['morning']['rows']]), (['Anna'], ['Anna']))
        self.goes('anna', 'Flur', at(7, 10))
        self.moves('off')
        await self.look(at(7, 12))
        await self.look(at(7, 15))
        self.moves('on')
        self.goes('ben', 'Bad', at(8))
        await self.look(at(8))
        self.assertEqual((await self.look(at(8) + 45))['morning']['greet'], ['Ben'])

    async def test_one_without_a_watch_gets_everybodys_and_uses_up_nobodys(self):
        self.moves('on')
        await self.look(at(7))
        self.assertNotIn('morning', await self.look(at(7) + 89))
        out = await self.look(at(7) + 90)
        self.assertEqual([r['name'] for r in out['morning']['rows']], ['Anna', 'Ben'])
        self.assertNotIn('greet', out['morning'])
        self.moves('off')
        self.assertNotIn('morning', await self.look(at(7, 10)))
        self.moves('on')
        self.assertNotIn('morning', await self.look(at(7, 20)))
        self.assertNotIn('morning', await self.look(at(7, 22)))                          # not a second time
        self.goes('anna', 'Bad', at(7, 23))
        self.assertEqual((await self.look(at(7, 24)))['morning']['greet'], ['Anna'])

    async def test_recognized_while_everybodys_is_up_is_greeted_once(self):
        self.moves('on')
        await self.look(at(7))
        first = (await self.look(at(7) + 90))['morning']['id']
        self.goes('anna', 'Bad', at(7) + 100)
        out = (await self.look(at(7) + 121))['morning']
        self.assertEqual((out['id'], out['greet']), (first, ['Anna']))
        self.assertEqual((await self.look(at(7) + 200))['morning']['id'], first)         # it does not come up anew
        self.assertNotIn('morning', await self.look(at(7, 30)))

    async def test_passing_by_shows_nothing(self):
        self.moves('on')
        await self.look(at(7))
        self.moves('off')
        for second in range(20, 200, 10):
            self.assertNotIn('morning', await self.look(at(7) + second))

    async def test_a_watch_nobody_moved_with_is_next_door(self):
        self.goes('anna', 'Bad', at(7))
        for second in (0, 60, 120):
            out = await self.look(at(7) + second)
            self.assertFalse('morning' in out or 'music' in out)
        self.moves('unavailable')                                                        # without the sensor as before it
        out = await self.look(at(7) + 180)
        self.assertTrue('morning' in out and 'music' in out)


class Morning(Base):
    async def test_once_a_day_for_each_person_never_at_night(self):
        self.m.ha.calendar['calendar.familie'] = [
            {'summary': 'Anna Zahnarzt', 'start': '2027-01-11T09:00:00+01:00', 'end': '2027-01-11T10:00:00+01:00', 'location': 'Beispielweg 1, Musterstadt'},
            {'summary': 'Chor', 'start': '2027-01-11T19:00:00+01:00', 'end': '2027-01-11T20:00:00+01:00'}]
        self.goes('anna', 'Bad', at(7))
        self.assertNotIn('morning', await self.look(at(7, 1), night=True))
        out = (await self.look(at(7, 2)))['morning']
        self.assertEqual([r['name'] for r in out['rows']], ['Anna'])
        self.assertEqual(out['rows'][0]['title'], 'Anna Zahnarzt')
        self.assertEqual(out['rows'][0]['leave'], at(8, 35))
        self.assertEqual(out['weather'], {'condition': 'rainy', 'temp': 3.4, 'high': 11, 'low': 8, 'rain': {'at': 14}})
        self.assertIn('morning', await self.look(at(7, 4)))
        self.assertNotIn('morning', await self.look(at(7, 5)))
        self.goes('ben', 'Bad', at(7, 30))
        out = (await self.look(at(7, 31)))['morning']
        self.assertEqual([(r['name'], r['title']) for r in out['rows']], [('Ben', 'Chor')])
        # A restart of this app does not bring them again.
        self.m.kachel_moments = km.Moments(self.folder)
        self.assertNotIn('morning', await self.look(at(7, 40)))

    async def test_somebody_without_a_name_gets_everybodys(self):
        self.m.ha.states['light.bad'] = {'state': 'on'}
        self.choice = km.clean({**SETUP, 'light': 'light.bad', 'by': ['watch', 'light']})
        out = await self.look(at(6))
        self.assertEqual([r['name'] for r in out['morning']['rows']], ['Anna', 'Ben'])
        self.assertNotIn('morning', await self.look(at(6, 10)))

    async def test_outside_its_hours_or_off_it_stays_away(self):
        self.goes('anna', 'Bad', at(4))
        self.assertNotIn('morning', await self.look(at(4, 30)))
        self.assertNotIn('morning', await self.look(at(11)))
        self.choice = km.clean({**SETUP, 'morning': {'on': False}})
        self.assertNotIn('morning', await self.look(at(7)))


class Leaving(Base):
    def event(self, title='Zahnarzt Anna', place='Beispielweg 1, Musterstadt'):
        self.m.ha.calendar['calendar.familie'] = [{'summary': title, 'start': '2027-01-11T09:00:00+01:00', 'end': '2027-01-11T10:00:00+01:00', 'location': place}]

    async def test_from_half_an_hour_before_until_fifteen_minutes_after(self):
        self.event()
        self.assertNotIn('leave', await self.look(at(8, 4)))
        out = (await self.look(at(8, 5)))['leave']
        self.assertEqual((out['who'], out['leave'], out['minutes'], out['soon'], out['gong']), ('Anna', at(8, 35), 20, 10, True))
        self.assertIn('leave', await self.look(at(8, 49)))
        self.assertNotIn('leave', await self.look(at(8, 50)))

    async def test_only_for_somebody_at_home(self):
        self.event()
        self.m.ha.states['person.anna'] = {'state': 'not_home'}
        self.assertNotIn('leave', await self.look(at(8, 20)))
        self.event('Elternabend')   # nobody named: everybody's, and Ben is at home
        self.m.kachel_moments.feeds.clear()
        out = await self.look(at(8, 21))
        self.assertEqual(out['leave']['who'], '')

    async def test_a_shift_leaves_when_its_helper_says(self):
        self.m.ha.states['input_datetime.ab'] = {'state': '12:00:00'}
        self.m.ha.states['input_datetime.beginn'] = {'state': '14:00:00'}
        self.m.ha.calendar['calendar.familie'] = [{'summary': 'Frühschicht', 'start': '2027-01-11', 'end': '2027-01-12'}]
        out = (await self.look(at(11, 45)))['leave']
        self.assertEqual((out['who'], out['leave'], out['start'], out['minutes']), ('Ben', at(12), at(14), 0))

    async def test_without_a_way_nothing_is_said_and_it_is_not_asked_again_and_again(self):
        self.event()
        with mock.patch('kachel_check.travel', new=mock.AsyncMock(side_effect=ValueError('no_route'))) as travel:
            for second in range(5):
                self.assertNotIn('leave', await self.look(at(8, 20) + second))
            self.assertEqual(travel.await_count, 1)

    def test_a_name_is_a_word_of_its_own(self):
        choice = km.clean(SETUP)
        self.assertEqual(km.owners(choice, 'Johanna besuchen'), ['Anna', 'Ben'])
        self.assertEqual(km.owners(choice, 'anna: Friseur'), ['Anna'])


class NextAppointment(Base):
    def next(self, *events, now=None):
        return km.next_up(self.choice, events, self.m.ha.states, now or at(12), TZ)

    @staticmethod
    def timed(title, start, hours=1):
        return {'summary': title, 'start': iso(start), 'end': iso(start + hours * 3600)}

    @staticmethod
    def whole(title, day, days=1):
        start = DAY.date() + timedelta(days=day)
        return {'summary': title, 'start': start.isoformat(), 'end': (start + timedelta(days=days)).isoformat()}

    async def test_it_is_told_whoever_is_there_and_read_for_the_week(self):
        read = mock.AsyncMock(return_value={'calendar.familie': [self.timed('Zahnarzt', at(9) + 2 * 86400)]})
        with mock.patch.object(self.m.ha, 'events', read):
            out = await self.look(at(12))
        self.assertFalse(out['here'])
        self.assertNotIn('morning', out)
        self.assertEqual(out['next'], {'title': 'Zahnarzt', 'start': int(at(9) + 2 * 86400), 'end': int(at(10) + 2 * 86400), 'all_day': False})
        first = next(c.args for c in read.await_args_list if c.args[0] == ['calendar.familie'])
        self.assertEqual((first[2] - first[1]).days, 8)

    async def test_nothing_ahead_says_nothing(self):
        self.assertNotIn('next', await self.look(at(12)))

    def test_the_soonest_that_has_not_ended(self):
        gone, runs, later = self.timed('Früh', at(8)), self.timed('Läuft', at(11, 30)), self.timed('Später', at(15))
        self.assertEqual(self.next(later, gone, runs)['title'], 'Läuft')
        self.assertEqual(self.next(later, gone, runs, now=at(12, 30))['title'], 'Später')
        self.assertIsNone(self.next(gone))

    def test_a_whole_day_comes_after_the_days_others_and_before_the_next_days(self):
        day, late, tomorrow = self.whole('Ausflug', 0), self.timed('Abendessen', at(19)), self.timed('Zahnarzt', at(8) + 86400)
        self.assertEqual(self.next(day, tomorrow, late)['title'], 'Abendessen')
        found = self.next(day, tomorrow, late, now=at(21))
        self.assertEqual((found['title'], found['all_day'], found['start']), ('Ausflug', True, int(at(0))))

    def test_what_began_before_today_or_is_far_off_or_broken_is_left_out(self):
        self.assertIsNone(self.next(self.whole('Urlaub', -3, 10), self.timed('Reise', at(8) - 86400, 48), self.whole('Fern', 8),
                                    {'summary': 'x', 'start': 'bald'}, {'summary': ' ', 'start': iso(at(15))}, {}))

    def test_a_shift_has_its_helpers_time(self):
        self.assertTrue(self.next(self.whole('Ben Frühschicht', 1))['all_day'])
        self.m.ha.states['input_datetime.ab'] = {'state': '05:10:00'}
        self.assertEqual(self.next(self.whole('Ben Frühschicht', 1))['start'], int(at(5, 10) + 86400))
        self.m.ha.states['input_datetime.beginn'] = {'state': '06:00:00'}
        found = self.next(self.whole('Ben Frühschicht', 1))
        self.assertEqual((found['start'], found['all_day']), (int(at(6) + 86400), False))

    def test_a_long_title_is_cut(self):
        self.assertEqual(len(self.next(self.timed('Wort ' * 40, at(15)))['title']), 60)


class Hints(Base):
    async def test_what_there_is_today(self):
        ha = self.m.ha
        ha.calendar['calendar.tonnen'] = [{'summary': 'Gelber Sack', 'start': '2027-01-11'}, {'summary': 'Papier', 'start': '2027-01-12'}]
        ha.calendar['calendar.geburtstage'] = [{'summary': 'Oma', 'start': '2027-01-11'}, {'summary': 'Opa', 'start': '2027-01-12'}]
        ha.states['binary_sensor.fenster'] = {'state': 'on', 'last_changed': iso(at(6)), 'attributes': {'friendly_name': 'Esszimmer'}}
        ha.states['binary_sensor.warning_ort_1'] = {'state': 'on', 'attributes': {'headline': 'Sturm ab 10 Uhr', 'severity': 'Severe'}}
        self.goes('anna', 'Bad', at(7))
        out = await self.look(at(7, 1))
        self.assertEqual([(h['kind'], h['text'], h.get('value')) for h in out['morning']['hints']],
                         [('warning', 'Sturm ab 10 Uhr', None), ('window', 'Esszimmer', 3), ('bins', 'Gelber Sack', 0), ('bins', 'Papier', 1),
                          ('birthday', 'Oma', None), ('car', '', 64)])
        self.assertEqual([n['kind'] for n in out['notes']], ['warning', 'window'])
        self.assertNotIn('notes', await self.look(at(7, 2), night=True))

    async def test_a_window_counts_when_it_is_open_long_and_cold_outside(self):
        states = self.m.ha.states
        states['binary_sensor.fenster'] = {'state': 'on', 'last_changed': iso(at(12))}
        self.assertNotIn('notes', await self.look(at(12, 29)))
        self.assertIn('notes', await self.look(at(12, 30)))
        states['weather.ort'] = {'state': 'sunny', 'attributes': {'temperature': 12}}
        self.assertNotIn('notes', await self.look(at(12, 31)))

    def test_rain_now_later_or_not(self):
        slots = [{'datetime': iso(at(h)), 'precipitation': 1 if h == 9 else 0} for h in range(24)]
        self.assertEqual(km.rain(slots, at(7), TZ), {'at': 9})
        self.assertEqual(km.rain(slots, at(9, 20), TZ), {'now': True})
        self.assertEqual(km.rain(slots, at(10), TZ), {})
        self.assertEqual(km.rain([{'datetime': 'x'}, {}], at(10), TZ), {})


class Damp(Base):
    async def day(self, minutes=40):
        for minute in range(minutes):
            await self.look(at(12) + minute * 60)

    def humid(self, value):
        self.m.ha.states['sensor.feuchte'] = {'state': str(value)}

    async def test_the_card_comes_with_the_shower_and_goes_when_it_is_nearly_normal(self):
        await self.day()
        self.humid(61.9)
        self.assertNotIn('air', await self.look(at(13)))
        self.humid(68)
        out = (await self.look(at(13, 1)))['air']
        self.assertEqual((out['state'], out['value'], out['normal'], out['can']), ('wet', 68, 54, True))
        self.humid(58)
        self.assertIn('air', await self.look(at(13, 30)))
        self.humid(56)
        self.assertNotIn('air', await self.look(at(13, 40)))
        self.assertEqual(self.m.ha.calls, [])   # nothing starts by itself

    async def test_a_fast_rise_in_an_aired_room_is_a_shower_too(self):
        await self.day(120)
        self.humid(48)
        self.assertNotIn('air', await self.look(at(14, 1)))
        self.humid(60.5)
        self.assertEqual((await self.look(at(14, 30)))['air']['state'], 'wet')

    async def test_a_room_that_only_goes_back_to_normal_is_not_damp(self):
        await self.day(120)
        self.humid(46)
        self.assertNotIn('air', await self.look(at(14, 1)))
        self.humid(55)
        self.assertNotIn('air', await self.look(at(14, 30)))

    async def test_a_slow_rise_is_none(self):
        await self.day(120)
        for minute, value in ((0, 52), (31, 56), (62, 60.5)):
            self.humid(value)
            self.assertNotIn('air', await self.look(at(14) + minute * 60))

    async def test_the_key_airs_and_says_until_when(self):
        await self.day()
        self.humid(68)
        await self.look(at(13))
        await km.air_start(self.m, self.m.kachel_moments, BOX, self.choice, at(13))
        self.assertEqual(self.m.ha.calls, [('button', 'press', {'entity_id': 'button.stosslueften'})])
        out = (await self.look(at(13, 1)))['air']
        self.assertEqual((out['state'], out['until'], out['total']), ('running', at(13, 10), 600))
        self.assertEqual((await self.look(at(13, 11)))['air']['state'], 'wet')

    async def test_a_ventilation_that_does_not_start_is_not_said_to_run(self):
        await self.day()
        self.humid(68)
        await self.look(at(13))
        self.m.ha.fails.add(('button', 'press'))
        with self.assertLogs('screen_manager', 'WARNING'), self.assertRaises(ValueError):
            await km.air_start(self.m, self.m.kachel_moments, BOX, self.choice, at(13))
        self.assertEqual((await self.look(at(13, 1)))['air']['state'], 'wet')

    def left(self, minutes):
        self.choice = km.clean({**SETUP, 'air': {**SETUP['air'], 'remaining': 'sensor.restzeit'}})
        self.m.ha.states['sensor.restzeit'] = {'state': str(minutes)}

    async def test_a_run_started_elsewhere_shows_as_long_as_the_ventilation_says(self):
        await self.day()
        self.left(0)
        self.assertNotIn('air', await self.look(at(13)))
        self.left(15)
        first = (await self.look(at(13, 1)))['air']
        self.assertEqual((first['state'], first['until'], first['total']), ('running', at(13, 16), 900))
        self.left(14)   # whole minutes, read late: the same run, the same end
        again = (await self.look(at(13, 2) + 20))['air']
        self.assertEqual((again['key'], again['until']), (first['key'], first['until']))
        self.left(1)
        self.assertNotIn('air', await self.look(at(13, 16) + 10))   # its last minute lasts: no second run
        self.left(0)
        self.assertNotIn('air', await self.look(at(13, 17)))
        self.left(15)
        self.assertNotEqual((await self.look(at(13, 30)))['air']['key'], first['key'])

    async def test_a_run_that_is_stopped_is_gone_at_once(self):
        await self.day()
        self.left(0)
        await km.air_start(self.m, self.m.kachel_moments, BOX, self.choice, at(13))
        self.assertEqual((await self.look(at(13) + 30))['air']['state'], 'running')   # it has not said so yet
        self.left(8)
        self.assertEqual((await self.look(at(13, 2)))['air']['until'], at(13, 10))
        self.left('unavailable')
        self.assertEqual((await self.look(at(13, 3)))['air']['state'], 'running')
        self.left(0)
        self.assertNotIn('air', await self.look(at(13, 4)))

    async def test_a_run_keeps_its_card_when_the_room_dries_meanwhile(self):
        await self.day()
        self.humid(68)
        wet = (await self.look(at(13)))['air']
        await km.air_start(self.m, self.m.kachel_moments, BOX, self.choice, at(13, 1))
        self.humid(54)
        self.assertEqual((await self.look(at(13, 5)))['air']['key'], wet['key'])

    def test_the_time_left_wakes_the_loop(self):
        self.left(0)
        self.assertIn('sensor.restzeit', km.watched(self.choice))

    async def damp(self, start, minutes, value=68):
        """The room damp and airing by itself, looked at every minute: the minutes a run started, and what was said."""
        self.humid(value)
        runs, said = [], []
        for minute in range(minutes):
            before = len(self.m.ha.calls)
            said.append((await self.look(start + minute * 60)).get('air', {}).get('state'))
            if len(self.m.ha.calls) > before:
                runs.append(minute)
        return runs, said

    async def test_by_itself_again_while_it_stays_damp_three_times_at_most(self):
        self.choice = km.clean({**SETUP, 'air': {**SETUP['air'], 'auto': True}})
        await self.day()
        runs, said = await self.damp(at(13), 90)
        self.assertEqual(runs, [0, 15, 30])            # ten minutes each, five between
        self.assertEqual((said[5], said[12], said[35], said[45]), ('running', None, 'running', 'wet'))
        await self.damp(at(14, 30), 1, 54)
        self.assertEqual((await self.damp(at(14, 40), 1))[0], [0])   # dry in between: the next shower counts anew

    async def test_not_again_once_it_is_dry_or_was_stopped_by_hand(self):
        self.left(0)
        self.choice['air']['auto'] = True
        await self.day()
        self.assertEqual((await self.damp(at(13), 2))[0], [0])
        self.left(8)
        self.choice['air']['auto'] = True
        await self.look(at(13, 2))
        self.m.ha.states['sensor.restzeit'] = {'state': '0'}         # stopped after three minutes
        self.assertEqual((await self.damp(at(13, 3), 40))[0], [])
        await self.damp(at(13, 45), 1, 54)
        self.assertEqual((await self.damp(at(13, 50), 1))[0], [0])
        self.assertEqual((await self.damp(at(13, 51), 40, 54))[0], [])

    async def test_a_ventilation_that_fails_is_not_tried_again_by_itself(self):
        self.choice = km.clean({**SETUP, 'air': {**SETUP['air'], 'auto': True}})
        await self.day()
        self.humid(68)
        self.m.ha.fails.add(('button', 'press'))
        with self.assertLogs('screen_manager', 'WARNING'), self.assertRaises(ValueError):
            await self.look(at(13))
        self.m.ha.fails.clear()
        self.assertEqual((await self.damp(at(13, 1), 30))[0], [])

    async def weighs(self, value, days, goal='78', **states):
        """What is said of Anna's weight, now `value`; `days` are what the scales said at 8 o'clock, by how many days ago."""
        people = [{**SETUP['people'][0], 'weight': 'sensor.gewicht', 'goal': 'sensor.ziel'}, SETUP['people'][1]]
        self.choice = km.clean({**SETUP, 'people': people, 'weight': {'on': states.get('on', True)}})
        self.m.ha.states['sensor.gewicht'] = {'state': str(value), 'attributes': {'unit_of_measurement': 'kg'}}
        self.m.ha.states['sensor.ziel'] = {'state': goal}
        rows, was = [], None
        for hour in range(-20 * 24, 7):
            ago, clock = -(hour // 24), hour % 24
            new = days.get(ago) if clock == 8 else None
            seen = [v for v in (was, new) if v is not None]
            was = new if new is not None else was
            if seen:
                rows.append({'start': (at(0) + hour * 3600) * 1000, 'min': min(seen), 'max': max(seen)})
        self.m.ha.request = mock.AsyncMock(return_value={'sensor.gewicht': rows})
        self.m.kachel_moments.feeds.clear()
        self.goes('anna', 'Bad', at(7))
        return (await self.look(at(7, 2), night=states.get('night', False))).get('weight')

    async def test_the_weight_of_who_is_recognised_and_what_it_changed_by(self):
        # Weighed just now, the last time four days ago: up, away from the goal, though the weeks before went down.
        self.assertEqual(await self.weighs(80.95, {9: 82.4, 6: 81, 4: 80.24}), {'name': 'Anna', 'value': 81.0, 'unit': 'kg', 'curve': True, 'change': 0.7, 'way': 'up', 'good': False})
        # Weighed yesterday and not since: still that change.
        self.assertEqual(await self.weighs(80.95, {4: 80.24, 1: 80.95}), {'name': 'Anna', 'value': 81.0, 'unit': 'kg', 'curve': True, 'change': 0.7, 'way': 'up', 'good': False})
        down = await self.weighs(80, {3: 80.6})
        self.assertEqual((down['change'], down['way'], down['good']), (-0.6, 'down', True))
        self.assertTrue((await self.weighs(80.6, {3: 80}, goal='85'))['good'])
        self.assertNotIn('good', await self.weighs(80, {3: 80.6}, goal='unknown'))
        flat = await self.weighs(80, {3: 80.1})
        self.assertEqual((flat['change'], flat['way'], 'good' in flat), (-0.1, 'flat', False))

    async def test_a_weight_of_the_first_time_has_no_change(self):
        for days in ({}, {2: 82}):
            self.assertEqual(await self.weighs(82, days), {'name': 'Anna', 'value': 82.0, 'unit': 'kg', 'curve': True})

    async def test_the_curve_of_whose_weight_is_shown(self):
        await self.weighs(80.95, {33: 90, 19: 84, 9: 82.4, 6: 81, 4: 80.24})
        ask = lambda: km.weight_curve(self.m, self.m.kachel_moments, BOX, self.choice, at(7, 3))
        self.assertEqual(await ask(), {'name': 'Anna', 'unit': 'kg', 'days': 30, 'goal': 78.0, 'points': [[19, 84], [9, 82.4], [6, 81], [4, 80.2], [0, 81.0]]})
        self.choice['weight']['curve'] = False
        with self.assertRaises(ValueError):
            await ask()
        self.choice['weight']['curve'] = True
        self.goes('anna', 'Flur', at(7, 3))
        await self.look(at(7, 10))
        with self.assertRaises(ValueError):          # she has gone: nobody else sees it
            await ask()

    def test_a_day_has_its_last_weighing(self):
        hour = lambda ago, clock, low, high: (at(clock) - ago * 86400, low, high)
        hours = [hour(31, 8, 90, 90), hour(3, 8, 81, 81), hour(3, 9, 81, 81), hour(2, 8, 80.5, 81), hour(2, 9, 80.5, 80.5), hour(1, 7, 80.5, 80.5),
                 hour(1, 18, 80.5, 80.5), hour(1, 19, 80.1, 80.1), hour(0, 6, 80.1, 80.1)]
        self.assertEqual(km.curve(hours, 79.96, at(7), TZ), [[3, 81], [2, 80.5], [1, 80.1], [0, 80.0]])
        self.assertEqual(km.curve(hours, 80.1, at(7), TZ), [[3, 81], [2, 80.5], [1, 80.1]], 'not weighed today')
        self.assertEqual(km.curve([*hours, hour(0, 7, 79.4, 80.1)], 79.4, at(8), TZ)[-1], [0, 79.4])
        self.assertEqual(km.curve([], 80, at(7), TZ), [[0, 80]])

    def nights(self, used, unit='kWh', entity='sensor.verbrauch', gap=()):
        """Hourly statistics: each of `used` {days ago: kWh between midnight and five}; 0.3 kWh in every other hour."""
        self.m.ha.states[entity] = {'state': '1', 'attributes': {'unit_of_measurement': unit, 'friendly_name': entity.split('.')[1].title()}}
        out = []
        for ago, much in used.items():
            for hour in range(24 if ago else 7):
                if (ago, hour) not in gap:
                    kwh = much / 5 if hour < 5 else 0.3
                    out.append({'start': (at(hour) - ago * 86400) * 1000, **({'mean': kwh * 1000} if unit == 'W' else {'change': kwh})})
        return out

    async def said_of_the_night(self, statistics, **settings):
        self.choice = km.clean({**SETUP, 'hints': {**SETUP['hints'], 'power_use': 'sensor.verbrauch', **settings}})
        self.m.ha.request = mock.AsyncMock(return_value=statistics)
        self.m.kachel_moments.feeds.clear()
        found = await km.night_power(self.m, self.choice, self.m.ha.states, at(7), TZ)
        said, notes = km.hints(self.choice, self.m.ha.states, {'night': found}, at(7), TZ)
        self.assertFalse([n for n in notes if n['kind'] == 'power'], 'only in the overview')
        return next(((h['text'], h['value'], h['usual']) for h in said if h['kind'] == 'power'), None)

    async def test_a_night_that_used_much_more_than_usual(self):
        usual = {ago: 1.0 for ago in range(1, 15)}
        for unit in ('kWh', 'W'):
            self.assertEqual(await self.said_of_the_night({'sensor.verbrauch': self.nights({**usual, 0: 2.4}, unit)}), ('', 24, 10), unit)
        self.assertIsNone(await self.said_of_the_night({'sensor.verbrauch': self.nights({**usual, 0: 1.4})}), 'less than power_above more')
        self.assertIsNone(await self.said_of_the_night({'sensor.verbrauch': self.nights({**{a: 5 for a in usual}, 0: 6})}), 'much, but not for this house')
        self.assertIsNone(await self.said_of_the_night({'sensor.verbrauch': self.nights({1: 1, 2: 1, 0: 9})}), 'too few nights to know')
        self.assertIsNone(await self.said_of_the_night({'sensor.verbrauch': self.nights({**usual, 0: 9}, gap={(0, 3)})}), 'an hour is missing')
        self.assertIsNone(await self.said_of_the_night({'sensor.verbrauch': self.nights({**usual, 0: 9}, '°C')}))
        self.assertIsNone(await self.said_of_the_night({}))

    async def test_the_device_that_ran(self):
        usual = {ago: 1.0 for ago in range(1, 15)}
        plugs = {'power_devices': ['sensor.rechner', 'sensor.lampe']}
        house = self.nights({**usual, 0: 2.4})
        rechner, lampe = (self.nights({**{a: 0.1 for a in usual}, 0: last}, 'W', f'sensor.{n}') for n, last in (('rechner', 1.2), ('lampe', 0.2)))
        self.assertEqual(await self.said_of_the_night({'sensor.verbrauch': house, 'sensor.rechner': rechner, 'sensor.lampe': lampe}, **plugs), ('Rechner', 24, 10))
        self.assertEqual(await self.said_of_the_night({'sensor.verbrauch': house, 'sensor.lampe': lampe}, **plugs), ('', 24, 10))

    async def test_the_night_is_asked_for_after_it_and_only_when_wanted(self):
        async def asked(hour, **settings):
            await self.said_of_the_night({}, **settings)
            self.m.ha.request.reset_mock()
            await km.read(self.m, self.m.kachel_moments, BOX, self.choice, at(hour), TZ)
            return self.m.ha.request.await_count
        self.assertEqual((await asked(4), await asked(6), await asked(6, power=False), await asked(6, power_use='')), (0, 1, 0, 0))
        self.assertIn('sensor.verbrauch', km.watched(km.clean({'hints': {'power_use': 'sensor.verbrauch'}})))

    def test_who_steps_on_twice_is_told_about_the_day_before(self):
        hour = lambda ago, clock, low, high: (at(clock) - ago * 86400, low, high)
        hours = [hour(2, 9, 81.0, 81.0), hour(1, 7, 81.0, 81.0), hour(1, 8, 80.4, 81.0), hour(1, 9, 80.4, 80.4), hour(1, 10, 80.2, 80.4), hour(1, 11, 80.2, 80.2)]
        self.assertEqual(km.last_time(hours, 80.2, at(7), TZ), 81.0)
        self.assertEqual(km.last_time(hours, 79.9, at(7), TZ), 80.2)

    async def test_no_weight_off_at_night_or_with_nobody_known(self):
        self.assertIsNone(await self.weighs(80, {3: 81}, on=False))
        self.assertIsNone(await self.weighs(80, {3: 81}, night=True))
        self.goes('anna', 'Flur', at(7, 3))
        self.assertNotIn('weight', await self.look(at(7, 10)))
        self.assertIn(('weight', 'on'), km.offered(self.choice))
        self.assertNotIn(('weight', 'on'), km.offered(km.clean(SETUP)))
        self.assertIn('sensor.gewicht', km.watched(self.choice))
        with self.assertRaises(ValueError):
            km.clean({'people': [{'name': 'Anna', 'weight': 'light.a'}]})

    async def test_by_itself_only_when_asked_for_and_not_at_night(self):
        self.choice = km.clean({**SETUP, 'air': {**SETUP['air'], 'auto': True}})
        await self.day()
        self.humid(68)
        await self.look(at(13), night=True)
        self.assertEqual(self.m.ha.calls, [])
        await self.look(at(13, 1))
        self.assertEqual(len(self.m.ha.calls), 1)


@types.coroutine
def turn():
    yield


class Radio(Base):
    def setUp(self):
        super().setUp()
        patch = mock.patch('kachel_moments.asyncio.sleep', new=mock.AsyncMock())
        patch.start()
        self.addCleanup(patch.stop)

    async def settle(self):
        """Lets the loop go round until what was started has run; asyncio.sleep is put aside here."""
        for _ in range(200):
            await turn()

    def played(self):
        return [d for domain, s, d in self.m.ha.calls if s == 'play_media']

    async def test_starts_quietly_for_the_person_it_is_on_for_once_a_day(self):
        self.goes('ben', 'Bad', at(7))
        await self.look(at(7, 1))
        await self.settle()
        self.assertEqual(self.m.ha.calls, [])
        self.goes('anna', 'Bad', at(7, 5))
        out = await self.look(at(7, 6))
        await self.settle()
        self.assertEqual(out['music'], {'on': True, 'name': 'Radio Beispiel'})
        self.assertEqual(self.played(), [{'entity_id': 'media_player.echo', 'media_id': 'Radio Beispiel', 'media_type': 'radio'}])
        levels = [d['volume_level'] for _, s, d in self.m.ha.calls if s == 'volume_set']
        self.assertEqual((levels[0], levels[-1]), (0.03, 0.4))
        self.m.ha.states['media_player.echo'] = {'state': 'playing'}
        self.assertIn('music', await self.look(at(7, 7)))
        self.m.ha.states['media_player.echo'] = {'state': 'idle'}   # stopped by voice
        self.assertNotIn('music', await self.look(at(7, 8)))
        self.assertNotIn('music', await self.look(at(7, 20)))
        self.assertEqual(len(self.played()), 1)

    async def test_not_at_night_not_over_other_music_not_outside_its_hours(self):
        self.goes('anna', 'Bad', at(5))
        await self.look(at(5, 59))
        await self.look(at(6, 1), night=True)
        self.assertEqual(self.m.ha.calls, [])
        self.m.ha.states['media_player.echo'] = {'state': 'playing'}
        self.assertNotIn('music', await self.look(at(6, 2)))
        await self.settle()
        self.assertEqual(self.m.ha.calls, [])

    async def test_stops_when_the_room_stays_empty(self):
        self.goes('anna', 'Bad', at(7))
        await self.look(at(7, 1))
        await self.settle()
        self.m.ha.states['media_player.echo'] = {'state': 'playing'}
        self.goes('anna', 'Flur', at(7, 10))
        await self.look(at(7, 12))
        self.assertIn('music', await self.look(at(7, 41)))
        self.assertNotIn('music', await self.look(at(7, 42)))
        await self.settle()
        self.assertEqual(self.m.ha.calls[-1], ('media_player', 'media_stop', {'entity_id': 'media_player.echo'}))

    async def test_a_station_that_does_not_play_leaves_the_volume_as_it_was(self):
        self.m.ha.fails.add(('music_assistant', 'play_media'))
        self.goes('anna', 'Bad', at(7))
        with self.assertLogs('screen_manager', 'WARNING'):
            await self.look(at(7, 1))
            await self.settle()
        self.assertEqual(self.m.ha.calls[-1], ('media_player', 'volume_set', {'entity_id': 'media_player.echo', 'volume_level': 0.4}))
        self.assertNotIn('music', await self.look(at(7, 2)))


class Session(Base):
    async def test_told_only_to_a_device_that_has_them_at_a_change_and_in_its_session(self):
        sent = []

        async def auxiliary(message, session=None, revision=None):
            sent.append(message)
            return True
        sender = SimpleNamespace(session='s1', confirmed='r1', features={'functions'}, name='Bad', auxiliary=auxiliary)
        self.m.page_senders[BOX] = sender
        with mock.patch('kachel_moments.night_of', return_value=False):
            self.assertFalse(await km.sync(self.m, BOX))
            sender.features.add('moments')
            self.assertTrue(await km.sync(self.m, BOX))
            self.assertEqual((sent[-1]['op'], sent[-1]['on']), ('moments', False))
            self.assertFalse(await km.sync(self.m, BOX))
            self.m.kachel_functions.put(BOX, {'moments': self.choice})
            self.assertTrue(await km.sync(self.m, BOX))
            self.assertTrue(sent[-1]['on'])
            self.assertFalse(await km.sync(self.m, BOX))
            sender.session = 's2'
            self.assertTrue(await km.sync(self.m, BOX))

    async def test_a_device_without_words_for_the_nights_power_is_not_told(self):
        sent = []

        async def auxiliary(message, session=None, revision=None):
            sent.append(message)
            return True
        sender = SimpleNamespace(session='s1', confirmed='r1', features={'moments'}, name='Bad', auxiliary=auxiliary)
        self.m.page_senders[BOX] = sender
        self.m.kachel_functions.put(BOX, {'moments': self.choice})
        said = {'on': True, 'morning': {'id': 'm', 'hints': [{'key': 'c', 'kind': 'car', 'value': 64}, {'key': 'p', 'kind': 'power', 'value': 24, 'usual': 10}]}}
        with mock.patch('kachel_moments.night_of', return_value=False), mock.patch('kachel_moments.look', side_effect=lambda *a: copy.deepcopy(said)):
            for features, kinds in (({'moments'}, ['car']), ({'moments', 'moments_power'}, ['car', 'power'])):
                sender.features = features
                await km.sync(self.m, BOX)
                self.assertEqual([h['kind'] for h in sent[-1]['morning']['hints']], kinds)

    async def test_the_devices_keys(self):
        self.assertIs(ka.ASKS['moments'], ka._moments)
        with self.assertRaises(ValueError):
            await km.act(self.m, BOX, {}, {'do': 'air_start'})
        self.m.kachel_functions.put(BOX, {'moments': self.choice})
        await km.act(self.m, BOX, {}, {'do': 'air_start'})
        await km.act(self.m, BOX, {}, {'do': 'music_stop'})
        self.assertEqual([c[:2] for c in self.m.ha.calls], [('button', 'press'), ('media_player', 'media_stop')])
        with self.assertRaises(ValueError):
            await km.act(self.m, BOX, {}, {'do': 'unlock'})

    async def test_what_the_device_sets_is_the_same_setting_as_here(self):
        self.m.kachel_functions.put(BOX, {'moments': self.choice, 'page_turn': 'swipe'})
        kept = lambda: self.m.kachel_functions.get(BOX)  # noqa: E731
        self.assertEqual((await self.look(at(13)))['set'], {
            'air.auto': False, 'morning.on': True, 'morning.greet': True, 'leave.on': True, 'brush.minutes': 3, 'brush.tones': True,
            'music.on': True, 'music.empty': 30, 'quiet.on': True, 'quiet.show': 'clock'})
        for key, value in {'air.auto': True, 'morning.on': False, 'morning.greet': False, 'leave.on': False, 'brush.minutes': 2,
                           'brush.tones': False, 'music.on': False, 'music.empty': 15, 'quiet.on': False, 'quiet.show': 'tiles'}.items():
            part, name = key.split('.')
            before = kept()['moments']
            await km.act(self.m, BOX, {}, {'do': 'set', 'key': key, 'value': value})
            self.assertEqual(kept()['moments'], {**before, part: {**before[part], name: value}})   # and nothing else
            self.choice = km.chosen(kept())
            self.assertEqual((await self.look(at(13)))['set'][key], value)   # off, it can still be turned on again
        self.assertEqual(kept()['page_turn'], 'swipe')
        self.assertEqual(self.m.ha.calls, [])

    async def test_the_device_sets_nothing_else_and_nothing_that_does_not_fit(self):
        self.m.kachel_functions.put(BOX, {'moments': self.choice})
        for key, value in (('air.auto', None), ('air.auto', 1), ('air.auto', 'on'), ('brush.minutes', 4), ('quiet.show', 'tv'), ('music.empty', 0),
                           ('air.button', 'button.anders'), ('music.station', 'Anderer Sender'), ('people', []), ('dwell', 5), (None, True), ('air', {})):
            with self.assertRaises(ValueError, msg=key):
                await km.act(self.m, BOX, {}, {'do': 'set', 'key': key, 'value': value})
        self.assertEqual(self.m.kachel_functions.get(BOX)['moments'], self.choice)

    async def test_only_what_is_set_up_is_offered(self):
        for air in ({'button': ''}, {'humidity': ''}, {'on': False}):
            choice = km.clean({**SETUP, 'air': {**SETUP['air'], **air}})
            self.assertNotIn(('air', 'auto'), km.offered(choice))
        bare = km.clean({**SETUP, 'people': [], 'calendars': [], 'music': {}, 'brush': {'on': False}, 'air': {}})
        self.assertEqual(km.offered(bare), [('morning', 'on'), ('quiet', 'on'), ('quiet', 'show')])

    def test_a_long_day_still_fits(self):
        body = {'morning': {'hints': [{'text': 'ä' * 700} for _ in range(6)]}, 'notes': [{'text': 'x'}]}
        km.fitting(body)
        self.assertLessEqual(len(json.dumps(body, ensure_ascii=False).encode()), km.BYTES)

    def test_the_night_is_the_devices_own_switch(self):
        self.m.ha.registry = [{'entity_id': 'switch.bad_night', 'original_name': 'Night mode', 'device_id': 'd1'}]
        self.m.ha.states['switch.bad_night'] = {'state': 'on'}
        with mock.patch('kachel_device.devices_of', return_value={'d1'}):
            self.assertTrue(km.night_of(self.m, {}))
        with mock.patch('kachel_device.devices_of', return_value={'d2'}):
            self.assertFalse(km.night_of(self.m, {}))


if __name__ == '__main__':
    unittest.main()
