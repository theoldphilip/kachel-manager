"""Kachel Manager: doorbell and mail to the Kachel devices Philip picks (screen_manager/app/kachel_notices.py, F4 2026-11-28)."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager/app'))
import kachel  # noqa: E402
import kachel_notices as kn  # noqa: E402


class HA:
    def __init__(self, link=True):
        self.devices = [{'id': 'fire', 'via_device_id': None}, {'id': 'fire-sub', 'via_device_id': 'fire'},
                        {'id': 'band', 'via_device_id': None}]
        self.services = {'kachel': {'fire_notify': {}, 'fire_notify_picture': {}, 'band_notify': {}, 'band_notify_picture': {}}}
        self.calls, self.link = [], link

    async def call(self, action, data):
        self.calls.append((action, data))

    async def call_answer(self, domain, service, data):
        self.calls.append((f'{domain}.{service}', data))
        if not self.link:
            raise ValueError('Service not found')
        return {'picture': 'http://ha:8123/api/kachel/camera/abc/picture.jpg', 'expires': 'x'}


class Manager:
    def __init__(self, folder, link=True):
        self.ha = HA(link)
        self.kachel_notices = kn.Choices(folder)

    def screens(self):
        return [{'id': 'text.fire_kachel_inbox', 'device_id': 'fire-sub', 'node': 'fire', 'name': 'Fire'}]

    def screen(self, inbox):
        return self.screens()[0] if inbox == 'text.fire_kachel_inbox' else None


def bare(manager, screens=None):
    return [{'id': 'kachel:band', 'device_id': 'band', 'node': 'band', 'name': 'Laufband'}]


class Notices(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patches = [mock.patch.object(kn.kachel_bare, 'bare', bare), mock.patch.dict(kachel.NODE_DOMAINS, {'fire': 'kachel', 'band': 'kachel'})]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_nothing_chosen_reaches_no_device(self):
        manager = Manager(self.tmp.name)
        self.assertEqual(asyncio.run(kn.deliver(manager, {'kind': 'doorbell'})), {'sent': [], 'skipped': []})
        self.assertEqual(manager.ha.calls, [])

    def test_each_device_gets_what_is_chosen_for_it(self):
        manager = Manager(self.tmp.name)
        manager.kachel_notices.put('fire', ['mailbox', 'doorbell', 'nonsense'])
        manager.kachel_notices.put('band', ['doorbell'])
        self.assertEqual(manager.kachel_notices.get('fire'), ['doorbell', 'mailbox'])
        self.assertEqual(kn.Choices(self.tmp.name).get('band'), ['doorbell'], 'kept on disk')
        out = asyncio.run(kn.deliver(manager, {'tag': 'mailbox', 'message': 'Post ist da', 'icon': 'kachel:mark'}))
        self.assertEqual(out['sent'], ['Fire'])
        self.assertEqual(manager.ha.calls, [('kachel.fire_notify', {'title': 'Post', 'message': 'Post ist da', 'chime': 'on', 'speak': 'off',
                                                                     'tag': 'mailbox', 'seconds': 30, 'icon': 'kachel:mark'})])

    def test_a_camera_comes_as_a_short_lived_link(self):
        manager = Manager(self.tmp.name)
        manager.kachel_notices.put('fire', ['doorbell'])
        manager.kachel_notices.put('band', ['doorbell'])
        out = asyncio.run(kn.deliver(manager, {'kind': 'doorbell', 'camera': 'camera.doorbird_live'}))
        self.assertEqual(sorted(out['sent']), ['Fire', 'Laufband'])
        self.assertEqual(manager.ha.calls[0], ('kachel.camera_link', {'entity_id': 'camera.doorbird_live', 'seconds': 120}))
        pictures = sorted((action, data['picture'], data['seconds']) for action, data in manager.ha.calls[1:])
        self.assertEqual(pictures, [('kachel.band_notify_picture', 'http://ha:8123/api/kachel/camera/abc/picture.jpg', 60),
                                    ('kachel.fire_notify_picture', 'http://ha:8123/api/kachel/camera/abc/picture.jpg', 60)])

    def test_without_the_link_the_text_still_comes(self):
        manager = Manager(self.tmp.name, link=False)
        manager.kachel_notices.put('fire', ['doorbell'])
        asyncio.run(kn.deliver(manager, {'kind': 'doorbell', 'camera': 'camera.doorbird_live', 'seconds': 45}))
        self.assertEqual(manager.ha.calls[-1][0], 'kachel.fire_notify')
        self.assertEqual(manager.ha.calls[-1][1]['seconds'], 45)

    def test_an_odd_camera_is_never_asked_for(self):
        manager = Manager(self.tmp.name)
        manager.kachel_notices.put('fire', ['other'])
        asyncio.run(kn.deliver(manager, {'title': 'Waschmaschine fertig', 'camera': 'http://x/y.jpg'}))
        self.assertEqual([action for action, _ in manager.ha.calls], ['kachel.fire_notify'])
        self.assertEqual(manager.ha.calls[0][1]['tag'], '')


if __name__ == '__main__':
    unittest.main()
