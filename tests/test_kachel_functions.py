"""Kachel Manager: what is set up for a Kachel device (screen_manager/app/kachel_functions.py): checked as the tablet
takes it (fire-app, `functions` v2), kept per screen, sent in the screen's session once per hello and on every change,
and the presence after the hello, on a change and at least every minute."""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_functions as kf  # noqa: E402


class Clean(unittest.TestCase):
    def test_everything_as_the_tablet_takes_it(self):
        self.assertEqual(kf.clean({
            'presence': {'entities': ['binary_sensor.wohnzimmer_praesenz', 'binary_sensor.wohnzimmer_praesenz']},
            'page_turn': {'ways': ['remote', 'swipe']},
            'assist': {'ways': ['wake_word'], 'pipeline': ' Home Assistant '},
            'notices': {'doorbell': 'event.haustuer', 'waste': 'calendar.abfall', 'missed': True, 'weather': '', 'post': None}}),
            {'presence': {'entities': ['binary_sensor.wohnzimmer_praesenz']}, 'page_turn': {'ways': ['swipe', 'remote']},
             'assist': {'ways': ['wake_word'], 'pipeline': 'Home Assistant'},
             'notices': {'doorbell': 'event.haustuer', 'waste': 'calendar.abfall', 'missed': True}})

    def test_nothing_is_everything_off(self):
        self.assertEqual(kf.clean({}), {})
        self.assertEqual(kf.clean({'presence': None, 'notices': {'weather': ''}}), {})

    def test_what_is_refused(self):
        self.assertEqual(kf.clean({'presence': {'entities': ['person.philip', 'device_tracker.handy']}})['presence']['entities'],
                         ['person.philip', 'device_tracker.handy'])
        for bad in ({'presence': {'entities': ['light.x']}}, {'page_turn': {'ways': ['shake']}}, {'assist': {'ways': ['clap']}},
                    {'notices': {'doorbell': 'light.x'}}, {'notices': {'alarm': 'event.x'}}, [],
                    {'presence': {'entities': [f'binary_sensor.p{i}' for i in range(5)]}}):
            with self.assertRaises(ValueError, msg=bad):
                kf.clean(bad)


    def test_weather_warnings_from_nina_and_the_dwd(self):
        """W6, 2026-12-14: the living room took its warnings from NINA (binary_sensor.warning_werne_…_1 to _5)."""
        nina = [f'binary_sensor.warning_werne_stadt_unna_nordrhein_westfalen_{i}' for i in range(1, 6)]
        self.assertEqual(kf.clean({'notices': {'weather': nina[0]}}), {'notices': {'weather': nina[0]}})
        self.assertEqual(kf.clean({'notices': {'weather': [nina[0]]}}), {'notices': {'weather': nina[0]}})
        self.assertEqual(kf.clean({'notices': {'weather': nina + [nina[0]]}}), {'notices': {'weather': nina}})
        self.assertEqual(kf.clean({'notices': {'weather': []}}), {})
        dwd = ['sensor.werne_current_warning_level', 'sensor.werne_advance_warning_level', 'weather.eikawaeldchen']
        self.assertEqual(kf.clean({'notices': {'weather': dwd}}), {'notices': {'weather': dwd}})
        for bad in ('binary_sensor.fenster', 'sensor.temperatur', 'light.x', nina + ['weather.werne'], [1], [{'x': 1}],
                    'binary_sensor.warning_werne'):
            with self.assertRaises(ValueError, msg=bad):
                kf.clean({'notices': {'weather': bad}})


    def test_room_sensors_with_their_rooms(self):
        """W6 M4: Bermuda's sensor.<device>_area says near when it names a room chosen."""
        wanted = {'presence': {'entities': ['sensor.philips_uhr_area', 'binary_sensor.flur'], 'rooms': [' Wohnzimmer ', 'Wohnzimmer', 'Küche']}}
        self.assertEqual(kf.clean(wanted), {'presence': {'entities': ['sensor.philips_uhr_area', 'binary_sensor.flur'], 'rooms': ['Wohnzimmer', 'Küche']}})
        self.assertEqual(kf.clean({'presence': {'entities': ['binary_sensor.flur'], 'rooms': []}}), {'presence': {'entities': ['binary_sensor.flur']}})
        for bad in ({'presence': {'entities': ['sensor.philips_uhr_area']}}, {'presence': {'entities': ['sensor.x_area'], 'rooms': 'Wohnzimmer'}},
                    {'presence': {'entities': ['sensor.x_area'], 'rooms': ['a', 'b', 'c', 'd', 'e']}}, {'presence': {'entities': ['sensor.x_area'], 'rooms': ['']}}):
            with self.assertRaises(ValueError, msg=bad):
                kf.clean(bad)
        functions = kf.clean(wanted)
        state = lambda area, flur='off': {'sensor.philips_uhr_area': {'state': area}, 'binary_sensor.flur': {'state': flur}}
        self.assertTrue(kf.present(functions, state('wohnzimmer')))
        self.assertTrue(kf.present(functions, state('Küche')))
        self.assertFalse(kf.present(functions, state('Büro')))
        self.assertFalse(kf.present(functions, state('unknown')))
        self.assertTrue(kf.present(functions, state('Büro', 'on')))
        self.assertIsNone(kf.present(functions, {'sensor.philips_uhr_area': {'state': 'unavailable'}}))


class Sender:
    def __init__(self, features=('functions',)):
        self.session, self.confirmed, self.features, self.name = 'a' * 16, 'rev1', set(features), 'Fire'
        self.sent = []

    async def auxiliary(self, message, *, session, revision):
        self.sent.append(message)
        return True


class HA:
    def __init__(self):
        self.states = {'binary_sensor.p': {'state': 'off', 'attributes': {'friendly_name': 'Flur Bewegung'}}}


class Manager:
    def __init__(self, folder, sender):
        self.kachel_functions = kf.Functions(folder)
        self.page_senders = {'text.fire': sender}
        self.ha = HA()


class Sync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_once_per_session_and_on_change_with_presence(self):
        sender = Sender()
        manager = Manager(self.tmp.name, sender)
        manager.kachel_functions.put('text.fire', kf.clean({'presence': {'entities': ['binary_sensor.p']}}))
        self.assertTrue(asyncio.run(kf.sync(manager, 'text.fire')))
        self.assertEqual(sender.sent, [{'op': 'functions', 'presence': {'entities': ['binary_sensor.p'], 'names': ['Flur Bewegung']}},
                                       {'op': 'presence', 'present': False}])
        self.assertFalse(asyncio.run(kf.sync(manager, 'text.fire')), 'nothing new')
        manager.ha.states['binary_sensor.p'] = {'state': 'on', 'attributes': {'friendly_name': 'Flur Bewegung'}}
        asyncio.run(kf.sync(manager, 'text.fire'))
        self.assertEqual(sender.sent[-1], {'op': 'presence', 'present': True})
        sender.session = 'b' * 16   # a new hello: everything again
        asyncio.run(kf.sync(manager, 'text.fire'))
        self.assertEqual([m['op'] for m in sender.sent[-2:]], ['functions', 'presence'])
        # kept across a restart of the app
        self.assertEqual(json.loads((Path(self.tmp.name) / kf.FILE).read_text())['text.fire']['presence']['entities'], ['binary_sensor.p'])
        self.assertEqual(kf.Functions(self.tmp.name).get('text.fire'), {'presence': {'entities': ['binary_sensor.p']}})

    def test_a_screen_without_the_word_gets_nothing(self):
        sender = Sender(features=())
        manager = Manager(self.tmp.name, sender)
        manager.kachel_functions.put('text.fire', {'page_turn': {'ways': ['swipe']}})
        self.assertFalse(asyncio.run(kf.sync(manager, 'text.fire')))
        self.assertEqual(sender.sent, [])

    def test_an_empty_choice_still_goes_out_once(self):
        sender = Sender()
        manager = Manager(self.tmp.name, sender)
        asyncio.run(kf.sync(manager, 'text.fire'))
        self.assertEqual(sender.sent, [{'op': 'functions'}])
        self.assertEqual(manager.kachel_functions.watched(), set())

    def test_people_and_trackers_at_home(self):
        functions = {'presence': {'entities': ['person.philip', 'device_tracker.handy']}}
        self.assertTrue(kf.present(functions, {'person.philip': {'state': 'home'}, 'device_tracker.handy': {'state': 'not_home'}}))
        self.assertFalse(kf.present(functions, {'person.philip': {'state': 'Arbeit'}, 'device_tracker.handy': {'state': 'not_home'}}))

    def test_presence_unknown_is_not_sent(self):
        self.assertIsNone(kf.present({'presence': {'entities': ['binary_sensor.gone']}}, {}))
        self.assertTrue(kf.present({'presence': {'entities': ['binary_sensor.a', 'binary_sensor.b']}},
                                   {'binary_sensor.a': {'state': 'off'}, 'binary_sensor.b': {'state': 'on'}}))


class TheLivingRoom(unittest.TestCase):
    """W6 M1 (Philip 2026-12-14: like the Fire): the living room's T510 (board gta3xl) gets its functions from here as soon as
    its hello names `functions`. Nothing in this module asks for the board: the Fire, Kachel light and the T510 are one case."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_everything_the_old_living_room_had(self):
        sender = Sender()
        sender.name = 'Wohnzimmer Display'
        manager = Manager(self.tmp.name, sender)
        wanted = {'presence': {'entities': ['binary_sensor.p']}, 'page_turn': {'ways': ['swipe', 'remote']},
                  'assist': {'ways': ['tap_clock', 'wake_word'], 'pipeline': 'preferred'},
                  'notices': {'doorbell': 'binary_sensor.p', 'missed': True}}
        manager.kachel_functions.put('text.fire', kf.clean(wanted))
        self.assertTrue(asyncio.run(kf.sync(manager, 'text.fire')))
        functions = sender.sent[0]
        self.assertEqual(functions['op'], 'functions')
        self.assertEqual(functions['page_turn'], {'ways': ['swipe', 'remote']})
        self.assertEqual(functions['assist'], {'ways': ['tap_clock', 'wake_word'], 'pipeline': 'preferred'})
        self.assertIn('doorbell', functions['notices'])
        self.assertEqual(sender.sent[1], {'op': 'presence', 'present': False})

    def test_no_board_decides_here(self):
        import inspect
        source = inspect.getsource(kf)
        for board in ('gta3xl', 'fire8', 'a12s', 'kachel_board', 'APP_BOARDS'):
            self.assertNotIn(board, source, 'the hello decides, never the board')


if __name__ == '__main__':
    unittest.main()


class Assistant(unittest.TestCase):
    """The Kachel integration's choice of assistant (kachel-verbindung 0.4.0), found by its translation key on the tablet."""

    def test_found_on_the_tablet(self):
        class HA:
            devices = [{'id': 'fire'}, {'id': 'seiten', 'via_device_id': 'fire'}]
            registry = [{'entity_id': 'select.neufire_assistant', 'platform': 'kachel', 'device_id': 'fire', 'translation_key': 'pipeline'},
                        {'entity_id': 'select.other_assistant', 'platform': 'kachel', 'device_id': 'other', 'translation_key': 'pipeline'}]
            states = {'select.neufire_assistant': {'state': 'preferred', 'attributes': {'options': ['preferred', 'Home Assistant']}}}

        class M:
            ha = HA()
        self.assertEqual(kf.assistant_of(M(), {'device_id': 'seiten'}),
                         {'entity': 'select.neufire_assistant', 'value': 'preferred', 'options': ['preferred', 'Home Assistant']})
        self.assertIsNone(kf.assistant_of(M(), {'device_id': 'nothing'}))
