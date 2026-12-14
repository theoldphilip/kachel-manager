"""Kachel Manager: a Kachel device asks (screen_ask), this app answers in its session (kachel_ask, W6)."""
import asyncio
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel  # noqa: E402
import kachel_ask as ka  # noqa: E402
import kachel_sources  # noqa: E402
import picture_links  # noqa: E402


class Sender:
    def __init__(self):
        self.session, self.confirmed, self.name, self.sent = 's' * 16, 'rev1', 'Wohnzimmer', []

    async def auxiliary(self, message, session=None, revision=None):
        self.sent.append((message, session, revision))
        return True


class Live:
    def __init__(self):
        self.made = []

    def link(self, entity, box, **kw):
        self.made.append((entity, box, kw))
        return 'T' * 24


class Manager:
    def __init__(self):
        self.page_senders = {'text.wz': Sender()}
        self.layouts = {'text.wz': {'tiles': [{'entity': 'camera.garten'}, {'entity': 'media_player.wohnzimmer'}]}}
        self.alert_cameras = {}
        self.live = Live()
        self.links = picture_links.Links()

    def screen(self, inbox):
        return {'id': inbox, 'ip': '192.168.1.20'}

    async def link_base(self, screen):
        return 'http://192.168.1.2:8098'

    def caps_of_screen(self, screen):
        return {'speaker': True}


def ask(manager, **body):
    with mock.patch.object(kachel_sources, 'screen_of_device', lambda m, d: 'text.wz' if d == 'dev1' else None):
        went = asyncio.run(ka.answer(manager, {'device_id': 'dev1', **body}))
    return went, manager.page_senders['text.wz'].sent[-1][0] if manager.page_senders['text.wz'].sent else None


class Asks(unittest.TestCase):
    def test_kachel_ask_is_read_as_its_esphome_twin(self):
        self.assertIn('kachel.screen_ask', kachel.KACHEL_SCREEN_EVENTS)
        self.assertEqual(kachel.as_esphome_event({'event_type': 'kachel.screen_ask'})['event_type'], ka.EVENT)

    def test_live_of_a_camera_on_its_pages(self):
        m = Manager()
        went, msg = ask(m, id='a1', what='live', args='{"entity":"camera.garten","room":"1920x1200"}')
        self.assertTrue(went)
        self.assertEqual(msg, {'op': 'answer', 'id': 'a1', 'what': 'live', 'ok': True,
                               'data': {'url': 'http://192.168.1.2:8098/camera/' + 'T' * 24 + '.mjpeg', 'seconds': 60}})
        self.assertEqual(m.live.made[0][:2], ('camera.garten', (1920, 1200)))
        self.assertEqual(m.page_senders['text.wz'].sent[-1][1:], ('s' * 16, 'rev1'))

    def test_live_of_the_last_ring_without_an_entity(self):
        m = Manager()
        m.kachel_last_camera = 'camera.doorbird_live'
        m.alert_cameras['camera.doorbird_live'] = time.monotonic()
        went, msg = ask(m, id='r1', what='live', args={'room': '1920x1200'})
        self.assertTrue(msg['ok'])
        self.assertEqual(m.live.made[0][0], 'camera.doorbird_live')

    def test_never_a_camera_it_has_no_business_with(self):
        m = Manager()
        _, msg = ask(m, id='a2', what='live', args={'entity': 'camera.schlafzimmer'})
        self.assertEqual(msg, {'op': 'answer', 'id': 'a2', 'what': 'live', 'ok': False, 'error': 'entity'})
        m.alert_cameras['camera.schlafzimmer'] = time.monotonic() - picture_links.STILL_SECONDS - 5
        _, msg = ask(m, id='a3', what='live', args={'entity': 'camera.schlafzimmer'})
        self.assertFalse(msg['ok'])
        _, msg = ask(m, id='a4', what='live', args={'entity': 'camera.garten', 'room': 'big'})
        self.assertEqual(msg['error'], 'room')

    def test_picture_is_a_link_painted_at_each_load(self):
        m = Manager()
        _, msg = ask(m, id='p1', what='picture', args={'entity': 'media_player.wohnzimmer', 'room': '1920x1200'})
        self.assertTrue(msg['ok'])
        self.assertTrue(msg['data']['url'].startswith('http://192.168.1.2:8098/camera/') and msg['data']['url'].endswith('.jpg'))
        token = msg['data']['url'].rsplit('/', 1)[1][:-4]
        link = m.links.links[token]
        self.assertEqual(link.recipe.question.sources[0].kind, 'cover')
        self.assertEqual(link.recipe.question.box, (1024, 640))
        self.assertEqual(link.suffix, 'jpg')

    def test_unknown_asks_and_bad_ids(self):
        m = Manager()
        _, msg = ask(m, id='u1', what='weather', args={})
        self.assertEqual(msg['error'], 'unknown')
        _, msg = ask(m, id='u2', what='live', args='{nope')
        self.assertEqual(msg['error'], 'args')
        n = len(m.page_senders['text.wz'].sent)
        went, _ = ask(m, id='has space', what='live', args={})
        self.assertFalse(went)
        self.assertEqual(len(m.page_senders['text.wz'].sent), n)

    def test_nothing_before_a_confirmed_session(self):
        m = Manager()
        m.page_senders['text.wz'].confirmed = None
        went, msg = ask(m, id='a1', what='live', args={'entity': 'camera.garten'})
        self.assertFalse(went)
        self.assertIsNone(msg)


if __name__ == '__main__':
    unittest.main()
