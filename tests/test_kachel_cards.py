"""Kachel Manager: the screensaver's cards for the bins, warnings, what is open and the car (kachel_cards.py). All made up."""
import asyncio
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager' / 'app'))

import kachel_ask as ka  # noqa: E402
import kachel_cards as kc  # noqa: E402
import kachel_check  # noqa: E402
import kachel_extras as ke  # noqa: E402

BOX = 'text.bad'
TZ = timezone(timedelta(hours=1))


def at(clock, day=5):
    h, m = map(int, clock.split(':'))
    return datetime(2027, 1, day, h, m, tzinfo=TZ).timestamp()


def state(value, changed=None, **attrs):
    return {'state': value, 'attributes': attrs, 'last_changed': datetime.fromtimestamp(changed or at('8:00'), timezone.utc).isoformat()}


class HA:
    time_zone = TZ

    def __init__(self, states=None, events=None):
        self.states, self.kept, self.asked = states or {}, events or {}, 0

    async def events(self, entities, start, end):
        self.asked += 1
        return {e: self.kept.get(e, []) for e in entities}


def manager(functions, states=None, events=None, tiles=()):
    return SimpleNamespace(ha=HA(states, events), kachel_functions=SimpleNamespace(get=lambda inbox: functions), screen=lambda inbox: {},
                           layouts={BOX: {'tiles': [{'entity': e, 'name': n} for e, n in tiles]}}, kachel_sources=None)


def ask(m, clock, day=5):
    return asyncio.run(kc.cards(m, BOX, {}, {}, now=at(clock, day)))


BINS = {'calendar.abfall': [{'summary': 'Wertstoffhof geöffnet', 'start': '2027-01-06'}, {'summary': 'Papier', 'start': '2027-01-06'}, {'summary': 'Gelber Sack', 'start': '2027-01-08'},
                            {'summary': 'Gelber Sack', 'start': '2027-01-08'}]}


class Bins(unittest.TestCase):
    F = {'notices': {'waste': 'calendar.abfall'}}

    def test_the_evening_before_and_the_morning(self):
        m = manager(self.F, events=BINS)
        self.assertNotIn('bins', ask(m, '16:59'))
        out = ask(m, '17:00')['bins']
        self.assertEqual((out['names'], out['day'], out['next']['names']), (['Papier'], int(at('0:00', 6)), ['Gelber Sack']))
        self.assertEqual(ask(m, '9:59', 6)['bins']['names'], ['Papier'])
        self.assertNotIn('bins', ask(m, '10:00', 6))

    def test_the_hour_can_be_set_and_the_other_choice_does_too(self):
        f = {'moments': {'hints': {'waste': 'calendar.abfall'}}, 'extra_values': {'card_bins': {'at': '19:00'}}}
        m = manager(f, events=BINS)
        self.assertNotIn('bins', ask(m, '18:30'))
        self.assertIn('bins', ask(m, '19:00'))

    def test_the_calendar_is_not_read_at_every_ask(self):
        m = manager(self.F, events=BINS)
        ask(m, '17:00'), ask(m, '17:01')
        self.assertEqual(m.ha.asked, 1)


class Warnings(unittest.TestCase):
    F = {'notices': {'weather': ['binary_sensor.warning_ort_1', 'binary_sensor.warning_ort_2', 'sensor.ort_current_warning_level', 'weather.ort']}}

    def nina(self, headline, severity='Severe', **more):
        return state('on', headline=headline, severity=severity, **more)

    def test_the_worst_that_still_holds(self):
        m = manager(self.F, {
            'binary_sensor.warning_ort_1': self.nina('Amtliche WARNUNG vor STURMBÖEN', 'Moderate', start='2027-01-05T21:00:00+01:00', expires='2027-01-06T06:00:00+01:00'),
            'binary_sensor.warning_ort_2': self.nina('Amtliche UNWETTERWARNUNG vor SCHWEREM GEWITTER', expires='2027-01-05T12:00:00+01:00')})
        out = ask(m, '18:00')['warning']
        self.assertEqual({k: out[k] for k in ('title', 'before', 'severe', 'kind', 'from', 'until')},
                         {'title': 'Sturmböen', 'before': True, 'severe': False, 'kind': 'wind', 'from': int(at('21:00')), 'until': int(at('6:00', 6))})
        out = ask(m, '11:00')['warning']
        self.assertEqual((out['title'], out['kind'], out['severe']), ('Schwerem Gewitter', 'storm', True))

    def test_small_ones_only_when_wanted(self):
        states = {'sensor.ort_current_warning_level': state('1', warning_1_headline='Amtliche WARNUNG vor FROST', warning_1_end='2027-01-06T10:00:00+01:00')}
        self.assertNotIn('warning', ask(manager(self.F, states), '18:00'))
        f = {**self.F, 'extra_values': {'card_warning': {'level': 1}}}
        self.assertEqual(ask(manager(f, states), '18:00')['warning']['kind'], 'ice')

    def test_another_headline_stays_as_it_is(self):
        out = ask(manager(self.F, {'binary_sensor.warning_ort_1': self.nina('Bombenfund: Bereich meiden')}), '18:00')['warning']
        self.assertEqual((out['title'], out['before'], out['kind']), ('Bombenfund: Bereich meiden', False, 'other'))
        self.assertNotIn('from', out)


class House(unittest.TestCase):
    F = {'moments': {'hints': {'windows': ['binary_sensor.esszimmer']}, 'weather': 'weather.ort'}}
    TILES = (('cover.garage', 'Garage'), ('cover.rollladen', 'Rollladen'), ('lock.tuer', 'Haustür'), ('light.bad', 'Licht'))

    def states(self, **more):
        return {'binary_sensor.esszimmer': state('on', at('20:20'), device_class='window', friendly_name='Fenster Esszimmer'),
                'cover.garage': state('open', at('19:00'), device_class='garage'), 'cover.rollladen': state('open', device_class='shutter'),
                'lock.tuer': state('locked'), 'light.bad': state('on'), 'weather.ort': state('cloudy', temperature=3.4), **more}

    def test_what_is_open_in_the_evening_the_longest_first(self):
        m = manager(self.F, self.states(), tiles=self.TILES)
        self.assertNotIn('house', ask(m, '19:59'))
        out = ask(m, '21:00')['house']
        self.assertEqual([(o['name'], o['kind']) for o in out['open']], [('Garage', 'cover'), ('Fenster Esszimmer', 'opening')])
        self.assertEqual((out['outside'], out['more']), (3, 0))
        self.assertEqual(len(ask(m, '20:25')['house']['open']), 1)   # the window only just

    def test_nothing_when_all_is_closed_or_unknown(self):
        m = manager(self.F, self.states(**{'binary_sensor.esszimmer': state('unavailable'), 'cover.garage': state('closed', device_class='garage')}), tiles=self.TILES)
        self.assertNotIn('house', ask(m, '21:00'))

    def test_no_more_than_three_are_named(self):
        f = {'moments': {'hints': {'windows': [f'binary_sensor.f{i}' for i in range(5)]}}}
        out = ask(manager(f, {f'binary_sensor.f{i}': state('on') for i in range(5)}), '21:00')['house']
        self.assertEqual((len(out['open']), out['more']), (3, 2))


class Trip(unittest.TestCase):
    F = {'moments': {'calendars': ['calendar.wir']}, 'energy': {'car': {'soc': 'sensor.soc', 'range': 'sensor.weit'}}}
    STATES = {'sensor.soc': state('78'), 'sensor.weit': state('310', unit_of_measurement='km')}

    def events(self, *places):
        return {'calendar.wir': [{'summary': 'Termin', 'start': f'2027-01-05T{9 + i:02}:00:00+01:00', 'end': f'2027-01-05T{9 + i:02}:30:00+01:00', 'location': p}
                                 for i, p in enumerate(places)]}

    def ask(self, clock, *places, states=None, functions=None):
        async def travel(manager, inbox, screen, args):
            if args['to'] == 'Nirgendwo':
                raise ValueError('no_route')
            return {'minutes': 10, 'distance': {'Musterweg 1': 14.2, 'Beispielplatz 2': 7.0, 'Fernweg 9': 150.0}[args['to']]}
        with mock.patch.object(kachel_check, 'travel', travel):
            return ask(manager(functions or self.F, states or self.STATES, self.events(*places)), clock).get('trip')

    def test_the_ways_there_and_back(self):
        self.assertEqual(self.ask('7:10', 'Musterweg 1', 'Beispielplatz 2'), {'soc': 78, 'range': 310, 'km': 42, 'enough': True, 'least': False})
        self.assertEqual(self.ask('9:30', 'Musterweg 1', 'Beispielplatz 2')['km'], 14)   # the first is over

    def test_too_far_with_the_reserve(self):
        self.assertFalse(self.ask('7:10', 'Fernweg 9')['enough'])
        self.assertTrue(self.ask('7:10', 'Fernweg 9', functions={**self.F, 'extra_values': {'card_trip': {'reserve': 10}}})['enough'])

    def test_a_place_without_a_way_makes_it_at_least(self):
        self.assertTrue(self.ask('7:10', 'Musterweg 1', 'Nirgendwo')['least'])
        self.assertIsNone(self.ask('7:10', 'Nirgendwo'))

    def test_nothing_without_places_a_range_or_after_noon(self):
        self.assertIsNone(self.ask('7:10'))
        self.assertIsNone(self.ask('7:10', 'https://example.org/call'))
        self.assertIsNone(self.ask('12:00', 'Musterweg 1'))
        self.assertIsNone(self.ask('7:10', 'Musterweg 1', states={'sensor.soc': state('78'), 'sensor.weit': state('unknown')}))


class Ask(unittest.TestCase):
    def test_each_can_be_turned_off_by_itself_and_all_off_is_none(self):
        m = manager({**Bins.F, 'extras': {'card_bins': {'on': False}}}, events=BINS)
        self.assertEqual(ask(m, '18:00'), {'seconds': 60})
        with self.assertRaises(ValueError):
            ask(manager({'extras': {idea: {'on': False} for idea in kc.IDEAS}}), '18:00')
        self.assertIn('cards', ka.ASKS)

    def test_nothing_set_up_is_an_empty_answer(self):
        self.assertEqual(ask(manager({}), '21:00'), {'seconds': 60})

    def test_the_values_have_their_limits(self):
        self.assertEqual(ke.clean_values({'card_warning': {'level': 2}, 'card_trip': {'reserve': 50}}), {'card_trip': {'reserve': 50}})
        with self.assertRaises(ValueError):
            ke.clean_values({'card_warning': {'level': 5}})

    def test_the_good_nights_hours(self):
        self.assertEqual(ke.clean_values({'good_night': {'from': '21:45', 'to': '06:00'}}), {'good_night': {'from': '21:45'}})
        for bad in ({'from': '12:00'}, {'to': '13:00'}):
            with self.assertRaises(ValueError):
                ke.clean_values({'good_night': bad})
        self.assertEqual(ke.full({'bath_busy': {'on': False}}, ['good_night', 'bath_busy']), {'good_night': {'on': True}, 'bath_busy': {'on': False}})


if __name__ == '__main__':
    unittest.main()
