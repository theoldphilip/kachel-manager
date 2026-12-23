"""Kachel Manager: a football club's match for the screensaver (Philip, 2026-12-23): from the day before whom it plays and
when, during the match the score, and the result until SHOW_AFTER after the end. Otherwise nothing.

The device asks (kachel_ask `football`, no args) and gets {match, seconds}: `seconds` until it should ask again, `match`
null or

    {"state": "soon"|"live"|"over", "home": "BVB", "away": "Mainz", "kickoff": "2027-01-08T19:30:00Z",
     "score": [1, 0] | null, "league": "1. Fußball-Bundesliga"}

`score` is null before the match, and during it while the source says nothing yet: a 0:0 is only said once somebody keeps
the match there. The club is chosen per device (functions.football_team), the extra `football` turns it off.

The source is OpenLigaDB (api.openligadb.de): free, no key, kept by volunteers, so a goal may come minutes late. Only the
club's number goes there. Its answer by club has the women's and lower leagues too: LEAGUES are the ones shown. It does not
say when a match ended: the end is when this app first saw it finished while watching, else guessed from the kick-off.
"""
import asyncio
import logging
import re
import time
from datetime import datetime, timedelta, timezone

import aiohttp
from aiohttp import web

import kachel_geocode

LOG = logging.getLogger('screen_manager')

API = 'https://api.openligadb.de'
TIMEOUT = 10
# The men's leagues and cups a club of LISTED plays in; some are kept twice, with the season in the name (ucl, ucl2026).
LEAGUES = re.compile(r'^(bl[123]|dfb|ucl|uel|uecl)(\d{4})?$')
LISTED = ('bl1', 'bl2', 'bl3')
SHOW_AFTER = timedelta(hours=4)
USUAL = timedelta(hours=2)      # from the kick-off to the end
LONGEST = timedelta(hours=4)    # a match nobody finished in the source is not live for ever
LIVE_SECONDS, IDLE_SECONDS, RETRY_SECONDS = 60, 1800, 300
TEAMS_SECONDS = 24 * 3600
# Where everybody says something else than the source's short name.
SHORT = {7: 'BVB'}


async def fetch(path):
    """The API's answer to `path`; a name of its own for the tests."""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT),
                                     headers={'User-Agent': kachel_geocode.user_agent()}) as session:
        async with session.get(f'{API}/{path}', allow_redirects=False) as response:
            response.raise_for_status()
            return await response.json(content_type=None)


def clean_team(value):
    """functions.football_team as kept: {id, name}, None for none; ValueError for what is not a club."""
    if value in (None, '', {}):
        return None
    if not isinstance(value, dict):
        raise ValueError('football_team')
    number, name = value.get('id'), value.get('name')
    if isinstance(number, bool) or not isinstance(number, int) or not 0 < number < 10_000_000:
        raise ValueError('football_team')
    if not isinstance(name, str) or not name.strip() or len(name) > 80:
        raise ValueError('football_team')
    return {'id': number, 'name': name.strip()}


def _time(text):
    at = datetime.fromisoformat(str(text).replace('Z', '+00:00'))
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _name(team):
    team = team if isinstance(team, dict) else {}
    return str(SHORT.get(team.get('teamId')) or team.get('shortName') or team.get('teamName') or '?')[:40]


def _pair(row, first, second):
    pair = [row.get(first), row.get(second)]
    return pair if all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in pair) else None


def score(raw, finished):
    """[home, away] as far as the source knows it, None when it says nothing."""
    results = sorted((r for r in raw.get('matchResults') or () if isinstance(r, dict)), key=lambda r: r.get('resultOrderID') or 0)
    pairs = [p for p in (_pair(r, 'pointsTeam1', 'pointsTeam2') for r in results) if p]
    if finished and pairs:
        return pairs[-1]
    goals = [p for p in (_pair(g, 'scoreTeam1', 'scoreTeam2') for g in raw.get('goals') or () if isinstance(g, dict)) if p]
    # The score only grows: the highest is the latest, in whatever order the goals and results were written down.
    return max([*pairs, *goals], key=sum, default=None)


def matches(data):
    """The club's matches in LEAGUES, each once: [{key, kickoff, finished, home, away, league, score}] by kick-off."""
    found = {}
    for raw in data if isinstance(data, list) else ():
        if not isinstance(raw, dict) or not LEAGUES.match(str(raw.get('leagueShortcut') or '').lower()):
            continue
        try:
            kickoff = _time(raw.get('matchDateTimeUTC'))
        except ValueError:
            continue
        teams = raw.get('team1'), raw.get('team2')
        finished = raw.get('matchIsFinished') is True
        match = {'key': (kickoff, *((t or {}).get('teamId') for t in teams)), 'kickoff': kickoff, 'finished': finished,
                 'home': _name(teams[0]), 'away': _name(teams[1]), 'score': score(raw, finished),
                 'league': re.sub(r'\s+\d{4}(/\d{2,4})?$', '', str(raw.get('leagueName') or ''))[:60]}
        other = found.get(match['key'])
        # Kept twice: the one that knows more.
        if other is None or (finished, match['score'] is not None) > (other['finished'], other['score'] is not None):
            found[match['key']] = match
    return sorted(found.values(), key=lambda m: m['kickoff'])


def choose(known, ends, now, tz):
    """(state, match) to show at `now`, (None, None) for none: a running match, else one just over, else the next from the
    day before (the calendar's, in Home Assistant's time zone)."""
    over = soon = None
    for match in known:
        if match['finished']:
            if now < ends.get(match['key'], match['kickoff'] + USUAL) + SHOW_AFTER:
                over = match
        elif match['kickoff'] <= now:
            if now < match['kickoff'] + LONGEST:
                return 'live', match
        elif soon is None and match['kickoff'].astimezone(tz).date() <= now.astimezone(tz).date() + timedelta(days=1):
            soon = match
    return ('over', over) if over else ('soon', soon) if soon else (None, None)


class Football:
    """What the source said, per club, shared by the devices that show the same one."""

    def __init__(self, get=None, clock=None):
        self.get = get or (lambda path: fetch(path))
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.known, self.ends, self.locks = {}, {}, {}
        self.listed = (0.0, [])

    def _due(self, team, now):
        """Whether the club's matches are to be read again."""
        kept = self.known.get(team)
        if kept is None:
            return True
        at, ok, found = kept
        # Near and during a match every minute, so a change of the kick-off, the start and the goals are seen.
        near = any(not m['finished'] and m['kickoff'] - timedelta(minutes=5) <= now < m['kickoff'] + LONGEST for m in found)
        wait = LIVE_SECONDS - 5 if near else IDLE_SECONDS - 5 if ok else RETRY_SECONDS - 5
        return (now - at).total_seconds() >= wait

    async def of(self, team):
        async with self.locks.setdefault(team, asyncio.Lock()):
            now = self.clock()
            if not self._due(team, now):
                return self.known[team][2]
            before = self.known.get(team)
            try:
                found, ok = matches(await self.get(f'getmatchesbyteamid/{team}/1/1')), True
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - the source is away: what is known stays
                LOG.info('Football: the matches could not be read (%s)', type(error).__name__)
                found, ok = before[2] if before else [], False
            if before and ok:
                running = {m['key'] for m in before[2] if not m['finished']}
                for match in found:
                    # Seen to end: only while it was watched, not when nobody asked for hours.
                    if match['finished'] and match['key'] in running and now - before[0] <= timedelta(minutes=10):
                        self.ends.setdefault(match['key'], now)
            self.ends = {k: v for k, v in self.ends.items() if now - v < timedelta(days=2)}
            self.known[team] = (now, ok, found)
            return found

    async def show(self, team, tz):
        """{match, seconds} for a device."""
        found = await self.of(team)
        now = self.clock()
        state, match = choose(found, self.ends, now, tz)
        seconds = IDLE_SECONDS if self.known[team][1] else RETRY_SECONDS
        if state == 'live':
            seconds = LIVE_SECONDS
        # Not later than a kick-off, so the score starts with the match.
        for coming in found:
            left = (coming['kickoff'] - now).total_seconds()
            if left > 0:
                seconds = min(seconds, max(int(left) + 1, 15))
        if match is None:
            return {'match': None, 'seconds': seconds}
        return {'seconds': seconds, 'match': {
            'state': state, 'home': match['home'], 'away': match['away'], 'league': match['league'],
            'kickoff': match['kickoff'].astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'score': None if state == 'soon' else match['score']}}

    async def teams(self, clock=time.monotonic):
        """The clubs to choose from, [{id, name}] by name; ValueError when the source is away and none are known."""
        at, kept = self.listed
        if kept and clock() - at < TEAMS_SECONDS:
            return kept
        today = self.clock()
        season = today.year if today.month >= 7 else today.year - 1
        answers = await asyncio.gather(*(self.get(f'getavailableteams/{league}/{season}') for league in LISTED), return_exceptions=True)
        found = {}
        for answer in answers:
            for team in answer if isinstance(answer, list) else ():
                try:
                    team = clean_team({'id': team.get('teamId'), 'name': team.get('teamName')})
                except (ValueError, AttributeError):
                    continue
                if team:
                    found[team['id']] = team
        if not found:
            if kept:
                return kept
            raise ValueError('football')
        teams = sorted(found.values(), key=lambda team: team['name'].casefold())
        if not any(isinstance(answer, BaseException) for answer in answers):
            self.listed = (clock(), teams)
        return teams


def keeper(manager):
    if getattr(manager, 'kachel_football', None) is None:
        manager.kachel_football = Football()
    return manager.kachel_football


async def football(manager, inbox, screen, args):
    """The ask: `no_source` without a club or with the extra off."""
    import kachel_ideas
    team = kachel_ideas._functions(manager, inbox).get('football_team')
    if not team or not kachel_ideas.idea_on(manager, inbox, 'football'):
        raise ValueError('no_source')
    return await keeper(manager).show(team['id'], kachel_ideas._tz(manager))


def routes(app, manager):
    async def teams(request):
        try:
            return web.json_response({'teams': await keeper(manager).teams()})
        except ValueError:
            return web.json_response({'teams': [], 'failed': True})

    app.router.add_get('/api/kachel/football/teams', teams)
