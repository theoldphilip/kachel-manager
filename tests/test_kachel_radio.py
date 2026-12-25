"""Kachel Manager: a device's radio page (kachel_radio.py). Stations, players and addresses are made up."""
import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager' / 'app'))

import kachel_ask as ka  # noqa: E402
import kachel_functions as kf  # noqa: E402
import kachel_radio as kr  # noqa: E402
import kachel_sources as ks  # noqa: E402

BOX = 'text.bad'
PLAYER = 'media_player.kueche_beispiel'
ONE = {'uri': 'probe://radio/eins', 'name': 'Radio Beispiel', 'sub': 'Pop'}
TWO = {'uri': 'library://radio/2', 'name': 'Welle Muster'}
SETUP = {'player': PLAYER, 'look': 'dial', 'stations': [ONE, TWO]}
ID1, ID2 = kr.station_id(ONE), kr.station_id(TWO)


class HA:
    def __init__(self):
        self.registry = [{'entity_id': PLAYER, 'platform': 'music_assistant', 'config_entry_id': 'e1'},
                         {'entity_id': 'media_player.fernseher', 'platform': 'cast', 'config_entry_id': 'e2'}]
        self.calls, self.down, self.answer = [], False, {}
        self.says('idle')

    def says(self, state, **attributes):
        self.states = {PLAYER: {'state': state, 'attributes': {'friendly_name': 'Beispiel', **attributes}}, 'media_player.fernseher': {'state': 'off'}}

    async def call_service(self, domain, service, data):
        self.calls.append((f'{domain}.{service}', data))
        if self.down:
            raise OSError('away')

    async def call_answer(self, domain, service, data):
        await self.call_service(domain, service, data)
        return self.answer


class Sender:
    def __init__(self, features=('radio',)):
        self.session, self.confirmed, self.features, self.sent = 's1', 'r1', features, []

    async def auxiliary(self, body, session, revision):
        self.sent.append(body)
        return True


class Page(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.functions = kf.Functions(folder.name)
        self.functions.put(BOX, kf.clean({'radio': SETUP}))
        self.sender = Sender()
        self.manager = SimpleNamespace(ha=HA(), kachel_functions=self.functions, page_senders={BOX: self.sender})

    def sync(self):
        return asyncio.run(kr.sync(self.manager, BOX))

    def ask(self, **args):
        return asyncio.run(kr.act(self.manager, BOX, None, args))

    def test_settings(self):
        kept = kr.clean(SETUP)
        self.assertEqual((kept['on'], kept['titles'], kept['sleep'], kept['stations'][1]['sub']), (True, True, True, ''))
        self.assertEqual(kr.clean(kept), kept)
        self.assertIsNone(kr.clean({}))
        for bad in ([], {'x': 1}, {'look': 'round'}, {'player': 'light.a'}, {'on': 'yes'}, {'stations': [{'uri': 'a'}]}, {'stations': [ONE, ONE]},
                    {'stations': [{**ONE, 'name': 'x' * 41}]}, {'stations': [{'uri': f'u{i}', 'name': 'n'} for i in range(13)]}):
            with self.assertRaises(ValueError, msg=str(bad)):
                kr.clean(bad)
            if bad:
                with self.assertRaises(ValueError):
                    kf.clean({'radio': bad})

    def test_the_functions_message_leaves_it_out_and_the_player_is_watched(self):
        self.assertNotIn('radio', kf.with_names(self.functions.get(BOX), {}))
        self.assertIn(PLAYER, self.functions.watched())

    def test_told_once_and_again_at_a_change_or_a_new_session(self):
        self.assertTrue(self.sync())
        said = self.sender.sent[0]
        self.assertEqual(said, {'op': 'radio', 'on': True, 'look': 'dial', 'titles': True, 'sleep': True, 'playing': '',
                                'stations': [{'id': ID1, 'name': 'Radio Beispiel', 'sub': 'Pop'}, {'id': ID2, 'name': 'Welle Muster'}]})
        self.assertNotIn('probe://', json.dumps(said), 'an address went to the device')
        self.assertFalse(self.sync())
        self.manager.ha.says('playing', media_content_id=ONE['uri'])
        self.assertTrue(self.sync())
        self.assertEqual(self.sender.sent[-1]['playing'], ID1)
        self.sender.session = 's2'
        self.assertTrue(self.sync())
        self.functions.put(BOX, {})
        self.assertTrue(self.sync())
        self.assertEqual(self.sender.sent[-1], {'op': 'radio', 'on': False})

    def test_only_a_device_that_has_it_and_only_when_it_is_whole(self):
        self.manager.page_senders = {BOX: Sender(('functions',))}
        self.assertFalse(self.sync())
        for part in ({'on': False}, {'player': ''}, {'stations': []}):
            self.assertIsNone(kr.chosen({'radio': {**SETUP, **part}}), part)

    def test_twelve_long_stations_fit_one_message(self):
        many = [{'uri': f'probe://{i}', 'name': 'Ü' * 40, 'sub': 'ß' * 30} for i in range(kr.MAX)]
        body = kr.message(self.manager, BOX, kr.clean({**SETUP, 'stations': many}), 0)
        self.assertLess(len(json.dumps(body, ensure_ascii=False).encode()), 3300)

    def test_a_station_starts(self):
        self.assertEqual(self.ask(do='play', id=ID2), {'done': True})
        self.assertEqual(self.manager.ha.calls, [('music_assistant.play_media', {'entity_id': PLAYER, 'media_id': TWO['uri'], 'media_type': 'radio',
                                                                                 'enqueue': 'replace'})])
        self.assertIn('radio', ka.ASKS)
        for args in ({'do': 'play', 'id': 'x'}, {'do': 'play'}, {'do': 'stop'}, {}):
            with self.assertRaises(ValueError):
                self.ask(**args)
        self.manager.ha.down = True
        with self.assertRaisesRegex(ValueError, 'failed'):
            self.ask(do='play', id=ID1)
        self.assertEqual(kr.keeper(self.manager).started[BOX][0], ID2, 'the one before is still the one')

    def test_which_one_plays(self):
        now, choice = time.time(), kr.clean(SETUP)
        def says(state='playing', at=now, **attributes):
            self.manager.ha.says(state, **attributes)
            return kr.playing(self.manager, BOX, choice, at)
        self.assertEqual(says(media_album_name='welle muster', media_title='Neonregen'), ID2)
        self.assertEqual(says(media_title='Neonregen', media_content_id='library://track/9'), '')
        # Started here, and the player names an address nobody knows: it stays the one until the player stops.
        self.ask(do='play', id=ID2)
        self.assertEqual(says('idle'), '')
        self.assertEqual(says(media_title='Neonregen', media_content_id='probe://radio/2x', at=now + 5), ID2)
        self.assertEqual(says('idle', at=now + 60), '')
        self.assertEqual(says(media_title='Alte Straßen', at=now + 90), '')

    def test_choosing(self):
        self.assertEqual(kr.players(self.manager), [[PLAYER, 'Beispiel']])
        self.manager.ha.answer = {'radio': [{'uri': 'a://1', 'name': ' Radio  Beispiel '}, {'uri': 'a://1', 'name': 'x'}, {'name': 'y'}, None], 'tracks': []}
        self.assertEqual(asyncio.run(kr.stations(self.manager, PLAYER, 'Beispiel')), [{'uri': 'a://1', 'name': 'Radio Beispiel'}])
        self.assertEqual(self.manager.ha.calls[-1], ('music_assistant.search', {'config_entry_id': 'e1', 'name': 'Beispiel', 'media_type': ['radio'], 'limit': 25}))
        self.manager.ha.answer = {'items': [{'uri': 'library://radio/2', 'name': 'Welle Muster'}]}
        self.assertEqual(asyncio.run(kr.stations(self.manager, PLAYER, ''))[0]['name'], 'Welle Muster')
        self.manager.ha.down = True
        for player in (PLAYER, 'media_player.fernseher', ''):
            with self.assertRaises(ValueError):
                asyncio.run(kr.stations(self.manager, player, 'x'))

    def test_the_hello_says_it_has_one(self):
        self.assertTrue(ks.hello({'features': ['radio']}).get('radio'))
        self.assertNotIn('radio', ks.hello({'features': ['moments']}))


if __name__ == '__main__':
    unittest.main()
