"""Kachel Manager: Kachel OS on the Fire HD 8 Plus (board fire8, raspite) from the browser, server side (K2-K4 of
PLAN-installer-fire-echo.md, format v1 of kachel-installer-tool, sections C, D and F). NOT TESTED ON A TABLET YET: behind
a switch that is off until someone turns it on (`enabled`); while it is off nothing here fetches, keeps, builds or
hands out anything.

What it does, and the browser does the rest over USB (web/src/kachel/FireInstallView.vue):
- Release: `install-profile.json` and `.sig` of kachel-fire-releases (stable and dev), fetched here (GitHub sends no
  CORS), signature with the Fire's key and `check` of kachel_installer.py. Files only from the addresses in the code
  (kachel_installer.RELEASES), handed out only once size and sha256 fit; cache.img also only with a KACHEL-ERST header
  that is signed, for this board and version, and matches its payload.
- Backup: the tablet's `boot` (and `recovery`, format v1 F), read over TWRP by the browser and sent here in pieces (the
  Supervisor takes at most 16 MB a request). It stays in this app: no route hands it out. A `boot` is kept with what it is
  (kachel_bootimg.origin). Only `fireos` is a way back to Fire OS (`way_back`); a saved Kachel boot never is.
- Build: the new `boot` from the saved one's kernel and the release's ramdisk (kachel_bootimg.build).

The tablet is known by `device`, a hash of its serial number made in the browser; the serial number itself never comes here.
"""
import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import struct
import time
from pathlib import Path

from aiohttp import web

import atomic
import core
import kachel_bootimg
import kachel_installer
import kachel_light

LOG = logging.getLogger('screen_manager')

BOARD = 'fire8'
MODEL = 'raspite'
CHANNELS = {'stable': 'latest/download/', 'dev': 'download/dev/'}
MIN_BATTERY = 50
# What is read from the tablet, with the partition's exact size (kachel-fire m2/fusszeile.sh).
BACKUP = {'boot': kachel_bootimg.PARTITION_SIZE, 'recovery': 50331648}
MAX_CHUNK = 8 << 20
MAX_PROFILE = 256 << 10
AGAIN = 600        # seconds before the profile is asked for again without ?refresh
KEEP_OTHERS = 2    # images per tablet and partition that are no Fire OS original; originals are never deleted
_SHA = re.compile(r'^[0-9a-f]{64}$')
_DEVICE = re.compile(r'^[0-9a-f]{32}$')


class Refused(ValueError):
    """Something that must not be used or done; the text says why (for the page and the log)."""


def check_cache(path, version, key):
    """Refuse a cache.img that is not KACHEL-ERST v1 (format v1, G) for this board and version, signed, payload intact."""
    size = path.stat().st_size
    with path.open('rb') as handle:
        head = handle.read(4096)
        if len(head) < 4096 or head[:16] != b'KACHEL-ERST'.ljust(16, b'\0') or struct.unpack_from('<2I', head, 16) != (1, 4096):
            raise Refused('cache.img has no KACHEL-ERST header version 1')
        length = struct.unpack_from('<Q', head, 0x18)[0]
        text = [head[at:at + n].rstrip(b'\0') for at, n in ((0x40, 32), (0x60, 32), (0x80, 16))]
        if text[0] != BOARD.encode() or text[1] != version.encode() or text[2] != b'erofs':
            raise Refused('cache.img is for another board, version or kind of system')
        if any(head[0x90:0x100]) or any(head[0x140:]):
            raise Refused('cache.img has unknown values in its header')
        if not length or size != 4096 + (length + 4095) // 4096 * 4096:
            raise Refused('cache.img has another size than its header says')
        if not kachel_installer.verify(head[:0x100], base64.b64encode(head[0x100:0x140]).decode(), key):
            raise Refused('cache.img is not signed with the key of this board')
        digest, left, magic = hashlib.sha256(), length, b''
        while left:
            chunk = handle.read(min(1 << 20, left))
            if not chunk:
                raise Refused('cache.img is cut short')
            magic = magic or chunk[1024:1028]
            digest.update(chunk)
            left -= len(chunk)
    if digest.digest() != head[0x20:0x40]:
        raise Refused('cache.img does not match the sha256 in its header')
    if magic != b'\xe2\xe1\xf5\xe0':
        raise Refused('cache.img holds no EROFS system')


class Fire:
    """The Fire's installer: switch, releases, saved images and the built boot, all below `folder`."""

    def __init__(self, folder, session=None):
        self.folder = Path(folder)
        self.session = session
        self.channels = {}      # channel: {profile, problems, present, asked}
        self.uploads = {}       # sha256: {partition, size, device, battery, received}
        self.built = None       # {path, size, sha256, ...} of the last build
        self.files = kachel_installer.Files()
        self.lock = asyncio.Lock()
        self.upload_lock = asyncio.Lock()

    # --- the switch and what is kept ---------------------------------------------------------------------------------

    @property
    def settings_path(self):
        return self.folder / 'settings.json'

    def enabled(self):
        return (atomic.read_json(self.settings_path, 1) or {}).get('fire') is True

    def switch(self, on):
        if not isinstance(on, bool):
            raise Refused('on must be true or false')
        atomic.write_json(self.settings_path, {'version': 1, 'fire': on})
        LOG.info('Fire installer (not tested on a tablet): %s', 'on' if on else 'off')

    def need_enabled(self):
        if not self.enabled():
            raise Refused('the Fire installer is switched off')

    def backups(self):
        """What is kept, newest first: [{sha256, partition, size, device, saved, origin, fingerprint, kernel_sha256}]."""
        kept = (atomic.read_json(self.folder / 'backups.json', 1) or {}).get('images')
        return [one for one in kept if isinstance(one, dict)] if isinstance(kept, list) else []

    def _image(self, sha256):
        return self.folder / 'backup' / f'{sha256}.img'

    # --- the releases ------------------------------------------------------------------------------------------------

    async def _get(self, url, limit):
        parts = []
        try:
            await kachel_light.fetch(url, limit, parts.append, self.session)
        except (kachel_light.Refused, TimeoutError) as error:
            raise Refused(str(error) or 'download timed out') from None
        return b''.join(parts)

    async def channel(self, name, force=False):
        """The channel's profile, its signature and content checked; asked for at most every AGAIN seconds unless force."""
        known = self.channels.get(name)
        if known and not force and time.monotonic() - known['asked'] < AGAIN:
            return known
        out = {'channel': name, 'present': False, 'profile': None, 'problems': [], 'asked': time.monotonic()}
        folder = kachel_installer.RELEASES[BOARD] + CHANNELS[name]
        try:
            raw = await self._get(folder + kachel_installer.PROFILE, MAX_PROFILE)
            out['present'] = True
            signature = await self._get(folder + kachel_installer.PROFILE + '.sig', 4096)
            if not kachel_installer.verify(raw, signature.decode('ascii', 'replace'), kachel_installer.KEYS[BOARD]):
                raise Refused(f'signature does not match the {BOARD} key')
            profile = json.loads(raw.decode('utf-8'))
            if not isinstance(profile, dict) or profile.get('board') != BOARD:
                raise Refused(f'the profile is not for {BOARD}')
            out['profile'], out['problems'] = profile, kachel_installer.check(profile, core.APP_VERSION)
        except Refused as error:
            # A release without a profile (404) is no fault: every release before the installer is one.
            out['problems'] = [] if not out['present'] and str(error).endswith('HTTP 404') else [str(error)]
        except ValueError:
            out['problems'] = ['profile unreadable']
        self.channels[name] = out
        return out

    async def usable(self, name):
        if name not in CHANNELS:
            raise Refused('no such channel')
        found = await self.channel(name)
        if found['profile'] is None or found['problems']:
            raise Refused('; '.join(found['problems']) or 'this channel has no profile')
        return found['profile']

    async def file(self, channel, name):
        """The path of a file of the channel's profile: fetched if need be, handed out only when it is the one the profile
        means (size, sha256, and cache.img's own header)."""
        profile = await self.usable(channel)
        entry = profile['files'].get(name)
        if entry is None:
            raise Refused('no such file in the profile')
        # `build` in the path: the app's backup leaves these folders out (config.yaml backup_exclude).
        path = self.folder / 'build' / entry['sha256']
        async with self.lock:
            if not await asyncio.to_thread(self.files.checked, path, entry['size'], entry['sha256']):
                url = kachel_installer.release_url(BOARD, kachel_installer.RELEASES[BOARD] + CHANNELS[channel], entry['url'])
                if url is None:
                    raise Refused('the address of the file is not allowed')
                path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with path.open('wb') as handle:
                        await kachel_light.fetch(url, entry['size'], handle.write, self.session)
                    if not await asyncio.to_thread(self.files.checked, path, entry['size'], entry['sha256']):
                        raise Refused(f'{name} does not match the size or sha256 of the profile')
                except BaseException as error:
                    path.unlink(missing_ok=True)
                    if isinstance(error, (kachel_light.Refused, TimeoutError)):
                        raise Refused(f'{name}: {error or "download timed out"}') from None
                    raise
                self._tidy()
            if name == profile['erst']['file']:
                await asyncio.to_thread(check_cache, path, profile['version'], kachel_installer.KEYS[BOARD])
        return path

    def _tidy(self):
        """Drop fetched files no known profile names any more, and built images other than the last."""
        wanted = {entry['sha256'] for found in self.channels.values() if found['profile'] and not found['problems']
                  for entry in found['profile']['files'].values()}
        if self.built:
            wanted.add(self.built['path'].name)
        for old in (self.folder / 'build').glob('*'):
            if old.name not in wanted:
                old.unlink(missing_ok=True)

    # --- the backup --------------------------------------------------------------------------------------------------

    async def begin(self, data):
        """Start (or go on with) saving an image. {received, done}: how many bytes are here, whether it is kept already."""
        partition, size, sha256 = data.get('partition'), data.get('size'), data.get('sha256')
        device, battery = data.get('device'), data.get('battery')
        if partition not in BACKUP or size != BACKUP[partition]:
            raise Refused('only boot and recovery in their exact size are saved')
        if not isinstance(sha256, str) or not _SHA.match(sha256) or not isinstance(device, str) or not _DEVICE.match(device):
            raise Refused('sha256 or device invalid')
        if data.get('model') != MODEL:
            raise Refused(f'model {str(data.get("model"))[:40]!r} is not {MODEL}')
        if not isinstance(battery, int) or isinstance(battery, bool) or not MIN_BATTERY <= battery <= 100:
            raise Refused(f'battery below {MIN_BATTERY} %')
        async with self.upload_lock:
            same = [one for one in self.backups() if one['sha256'] == sha256 and one['partition'] == partition]
            if same and await asyncio.to_thread(self.files.checked, self._image(sha256), size, sha256):
                if any(one['device'] == device for one in same):
                    return {'received': size, 'done': True}
                # Two tablets with the same Fire OS have the same boot: the image that is here stays as it is.
                self.uploads[sha256] = {'partition': partition, 'size': size, 'device': device, 'received': size}
            running = self.uploads.get(sha256)
            if not running or (running['partition'], running['device']) != (partition, device):
                path = self._image(sha256)
                path.parent.mkdir(parents=True, exist_ok=True)
                kept = {one['sha256'] for one in self.backups()}
                for old in path.parent.glob('*.img'):    # halves of uploads that never ended
                    if old.stem not in kept and old.stem not in self.uploads:
                        old.unlink(missing_ok=True)
                path.write_bytes(b'')
                os.chmod(path, 0o600)
                running = self.uploads[sha256] = {'partition': partition, 'size': size, 'device': device, 'received': 0}
            return {'received': running['received'], 'done': False}

    async def piece(self, sha256, offset, content):
        """One piece of an image at `offset`, which must be where the last one ended."""
        data = bytearray()
        async for chunk in content.iter_chunked(1 << 16):
            data += chunk
            if len(data) > MAX_CHUNK:
                raise Refused('piece too big')
        async with self.upload_lock:
            running = self.uploads.get(sha256)
            if running is None:
                raise Refused('no such upload')
            if offset != running['received'] or not data or offset + len(data) > running['size']:
                raise Refused(f'piece at {offset} does not follow {running["received"]}')

            def write():
                with self._image(sha256).open('r+b') as handle:
                    handle.seek(offset)
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
            await asyncio.to_thread(write)
            running['received'] += len(data)
            return {'received': running['received']}

    async def finish(self, sha256):
        """The whole image is here: check it, say what it is and keep it."""
        async with self.upload_lock:
            running = self.uploads.get(sha256)
            if running is None or running['received'] != running['size']:
                raise Refused('the image is not complete')
            path = self._image(sha256)
            self.uploads.pop(sha256)
            entry = {'sha256': sha256, 'partition': running['partition'], 'size': running['size'], 'device': running['device'],
                     'saved': int(time.time()), 'origin': 'recovery'}
            known = self.backups()
            try:
                if not await asyncio.to_thread(self.files.checked, path, running['size'], sha256):
                    raise Refused('the image does not match its sha256')
                if running['partition'] == 'boot':
                    try:
                        entry.update(await asyncio.to_thread(lambda: kachel_bootimg.origin(path.read_bytes())))
                    except kachel_bootimg.BootError as error:
                        raise Refused(f'the boot of this tablet is not intact: {error}') from None
            except BaseException:
                if all(one['sha256'] != sha256 for one in known):
                    path.unlink(missing_ok=True)
                raise
            images = [entry] + [one for one in known if (one['sha256'], one['partition'], one['device']) != (sha256, entry['partition'], entry['device'])]
            kept, count = [], {}
            for one in images:
                group = (one['partition'], one['device'])
                if one['origin'] != 'fireos':
                    count[group] = count.get(group, 0) + 1
                    if count[group] > KEEP_OTHERS:
                        continue
                kept.append(one)
            atomic.write_json(self.folder / 'backups.json', {'version': 1, 'images': kept})
            for gone in {one['sha256'] for one in images} - {one['sha256'] for one in kept}:
                self._image(gone).unlink(missing_ok=True)
            LOG.info('Fire installer: %s saved (%s, sha256 %s…)', entry['partition'], entry['origin'], sha256[:12])
            return self.show(entry)

    @staticmethod
    def show(entry):
        """A saved image for the page. `way_back`: only Amazon's own, intact boot leads back to Fire OS."""
        return {**entry, 'way_back': entry.get('partition') == 'boot' and entry.get('origin') == 'fireos'}

    # --- the new boot ------------------------------------------------------------------------------------------------

    async def build(self, channel, sha256):
        """Build `boot` for the tablet the saved image `sha256` is from. {sha256, size, device, version, backup}."""
        saved = next((one for one in self.backups() if one['sha256'] == sha256 and one['partition'] == 'boot'), None)
        if saved is None:
            raise Refused('no such saved boot')
        profile = await self.usable(channel)
        ramdisk = await self.file(channel, profile['build']['boot']['ramdisk'])
        await self.file(channel, profile['erst']['file'])
        async with self.lock:
            def make():
                source = self._image(sha256)
                if not self.files.checked(source, saved['size'], sha256):
                    raise Refused('the saved boot does not match its sha256 any more')
                image = kachel_bootimg.build(source.read_bytes(), ramdisk.read_bytes())
                digest = hashlib.sha256(image).hexdigest()
                path = self.folder / 'build' / digest
                path.write_bytes(image)
                if not self.files.checked(path, len(image), digest):
                    raise Refused('the built boot does not read back from the disk')
                return {'path': path, 'size': len(image), 'sha256': digest}
            try:
                made = await asyncio.to_thread(make)
            except kachel_bootimg.BootError as error:
                raise Refused(f'boot cannot be built: {error}') from None
            self.built = {**made, 'device': saved['device'], 'version': profile['version'], 'backup': sha256, 'channel': channel}
            self._tidy()
        LOG.info('Fire installer: boot built for Kachel OS %s (sha256 %s…)', profile['version'], made['sha256'][:12])
        return {key: value for key, value in self.built.items() if key != 'path'}

    async def view(self, force=False):
        out = {'enabled': self.enabled(), 'tested': False, 'manager': core.APP_VERSION, 'min_battery': MIN_BATTERY,
               'channels': [], 'backups': []}
        if out['enabled']:
            async with self.lock:
                for name in CHANNELS:
                    found = await self.channel(name, force)
                    out['channels'].append({key: found[key] for key in ('channel', 'present', 'profile', 'problems')})
            out['backups'] = [self.show(one) for one in self.backups()]
        return out


def routes(app, folder=None, fire=None):
    fire = fire or Fire(folder or Path(os.environ.get('SCREEN_DATA', '/data')) / 'kachel_installer')

    def guarded(handler, switch=True):
        async def answer(request):
            try:
                if switch:
                    fire.need_enabled()
                return await handler(request)
            except Refused as error:
                LOG.warning('Fire installer: %s', error)
                return web.json_response({'error': str(error)}, status=409)
            except OSError as error:
                LOG.warning('Fire installer: %s', error)
                return web.json_response({'error': f'cannot keep the file: {error.strerror or type(error).__name__}'}, status=507)
        return answer

    async def body(request):
        try:
            data = await request.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise Refused('no JSON object')
        return data

    async def show(request):
        return web.json_response(await fire.view(request.query.get('refresh') == '1'))

    async def switch(request):
        fire.switch((await body(request)).get('on'))
        return web.json_response(await fire.view())

    async def serve(request):
        path = await fire.file(request.match_info['channel'], request.match_info['name'])
        return web.FileResponse(path, headers={'Cache-Control': 'no-store', 'Content-Type': _kind(request.match_info['name'])})

    async def begin(request):
        return web.json_response(await fire.begin(await body(request)))

    async def piece(request):
        offset = request.query.get('offset', '')
        if not re.fullmatch(r'[0-9]{1,9}', offset):
            raise Refused('offset missing')
        return web.json_response(await fire.piece(request.match_info['sha256'], int(offset), request.content))

    async def finish(request):
        return web.json_response(await fire.finish(request.match_info['sha256']))

    async def build(request):
        data = await body(request)
        return web.json_response(await fire.build(data.get('channel'), data.get('backup')))

    async def built(request):
        made = fire.built
        if made is None or made['sha256'] != request.match_info['sha256'] \
                or not await asyncio.to_thread(fire.files.checked, made['path'], made['size'], made['sha256']):
            raise Refused('no such built boot')
        return web.FileResponse(made['path'], headers={'Cache-Control': 'no-store', 'Content-Type': 'application/octet-stream'})

    base = '/api/kachel/installer-fire'
    app.router.add_get(base, guarded(show, switch=False))
    app.router.add_post(base + '/switch', guarded(switch, switch=False))
    app.router.add_get(base + '/{channel}/file/{name}', guarded(serve))
    app.router.add_post(base + '/backup', guarded(begin))
    app.router.add_put(base + '/backup/{sha256}', guarded(piece))
    app.router.add_post(base + '/backup/{sha256}/finish', guarded(finish))
    app.router.add_post(base + '/build', guarded(build))
    app.router.add_get(base + '/built/{sha256}', guarded(built))
    return fire


def _kind(name):
    return {'png': 'image/png', 'jpg': 'image/jpeg', 'webp': 'image/webp'}.get(name.rsplit('.', 1)[-1].lower(), 'application/octet-stream')
