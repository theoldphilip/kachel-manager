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
        with mock.patch.object(ka, 'CONFIRM_WAIT', 0.05), mock.patch.object(ka, 'CONFIRM_STEP', 0.01):
            went, msg = ask(m, id='a1', what='live', args={'entity': 'camera.garten'})
        self.assertFalse(went)
        self.assertIsNone(msg)

    def test_an_ask_waits_for_its_session_made_again(self):
        # T510 17.12. 10:13:22: `live` came while the session was made again and went unanswered.
        m = Manager()
        sender = m.page_senders['text.wz']
        sender.confirmed = None

        async def confirm_later():
            await asyncio.sleep(0.03)
            sender.confirmed = 'rev2'

        async def both():
            with mock.patch.object(kachel_sources, 'screen_of_device', lambda m, d: 'text.wz'):
                went, _ = await asyncio.gather(ka.answer(m, {'device_id': 'dev1', 'id': 'w1', 'what': 'live',
                                                             'args': {'entity': 'camera.garten'}}), confirm_later())
            return went
        with mock.patch.object(ka, 'CONFIRM_STEP', 0.01):
            self.assertTrue(asyncio.run(both()))
        self.assertEqual(sender.sent[-1][2], 'rev2')
        self.assertTrue(sender.sent[-1][0]['ok'])


class TodoAsk(unittest.TestCase):
    """`todo` (wohnzimmer-app 2026-12-15): the open items of the to-do list chosen for a source the device offered."""

    def manager(self, items, folder):
        m = Manager()
        m.kachel_sources = kachel_sources.Sources(folder)
        m.kachel_sources.offered['text.wz'] = {'kind': 'tiles', 'sources': [{'key': 'duty_log', 'name': {}, 'domains': ['todo'], 'device_class': [], 'required': False},
                                                                         {'key': 'garage', 'name': {}, 'domains': ['cover'], 'device_class': [], 'required': False}]}
        m.kachel_sources.chosen['text.wz'] = {'sources': {'duty_log': 'todo.julias_dienstzeiten_log', 'garage': 'cover.garage'}, 'room': None}
        asked = []

        class HA:
            async def request(self, kind, **data):
                asked.append((kind, data))
                if items is None:
                    raise ConnectionError('away')
                return {'items': items}
        m.ha = HA()
        m.asked = asked
        return m

    def setUp(self):
        import tempfile
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def test_the_open_items_of_the_chosen_list_the_last_31(self):
        items = [{'uid': f'u{i}', 'summary': f'Tag {i} 05:58 – 14:12', 'status': 'needs_action'} for i in range(40)]
        items.insert(3, {'uid': 'x', 'summary': 'erledigt', 'status': 'completed'})
        m = self.manager(items, self.folder.name)
        went, msg = ask(m, id='t1', what='todo', args='{"source":"duty_log"}')
        self.assertTrue(went)
        self.assertTrue(msg['ok'])
        rows = msg['data']['items']
        self.assertEqual(len(rows), 31)
        self.assertEqual(rows[0], {'uid': 'u9', 'summary': 'Tag 9 05:58 – 14:12'})
        self.assertEqual(rows[-1]['uid'], 'u39')
        self.assertEqual(m.asked, [('todo/item/list', {'entity_id': 'todo.julias_dienstzeiten_log'})])

    def test_long_lines_drop_the_oldest_so_the_answer_fits(self):
        items = [{'uid': 'u' * 64 + str(i), 'summary': 'x' * 200, 'status': 'needs_action'} for i in range(31)]
        _, msg = ask(self.manager(items, self.folder.name), id='t2', what='todo', args={'source': 'duty_log'})
        self.assertTrue(msg['ok'])
        self.assertLess(len(msg['data']['items']), 31)
        self.assertLessEqual(len(ka.json.dumps(msg, ensure_ascii=False).encode()), 4096)

    def test_only_a_chosen_to_do_list_of_an_offered_source(self):
        m = self.manager([], self.folder.name)
        for args in ('{"source":"garage"}', '{"source":"other"}', '{}'):
            _, msg = ask(m, id='t3', what='todo', args=args)
            self.assertEqual((msg['ok'], msg['error']), (False, 'source'), args)
        self.assertEqual(m.asked, [])

    def test_a_list_home_assistant_cannot_give_is_entity(self):
        _, msg = ask(self.manager(None, self.folder.name), id='t4', what='todo', args='{"source":"duty_log"}')
        self.assertEqual((msg['ok'], msg['error']), (False, 'entity'))


class DoorbellCamera(unittest.TestCase):
    """0.3.34 (T510 16.12.): the doorbell the tablet watches itself (notices.doorbell) brings no alert camera, and the camera
    is on none of its pages: its picture must come all the same, as must a camera chosen as one of its sources."""

    def manager(self, folder, sources=None, bell='event.doorbird_doorbell'):
        import kachel_functions
        m = Manager()
        m.ha = type('HA', (), {'registry': [
            {'entity_id': 'event.doorbird_doorbell', 'device_id': 'doorbird'}, {'entity_id': 'camera.doorbird_live', 'device_id': 'doorbird'},
            {'entity_id': 'camera.garage', 'device_id': 'garage'}]})()
        m.kachel_sources = kachel_sources.Sources(folder)
        m.kachel_sources.chosen['text.wz'] = {'sources': sources or {}, 'room': None}
        m.kachel_functions = kachel_functions.Functions(folder)
        if bell:
            m.kachel_functions.put('text.wz', {'notices': {'doorbell': bell}})
        return m

    def setUp(self):
        import tempfile
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def test_the_camera_of_the_watched_doorbell_shows(self):
        m = self.manager(self.folder.name)
        _, msg = ask(m, id='d1', what='live', args={'entity': 'camera.doorbird_live'})
        self.assertTrue(msg['ok'], msg)
        self.assertTrue(ka.may_show(m, 'text.wz', 'camera.doorbird_live'))
        self.assertFalse(ka.may_show(m, 'text.wz', 'camera.garage'), 'another device\'s camera stays refused')

    def test_still_and_live_of_the_chosen_door_cam_by_source_or_by_entity(self):
        """The T510's case (zentrale 16.12.): source.door_cam = camera.doorbird_live, on no page, no alert camera."""
        m = self.manager(self.folder.name, sources={'door_cam': 'camera.doorbird_live'}, bell=None)
        m.kachel_sources.offered['text.wz'] = {'kind': 'tiles', 'sources': [{'key': 'door_cam', 'domains': ['camera']}]}
        for what in ('picture', 'live'):
            for args in ({'source': 'door_cam'}, {'entity': 'camera.doorbird_live'}, {'source': 'door_cam', 'entity': 'camera.doorbird_live'}):
                _, msg = ask(m, id='d2', what=what, args=args)
                self.assertTrue(msg['ok'], (what, args, msg))
            _, msg = ask(m, id='d3', what=what, args={'source': 'door_cam', 'entity': 'camera.garage'})
            self.assertEqual((msg['ok'], msg['error']), (False, 'entity'), what)
            _, msg = ask(m, id='d4', what=what, args={'entity': 'camera.garage'})
            self.assertEqual((msg['ok'], msg['error']), (False, 'entity'), what)

    def test_a_camera_chosen_as_a_source_shows(self):
        m = self.manager(self.folder.name, sources={'door_cam': 'camera.garage', 'garage': 'cover.garage'}, bell=None)
        self.assertTrue(ka.may_show(m, 'text.wz', 'camera.garage'))
        self.assertFalse(ka.may_show(m, 'text.wz', 'camera.doorbird_live'))
        self.assertFalse(ka.may_show(m, 'text.wz', 'cover.garage'))


class HomeAssistantLinks(unittest.TestCase):
    """0.3.35 (T510 16.12.: "picture: 404 Not Found"): the add-on has no LAN port, so a camera's still and stream come from
    Home Assistant's kachel.camera_link, not from a link on :8098 (Tessera's port, which knows no token of ours)."""

    class HA:
        def __init__(self, fail=False):
            self.calls, self.fail = [], fail

        async def call_answer(self, domain, service, data):
            self.calls.append((f'{domain}.{service}', data))
            if self.fail:
                raise ValueError('Service not found')
            token = 'x' * 8
            return {'picture': f'http://ha:8123/api/kachel/camera/{token}/picture.jpg?camera={data["entity_id"]}',
                    'stream': f'http://ha:8123/api/kachel/camera/{token}/stream.mjpeg', 'expires': 'later'}

    def test_still_and_live_of_a_camera_come_from_home_assistant(self):
        m = Manager()
        m.ha = self.HA()
        _, msg = ask(m, id='h1', what='picture', args={'entity': 'camera.garten'})
        self.assertEqual(msg['data'], {'url': 'http://ha:8123/api/kachel/camera/xxxxxxxx/picture.jpg?camera=camera.garten', 'seconds': ka.HA_PICTURE_SECONDS})
        _, msg = ask(m, id='h2', what='live', args={'entity': 'camera.garten'})
        self.assertEqual(msg['data'], {'url': 'http://ha:8123/api/kachel/camera/xxxxxxxx/stream.mjpeg', 'seconds': ka.HA_STREAM_SECONDS})
        self.assertEqual(m.ha.calls, [('kachel.camera_link', {'entity_id': 'camera.garten', 'seconds': ka.HA_PICTURE_SECONDS}),
                                      ('kachel.camera_link', {'entity_id': 'camera.garten', 'seconds': ka.HA_STREAM_SECONDS})])
        self.assertEqual(m.live.made, [], 'no link on the camera port')

    def test_a_refused_camera_asks_home_assistant_nothing(self):
        m = Manager()
        m.ha = self.HA()
        _, msg = ask(m, id='h3', what='picture', args={'entity': 'camera.nachbar'})
        self.assertEqual((msg['ok'], msg['error']), (False, 'entity'))
        self.assertEqual(m.ha.calls, [])

    def test_without_the_integrations_action_the_old_way_stays(self):
        m = Manager()
        m.ha = self.HA(fail=True)
        _, msg = ask(m, id='h4', what='live', args={'entity': 'camera.garten'})
        self.assertTrue(msg['data']['url'].startswith('http://192.168.1.2:8098/camera/'))


if __name__ == '__main__':
    unittest.main()
