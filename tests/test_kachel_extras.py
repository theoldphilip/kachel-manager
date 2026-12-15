"""Kachel Manager: the tablet's extras, each idea on or off by itself (kachel_extras, Philip 2026-12-15, with wohnzimmer-app)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_extras as ke  # noqa: E402
import kachel_functions as kf  # noqa: E402
import kachel_sources as ks  # noqa: E402


class Extras(unittest.TestCase):
    def test_all_on_is_nothing_kept_and_only_what_is_off_is(self):
        self.assertIsNone(ke.clean(None))
        self.assertIsNone(ke.clean({'morning': {'on': True}, 'leave': {'on': True, 'gong': True, 'car_climate': True}}))
        self.assertEqual(ke.clean({'leave': {'on': True, 'gong': False}}), {'leave': {'gong': False}})
        self.assertEqual(ke.clean({'leave': {'on': False, 'gong': False}}), {'leave': {'on': False}})

    def test_unknown_ideas_or_values_are_refused(self):
        for bad in ({'later': {'on': True}}, {'leave': {'beep': False}}, {'morning': {'on': 'no'}}, {'morning': True}, ['morning']):
            with self.assertRaises(ValueError, msg=bad):
                ke.clean(bad)

    def test_written_out_for_the_tablet_with_the_sub_points_of_an_idea_off_off(self):
        self.assertEqual(ke.full(None, ['morning', 'leave']), {'morning': {'on': True}, 'leave': {'on': True, 'gong': True, 'car_climate': True}})
        self.assertEqual(ke.full({'leave': {'on': False}}, ['leave']), {'leave': {'on': False, 'gong': False, 'car_climate': False}})
        self.assertEqual(ke.full({'leave': {'car_climate': False}}, ['morning', 'leave'])['leave'], {'on': True, 'gong': True, 'car_climate': False})

    def test_only_the_ideas_its_hello_lists(self):
        self.assertEqual(ke.offered({'extras': ['leave', 'morning', 'someday']}), ['morning', 'leave'])
        self.assertEqual(ke.offered({}), [])
        self.assertEqual(ks.hello({'extras': ['morning', 'leave', 7, 'Bad Key!']})['extras'], ['morning', 'leave'])
        self.assertNotIn('extras', ks.hello({}))

    def test_kept_with_the_functions_and_sent_only_to_a_device_that_offers_them(self):
        self.assertEqual(kf.clean({'extras': {'morning': {'on': False}}, 'page_turn': {'ways': ['swipe']}}),
                         {'page_turn': {'ways': ['swipe']}, 'extras': {'morning': {'on': False}}})
        with self.assertRaises(ValueError):
            kf.clean({'extras': {'later': {'on': False}}})
        manager = SimpleNamespace(ha=SimpleNamespace(states={}))
        functions = {'extras': {'leave': {'gong': False}}, 'page_turn': {'ways': ['swipe']}}
        b7 = SimpleNamespace(features={'functions', 'extras'}, kachel={'kind': 'tiles', 'sources': [], 'extras': ['morning', 'leave']})
        self.assertEqual(kf.going(manager, functions, b7)['extras'],
                         {'morning': {'on': True}, 'leave': {'on': True, 'gong': False, 'car_climate': True}})
        older = SimpleNamespace(features={'functions'}, kachel={'kind': 'tiles', 'sources': []})
        self.assertEqual(kf.going(manager, functions, older), {'page_turn': {'ways': ['swipe']}})


if __name__ == '__main__':
    unittest.main()
