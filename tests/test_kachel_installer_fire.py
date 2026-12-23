"""Kachel Manager: Kachel OS on the Fire from the browser, server side (screen_manager/app/kachel_installer_fire.py): off
until switched on, the profile against the lists in the code, files only from the public releases, the saved boot and
what it is, the boot built from it."""
import base64
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kachel_fire_parts as parts  # noqa: E402
import kachel_installer as ki  # noqa: E402
import kachel_installer_fire as kf  # noqa: E402

KEY = Ed25519PrivateKey.generate()
CACHE = parts.cache(KEY)
RELEASES = 'https://github.com/theoldphilip/kachel-fire-releases/releases/'
BASE = '/api/kachel/installer-fire'
DEVICE = 'a' * 32


class Profile(unittest.TestCase):
    def test_the_one_of_format_v1_is_fine(self):
        self.assertEqual(ki.check(parts.profile(CACHE), '1.0.1'), [])

    def test_the_key_is_the_one_kacheld_updates_with(self):
        # kachel-fire, branch app, echod/internal/update/board_fire8.go:19 (fire8ReleaseKey).
        self.assertEqual(ki.KEYS['fire8'], 'D957Wr+EncEZM9v9ALbz6ZOJV2dCMreIpfctDdQiWUY=')
        self.assertEqual(len(base64.b64decode(ki.KEYS['fire8'])), 32)

    def test_anything_else_is_refused(self):
        cases = {
            'another product': lambda p: p['match']['fastboot']['getvar'].update(product='other'),
            'locked': lambda p: p['match']['fastboot']['getvar'].update(unlocked='no'),
            'no unlocked': lambda p: p['match']['fastboot']['getvar'].pop('unlocked'),
            'no kaeru': lambda p: p['match']['fastboot'].update(getvar_present=[]),
            'boot size': lambda p: p['match']['fastboot']['partition_size'].update(boot='0x4000000'),
            'cache size': lambda p: p['match']['fastboot']['partition_size'].update(cache='0x100'),
            'no match': lambda p: p.update(match={}),
            'usb': lambda p: p.update(usb=[{'vid': '18d1', 'pid': '4ee0'}]),
            'odin': lambda p: p.update(protocol='odin'),
            'recovery': lambda p: p['write'][0].update(partition='recovery'),
            'vbmeta': lambda p: p['write'].append({'partition': 'vbmeta', 'file': 'cache.img', 'max_size': 566231040}),
            'userdata': lambda p: p['write'][0].update(partition='userdata'),
            'order': lambda p: p['write'].reverse(),
            'boot only': lambda p: p['write'].pop(0),
            'boot from the release': lambda p: p['write'][1].update(file='kachel-ramdisk.cpio'),
            'cache built': lambda p: p['write'][0].update(file='boot.built'),
            'max_size': lambda p: p['write'][0].update(max_size=566231041),
            'never': lambda p: p['never'].append('cache'),
            'rollback': lambda p: p['build']['boot']['avb'].update(rollback_index=11),
            'fixed key': lambda p: p['build']['boot']['avb'].update(key='kachel'),
            'kernel': lambda p: p['build']['boot'].update(kernel_from='release'),
            'ramdisk': lambda p: p['build']['boot'].update(ramdisk='nope.cpio'),
            'cmdline': lambda p: p['build']['boot'].update(cmdline='enforcing=1'),
            'os_version': lambda p: p['build']['boot'].update(os_version='0x16000199'),
            'ramdisk_format': lambda p: p['build']['boot'].update(ramdisk_format='lz4'),
            'props': lambda p: p['build']['boot']['avb'].update(props={}),
            'algorithm': lambda p: p['build']['boot']['avb'].update(algorithm='NONE'),
            'unknown in build': lambda p: p['build'].update(vbmeta={}),
            'unknown in build.boot': lambda p: p['build']['boot'].update(second='x'),
            'unknown in avb': lambda p: p['build']['boot']['avb'].update(flags=2),
            'no build': lambda p: p.pop('build'),
            'no prepare': lambda p: p.pop('prepare'),
            'no battery check': lambda p: p['prepare'].update(steps=['check_model', 'backup']),
            'payload': lambda p: p['erst'].update(max_payload=566231040),
            'too big for a download': lambda p: p['files']['cache.img'].update(size=0x8000001),
        }
        for what, change in cases.items():
            bad = parts.profile(CACHE)
            change(bad)
            self.assertTrue(ki.check(bad, '1.0.1'), what)

    def test_odd_types_are_refused_not_crashed_on(self):
        for field in ('match', 'usb', 'write', 'prepare', 'build', 'erst', 'files', 'never'):
            for value in (None, 5, 'x', [], [5], {}, {'fastboot': 5, 'boot': 5}):
                bad = parts.profile(CACHE)
                bad[field] = value
                if field == 'never' and isinstance(value, list):
                    continue
                self.assertTrue(ki.check(bad, '1.0.1'), (field, value))

    def test_files_only_below_the_public_releases(self):
        folder = RELEASES + 'latest/download/'
        self.assertEqual(ki.release_url('fire8', folder, '../../download/v1.2.3/cache.img'), RELEASES + 'download/v1.2.3/cache.img')
        self.assertEqual(ki.release_url('fire8', folder, RELEASES + 'download/v1.2.3/cache.img'), RELEASES + 'download/v1.2.3/cache.img')
        for url in ('https://example.org/cache.img', 'http://github.com/theoldphilip/kachel-fire-releases/releases/download/v1/a',
                    'https://github.com/other/kachel-fire-releases/releases/download/v1/a', '../../../../other/x/releases/download/v1/a',
                    RELEASES + 'download/v1/../../../../a', RELEASES + '../../x', '//evil/x', '/etc/passwd', 'a%2fb', 'a?b', 'a b', '', None, 5):
            self.assertIsNone(ki.release_url('fire8', folder, url), url)
        self.assertFalse(ki.file_url_ok('gta3xl', RELEASES + 'download/v1/a'), 'the T510 stays with the mirror')

    def test_the_mirror_takes_no_fire_profile(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(ki.KEYS, fire8=parts.raw_public(KEY)):
            place = Path(tmp).joinpath(*ki.CHANNELS['dev'])
            place.mkdir(parents=True)
            raw = json.dumps(parts.profile(CACHE)).encode()
            (place / ki.PROFILE).write_bytes(raw)
            (place / (ki.PROFILE + '.sig')).write_text(base64.b64encode(KEY.sign(raw)).decode())
            loaded = ki.load('dev', Path(tmp), '1.0.1')
        self.assertIsNone(loaded['profile'])
        self.assertIn('public releases', loaded['problems'][0])


class Mkinstall(unittest.TestCase):
    """Files made by kachel-fire's own mkinstall (m3/werkzeug-go, d0d94395) with a throw-away key, tests/kachel-fire-install."""
    FOLDER = Path(__file__).resolve().parent / 'kachel-fire-install'

    def test_its_profile_and_cache_are_taken_as_they_are(self):
        raw = (self.FOLDER / ki.PROFILE).read_bytes()
        key = (self.FOLDER / 'key.pub').read_text().strip()
        self.assertTrue(ki.verify(raw, (self.FOLDER / (ki.PROFILE + '.sig')).read_text(), key))
        profile = json.loads(raw)
        self.assertEqual(ki.check(profile, None), [])
        for name, entry in profile['files'].items():
            self.assertTrue(ki.Files().checked(self.FOLDER / name, entry['size'], entry['sha256']), name)
            self.assertEqual(ki.release_url('fire8', RELEASES + 'latest/download/', entry['url']), RELEASES + 'download/v0.9.0/' + name)
        kf.check_cache(self.FOLDER / 'cache.img', profile['version'], key)
        parts.bi.check_ramdisk((self.FOLDER / 'kachel-ramdisk.cpio').read_bytes())


class Cache(unittest.TestCase):
    def test_the_header_must_be_signed_for_this_board_and_version(self):
        bad = {'fine': CACHE, 'board': parts.cache(KEY, board='gta3xl'), 'version': parts.cache(KEY, version='1.2.4'),
               'kind': parts.cache(KEY, kind=b'tar.gz'), 'key': parts.cache(Ed25519PrivateKey.generate()),
               'no erofs': parts.cache(KEY, payload=b'x' * 9000), 'payload byte': CACHE[:6000] + b'!' + CACHE[6001:],
               'cut': CACHE[:-4096], 'no header': b'\0' * len(CACHE), 'seed': CACHE[:0x200] + b'x' + CACHE[0x201:]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cache.img'
            for what, data in bad.items():
                path.write_bytes(data)
                if what == 'fine':
                    kf.check_cache(path, '1.2.3', parts.raw_public(KEY))
                    continue
                with self.assertRaises(kf.Refused, msg=what):
                    kf.check_cache(path, '1.2.3', parts.raw_public(KEY))


class _Content:
    def __init__(self, body):
        self.body = body

    async def iter_chunked(self, size):
        for at in range(0, len(self.body), size):
            yield self.body[at:at + size]


class _Answer:
    def __init__(self, status, body=b''):
        self.status, self.headers, self.content, self.content_length = status, {}, _Content(body), len(body)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeGitHub:
    def __init__(self, files):
        self.files, self.asked = files, []

    def get(self, url, allow_redirects=True):
        self.asked.append(url)
        return _Answer(200, self.files[url]) if url in self.files else _Answer(404)


def release(change=None, cache=CACHE, key=KEY):
    data = parts.profile(cache)
    if change:
        change(data)
    raw = json.dumps(data).encode()
    at = RELEASES + 'latest/download/' + ki.PROFILE
    return {at: raw, at + '.sig': base64.b64encode(key.sign(raw)) + b'\n',
            RELEASES + 'download/v1.2.3/cache.img': cache, RELEASES + 'download/v1.2.3/kachel-ramdisk.cpio': parts.RAMDISK}


class Routes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        parts.KNOWN.start()
        self.addCleanup(parts.KNOWN.stop)
        patched = mock.patch.dict(ki.KEYS, fire8=parts.raw_public(KEY))
        patched.start()
        self.addCleanup(patched.stop)
        self.github = FakeGitHub(release())
        await self.start()

    async def start(self):
        self.fire = kf.Fire(self.tmp.name, self.github)
        app = web.Application(client_max_size=128 * 1024)   # as server.py: the pieces must not depend on it
        kf.routes(app, fire=self.fire)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def on(self):
        answer = await self.client.post(BASE + '/switch', json={'on': True})
        self.assertEqual(answer.status, 200)
        return await answer.json()

    def head(self, data, partition='boot', **other):
        return {'partition': partition, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(), 'device': DEVICE,
                'battery': 80, 'model': 'raspite', **other}

    async def save(self, data, partition='boot', **other):
        head = self.head(data, partition, **other)
        begun = await self.client.post(BASE + '/backup', json=head)
        self.assertEqual(begun.status, 200, await begun.text())
        at = (await begun.json())['received']
        while at < len(data):
            answer = await self.client.put(f'{BASE}/backup/{head["sha256"]}?offset={at}', data=data[at:at + (4 << 20)])
            self.assertEqual(answer.status, 200, await answer.text())
            at = (await answer.json())['received']
        return await self.client.post(f'{BASE}/backup/{head["sha256"]}/finish')

    async def test_off_until_switched_on(self):
        self.assertEqual(await (await self.client.get(BASE)).json(),
                         {'enabled': False, 'tested': False, 'manager': kf.core.APP_VERSION, 'min_battery': 50, 'channels': [], 'backups': []})
        for method, path in (('get', '/stable/file/cache.img'), ('post', '/backup'), ('put', '/backup/' + 'a' * 64 + '?offset=0'),
                             ('post', '/backup/' + 'a' * 64 + '/finish'), ('post', '/build'), ('get', '/built/' + 'a' * 64)):
            answer = await getattr(self.client, method)(BASE + path)
            self.assertEqual((answer.status, (await answer.json())['error']), (409, 'the Fire installer is switched off'), path)
        self.assertEqual(self.github.asked, [], 'nothing is fetched while it is off')
        self.assertTrue((await self.on())['enabled'])
        self.assertTrue(kf.Fire(self.tmp.name).enabled(), 'kept over a restart')
        self.assertEqual((await self.client.post(BASE + '/switch', json={'on': 'yes'})).status, 409)

    async def test_the_profile_is_shown_checked(self):
        stable, dev = (await self.on())['channels']
        self.assertEqual((stable['problems'], stable['profile']['version'], dev['present'], dev['problems']), ([], '1.2.3', False, []))
        self.github.files = release(key=Ed25519PrivateKey.generate())
        stable = (await (await self.client.get(BASE + '?refresh=1')).json())['channels'][0]
        self.assertEqual((stable['profile'], stable['problems']), (None, ['signature does not match the fire8 key']))
        self.github.files = release(lambda p: p['write'][0].update(partition='recovery'))
        self.assertTrue((await (await self.client.get(BASE + '?refresh=1')).json())['channels'][0]['problems'])
        self.assertEqual((await self.client.get(BASE + '/stable/file/cache.img')).status, 409)

    async def test_files_only_as_the_profile_means_them(self):
        await self.on()
        answer = await self.client.get(BASE + '/stable/file/cache.img')
        self.assertEqual((answer.status, await answer.read()), (200, CACHE))
        part = await self.client.get(BASE + '/stable/file/cache.img', headers={'Range': 'bytes=4000-'})
        self.assertEqual((part.status, await part.read()), (206, CACHE[4000:]))
        self.assertEqual((await self.client.get(BASE + '/stable/file/other')).status, 409)
        self.assertEqual((await self.client.get(BASE + '/nope/file/cache.img')).status, 409)

    async def test_a_damaged_file_is_not_handed_out_or_kept(self):
        self.github.files[RELEASES + 'download/v1.2.3/cache.img'] = CACHE[:-1] + b'!'
        await self.on()
        answer = await self.client.get(BASE + '/stable/file/cache.img')
        self.assertEqual(answer.status, 409)
        self.assertIn('sha256', (await answer.json())['error'])
        self.assertEqual(list((Path(self.tmp.name) / 'build').iterdir()), [])

    async def test_an_original_is_saved_and_boot_built_from_it(self):
        await self.on()
        amazon = parts.boot()
        saved = await (await self.save(amazon)).json()
        self.assertEqual((saved['origin'], saved['way_back'], saved['device']), ('fireos', True, DEVICE))
        self.assertEqual((await (await self.client.post(BASE + '/backup', json=self.head(amazon))).json()), {'received': len(amazon), 'done': True})
        made = await self.client.post(BASE + '/build', json={'channel': 'stable', 'backup': saved['sha256']})
        self.assertEqual(made.status, 200, await made.text())
        made = await made.json()
        self.assertEqual((made['size'], made['device'], made['version'], made['backup']), (33554432, DEVICE, '1.2.3', saved['sha256']))
        self.assertNotIn('path', made)
        data = await (await self.client.get(f'{BASE}/built/{made["sha256"]}')).read()
        self.assertEqual(hashlib.sha256(data).hexdigest(), made['sha256'])
        self.assertEqual(parts.bi.parse(data)['kernel'], parts.KERNEL)
        self.assertEqual((await self.client.get(f'{BASE}/built/{"b" * 64}')).status, 409)

    async def test_a_kachel_boot_is_never_a_way_back_but_gives_its_kernel(self):
        await self.on()
        kachel = parts.bi.build(parts.boot(), parts.RAMDISK)
        saved = await (await self.save(kachel)).json()
        self.assertEqual((saved['origin'], saved['way_back']), ('kachel', False))
        view = await (await self.client.get(BASE)).json()
        self.assertEqual([one['way_back'] for one in view['backups']], [False])
        self.assertEqual((await self.client.post(BASE + '/build', json={'channel': 'stable', 'backup': saved['sha256']})).status, 200)

    async def test_an_unknown_kernel_is_saved_but_not_built_from(self):
        await self.on()
        kernel = parts.gzip.compress(parts.gzip.decompress(parts.KERNEL) + b'newer', mtime=0)
        saved = await (await self.save(parts.boot(kernel=kernel))).json()
        self.assertEqual((saved['origin'], saved['kernel_known']), ('fireos', False))
        answer = await self.client.post(BASE + '/build', json={'channel': 'stable', 'backup': saved['sha256']})
        self.assertEqual(answer.status, 409)
        self.assertIn('kernel', (await answer.json())['error'])

    async def test_an_original_outlives_every_later_image(self):
        await self.on()
        original = await (await self.save(parts.boot())).json()
        for _ in range(4):
            self.assertEqual((await self.save(parts.bi.build(parts.boot(), parts.RAMDISK))).status, 200)
        kept = (await (await self.client.get(BASE)).json())['backups']
        self.assertEqual([one['origin'] for one in kept], ['kachel', 'kachel', 'fireos'])
        self.assertEqual({p.stem for p in (Path(self.tmp.name) / 'backup').iterdir()}, {one['sha256'] for one in kept})
        self.assertIn(original['sha256'], {one['sha256'] for one in kept})

    async def test_two_tablets_with_the_same_boot_share_it(self):
        await self.on()
        amazon = parts.boot()
        await self.save(amazon)
        second = await (await self.save(amazon, device='b' * 32)).json()
        self.assertEqual((second['device'], second['origin']), ('b' * 32, 'fireos'))
        self.assertEqual(len((await (await self.client.get(BASE)).json())['backups']), 2)

    async def test_recovery_is_kept_but_no_way_back_and_nothing_to_build_from(self):
        await self.on()
        saved = await (await self.save(b'twrp'.ljust(50331648, b'\0'), 'recovery')).json()
        self.assertEqual((saved['origin'], saved['way_back']), ('recovery', False))
        self.assertEqual((await self.client.post(BASE + '/build', json={'channel': 'stable', 'backup': saved['sha256']})).status, 409)

    async def test_what_is_not_saved(self):
        await self.on()
        amazon = parts.boot()
        for what, change in {'model': {'model': 'karnak'}, 'battery 49': {'battery': 49}, 'no battery': {'battery': None},
                             'battery text': {'battery': '80'}, 'partition': {'partition': 'lk'}, 'size': {'size': 100},
                             'sha256': {'sha256': '../../x'}, 'device': {'device': 'SERIAL'}}.items():
            answer = await self.client.post(BASE + '/backup', json={**self.head(amazon), **change})
            self.assertEqual(answer.status, 409, what)
        damaged = bytearray(amazon)
        damaged[5000] ^= 1
        answer = await self.save(bytes(damaged))
        self.assertEqual(answer.status, 409)
        self.assertIn('not intact', (await answer.json())['error'])
        self.assertEqual((await (await self.client.get(BASE)).json())['backups'], [])
        self.assertEqual(list((Path(self.tmp.name) / 'backup').iterdir()), [])

    async def test_pieces_follow_each_other_and_the_whole_must_match(self):
        await self.on()
        amazon = parts.boot()
        head = self.head(amazon)
        await self.client.post(BASE + '/backup', json=head)
        put = f'{BASE}/backup/{head["sha256"]}?offset='
        self.assertEqual((await self.client.put(put + '4096', data=b'x')).status, 409)
        self.assertEqual((await self.client.put(put + '0', data=amazon[:1000])).status, 200)
        self.assertEqual((await self.client.put(put + '0', data=amazon[:1000])).status, 409, 'the same piece twice')
        self.assertEqual((await self.client.put(put + '-1', data=b'x')).status, 409)
        self.assertEqual((await self.client.post(f'{BASE}/backup/{head["sha256"]}/finish')).status, 409, 'not complete')
        begun = await (await self.client.post(BASE + '/backup', json=head)).json()
        self.assertEqual(begun, {'received': 1000, 'done': False}, 'goes on where it broke')
        with mock.patch.object(kf, 'MAX_CHUNK', 100):
            self.assertEqual((await self.client.put(put + '1000', data=b'x' * 5000)).status, 409)
        wrong = {**self.head(amazon), 'sha256': 'c' * 64}
        await self.client.post(BASE + '/backup', json=wrong)
        for at in range(0, len(amazon), 4 << 20):
            await self.client.put(f'{BASE}/backup/{"c" * 64}?offset={at}', data=amazon[at:at + (4 << 20)])
        answer = await self.client.post(f'{BASE}/backup/{"c" * 64}/finish')
        self.assertIn('sha256', (await answer.json())['error'])

    async def test_nothing_is_built_from_a_damaged_ramdisk_or_cache(self):
        for name, files in {
                'ramdisk': release(lambda p: p['files'].update({'kachel-ramdisk.cpio': parts.entry(b'junk' * 99, '../../download/v1.2.3/junk')})),
                'cache': release(cache=parts.cache(Ed25519PrivateKey.generate()))}.items():
            files[RELEASES + 'download/v1.2.3/junk'] = b'junk' * 99
            self.github = FakeGitHub(files)
            await self.start()
            await self.on()
            saved = await (await self.save(parts.boot())).json()
            answer = await self.client.post(BASE + '/build', json={'channel': 'stable', 'backup': saved['sha256']})
            self.assertEqual(answer.status, 409, name)
            self.assertIsNone(self.fire.built)

    async def test_no_route_gives_the_saved_images_away(self):
        await self.on()
        saved = await (await self.save(parts.boot())).json()
        for path in (f'/backup/{saved["sha256"]}', f'/built/{saved["sha256"]}', f'/stable/file/{saved["sha256"]}.img'):
            self.assertNotEqual((await self.client.get(BASE + path)).status, 200, path)


class Unchanged(unittest.TestCase):
    def test_the_boards_lists_do_not_touch_the_t510(self):
        self.assertEqual(ki.PROTOCOLS['gta3xl'], 'odin')
        self.assertNotIn('gta3xl', ki.FASTBOOT)
        self.assertNotIn('gta3xl', ki.RELEASES)
        self.assertEqual(copy.deepcopy(ki.ALLOWED['fire8']), ('boot', 'cache'))


if __name__ == '__main__':
    unittest.main()
