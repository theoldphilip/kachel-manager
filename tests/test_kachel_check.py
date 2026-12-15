"""Kachel Manager: the good-night check and the way's time for a Kachel tablet (kachel_check, asks of kachel_ask, W6 P5)."""
import asyncio
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_check as kc  # noqa: E402
import kachel_functions as kf  # noqa: E402


class HA:
    def __init__(self, states):
        self.states, self.calls, self.answers = states, [], []

    async def call_service(self, domain, service, data):
        self.calls.append((domain, service, data))
        for entity in data['entity_id']:
            self.states[entity]['state'] = {'turn_off': 'off', 'close_cover': 'closed', 'lock': 'locked'}[service]

    async def call_answer(self, domain, service, data):
        self.answers.append((domain, service, data))
        return {'routes': [{'duration': 31.6, 'distance': 27.42, 'name': 'A1'}, {'duration': 35, 'distance': 25, 'name': 'B54'}]}


class Keeper:
    def __init__(self, chosen):
        self.chosen = chosen

    def get(self, inbox):
        return self.chosen


class Manager:
    def __init__(self, states, chosen=None):
        self.ha = HA(states)
        self.layouts = {'text.wz': {'tiles': [
            {'entity': 'light.wohnzimmer', 'name': 'Wohnzimmer'}, {'entity': 'light.flur', 'name': ''},
            {'entity': 'cover.terrasse', 'name': 'Terrasse'}, {'entity': 'lock.haustuer', 'name': 'Haustür'},
            {'entity': 'binary_sensor.fenster', 'name': 'Fenster & Türen'}, {'entity': 'sensor.temperatur', 'name': 'T'}]}}
        self.kachel_functions = Keeper(chosen or {})


def states():
    return {
        'light.wohnzimmer': {'state': 'on', 'attributes': {}}, 'light.flur': {'state': 'off', 'attributes': {'friendly_name': 'Flur'}},
        'cover.terrasse': {'state': 'open', 'attributes': {}}, 'lock.haustuer': {'state': 'unlocked', 'attributes': {}},
        'binary_sensor.fenster': {'state': 'on', 'attributes': {'entity_id': ['binary_sensor.a', 'binary_sensor.b']}},
        'sensor.temperatur': {'state': '21', 'attributes': {}},
        'media_player.frame': {'state': 'on', 'attributes': {'friendly_name': 'The Frame'}},
        'sensor.waschmaschine': {'state': 'Fertig', 'last_changed': '2026-12-15T20:00:00+00:00', 'attributes': {'friendly_name': 'Waschmaschine'}},
        'zone.home': {'state': '2', 'attributes': {'latitude': 52.51, 'longitude': 13.23}}}


def run(coro):
    return asyncio.run(coro)


class Check(unittest.TestCase):
    def test_what_is_still_on_or_open(self):
        m = Manager(states(), {'check': {'extra': ['media_player.frame', 'sensor.waschmaschine']}})
        data = run(kc.check(m, 'text.wz', {}, {}))
        by = {i['entity']: i for i in data['items']}
        self.assertEqual(list(by), ['light.wohnzimmer', 'light.flur', 'cover.terrasse', 'lock.haustuer', 'binary_sensor.fenster',
                                    'media_player.frame', 'sensor.waschmaschine'])
        self.assertEqual(by['light.wohnzimmer'], {'entity': 'light.wohnzimmer', 'name': 'Wohnzimmer', 'state': 'on', 'kind': 'light', 'ok': False})
        self.assertEqual(by['light.flur']['name'], 'Flur')
        self.assertTrue(by['light.flur']['ok'])
        self.assertEqual(by['binary_sensor.fenster']['kind'], 'opening')
        self.assertEqual(by['media_player.frame']['kind'], 'media')
        self.assertEqual(by['sensor.waschmaschine']['changed'], 1797364800)
        self.assertEqual(data['actions'], ['cover', 'light', 'lock', 'media'])

    def test_one_kind_and_then_all(self):
        m = Manager(states(), {'check': {'extra': ['media_player.frame']}})
        data = run(kc.check(m, 'text.wz', {}, {'action': 'light'}))
        self.assertEqual(m.ha.calls, [('light', 'turn_off', {'entity_id': ['light.wohnzimmer']})])
        self.assertNotIn('light', data['actions'])
        data = run(kc.check(m, 'text.wz', {}, {'action': 'all'}))
        self.assertEqual(data['actions'], [])
        self.assertIn(('lock', 'lock', {'entity_id': ['lock.haustuer']}), m.ha.calls)
        with self.assertRaises(ValueError):
            run(kc.check(m, 'text.wz', {}, {'action': 'opening'}))

    def test_kept_in_the_functions(self):
        self.assertEqual(kf.clean({'check': {'extra': ['media_player.frame', 'media_player.frame', 'sensor.w']}}),
                         {'check': {'extra': ['media_player.frame', 'sensor.w']}})
        self.assertEqual(kf.clean({'check': {'extra': []}}), {})
        for bad in ({'check': {'extra': ['switch.x']}}, {'check': {'extra': 'media_player.frame'}}, {'check': {'extra': [f'sensor.s{i}' for i in range(13)]}}):
            with self.assertRaises(ValueError, msg=bad):
                kf.clean(bad)


class Travel(unittest.TestCase):
    def test_the_quickest_way_from_home_kept_a_while(self):
        m = Manager(states())
        data = run(kc.travel(m, 'text.wz', {}, {'to': ' Dortmund Hbf '}))
        self.assertEqual(data, {'minutes': 32, 'distance': 27.4, 'route': 'A1', 'home': {'lat': 52.51, 'lon': 13.23}})
        self.assertEqual(m.ha.answers[0][2]['origin'], '52.51,13.23')
        self.assertEqual(m.ha.answers[0][2]['destination'], 'Dortmund Hbf')
        run(kc.travel(m, 'text.wz', {}, {'to': 'Dortmund Hbf'}))
        self.assertEqual(len(m.ha.answers), 1, 'kept')

    def test_refused(self):
        m = Manager(states())
        for args in ({}, {'to': ''}, {'to': 'x' * 201}):
            with self.assertRaises(ValueError):
                run(kc.travel(m, 'text.wz', {}, args))
        del m.ha.states['zone.home']
        with self.assertRaises(ValueError):
            run(kc.travel(m, 'text.wz', {}, {'to': 'Unna'}))


class TravelFallbacks(unittest.TestCase):
    """Waze finds no text address at times (zentrale 2026-12-15): plain, then without ß, then Google; else no_route."""

    def manager(self, waze_takes=lambda destination: False, google=None):
        m = Manager(states())
        asked = m.ha.answers

        async def call_answer(domain, service, data):
            asked.append((domain, service, data))
            if domain == 'waze_travel_time':
                if not waze_takes(data['destination']):
                    raise RuntimeError('An error occurred while retrieving data from Waze')
                return {'routes': [{'duration': 20, 'distance': 15.04, 'name': 'B63'}]}
            return google
        m.ha.call_answer = call_answer
        if google is not None:
            m.ha.services = {'google_travel_time': {'get_travel_times': {}}}

            async def request(kind, **data):
                self.assertEqual((kind, data), ('config_entries/get', {'domain': 'google_travel_time'}))
                return [{'entry_id': 'g1', 'domain': 'google_travel_time', 'state': 'loaded'}]
            m.ha.request = request
        return m

    def test_plain_addresses(self):
        self.assertEqual(kc.plain('Muster-Allee-Straße 2, D-12345 Neustadt, Deutschland'), 'Muster-Allee-Straße 2, 12345 Neustadt')
        self.assertEqual(kc.plain('Muster-Allee-Straße 2, 12345 Neustadt, D'), 'Muster-Allee-Straße 2, 12345 Neustadt')
        self.assertEqual(kc.plain('Musterweg 1, Hinterhaus, Unna'), 'Musterweg 1, Unna')
        self.assertIsNone(kc.plain('Muster-Allee-Straße 2, Neustadt'))
        self.assertIsNone(kc.plain('Dortmund Hbf'))
        self.assertEqual(kc.spelled('Muster-Allee-Straße 2, Neustadt'), 'Muster-Allee-Strasse 2, Neustadt')

    def test_the_plain_address_when_waze_fails_on_the_one_given(self):
        m = self.manager(lambda d: d == 'Muster-Allee-Straße 2, 12345 Neustadt')
        data = run(kc.travel(m, 'text.wz', {}, {'to': 'Muster-Allee-Straße 2, 12345 Neustadt, D'}))
        self.assertEqual(data['minutes'], 20)
        self.assertEqual([a[2]['destination'] for a in m.ha.answers], ['Muster-Allee-Straße 2, 12345 Neustadt, D', 'Muster-Allee-Straße 2, 12345 Neustadt'])
        self.assertTrue(all(a[2]['origin'] == '52.51,13.23' for a in m.ha.answers), 'from home\'s coordinates')

    def test_without_eszett_last(self):
        m = self.manager(lambda d: 'ß' not in d)
        self.assertEqual(run(kc.travel(m, 'text.wz', {}, {'to': 'Muster-Allee-Straße 2, Neustadt'}))['minutes'], 20)
        self.assertEqual(m.ha.answers[-1][2]['destination'], 'Muster-Allee-Strasse 2, Neustadt')

    def test_google_when_set_up(self):
        m = self.manager(google={'routes': [{'duration': 1920, 'distance_meters': 27400}, {'duration': 0, 'distance_meters': 1}]})
        data = run(kc.travel(m, 'text.wz', {}, {'to': 'Muster-Allee-Straße 2, Neustadt'}))
        self.assertEqual(data, {'minutes': 32, 'distance': 27.4, 'route': '', 'home': {'lat': 52.51, 'lon': 13.23}})
        self.assertEqual(m.ha.answers[-1][:2], ('google_travel_time', 'get_travel_times'))
        self.assertEqual(m.ha.answers[-1][2], {'config_entry_id': 'g1', 'origin': '52.51,13.23', 'destination': 'Muster-Allee-Straße 2, Neustadt',
                                               'mode': 'driving', 'units': 'metric'})

    def test_no_way_is_no_route_and_logged(self):
        m = self.manager()
        with self.assertLogs('screen_manager', 'WARNING') as logs, self.assertRaises(ValueError) as caught:
            run(kc.travel(m, 'text.wz', {}, {'to': 'Muster-Allee-Straße 2, Neustadt'}))
        self.assertEqual(str(caught.exception), 'no_route')
        self.assertIn('waze "Muster-Allee-Straße 2, Neustadt": An error occurred', logs.output[0])
        self.assertIn('waze "Muster-Allee-Strasse 2, Neustadt"', logs.output[0])
        self.assertEqual(m.kachel_travel, {})


if __name__ == '__main__':
    unittest.main()
