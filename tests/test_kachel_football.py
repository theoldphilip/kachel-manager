"""Kachel Manager: a football club's match for the screensaver (kachel_football). Made-up clubs and matches."""
import asyncio
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager/app'))

import kachel_football as fb  # noqa: E402
import kachel_functions as kf  # noqa: E402

BERLIN = ZoneInfo('Europe/Berlin')
KICKOFF = datetime(2027, 1, 8, 19, 30, tzinfo=timezone.utc)  # 20:30 in Berlin
M = timedelta(minutes=1)


def raw(kickoff=KICKOFF, league='bl1', finished=False, goals=(), results=(), away=2):
    return {'matchDateTimeUTC': kickoff.strftime('%Y-%m-%dT%H:%M:%SZ'), 'leagueShortcut': league, 'leagueName': '1. Beispielliga 2026/2027',
            'matchIsFinished': finished, 'team1': {'teamId': 1, 'teamName': 'SV Beispiel 09', 'shortName': 'Beispiel'},
            'team2': {'teamId': away, 'teamName': 'FC Muster', 'shortName': ''},
            'goals': [{'scoreTeam1': a, 'scoreTeam2': b} for a, b in goals],
            'matchResults': [{'pointsTeam1': a, 'pointsTeam2': b, 'resultOrderID': i} for i, (a, b) in enumerate(results, 1)]}


class Source:
    """The source and the clock, both set by the test."""

    def __init__(self, *rows, now=KICKOFF):
        self.rows, self.now, self.asked, self.down = list(rows), now, 0, False
        self.club = fb.Football(self.get, lambda: self.now)

    async def get(self, path):
        assert path.startswith('getmatchesbyteamid/1/')
        self.asked += 1
        if self.down:
            raise OSError('away')
        return self.rows

    def show(self, now=None):
        self.now = now or self.now
        return asyncio.run(self.club.show(1, BERLIN))


class Show(unittest.TestCase):
    def test_from_the_day_before_whom_and_when(self):
        midnight = datetime(2027, 1, 7, tzinfo=BERLIN)
        self.assertIsNone(Source(raw(), now=midnight - M).show()['match'])
        said = Source(raw(), now=midnight).show()
        self.assertEqual(said['match'], {'state': 'soon', 'home': 'Beispiel', 'away': 'FC Muster', 'kickoff': '2027-01-08T19:30:00Z',
                                         'score': None, 'league': '1. Beispielliga'})
        self.assertEqual(said['seconds'], fb.IDLE_SECONDS)
        self.assertEqual(Source(raw(), now=KICKOFF - M).show()['seconds'], 61, 'asked again as it starts')

    def test_the_score_during_the_match_and_none_until_the_source_says_one(self):
        source = Source(raw())
        said = source.show(KICKOFF)
        self.assertEqual((said['match']['state'], said['match']['score'], said['seconds']), ('live', None, fb.LIVE_SECONDS))
        source.rows = [raw(goals=[(1, 0), (2, 1), (1, 1)])]
        self.assertEqual(source.show(KICKOFF + 30 * M)['match']['score'], [2, 1])
        source.rows = [raw(results=[(0, 0)])]
        self.assertEqual(source.show(KICKOFF + 50 * M)['match']['score'], [0, 0])

    def test_the_result_until_four_hours_after_the_end_seen(self):
        source = Source(raw(goals=[(1, 0)]))
        source.show(KICKOFF + 113 * M)
        source.rows = [raw(finished=True, goals=[(1, 0)], results=[(1, 0), (2, 0)])]
        end = KICKOFF + 114 * M
        said = source.show(end)['match']
        self.assertEqual((said['state'], said['score']), ('over', [2, 0]))
        self.assertEqual(source.show(end + timedelta(hours=4) - M)['match']['state'], 'over')
        self.assertIsNone(source.show(end + timedelta(hours=4))['match'])

    def test_an_end_nobody_watched_is_guessed_from_the_kickoff(self):
        over = raw(finished=True, results=[(0, 1)])
        self.assertEqual(Source(over, now=KICKOFF + timedelta(hours=6) - M).show()['match']['score'], [0, 1])
        self.assertIsNone(Source(over, now=KICKOFF + timedelta(hours=6)).show()['match'])
        source = Source(raw(), now=KICKOFF + 10 * M)
        source.show()
        source.rows = [over]
        self.assertIsNone(source.show(KICKOFF + timedelta(hours=9))['match'], 'not asked for hours: no new end')

    def test_a_match_never_finished_in_the_source_does_not_stay(self):
        self.assertEqual(Source(raw(), now=KICKOFF + timedelta(hours=4) - M).show()['match']['state'], 'live')
        self.assertIsNone(Source(raw(), now=KICKOFF + timedelta(hours=4)).show()['match'])

    def test_other_leagues_are_left_out_and_a_match_kept_twice_shows_once(self):
        for league in ('rlw-frauen', 'dfbf', 'bl1test', 'ffb1'):
            self.assertEqual(fb.matches([raw(league=league)]), [], league)
        found = fb.matches([raw(league='ucl2026'), raw(league='ucl', goals=[(1, 0)]), raw(KICKOFF + timedelta(days=4), 'dfb')])
        self.assertEqual([(m['league'], m['score']) for m in found], [('1. Beispielliga', [1, 0]), ('1. Beispielliga', None)])
        self.assertEqual(fb.matches({'no': 'list'}), [])
        self.assertEqual(fb.matches([None, {'leagueShortcut': 'bl1'}]), [])

    def test_the_result_goes_before_the_next_match(self):
        source = Source(raw(finished=True, results=[(1, 1)]), raw(KICKOFF + timedelta(days=1), away=3), now=KICKOFF + timedelta(hours=3))
        self.assertEqual(source.show()['match']['state'], 'over')
        self.assertEqual(source.show(KICKOFF + timedelta(hours=7))['match']['state'], 'soon')

    def test_asked_seldom_and_every_minute_in_a_match(self):
        source = Source(raw(), now=KICKOFF - timedelta(hours=5))
        source.show()
        source.show(source.now + 10 * M)
        self.assertEqual(source.asked, 1)
        source.show(KICKOFF)
        source.show(KICKOFF + M / 2)
        self.assertEqual(source.asked, 2)
        source.show(KICKOFF + M)
        self.assertEqual(source.asked, 3)

    def test_with_the_source_away_what_is_known_stays(self):
        source = Source(raw(goals=[(1, 0)]))
        source.show()
        source.down = True
        self.assertEqual(source.show(KICKOFF + 2 * M)['match']['score'], [1, 0])
        empty = Source()
        empty.down = True
        self.assertEqual(empty.show(), {'match': None, 'seconds': fb.RETRY_SECONDS})


class Choice(unittest.TestCase):
    def manager(self, functions):
        return SimpleNamespace(ha=SimpleNamespace(time_zone=BERLIN), kachel_football=Source(raw()).club,
                               kachel_functions=SimpleNamespace(get=lambda inbox: functions))

    def test_nothing_without_a_club_or_with_the_extra_off(self):
        team = {'id': 1, 'name': 'SV Beispiel 09'}
        for functions in ({}, {'football_team': team, 'extras': {'football': {'on': False}}}):
            with self.assertRaisesRegex(ValueError, 'no_source'):
                asyncio.run(fb.football(self.manager(functions), 'text.x', {}, {}))
        said = asyncio.run(fb.football(self.manager({'football_team': team}), 'text.x', {}, {}))
        self.assertEqual(said['match']['state'], 'live')

    def test_the_club_is_kept_and_does_not_go_to_the_device(self):
        team = {'id': 1, 'name': 'SV Beispiel 09'}
        kept = kf.clean({'football_team': {**team, 'more': 'x'}})
        self.assertEqual(kept, {'football_team': team})
        self.assertEqual(kf.with_names(kept, {}, ['football']), {'extras': {'football': {'on': True}}})
        for bad in ({'id': '1', 'name': 'x'}, {'id': 0, 'name': 'x'}, {'id': True, 'name': 'x'}, {'id': 1, 'name': ' '}, {'id': 1}, 'x', [1]):
            with self.assertRaises(ValueError, msg=bad):
                kf.clean({'football_team': bad})

    def test_the_clubs_of_the_leagues_once_by_name(self):
        asked = []

        async def get(path):
            asked.append(path)
            if 'bl3' in path:
                raise OSError('away')
            return [{'teamId': 2, 'teamName': 'Muster'}, {'teamId': 1, 'teamName': 'Beispiel'}, {'teamId': None}, None]
        club = fb.Football(get, lambda: datetime(2027, 5, 1, tzinfo=timezone.utc))
        self.assertEqual(asyncio.run(club.teams()), [{'id': 1, 'name': 'Beispiel'}, {'id': 2, 'name': 'Muster'}])
        self.assertIn('getavailableteams/bl1/2026', asked)

        async def away(path):
            raise OSError('away')
        with self.assertRaises(ValueError):
            asyncio.run(fb.Football(away).teams())


if __name__ == '__main__':
    unittest.main()
