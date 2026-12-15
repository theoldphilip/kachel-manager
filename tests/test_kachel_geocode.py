"""Kachel Manager: addresses as coordinates for the way's time (kachel_geocode), kept so each is looked up once."""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_check as kc  # noqa: E402
import kachel_geocode as kg  # noqa: E402
from test_kachel_check import Manager, states  # noqa: E402


def run(coro):
    return asyncio.run(coro)


class Geocode(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.asked = []

        async def lookup(manager, address):
            self.asked.append(address)
            return {'neustadt': (52.512, 13.379)}.get(kg.key(address))
        kg.LOOKUPS['test'] = lookup
        self.addCleanup(kg.LOOKUPS.pop, 'test', None)

    def test_none_chosen_finds_nothing_and_asks_nobody(self):
        geo = kg.Geocode(self.folder.name, None)
        self.assertIsNone(run(geo.coords(None, 'Neustadt')))
        self.assertEqual(self.asked, [])

    def test_a_hit_is_kept_on_disk_and_asked_once(self):
        geo = kg.Geocode(self.folder.name, 'test')
        self.assertEqual(run(geo.coords(None, ' Neustadt ')), (52.512, 13.379))
        self.assertEqual(run(geo.coords(None, 'neustadt')), (52.512, 13.379))
        self.assertEqual(self.asked, [' Neustadt '])
        kept = json.loads((Path(self.folder.name) / kg.FILE).read_text())
        self.assertEqual(kept['neustadt']['lat'], 52.512)
        self.assertEqual(kept['neustadt']['by'], 'test')
        again = kg.Geocode(self.folder.name, None)  # after a restart, asking nobody: still known
        self.assertEqual(run(again.coords(None, 'NEUSTADT')), (52.512, 13.379))

    def test_a_miss_is_not_asked_again_for_a_while_nor_kept(self):
        geo = kg.Geocode(self.folder.name, 'test')
        self.assertIsNone(run(geo.coords(None, 'Nirgendwo 1')))
        self.assertIsNone(run(geo.coords(None, 'Nirgendwo 1')))
        self.assertEqual(self.asked, ['Nirgendwo 1'])
        self.assertFalse((Path(self.folder.name) / kg.FILE).exists())

    def test_the_oldest_go_past_the_limit(self):
        geo = kg.Geocode(self.folder.name, 'test')
        for i in range(kg.MAX_KEPT + 3):
            geo.kept[f'a{i}'] = {'lat': 1, 'lon': 1, 'at': i}
        geo.keep('neu', (2, 2))
        self.assertEqual(len(geo.kept), kg.MAX_KEPT)
        self.assertNotIn('a0', geo.kept)
        self.assertIn('neu', geo.kept)

    def test_a_broken_file_or_wrong_entries_are_left_out(self):
        (Path(self.folder.name) / kg.FILE).write_text(json.dumps({'x': {'lat': 'a', 'lon': 1}, 'y': {'lat': 1, 'lon': 2}}))
        self.assertEqual(kg.Geocode(self.folder.name).kept, {'y': {'lat': 1, 'lon': 2}})
        (Path(self.folder.name) / kg.FILE).write_text('{kaputt')
        self.assertEqual(kg.Geocode(self.folder.name).kept, {})

    def test_travel_sends_the_coordinates_to_waze(self):
        m = Manager(states())
        m.kachel_geocode = kg.Geocode(self.folder.name, 'test')
        data = run(kc.travel(m, 'text.wz', {}, {'to': 'Neustadt'}))
        self.assertEqual(data['minutes'], 32)
        self.assertEqual(m.ha.answers[0][2]['destination'], '52.512,13.379')
        self.assertEqual(len(m.ha.answers), 1)

    def test_coordinates_from_the_tablet_go_straight_to_waze_never_to_a_search(self):
        m = Manager(states())
        m.kachel_geocode = kg.Geocode(self.folder.name, 'test')
        data = run(kc.travel(m, 'text.wz', {}, {'to': '52.500000,13.400000'}))
        self.assertEqual(data['minutes'], 32)
        self.assertEqual(self.asked, [])
        self.assertEqual([a[2]['destination'] for a in m.ha.answers], ['52.500000,13.400000'])

    def test_travel_without_coordinates_asks_with_the_text_as_before(self):
        m = Manager(states())
        m.kachel_geocode = kg.Geocode(self.folder.name, None)
        run(kc.travel(m, 'text.wz', {}, {'to': 'Neustadt'}))
        self.assertEqual(m.ha.answers[0][2]['destination'], 'Neustadt')


class Response:
    def __init__(self, data, status=200):
        self.data, self.status = data, status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(f'HTTP {self.status}')

    async def json(self, content_type=None):
        return self.data


class Session:
    def __init__(self, data, seen, status=200):
        self.data, self.seen, self.status = data, seen, status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def get(self, url, params=None, allow_redirects=True):
        self.seen.append((url, params, allow_redirects))
        return Response(self.data, self.status)


class Photon(unittest.TestCase):
    NEUSTADT = {'features': [{'geometry': {'type': 'Point', 'coordinates': [13.4160, 52.5139]}, 'properties': {'name': 'Neustadt'}}]}

    def setUp(self):
        kg._last[0] = -kg.SPACING
        self.slept, self.now = [], [100.0]

    def ask(self, data, address='Neustadt', status=200):
        seen = []

        async def sleep(seconds):
            self.slept.append(seconds)
            self.now[0] += seconds
        found = run(kg.photon(None, address, session_factory=lambda: Session(data, seen, status), clock=lambda: self.now[0], sleep=sleep))
        return found, seen

    def test_only_the_address_goes_there_and_its_best_match_comes_back(self):
        found, seen = self.ask(self.NEUSTADT, 'Muster-Allee-Straße 2, 12345 Neustadt')
        self.assertEqual(found, (52.5139, 13.416))
        self.assertEqual(seen, [(kg.PHOTON, {'q': 'Muster-Allee-Straße 2, 12345 Neustadt', 'limit': '1', 'lang': 'de'}, False)])

    def test_one_request_a_second_at_most(self):
        self.ask(self.NEUSTADT)
        self.now[0] += 0.3
        self.ask(self.NEUSTADT)
        self.assertEqual(len(self.slept), 1)
        self.assertAlmostEqual(self.slept[0], 0.7)

    def test_nothing_known_is_none_and_an_error_raises(self):
        self.assertEqual(self.ask({'features': []})[0], None)
        self.assertEqual(self.ask({'features': [{'geometry': {}}]})[0], None)
        with self.assertRaises(RuntimeError):
            self.ask({}, status=503)

    def test_its_user_agent_names_only_the_add_on_and_its_version(self):
        self.assertRegex(kg.user_agent(), r'^kachel-manager/\d+\.\d+\.\d+$')

    def test_photon_is_the_default(self):
        self.assertIs(kg.LOOKUPS[kg.DEFAULT], kg.photon)
        self.assertEqual(kg.Geocode(tempfile.gettempdir()).lookup, 'photon')


if __name__ == '__main__':
    unittest.main()
