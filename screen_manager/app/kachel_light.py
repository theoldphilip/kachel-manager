"""Kachel Manager: Kachel light set up from the browser, server side (L1 of the plan "Kachel light einrichten im KM",
Philip 2026-11-30: P1 adb key in the browser, P2 only the newest release, P3 "careful" packages behind a tick, P4 no
profile format for now).

Kachel light is kacheld as an Android app (board `light`, SM-X130). Its page in the editor (L2 on) talks adb to the
tablet over WebUSB and does what `tools/kiosk.sh` of kachel-light does. The browser cannot read GitHub's release files
(no CORS), so this module fetches them and hands out the APK only once it is checked:

- `version.json` of the newest release in RELEASES ({versionCode, versionName, apk, sha256}); only the newest (P2).
- The APK: its sha256 must match `version.json`. That only proves the transfer, both come from the same release.
- Its origin: every signer in the APK Signature Scheme v2/v3/v3.1 blocks must carry the release certificate SIGNER
  (SHA-256 of its DER), fixed here in the code, never from a download. An APK without such a block (v1 only) is refused.
  Android itself checks the signatures and the content at install and keeps every later update on the same key.
- The package lists to switch off come from the checked APK itself (`assets/kiosk.json`, kachel-light-app), so they are
  covered by the same certificate. NEVER here in the code is taken out of them, whatever they say.

Fetches go only to HOSTS over https (redirects followed by hand, each checked). Nothing is sent to the device here.

Routes: GET /api/kachel/light (the newest release as checked, or what is wrong; `?refresh=1` asks GitHub again),
GET /api/kachel/light/apk (the checked APK).
"""
import asyncio
import hashlib
import json
import logging
import os
import re
import struct
import time
import zipfile
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, web

LOG = logging.getLogger('screen_manager')

RELEASES = 'https://github.com/theoldphilip/kachel-light-releases/releases/latest/download/'
VERSION = 'version.json'
# SHA-256 of the DER of the release certificate (kachel-light-app, 2026-11-30, key kachel-light-release.keystore).
SIGNER = '9c7f52729904ddd554cc8009a21e71e93439bcd4bcef67f95e6646a37ca28987'
# The fixed parts of the app (kachel-light-app, plan 2026-11-30): what the page names in its adb commands.
APP = {'package': 'app.kachel.light', 'admin': 'app.kachel.light/.KioskAdmin', 'control': 'app.kachel.light/.KioskControl',
       'start': 'app.kachel.light/.MainActivity', 'min_sdk': 30}
# Where a download may come from or be redirected to.
HOSTS = ('github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com')
MAX_APK = 256 << 20
MAX_JSON = 64 << 10
AGAIN = 600  # seconds before version.json is asked for again without ?refresh
# Never switched off, whatever a list says: without them the tablet does not run cleanly (kiosk.sh), or it is the app.
NEVER = ('app.kachel.light', 'android', 'com.android.settings', 'com.android.systemui', 'com.android.phone',
         'com.android.shell', 'com.android.packageinstaller', 'com.google.android.packageinstaller',
         'com.google.android.gms', 'com.google.android.gsf', 'com.google.android.webview', 'com.android.webview',
         'com.samsung.android.honeyboard', 'com.sec.android.inputmethod', 'com.samsung.android.fmm')
NEVER_PREFIX = ('com.android.providers.',)

SCHEMES = {0x7109871a: 'v2', 0xf05368c0: 'v3', 0x1b93ad61: 'v3.1'}
_MAGIC = b'APK Sig Block 42'
_SHA = re.compile(r'^[0-9a-f]{64}$')
_APK = re.compile(r'^[A-Za-z0-9_.-]{1,64}\.apk$')
_PACKAGE = re.compile(r'^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$')
_VERSION_NAME = re.compile(r'^[0-9A-Za-z.+_-]{1,32}$')


class Refused(Exception):
    """A download or file that must not be used; the text says why (for the page and the log)."""


# --- APK signature block ---------------------------------------------------------------------------------------------

def _prefixed(data, at):
    """A uint32-length-prefixed slice of data at `at`: (slice, next position)."""
    if at + 4 > len(data):
        raise Refused('signature block cut short')
    size = struct.unpack_from('<I', data, at)[0]
    end = at + 4 + size
    if end > len(data):
        raise Refused('signature block cut short')
    return data[at + 4:end], end


def _sequence(data):
    """All uint32-length-prefixed items of data."""
    items, at = [], 0
    while at < len(data):
        item, at = _prefixed(data, at)
        items.append(item)
    return items


def signing_block(handle):
    """The id-value pairs of the APK Signing Block before the central directory: {id: value}. Refused without one."""
    handle.seek(0, os.SEEK_END)
    size = handle.tell()
    tail_size = min(size, 22 + 0xffff)
    handle.seek(size - tail_size)
    tail = handle.read(tail_size)
    eocd = tail.rfind(b'PK\x05\x06')
    if eocd < 0 or eocd + 22 > len(tail):
        raise Refused('not a zip file')
    cd_offset = struct.unpack_from('<I', tail, eocd + 16)[0]
    if cd_offset < 32 or cd_offset > size:
        raise Refused('no APK signature block (v1 only?)')
    handle.seek(cd_offset - 24)
    footer = handle.read(24)
    if footer[8:] != _MAGIC:
        raise Refused('no APK signature block (v1 only?)')
    block_size = struct.unpack_from('<Q', footer, 0)[0]
    start = cd_offset - block_size - 8
    if block_size < 24 or start < 0:
        raise Refused('APK signature block has a wrong size')
    handle.seek(start)
    block = handle.read(block_size + 8)
    if struct.unpack_from('<Q', block, 0)[0] != block_size:
        raise Refused('APK signature block has a wrong size')
    pairs, at, end = {}, 8, len(block) - 24
    while at < end:
        if at + 12 > end:
            raise Refused('APK signature block cut short')
        length = struct.unpack_from('<Q', block, at)[0]
        if length < 4 or at + 8 + length > end:
            raise Refused('APK signature block cut short')
        pairs[struct.unpack_from('<I', block, at + 8)[0]] = block[at + 12:at + 8 + length]
        at += 8 + length
    return pairs


def signers(path):
    """{scheme: [sha256 of each signer's certificate]} of the APK's v2/v3/v3.1 blocks (first certificate of each signer)."""
    with open(path, 'rb') as handle:
        pairs = signing_block(handle)
    found = {}
    for block_id, scheme in SCHEMES.items():
        if block_id not in pairs:
            continue
        outer, _ = _prefixed(pairs[block_id], 0)
        certs = []
        for signer in _sequence(outer):
            signed, _ = _prefixed(signer, 0)
            _, at = _prefixed(signed, 0)           # digests
            certificates, _ = _prefixed(signed, at)
            listed = _sequence(certificates)
            if not listed:
                raise Refused(f'a {scheme} signer has no certificate')
            certs.append(hashlib.sha256(listed[0]).hexdigest())
        if not certs:
            raise Refused(f'the {scheme} block has no signer')
        found[scheme] = certs
    return found


def check_signer(path, expected=SIGNER):
    """Refused unless there is a v2/v3 block and every signer in every block is `expected`. Returns the schemes."""
    found = signers(path)
    if not found:
        raise Refused('no APK signature v2/v3 (v1 only?)')
    for scheme, certs in found.items():
        for cert in certs:
            if cert != expected:
                raise Refused(f'signed by another certificate ({scheme}: {cert[:8]}…)')
    return sorted(found)


# --- package lists ---------------------------------------------------------------------------------------------------

def never(package):
    return package in NEVER or package.startswith(NEVER_PREFIX)


def _text(value):
    if isinstance(value, str):
        return {'de': value[:300]}
    if isinstance(value, dict):
        return {k: str(v)[:300] for k, v in value.items() if k in ('de', 'en') and isinstance(v, str)}
    return {}


def packages(raw):
    """The lists of `assets/kiosk.json` as the page may use them: {'safe': [package], 'careful': [{package, effect}],
    'dropped': [package]}. A name that is no package or that NEVER names is left out (and listed in `dropped`)."""
    if not isinstance(raw, dict) or raw.get('version') != 1:
        raise Refused('kiosk.json: unknown format')
    out = {'safe': [], 'careful': [], 'dropped': []}
    seen = set()
    for kind in ('safe', 'careful'):
        listed = raw.get(kind) or []
        if not isinstance(listed, list):
            raise Refused(f'kiosk.json: {kind} is no list')
        for item in listed[:300]:
            entry = item if isinstance(item, dict) else {'package': item}
            name = entry.get('package')
            if not isinstance(name, str) or not _PACKAGE.match(name) or len(name) > 128:
                out['dropped'].append(str(name)[:128])
                continue
            if never(name) or name in seen:
                if never(name):
                    out['dropped'].append(name)
                continue
            seen.add(name)
            if kind == 'safe':
                out['safe'].append(name)
            else:
                out['careful'].append({'package': name, 'effect': _text(entry.get('effect', entry.get('folge')))})
    return out


def kiosk_lists(path):
    """The package lists inside the APK (`assets/kiosk.json`), or None when this APK has none yet."""
    try:
        with zipfile.ZipFile(path) as apk:
            try:
                info = apk.getinfo('assets/kiosk.json')
            except KeyError:
                return None
            if info.file_size > MAX_JSON:
                raise Refused('kiosk.json too big')
            raw = json.loads(apk.read(info).decode('utf-8'))
    except (zipfile.BadZipFile, UnicodeDecodeError, ValueError) as error:
        raise Refused(f'kiosk.json unreadable: {error}') from None
    return packages(raw)


# --- the release -----------------------------------------------------------------------------------------------------

def release_info(raw):
    """version.json as it may be used: {code, name, apk, sha256}. Refused when anything is off."""
    if not isinstance(raw, dict):
        raise Refused('version.json: no object')
    code, name, apk, sha = raw.get('versionCode'), raw.get('versionName'), raw.get('apk'), raw.get('sha256')
    if not isinstance(code, int) or isinstance(code, bool) or code <= 0:
        raise Refused('version.json: versionCode')
    if not isinstance(name, str) or not _VERSION_NAME.match(name):
        raise Refused('version.json: versionName')
    if not isinstance(apk, str) or not _APK.match(apk):
        raise Refused('version.json: apk')
    if not isinstance(sha, str) or not _SHA.match(sha.lower()):
        raise Refused('version.json: sha256')
    return {'code': code, 'name': name, 'apk': apk, 'sha256': sha.lower()}


def allowed(url):
    parts = urlsplit(url)
    return parts.scheme == 'https' and (parts.hostname or '') in HOSTS and parts.port in (None, 443)


async def fetch(url, limit, sink, session=None):
    """GET url (https, HOSTS only, redirects checked by hand) into sink(chunk); at most `limit` bytes. Returns how many.
    Also used for the Fire's releases (kachel_installer_fire.py)."""
    own = session is None
    session = session or ClientSession(timeout=ClientTimeout(total=600, sock_read=60))
    try:
        for _ in range(6):
            if not allowed(url):
                raise Refused(f'not an allowed address: {urlsplit(url).hostname}')
            async with session.get(url, allow_redirects=False) as response:
                if response.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, response.headers.get('Location', ''))
                    continue
                if response.status != 200:
                    raise Refused(f'{urlsplit(url).path.rsplit("/", 1)[-1]}: HTTP {response.status}')
                if (response.content_length or 0) > limit:
                    raise Refused('too big')
                got = 0
                async for chunk in response.content.iter_chunked(1 << 16):
                    got += len(chunk)
                    if got > limit:
                        raise Refused('too big')
                    sink(chunk)
                return got
        raise Refused('too many redirects')
    except ClientError as error:
        raise Refused(f'download failed: {error}') from None
    finally:
        if own:
            await session.close()


class Release:
    """The newest release, fetched and checked; the APK is kept in `folder` (only the newest one)."""

    def __init__(self, folder, base=RELEASES, signer=SIGNER, session=None):
        self.folder = Path(folder)
        self.base = base
        self.signer = signer
        self.session = session
        self.lock = asyncio.Lock()
        self.info = None        # release_info of the newest version.json
        self.apk = None         # path of the checked APK
        self.schemes = []
        self.lists = None
        self.error = None
        self.asked = 0.0

    async def _get(self, url, limit, sink):
        return await fetch(url, limit, sink, self.session)

    async def _version(self):
        parts = []
        await self._get(self.base + VERSION, MAX_JSON, parts.append)
        try:
            return release_info(json.loads(b''.join(parts).decode('utf-8')))
        except (UnicodeDecodeError, ValueError):
            raise Refused('version.json unreadable') from None

    def _usable(self, path, info):
        """The checks on a file on disk: sha256, then the certificate, then the lists. Sets schemes and lists."""
        digest = hashlib.sha256()
        with open(path, 'rb') as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b''):
                digest.update(chunk)
        if digest.hexdigest() != info['sha256']:
            raise Refused('the APK does not match the sha256 of version.json')
        self.schemes = check_signer(path, self.signer)
        self.lists = kiosk_lists(path)

    async def _fetch_apk(self, info):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / info['apk']
        if path.exists():
            try:
                await asyncio.to_thread(self._usable, path, info)
                return path
            except Refused:
                path.unlink(missing_ok=True)
        # Straight into its place, no store of ours (atomic.py): a half or wrong file fails the checks above on its next
        # use and is fetched again, and a failed download is removed at once.
        try:
            with open(path, 'wb') as handle:
                await self._get(self.base + info['apk'], MAX_APK, handle.write)
            await asyncio.to_thread(self._usable, path, info)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return path

    def _tidy(self, keep):
        for old in self.folder.glob('*.apk'):
            if old != keep:
                old.unlink(missing_ok=True)

    async def refresh(self, force=False):
        """Ask for version.json (at most every AGAIN seconds unless force) and fetch and check a new APK."""
        async with self.lock:
            if not force and self.asked and time.monotonic() - self.asked < AGAIN:
                return
            self.asked = time.monotonic()
            try:
                info = await self._version()
                if self.apk is None or self.info != info or not self.apk.exists():
                    self.apk, self.schemes, self.lists = None, [], None
                    self.apk = await self._fetch_apk(info)
                    self._tidy(self.apk)
                self.info, self.error = info, None
            except Refused as error:
                self.error = str(error)
                self.apk, self.info, self.schemes, self.lists = None, None, [], None
                LOG.warning('Kachel light: %s', error)
            except OSError as error:
                self.error = f'cannot keep the APK: {error}'
                self.apk = None
                LOG.warning('Kachel light: %s', self.error)

    def view(self):
        ready = self.apk is not None and self.error is None
        out = {'app': APP, 'signer': self.signer, 'ready': ready, 'error': self.error,
               'never': list(NEVER) + [p + '*' for p in NEVER_PREFIX]}
        if ready:
            out.update({'version': self.info['name'], 'code': self.info['code'], 'apk': self.info['apk'],
                        'sha256': self.info['sha256'], 'size': self.apk.stat().st_size, 'schemes': self.schemes,
                        'lists': self.lists})
        return out


def routes(app, folder=None, release=None):
    release = release or Release(folder or Path(os.environ.get('SCREEN_DATA', '/data')) / 'kachel_light')

    async def show(request):
        await release.refresh(force=request.query.get('refresh') == '1')
        return web.json_response(release.view())

    async def apk(request):
        if release.apk is None or release.error:
            await release.refresh()
        if release.apk is None or release.error or not release.apk.exists():
            raise web.HTTPConflict(text=release.error or 'no checked APK')
        return web.FileResponse(release.apk, headers={
            'Cache-Control': 'no-store', 'Content-Type': 'application/vnd.android.package-archive',
            'Content-Disposition': f'attachment; filename="{release.info["apk"]}"'})

    app.router.add_get('/api/kachel/light', show)
    app.router.add_get('/api/kachel/light/apk', apk)
    return release
