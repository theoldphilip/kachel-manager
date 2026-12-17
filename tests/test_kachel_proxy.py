"""Kachel Manager 0.3.36: a Kachel device's pictures through Home Assistant's kachel.picture_link (kachel_proxy.py)."""
import asyncio
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager/app'))
import kachel_proxy as kp  # noqa: E402

TABLET = {'id': 'text.wohnzimmer_display_seiten_kachel_inbox', 'ip': '172.30.200.40'}  # as Manager.screen gives it (no kachel flag)
BARE = {'id': 'kachel:abc', 'kachel_kind': 'special'}
ESP = {'id': 'text.esp32_screen'}


class HA:
    def __init__(self, services=True, fail=False, answer=None):
        self.services = {'kachel': {'picture_link': {}}} if services else {'kachel': {'camera_link': {}}}
        self.fail, self.answer, self.calls = fail, answer, []

    async def call_answer(self, domain, service, data):
        self.calls.append((f'{domain}.{service}', data))
        if self.fail:
            raise ValueError('Action kachel.picture_link not found')
        if self.answer is not None:
            return self.answer
        # 0.8.5 (proposed to kachel-verbindung-plugin): …/camera/<token>/talk → <HA>/api/kachel/picture/<random>.talk
        return {'urls': [f'http://ha:8123/api/kachel/picture/R{i}.{"talk" if u.endswith("/talk") else u.rsplit(".", 1)[1]}'
                         for i, u in enumerate(data['urls'])], 'expires': 'x'}


class Manager:
    def __init__(self, ha):
        self.ha = ha


def run(coro):
    with mock.patch.object(kp.socket, 'gethostname', return_value='a0d7b954-kachel-manager'):
        return asyncio.run(coro)


class Proxy(unittest.TestCase):
    def test_a_screen_as_the_manager_holds_it_is_a_kachel_device(self):
        # T510 17.12.: Manager.screen(inbox) has neither `kachel` nor `kachel_kind` (only the editor's copies).
        self.assertTrue(kp.is_kachel({'id': 'text.wohnzimmer_display_seiten_kachel_inbox', 'ip': '172.30.200.40'}))
        self.assertTrue(kp.is_kachel({'id': 'text.x', 'kachel_version': '4.0.1-b22'}))
        self.assertFalse(kp.is_kachel({'id': 'text.esp32_screen', 'kachel_version': None}))

    def test_a_kachel_devices_links_go_through_home_assistant_with_our_own_address(self):
        m = Manager(HA())
        urls = ['http://192.168.1.2:8098/camera/' + 'a' * 24 + '.jpg', 'http://192.168.1.2:8098/camera/' + 'b' * 24 + '.mjpeg']
        self.assertEqual(run(kp.public(m, TABLET, urls, 1800)),
                         ['http://ha:8123/api/kachel/picture/R0.jpg', 'http://ha:8123/api/kachel/picture/R1.mjpeg'])
        self.assertEqual(m.ha.calls, [('kachel.picture_link', {'urls': [
            'http://a0d7b954-kachel-manager:8098/camera/' + 'a' * 24 + '.jpg',
            'http://a0d7b954-kachel-manager:8098/camera/' + 'b' * 24 + '.mjpeg'], 'seconds': 1800})])
        self.assertEqual(run(kp.one(m, BARE, urls[0], 9999)), 'http://ha:8123/api/kachel/picture/R0.jpg')
        self.assertEqual(m.ha.calls[-1][1]['seconds'], 3600, 'at most an hour')

    def test_a_query_of_ours_stays_on_the_new_address(self):
        m = Manager(HA())
        self.assertEqual(run(kp.one(m, TABLET, 'http://h:8098/camera/' + 's' * 24 + '.mjpeg?fit=contain', 60)),
                         'http://ha:8123/api/kachel/picture/R0.mjpeg?fit=contain')
        self.assertEqual(m.ha.calls[0][1]['urls'], ['http://a0d7b954-kachel-manager:8098/camera/' + 's' * 24 + '.mjpeg'])

    def test_many_photos_in_parts_of_64(self):
        m = Manager(HA())
        urls = [f'http://h:8098/camera/{i:024d}.jpg' for i in range(70)]
        self.assertEqual(len(run(kp.public(m, TABLET, urls, 120))), 70)
        self.assertEqual([len(c[1]['urls']) for c in m.ha.calls], [64, 6])

    def test_the_old_link_stays_for_an_esp32_screen_an_old_integration_or_a_failure(self):
        url = 'http://192.168.1.2:8098/camera/' + 'a' * 24 + '.jpg'
        for ha, screen in ((HA(), ESP), (HA(services=False), TABLET), (HA(fail=True), TABLET), (HA(answer={'urls': []}), TABLET),
                           (HA(answer={'urls': ['ftp://x']}), TABLET)):
            self.assertEqual(run(kp.one(Manager(ha), screen, url, 120)), url)
        self.assertEqual(HA(services=False).calls, [])


class Ways(unittest.TestCase):
    """The three ways of the order: photos, covers, camera tiles."""

    def test_a_cover_of_a_kachel_device_comes_through_home_assistant(self):
        import kachel_ask as ka
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_kachel_ask import Manager as AskManager, ask
        m = AskManager()
        m.layouts['text.wz']['tiles'].append({'entity': 'media_player.wohnzimmer'})
        m.ha = HA()
        m.screen = lambda inbox: {'id': inbox, 'ip': '192.168.1.20', 'kachel': {'board': 'gta3xl'}}
        with mock.patch.object(kp.socket, 'gethostname', return_value='km'):
            _, msg = ask(m, id='c1', what='picture', args={'entity': 'media_player.wohnzimmer'})
        self.assertEqual(msg['data']['url'], 'http://ha:8123/api/kachel/picture/R0.jpg')
        self.assertTrue(m.ha.calls[0][1]['urls'][0].startswith('http://km:8098/camera/'))
        self.assertTrue(ka)

    def test_the_doorbell_live_of_a_kachel_device_is_our_own_stream_through_home_assistant(self):
        """T510 16.12. hung at "Verbinde mit Haustür…": camera_link's stream is Home Assistant's still stream (a picture
        every ~23 s at the Doorbird, parts at a boundary its head names differently); ours goes through picture_link."""
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_kachel_ask import Manager as AskManager, ask
        m = AskManager()
        m.ha = HA()
        m.screen = lambda inbox: {'id': inbox, 'ip': '192.168.1.20', 'kachel': {'board': 'gta3xl'}}
        with mock.patch.object(kp.socket, 'gethostname', return_value='km'):
            _, msg = ask(m, id='l1', what='live', args={'entity': 'camera.garten', 'room': '1920x1200'})
        self.assertEqual(msg['data'], {'url': 'http://ha:8123/api/kachel/picture/R0.mjpeg', 'seconds': 60})
        self.assertEqual(m.ha.calls, [('kachel.picture_link', {'urls': ['http://km:8098/camera/' + 'T' * 24 + '.mjpeg'], 'seconds': 60})])
        self.assertEqual(m.live.made[0][:2], ('camera.garten', (1920, 1200)))

    def test_the_t510_as_the_manager_holds_it_gets_our_own_live_stream(self):
        """T510 17.12.: the screen as Manager.screen(inbox) gives it – the inbox, its address, its Kachel version, no
        `kachel`/`kachel_kind` (those sit only on the editor's copies) – must still get our own stream through picture_link."""
        import kachel_ask as ka
        import kachel_sources
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_kachel_ask import Manager as AskManager
        inbox = 'text.wohnzimmer_display_seiten_kachel_inbox'
        m = AskManager()
        m.page_senders = {inbox: m.page_senders['text.wz']}
        m.layouts = {inbox: m.layouts['text.wz']}
        m.ha = HA()
        m.screen = lambda i: {'id': i, 'ip': '172.30.200.40', 'node': 'wohnzimmer_display_seiten', 'kachel_version': '4.0.1-b22'}
        with mock.patch.object(kachel_sources, 'screen_of_device', lambda m, d: inbox), \
                mock.patch.object(kp.socket, 'gethostname', return_value='8d4b84c9-kachel-manager'):
            asyncio.run(ka.answer(m, {'device_id': 'dev1', 'id': 'r1', 'what': 'live', 'args': {'entity': 'camera.garten'}}))
        msg = m.page_senders[inbox].sent[-1][0]
        self.assertEqual(msg['data'], {'url': 'http://ha:8123/api/kachel/picture/R0.mjpeg', 'seconds': 60})
        self.assertEqual(m.ha.calls[0][0], 'kachel.picture_link')
        self.assertEqual(m.ha.calls[0][1]['urls'][0].split('/camera/')[0], 'http://8d4b84c9-kachel-manager:8098')

    def test_without_picture_link_the_live_comes_from_camera_link(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_kachel_ask import Manager as AskManager, HomeAssistantLinks, ask
        m = AskManager()
        m.ha = HomeAssistantLinks.HA()
        m.ha.services = {'kachel': {'camera_link': {}}}
        m.screen = lambda inbox: {'id': inbox, 'ip': '192.168.1.20', 'kachel': {'board': 'gta3xl'}}
        _, msg = ask(m, id='l2', what='live', args={'entity': 'camera.garten'})
        self.assertTrue(msg['data']['url'].endswith('/stream.mjpeg'))

    def test_photos_of_a_kachel_device_come_through_home_assistant(self):
        import kachel_ideas
        self.assertIn('kachel_proxy.public(manager, screen', Path(kachel_ideas.__file__).read_text(encoding='utf8'))


class Doorbell(unittest.TestCase):
    """0.3.37 (zentrale: a dead way, a fault): the ring's stream, its Talk and a call's links of a Kachel device came on
    link_base (:8098 on the LAN, Tessera's) too; now through picture_link. An ESP32 screen keeps its own link."""

    def setUp(self):
        import importlib.util
        if importlib.util.find_spec('aiohttp') is None:
            self.skipTest('aiohttp')
        import types
        from server import Manager
        self.Manager = Manager
        made = []

        async def link_base(screen):
            return 'http://192.168.1.2:8098'

        async def camera_talks(camera):
            return True
        self.fake = types.SimpleNamespace(
            ha=HA(), link_base=link_base, caps_of_screen=lambda screen: {'speaker': True, 'microphone': True},
            picture_turn_of=lambda inbox: 0, camera_talks=camera_talks, door_switch=lambda camera: None,
            live=types.SimpleNamespace(link=lambda *a, **kw: made.append(a) or 'L' * 24),
            talks=types.SimpleNamespace(sink=None, link=lambda camera, **kw: 'K' * 24))

    def test_a_kachel_devices_ring_stream_and_talk_go_through_home_assistant(self):
        stream = run(self.Manager.doorbell_link(self.fake, TABLET, 'camera.doorbird_live'))
        talk = run(self.Manager.doorbell_talk(self.fake, TABLET, 'camera.doorbird_live'))
        self.assertEqual((stream, talk), ('http://ha:8123/api/kachel/picture/R0.mjpeg', 'http://ha:8123/api/kachel/picture/R0.talk'))
        self.assertEqual([c[1]['urls'] for c in self.fake.ha.calls],
                         [['http://a0d7b954-kachel-manager:8098/camera/' + 'L' * 24 + '.mjpeg'],
                          ['http://a0d7b954-kachel-manager:8098/camera/' + 'K' * 24 + '/talk']])

    def test_an_esp32_screen_and_an_old_integration_keep_the_link(self):
        self.assertEqual(run(self.Manager.doorbell_link(self.fake, ESP, 'camera.x')), 'http://192.168.1.2:8098/camera/' + 'L' * 24 + '.mjpeg')
        self.fake.ha = HA(fail=True)  # before 0.8.5 the integration refuses a /talk address
        self.assertEqual(run(self.Manager.doorbell_talk(self.fake, TABLET, 'camera.x')), 'http://192.168.1.2:8098/camera/' + 'K' * 24 + '/talk')

    def test_the_alert_picture_and_a_calls_links_go_through_kachel_proxy(self):
        text = (Path(__file__).resolve().parents[1] / 'screen_manager/app/server.py').read_text(encoding='utf8')
        self.assertIn("outside = await kachel_proxy.one(self, tablet, url, picture_links.LINK_SECONDS)", text)
        self.assertIn("message['l'] = await kachel_proxy.one(self, mine['screen']", text)
        self.assertIn("message['tk'] = await kachel_proxy.one(self, mine['screen']", text)


if __name__ == '__main__':
    unittest.main()
