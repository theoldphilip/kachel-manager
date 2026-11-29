"""Kachel Manager: a screen_message that can answer is always asked for its answer (fire-app 2026-11-29): asked without,
aioesphomeapi waits 30 s for an answer the device never sends and Home Assistant logs "did not answer in time". The
answer is dropped where nobody needs it; an action that cannot answer (ESPHome firmware before 0.2.49) is called as before."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager/app'))
try:
    from server import HomeAssistant
    HAS_AIOHTTP = True
except ImportError:  # pragma: no cover
    HAS_AIOHTTP = False


@unittest.skipUnless(HAS_AIOHTTP, 'needs aiohttp')
class AlwaysAskForTheAnswer(unittest.IsolatedAsyncioTestCase):
    async def test_an_answering_action_is_asked_and_its_answer_dropped(self):
        ha = HomeAssistant(None, 'http://ha/api', 'token')
        seen = []

        async def request(kind, **data):
            seen.append(data)
            return {'context': {}, 'response': {'status': 'Synced'}}
        ha.request = request
        ha.responses = {'kachel.fire_screen_message', 'esphome.wohnzimmer_screen_message'}
        for action in ('kachel.fire_screen_message', 'esphome.wohnzimmer_screen_message'):
            self.assertIsNone(await ha.send('text.x', {'v': 2, 'op': 'ping'}, action))
            self.assertTrue(seen[-1].get('return_response'), action)
        self.assertIsNone(await ha.send('text.x', {'v': 1, 'op': 'ping'}, 'esphome.old_screen_message'))
        self.assertNotIn('return_response', seen[-1], 'an action that cannot answer is called as before')


if __name__ == '__main__':
    unittest.main()
