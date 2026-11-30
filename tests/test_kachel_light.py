"""Kachel Manager: Kachel light set up from the browser, the server side (screen_manager/app/kachel_light.py, L1 of the plan
"Kachel light einrichten im KM", 2026-11-30): the newest release fetched by the app, the APK handed out only when its
sha256 matches version.json and every v2/v3 signer carries the release certificate from the code; the package lists come
from the checked APK, without what NEVER names."""
import asyncio
import hashlib
import io
import json
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_light as kl  # noqa: E402

CERT = b'0\x82release-certificate-der'
OTHER = b'0\x82someone-elses-certificate'
SIGNER = hashlib.sha256(CERT).hexdigest()
KIOSK = {'version': 1, 'safe': ['com.samsung.android.bixby.agent', 'com.google.android.gms', 'no package', 'com.sec.android.gallery3d'],
         'careful': [{'package': 'com.wssyncmldm', 'effect': {'de': 'Keine Android-Updates mehr', 'en': 'No Android updates'}},
                     'com.android.providers.media', {'package': 'com.sec.android.app.launcher', 'folge': 'Kein Notfall-Launcher'}]}


def _p(data):
    return struct.pack('<I', len(data)) + data


def _seq(items):
    return b''.join(_p(item) for item in items)


def apk(certs_by_scheme=None, kiosk=KIOSK, block=True):
    """A small zip with an APK Signing Block before its central directory, as apksigner lays it out."""
    if certs_by_scheme is None:
        certs_by_scheme = {0x7109871a: [CERT], 0xf05368c0: [CERT]}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        z.writestr('AndroidManifest.xml', b'manifest')
        z.writestr('classes.dex', b'dex' * 100)
        if kiosk is not None:
            z.writestr('assets/kiosk.json', kiosk if isinstance(kiosk, bytes) else json.dumps(kiosk))
    data = buffer.getvalue()
    if not block:
        return data
    eocd = data.rfind(b'PK\x05\x06')
    cd_offset = struct.unpack_from('<I', data, eocd + 16)[0]
    pairs = b''
    for scheme, certs in certs_by_scheme.items():
        signers = []
        for cert in certs:
            signed = _p(b'') + _p(_seq([cert])) + b'\0' * 8 + _p(b'')
            signers.append(_p(signed) + _p(b'') + _p(b'pubkey'))
        value = _p(_seq(signers))
        pairs += struct.pack('<QI', len(value) + 4, scheme) + value
    size = len(pairs) + 8 + 16
    signing = struct.pack('<Q', size) + pairs + struct.pack('<Q', size) + kl._MAGIC
    end = bytearray(data[eocd:])
    struct.pack_into('<I', end, 16, cd_offset + len(signing))
    return data[:cd_offset] + signing + data[cd_offset:eocd] + bytes(end)


def write(folder, data, name='x.apk'):
    path = Path(folder) / name
    path.write_bytes(data)
    return path


class TheSignature(unittest.TestCase):
    def test_the_release_certificate_in_v2_and_v3_passes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write(folder, apk())
            self.assertEqual(kl.signers(path), {'v2': [SIGNER], 'v3': [SIGNER]})
            self.assertEqual(kl.check_signer(path, SIGNER), ['v2', 'v3'])
            with zipfile.ZipFile(path) as z:  # still a zip Android and Python can read
                self.assertEqual(z.read('AndroidManifest.xml'), b'manifest')

    def test_another_certificate_anywhere_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            for certs in ({0x7109871a: [OTHER]}, {0x7109871a: [CERT], 0xf05368c0: [OTHER]},
                          {0x7109871a: [CERT, OTHER]}, {0x1b93ad61: [OTHER], 0x7109871a: [CERT]}):
                with self.assertRaisesRegex(kl.Refused, 'another certificate'):
                    kl.check_signer(write(folder, apk(certs)), SIGNER)

    def test_v1_only_or_no_zip_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(kl.Refused, 'v1 only'):
                kl.check_signer(write(folder, apk(block=False)), SIGNER)
            with self.assertRaisesRegex(kl.Refused, 'v1'):
                kl.check_signer(write(folder, apk({0x42: [CERT]})), SIGNER)  # a block, but no v2/v3 in it
            with self.assertRaisesRegex(kl.Refused, 'not a zip'):
                kl.check_signer(write(folder, b'hello' * 10), SIGNER)

    def test_a_cut_block_is_refused_not_crashed(self):
        with tempfile.TemporaryDirectory() as folder:
            data = bytearray(apk())
            at = data.find(struct.pack('<I', 0x7109871a))
            struct.pack_into('<I', data, at + 4, 0xffffff)  # the signers' length points far past the block
            with self.assertRaises(kl.Refused):
                kl.check_signer(write(folder, bytes(data)), SIGNER)

    def test_the_fingerprint_in_the_code_is_the_one_of_kachel_light_app(self):
        self.assertEqual(kl.SIGNER, '9c7f52729904ddd554cc8009a21e71e93439bcd4bcef67f95e6646a37ca28987')


class ThePackageLists(unittest.TestCase):
    def test_come_from_the_apk_without_what_never_names(self):
        with tempfile.TemporaryDirectory() as folder:
            lists = kl.kiosk_lists(write(folder, apk()))
        self.assertEqual(lists['safe'], ['com.samsung.android.bixby.agent', 'com.sec.android.gallery3d'])
        self.assertEqual(lists['careful'], [
            {'package': 'com.wssyncmldm', 'effect': {'de': 'Keine Android-Updates mehr', 'en': 'No Android updates'}},
            {'package': 'com.sec.android.app.launcher', 'effect': {'de': 'Kein Notfall-Launcher'}}])
        self.assertEqual(sorted(lists['dropped']), ['com.android.providers.media', 'com.google.android.gms', 'no package'])

    def test_an_apk_without_lists_has_none_and_a_bad_one_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(kl.kiosk_lists(write(folder, apk(kiosk=None))))
            with self.assertRaises(kl.Refused):
                kl.kiosk_lists(write(folder, apk(kiosk=b'{not json')))
            with self.assertRaisesRegex(kl.Refused, 'format'):
                kl.kiosk_lists(write(folder, apk(kiosk={'version': 2, 'safe': []})))

    def test_never_covers_the_app_itself_and_the_providers(self):
        for name in ('app.kachel.light', 'com.android.systemui', 'com.android.providers.settings', 'com.samsung.android.honeyboard'):
            self.assertTrue(kl.never(name), name)
        self.assertFalse(kl.never('com.samsung.android.bixby.agent'))


class TheVersionFile(unittest.TestCase):
    GOOD = {'versionCode': 480394, 'versionName': '0.1.0-b2', 'apk': 'kachel-light-480394.apk', 'sha256': 'A' * 64}

    def test_is_taken_as_it_may_be_used(self):
        self.assertEqual(kl.release_info(self.GOOD), {'code': 480394, 'name': '0.1.0-b2', 'apk': 'kachel-light-480394.apk',
                                                      'sha256': 'a' * 64})

    def test_anything_off_is_refused(self):
        for key, value in (('versionCode', '1'), ('versionCode', True), ('versionName', 'a b'), ('apk', '../x.apk'),
                           ('apk', 'x.zip'), ('apk', 'https://evil/x.apk'), ('sha256', 'abc')):
            with self.assertRaises(kl.Refused, msg=f'{key}={value}'):
                kl.release_info({**self.GOOD, key: value})

    def test_downloads_only_from_github_over_https(self):
        self.assertTrue(kl.allowed(kl.RELEASES + 'version.json'))
        self.assertTrue(kl.allowed('https://release-assets.githubusercontent.com/github-production-release-asset/1'))
        for url in ('http://github.com/x', 'https://github.com.evil.net/x', 'https://evil.net/github.com', 'https://github.com:8443/x'):
            self.assertFalse(kl.allowed(url), url)


class _Response:
    def __init__(self, status, body=b'', location=None):
        self.status, self.body = status, body
        self.headers = {'Location': location} if location else {}
        self.content_length = len(body)
        self.content = self

    async def iter_chunked(self, size):
        for at in range(0, len(self.body), size):
            yield self.body[at:at + size]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeGitHub:
    """GitHub as the app sees it: latest/download redirects to the tag, the tag's files to the asset host."""

    def __init__(self, files):
        self.files, self.asked = files, []

    def get(self, url, allow_redirects=True):
        assert allow_redirects is False
        self.asked.append(url)
        name = url.rsplit('/', 1)[-1]
        if '/latest/download/' in url:
            return _Response(302, location=f'/theoldphilip/kachel-light-releases/releases/download/v1/{name}')
        if '/releases/download/v1/' in url:
            return _Response(302, location=f'https://release-assets.githubusercontent.com/asset/{name}')
        if name in self.files:
            return _Response(200, self.files[name])
        return _Response(404)


def release_files(data, sha=None, name='kachel-light-480394.apk', code=480394):
    version = {'versionCode': code, 'versionName': '0.1.0-b2', 'apk': name, 'sha256': sha or hashlib.sha256(data).hexdigest()}
    return {'version.json': json.dumps(version).encode(), name: data}


class TheRelease(unittest.TestCase):
    def run_release(self, files, folder, session=None):
        release = kl.Release(folder, signer=SIGNER, session=session or FakeGitHub(files))
        asyncio.run(release.refresh(force=True))
        return release

    def test_the_newest_is_fetched_checked_and_kept(self):
        data = apk()
        with tempfile.TemporaryDirectory() as folder:
            github = FakeGitHub(release_files(data))
            release = self.run_release(None, folder, github)
            view = release.view()
            self.assertTrue(view['ready'], view)
            self.assertEqual((view['version'], view['size'], view['schemes']), ('0.1.0-b2', len(data), ['v2', 'v3']))
            self.assertEqual(view['lists']['safe'], ['com.samsung.android.bixby.agent', 'com.sec.android.gallery3d'])
            self.assertEqual(view['app']['admin'], 'app.kachel.light/.KioskAdmin')
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ['kachel-light-480394.apk'])
            self.assertTrue(all(kl.allowed(url) for url in github.asked))
            # Asked again: version.json only, the kept APK is not fetched twice.
            asked = len(github.asked)
            asyncio.run(release.refresh(force=True))
            self.assertEqual([u.rsplit('/', 1)[-1] for u in github.asked[asked:]], ['version.json'] * 3)

    def test_a_new_release_replaces_the_old_apk(self):
        with tempfile.TemporaryDirectory() as folder:
            self.run_release(release_files(apk()), folder)
            newer = apk(kiosk={'version': 1, 'safe': ['com.netflix.mediaclient']})
            release = self.run_release(release_files(newer, name='kachel-light-500000.apk', code=500000), folder)
            self.assertEqual(release.view()['lists']['safe'], ['com.netflix.mediaclient'])
            self.assertEqual([p.name for p in Path(folder).iterdir()], ['kachel-light-500000.apk'])

    def test_a_wrong_sha256_or_certificate_is_not_kept_or_handed_out(self):
        with tempfile.TemporaryDirectory() as folder:
            release = self.run_release(release_files(apk(), sha='0' * 64), folder)
            self.assertFalse(release.view()['ready'])
            self.assertIn('sha256', release.view()['error'])
            release = self.run_release(release_files(apk({0x7109871a: [OTHER]})), folder)
            self.assertIn('another certificate', release.view()['error'])
            self.assertNotIn('version', release.view())
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_a_redirect_elsewhere_is_refused(self):
        class Elsewhere(FakeGitHub):
            def get(self, url, allow_redirects=True):
                self.asked.append(url)
                return _Response(302, location='https://evil.example/version.json')
        with tempfile.TemporaryDirectory() as folder:
            github = Elsewhere({})
            release = self.run_release(None, folder, github)
            self.assertIn('not an allowed address', release.view()['error'])
            self.assertFalse(any('evil' in url for url in github.asked))

    def test_too_big_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            files = release_files(apk())
            files['version.json'] = b' ' * (kl.MAX_JSON + 1)
            self.assertIn('too big', self.run_release(files, folder).view()['error'])


class TheRoutes(unittest.IsolatedAsyncioTestCase):
    async def test_the_page_gets_the_view_and_only_a_checked_apk(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        data = apk()
        with tempfile.TemporaryDirectory() as folder:
            github = FakeGitHub(release_files(data))
            app = web.Application()
            release = kl.routes(app, release=kl.Release(folder, signer=SIGNER, session=github))
            client = TestClient(TestServer(app))
            await client.start_server()
            try:
                view = await (await client.get('/api/kachel/light')).json()
                self.assertTrue(view['ready'])
                response = await client.get('/api/kachel/light/apk')
                self.assertEqual(response.status, 200)
                self.assertEqual(await response.read(), data)
                self.assertEqual(response.headers['Content-Type'], 'application/vnd.android.package-archive')
                github.files = release_files(apk({0xf05368c0: [OTHER]}), name='kachel-light-2.apk', code=2)
                view = await (await client.get('/api/kachel/light?refresh=1')).json()
                self.assertFalse(view['ready'])
                self.assertEqual((await client.get('/api/kachel/light/apk')).status, 409)
                self.assertIsNone(release.apk)
            finally:
                await client.close()


if __name__ == '__main__':
    unittest.main()
