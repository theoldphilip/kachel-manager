"""Kachel Manager 0.3.36: a Kachel device's picture links through Home Assistant (screen_manager/app/kachel_proxy.py)."""
import asyncio
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager/app'))
import kachel_proxy as kp  # noqa: E402


class HA:
    def __init__(self, services=True, answer=None, fail=False):
        self.services = {'kachel': {'manager_proxy': {}}} if services else {'kachel': {'camera_link': {}}}
        self.answer = answer if answer is not None else {'base': 'http://192.168.1.2:8123/api/kachel/km/'}
        self.fail, self.calls = fail, []

    async def call_answer(self, domain, service, data):
        self.calls.append((f'{domain}.{service}', data))
        if self.fail:
            raise ValueError('address refused')
        return self.answer


class Manager:
    def __init__(self, ha):
        self.ha = ha


TABLET = {'id': 'text.wz_kachel_inbox', 'kachel': {'board': 'gta3xl'}}
BARE = {'id': 'kachel:abc', 'kachel_kind': 'special'}
ESP = {'id': 'text.esp32_screen'}


class Proxy(unittest.TestCase):
    def test_the_integration_learns_the_camera_port_and_kachel_devices_take_its_base(self):
        m = Manager(HA())
        with mock.patch.object(kp.socket, 'gethostname', return_value='a1b2c3d4-kachel-manager'):
            self.assertEqual(asyncio.run(kp.refresh(m)), 'http://192.168.1.2:8123/api/kachel/km')
        self.assertEqual(m.ha.calls, [('kachel.manager_proxy', {'address': 'http://a1b2c3d4-kachel-manager:8098'})])
        self.assertEqual(kp.base_for(m, TABLET), 'http://192.168.1.2:8123/api/kachel/km')
        self.assertEqual(kp.base_for(m, BARE), 'http://192.168.1.2:8123/api/kachel/km')
        self.assertIsNone(kp.base_for(m, ESP), 'an ESP32 screen keeps the camera port')

    def test_without_the_action_or_when_refused_the_camera_port_stays(self):
        for ha in (HA(services=False), HA(fail=True), HA(answer={'base': 'ftp://x'}), HA(answer={})):
            m = Manager(ha)
            self.assertIsNone(asyncio.run(kp.refresh(m)))
            self.assertIsNone(kp.base_for(m, TABLET))
        self.assertEqual(HA(services=False).calls, [])

    def test_nothing_learned_yet_is_the_camera_port(self):
        self.assertIsNone(kp.base_for(Manager(HA()), TABLET))

    def test_link_base_takes_it_for_a_kachel_device(self):
        import server
        m = mock.Mock()
        m.kachel_proxy = {'base': 'http://ha:8123/api/kachel/km'}
        self.assertEqual(asyncio.run(server.Manager.link_base(m, TABLET)), 'http://ha:8123/api/kachel/km')


if __name__ == '__main__':
    unittest.main()
