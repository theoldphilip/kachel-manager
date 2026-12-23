"""Kachel Manager: the first install of Kachel OS from the browser (Spur K, plan of kachel-installer-tool, Philip 2026-11-27).

The device hangs by USB at the person's PC, the editor talks to it over WebUSB (Odin for Samsung, through
@lineageos-infra/libmjolnir), and this module gives it what it may use: the device's install profile and its files,
checked first. Format v1 (~/kachel-installer/STAND.md, "Formate v1 – FESTGELEGT"):

- `install-profile.json` with `install-profile.json.sig` (Base64 of the raw 64-byte Ed25519 signature over the file, byte
  for byte, then a newline), signed with the board's release key. The public keys are KEYS, here in the code, never from
  a download.
- The profile lies in the Home Assistant mirror (`/homeassistant/www/kachel/` in this app = HA `/config/www/kachel/`), in
  the channel folders like the manifest: CHANNELS. A file's `url` is relative to the profile's folder (an absolute URL is
  for public releases, later, the Fire).
- A double lock: what may be written is ALLOWED per board and never what NEVER names (any case, any part of a name), both
  here in the code; the profile can only make it smaller. No PIT is ever written and no lock command sent (the editor has
  neither in its code).

The editor reads the device's PIT and compares it with `match` (the trial), and since stage 2 (W4, 2026-12-02) writes the
files the profile names through web/src/kachel/odin-write.ts, only in the code's order and lists. This module writes to no
device itself: it hands out files only after their size and sha256 matched, and the editor checks them once more.

The Fire (board fire8, protocol fastboot) has the same format and the same `check`; its public releases, its saved `boot`
and its page are kachel_installer_fire.py's. A Fire profile in the mirror is refused here.

Routes: GET /api/kachel/installer (both channels: the profile as checked, or what is wrong), GET
/api/kachel/installer/{channel}/file/{name} (a file of the profile, after its size and sha256 matched).
"""
import base64
import hashlib
import json
import logging
import os
import re
from pathlib import Path
from urllib.parse import urljoin

from aiohttp import web

import core
import kachel_bootimg

LOG = logging.getLogger('screen_manager')

FORMAT = 'kachel-install-profile'
FORMAT_VERSION = 1
PROFILE = 'install-profile.json'
# The channel folders in the mirror, as the manifest's (STAND.md B).
CHANNELS = {'stable': ('latest', 'download'), 'dev': ('download', 'dev')}
# The release keys per board: Base64 of the 32 raw bytes of the Ed25519 public key (STAND.md A.3).
KEYS = {
    'gta3xl': 'cRXQxPrwY4uSwH8FcEKUz2ZKFfXGqmdNxVyeB5XbVpY=',   # Wohnzimmer release key (wohnzimmer-firmware, 2026-11-27)
    # Fire release key: kachel-fire, branch app, echod/internal/update/board_fire8.go:19 (fire8ReleaseKey).
    'fire8': 'D957Wr+EncEZM9v9ALbz6ZOJV2dCMreIpfctDdQiWUY=',
}
# What may ever be written, per board (STAND.md E). The profile's `write` must stay inside.
ALLOWED = {'gta3xl': ('BOOT', 'VBMETA', 'CACHE'), 'fire8': ('boot', 'cache'), 'a12s': ('boot', 'cache')}
# Never on any device, as any part of a partition's name, any case (STAND.md E).
NEVER = ('bootloader', 'param', 'efs', 'persistent', 'steady', 'rpmb', 'preloader', 'lk', 'tee', 'nvcfg', 'boot_para',
         'kb', 'dkb', 'metadata', 'misc', 'recovery')
# How each board is written: Odin (web/src/kachel/odin-write.ts) or fastboot (web/src/kachel/fastboot.ts).
PROTOCOLS = {'gta3xl': 'odin', 'fire8': 'fastboot'}
# Boards whose files come from public releases: the only addresses a file of their profile may have (GitHub's own
# redirects are followed to kachel_light.HOSTS only). Every other board's files lie in the mirror.
RELEASES = {'fire8': 'https://github.com/theoldphilip/kachel-fire-releases/releases/'}
# What a fastboot board must be, here in the code: a profile that says anything else is refused. The editor has the same
# values (web/src/kachel/fastboot.ts FIRE) and reads them again from the tablet right before it writes.
FASTBOOT = {'fire8': {
    'usb': [('1949', '0650')], 'getvar': {'product': 'raspite', 'unlocked': 'yes'}, 'getvar_present': ['kaeru-version'],
    'partition_size': {'boot': kachel_bootimg.PARTITION_SIZE, 'cache': 0x21c00000}, 'write': ['cache', 'boot'],
    'max_download': 0x8000000}}
# The file name format v1 gives the `boot` built in this app (section F), and what it is built from and how.
BUILT = 'boot.built'
PREPARE = ['check_model', 'battery', 'backup']
# build.boot: format v1's own fields must be there, the optional ones of kachel-fire's mkinstall may be; each with exactly
# this value, because it is what kachel_bootimg.build makes. Any other field is refused.
BUILD = {'kernel_from': 'backup:boot', 'header_version': 3}
BUILD_MORE = {'ramdisk_format': 'gzip', 'cmdline': kachel_bootimg.CMDLINE, 'os_version': '0x%08x' % kachel_bootimg.OS_VERSION}
AVB = {'key': 'ephemeral-rsa2048', 'rollback_index': kachel_bootimg.ROLLBACK_INDEX, 'partition_size': kachel_bootimg.PARTITION_SIZE}
AVB_MORE = {'partition_name': 'boot', 'algorithm': 'SHA256_RSA2048', 'props': dict(kachel_bootimg.PROPS)}
ERST_HEADER = 4096
_SHA = re.compile(r'^[0-9a-f]{64}$')
_HEX4 = re.compile(r'^[0-9a-fA-F]{4}$')
_NAME = re.compile(r'^[A-Za-z0-9_.-]{1,64}$')


def mirror(config=None):
    """The Home Assistant mirror of the releases: <HA configuration>/www/kachel."""
    return Path(config or os.environ.get('HA_CONFIG', '/homeassistant')) / 'www' / 'kachel'


def never_hit(partition):
    """Whether a partition's name holds a word of NEVER (any case)."""
    name = str(partition or '').lower()
    return any(word in name for word in NEVER)


def verify(data, signature_text, key_b64):
    """Whether `signature_text` (Base64 of a raw Ed25519 signature, with whitespace around it) signs `data` with the key."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        signature = base64.b64decode(str(signature_text).strip(), validate=True)
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(key_b64, validate=True))
        key.verify(signature, data)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def _version(text):
    parts = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)', str(text or ''))
    return tuple(int(part) for part in parts.groups()) if parts else None


def _text(value):
    return isinstance(value, str) and value.strip() or (isinstance(value, dict) and any(
        isinstance(value.get(lang), str) and value[lang].strip() for lang in ('de', 'en')))


def _steps(value, need_text=True):
    return isinstance(value, list) and all(isinstance(step, dict) and (_text(step.get('text')) or not need_text)
                                           and (step.get('image') is None or isinstance(step.get('image'), str)) for step in value)


def check(profile, mine=None):
    """What is wrong with a profile, as a list of short English reasons (empty: it may be used). `mine`: this app's
    version for `min_manager`. Checked here as well as in the editor: the lists in the code win over the profile."""
    wrong = []
    if not isinstance(profile, dict):
        return ['not a JSON object']
    if profile.get('format') != FORMAT:
        wrong.append('format is not kachel-install-profile')
    if profile.get('format_version') != FORMAT_VERSION:
        wrong.append('update the Kachel Manager: format_version %r' % profile.get('format_version'))
    need = profile.get('min_manager')
    if need is not None and (_version(need) is None or (_version(mine) or (0, 0, 0)) < _version(need)):
        wrong.append('update the Kachel Manager: needs %s' % need)
    board = profile.get('board')
    if board not in KEYS or board not in ALLOWED:
        wrong.append('unknown board %r' % board)
    if profile.get('protocol') != PROTOCOLS.get(board):
        wrong.append('protocol %r not supported for %s' % (profile.get('protocol'), board))
    if not _text(profile.get('name')) or not isinstance(profile.get('version'), str):
        wrong.append('name or version missing')
    usb = profile.get('usb')
    if not isinstance(usb, list) or not usb or not all(isinstance(u, dict) and _HEX4.match(str(u.get('vid', '')))
                                                       and _HEX4.match(str(u.get('pid', ''))) for u in usb):
        wrong.append('usb filter invalid')
    odin = (profile.get('match') or {}).get('odin') if isinstance(profile.get('match'), dict) else None
    if profile.get('protocol') == 'odin':
        if not (isinstance(odin, dict) and isinstance(odin.get('pit_entries'), int) and isinstance(odin.get('block_size'), int)
                and odin['block_size'] > 0 and isinstance(odin.get('partitions'), dict) and odin['partitions']
                and all(isinstance(k, str) and isinstance(v, int) and v > 0 for k, v in odin['partitions'].items())):
            wrong.append('match.odin invalid')
    if not isinstance(profile.get('confirm'), list) or not all(isinstance(c, dict) and isinstance(c.get('id'), str)
                                                              and _text(c.get('text')) for c in profile['confirm']):
        wrong.append('confirm invalid')
    if not _steps(profile.get('mode_entry')) or not profile.get('mode_entry'):
        wrong.append('mode_entry invalid')
    if profile.get('leave_mode') is not None and not _steps(profile.get('leave_mode')):
        wrong.append('leave_mode invalid')
    files = profile.get('files')
    if not isinstance(files, dict) or not files:
        wrong.append('files missing')
        files = {}
    for name, entry in files.items():
        if not _NAME.match(str(name)) or not isinstance(entry, dict) or not file_url_ok(board, entry.get('url')) \
                or not _SHA.match(str(entry.get('sha256', ''))) or not isinstance(entry.get('size'), int) \
                or isinstance(entry.get('size'), bool) or entry['size'] <= 0:
            wrong.append('file %s invalid (url, sha256 and a real size)' % name)
    for step in (profile.get('mode_entry') or []) + (profile.get('leave_mode') or []):
        if isinstance(step, dict) and step.get('image') and step['image'] not in files:
            wrong.append('image %s not in files' % step['image'])
    write = profile.get('write')
    if not isinstance(write, list) or not write:
        wrong.append('write missing')
        write = []
    allowed = ALLOWED.get(board, ())
    never = profile['never'] if isinstance(profile.get('never'), list) else []
    for item in write:
        if not isinstance(item, dict):
            wrong.append('write entry invalid')
            continue
        part, file, most = item.get('partition'), item.get('file'), item.get('max_size')
        if part not in allowed:
            wrong.append('partition %r not allowed for %s' % (part, board))
        if never_hit(part) or part in never:
            wrong.append('partition %r is never written' % part)
        if file == BUILT and PROTOCOLS.get(board) == 'fastboot' and part == 'boot':
            continue   # built in this app: _check_fastboot
        if file not in files:
            wrong.append('file %r of %r not in files' % (file, part))
        elif not isinstance(most, int) or most <= 0 or (isinstance(files[file].get('size'), int) and files[file]['size'] > most):
            wrong.append('%s larger than max_size of %s' % (file, part))
    if not isinstance(profile.get('never'), list):
        wrong.append('never missing')
    erst = profile.get('erst')
    if not (isinstance(erst, dict) and erst.get('header') == 'KACHEL-ERST' and erst.get('header_version') == 1
            and erst.get('file') in files and isinstance(erst.get('max_payload'), int)):
        wrong.append('erst invalid')
    after = profile.get('after')
    if not (isinstance(after, dict) and isinstance(after.get('reboot'), bool) and _text(after.get('text'))):
        wrong.append('after invalid')
    if board in FASTBOOT:
        wrong.extend(_check_fastboot(profile, FASTBOOT[board], files, write))
    return wrong


def _hex(value):
    """A size as fastboot says it: hex, with or without 0x (kaeru: `21c00000`, format v1: `0x21c00000`)."""
    return int(value, 16) if isinstance(value, str) and re.fullmatch(r'(0[xX])?[0-9a-fA-F]{1,16}', value) else None


def _dict(value):
    return value if isinstance(value, dict) else {}


def _check_fastboot(profile, rule, files, write):
    """What is wrong with a fastboot profile (format v1, D and F) against the board's `rule` in the code. Exactly the
    code's values, not only no worse ones: a profile for something else is not for this tablet."""
    wrong = []
    usb = [(str(u.get('vid')).lower(), str(u.get('pid')).lower()) for u in profile.get('usb') or [] if isinstance(u, dict)] \
        if isinstance(profile.get('usb'), list) else []
    if usb != rule['usb']:
        wrong.append('usb is not the one of this board')
    match = _dict(_dict(profile.get('match')).get('fastboot'))
    if match.get('getvar') != rule['getvar'] or match.get('getvar_present') != rule['getvar_present'] \
            or {k: _hex(v) for k, v in _dict(match.get('partition_size')).items()} != rule['partition_size']:
        wrong.append('match.fastboot is not the one of this board')
    entries = [item for item in write if isinstance(item, dict)]
    if [item.get('partition') for item in entries] != rule['write']:
        wrong.append('write must be %s in this order' % ', '.join(rule['write']))
    for item in entries:
        room = rule['partition_size'].get(item.get('partition'))
        most = item.get('max_size')
        if room and not (isinstance(most, int) and not isinstance(most, bool) and 0 < most <= room):
            wrong.append('max_size of %s larger than the partition' % item.get('partition'))
        if item.get('partition') == 'boot' and (item.get('file') != BUILT or most != room):
            wrong.append('boot must be %s, the whole partition' % BUILT)
    for name, entry in files.items():
        if isinstance(entry, dict) and isinstance(entry.get('size'), int) and entry['size'] > rule['max_download']:
            wrong.append('file %s larger than one fastboot download (%d bytes)' % (name, rule['max_download']))
    erst = _dict(profile.get('erst'))
    cache = next((item.get('file') for item in entries if item.get('partition') == 'cache'), None)
    if erst.get('file') != cache or not isinstance(erst.get('max_payload'), int) \
            or erst['max_payload'] > rule['partition_size']['cache'] - ERST_HEADER:
        wrong.append('erst does not fit cache')
    prepare = _dict(profile.get('prepare'))
    usb = prepare.get('usb')
    if prepare.get('protocol') != 'adb' or prepare.get('steps') != PREPARE or not isinstance(usb, list) or not usb \
            or not all(isinstance(u, dict) and _HEX4.match(str(u.get('vid', ''))) and _HEX4.match(str(u.get('pid', ''))) for u in usb):
        wrong.append('prepare invalid (adb: %s)' % ', '.join(PREPARE))
    build = _dict(profile.get('build'))
    boot = _dict(build.get('boot'))
    bad = [name for name in build if name != 'boot']
    bad += _not_exactly({k: v for k, v in boot.items() if k not in ('ramdisk', 'avb')}, BUILD, BUILD_MORE)
    bad += ['avb.' + name for name in _not_exactly(_dict(boot.get('avb')), AVB, AVB_MORE)]
    if not isinstance(boot.get('ramdisk'), str) or boot['ramdisk'] not in files or boot['ramdisk'] == cache:
        bad.append('ramdisk')
    if bad:
        wrong.append('build.boot: missing, unknown or not the value in the code: %s' % ', '.join(map(str, bad)))
    return wrong


def _not_exactly(found, must, may):
    """The names in `found` that are missing (of `must`), unknown, or have another value than `must` and `may` give them."""
    known = {**must, **may}
    return [name for name in must if name not in found] + [
        name for name, value in found.items()
        if name not in known or type(value) is not type(known[name]) or value != known[name]]


def load(channel, folder=None, mine=None):
    """{channel, profile, problems, present}: the channel's profile from the mirror, its signature checked with the key of
    the board it names, then `check`. A profile with problems is shown with them and never used."""
    folder = folder or mirror()
    place = folder.joinpath(*CHANNELS[channel])
    path = place / PROFILE
    out = {'channel': channel, 'present': path.is_file(), 'profile': None, 'problems': []}
    if not out['present']:
        return out
    try:
        data = path.read_bytes()
        signature = (place / (PROFILE + '.sig')).read_text(encoding='ascii')
        profile = json.loads(data.decode('utf8'))
    except (OSError, ValueError) as error:
        out['problems'] = ['profile or signature unreadable (%s)' % type(error).__name__]
        return out
    board = profile.get('board') if isinstance(profile, dict) else None
    if board not in KEYS:
        out['problems'] = ['unknown board %r' % board]
        return out
    if board in RELEASES:
        out['problems'] = ['%s is installed from its public releases, not from the mirror' % board]
        return out
    if not verify(data, signature, KEYS[board]):
        out['problems'] = ['signature does not match the %s key' % board]
        return out
    out['profile'] = profile
    out['problems'] = check(profile, mine)
    return out


def relative_url(url):
    """Whether `url` is a clean relative link (format v1, clarification 27.11.): `..` is allowed, but no leading `/`, no
    `\\`, NUL or `%` (never decoded), no empty or `.` parts and no scheme. Absolute https URLs come later, with the Fire."""
    if not isinstance(url, str) or not url or url.startswith('/') or re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', url):
        return False
    if any(bad in url for bad in ('\\', '\0', '%')):
        return False
    return all(part not in ('', '.') for part in url.split('/'))


def release_url(board, folder, url):
    """The address of a file of a public release: `url` resolved against the profile's `folder` (or absolute), or None
    when it is not below the board's own releases (RELEASES)."""
    base = RELEASES.get(board)
    if base is None or not isinstance(url, str) or any(bad in url for bad in ('\\', '%', '?', '#')) \
            or any(ord(c) <= 32 or ord(c) > 126 for c in url):
        return None
    if not relative_url(url) and not url.startswith(base):
        return None
    full = urljoin(folder, url)
    rest = full[len(base):]
    if not full.startswith(base) or not re.fullmatch(r'(latest/download|download/[A-Za-z0-9_.-]+)/[A-Za-z0-9_.-]+', rest) \
            or any(part in ('.', '..') for part in rest.split('/')):
        return None
    return full


def file_url_ok(board, url):
    """Whether a file's `url` may be used: relative in the mirror, or below the board's public releases."""
    if board in RELEASES:
        return release_url(board, RELEASES[board] + 'download/dev/', url) is not None
    return relative_url(url)


def file_path(channel, profile, name, folder=None):
    """Where a profile's file lies in the mirror: its `url` resolved like a relative link against the profile's folder
    (`..` allowed), symlinks followed, never outside the mirror. None for anything `relative_url` refuses or a path that
    leaves the mirror."""
    folder = (folder or mirror()).resolve()
    entry = (profile.get('files') or {}).get(name)
    url = entry.get('url') if isinstance(entry, dict) else None
    if not relative_url(url):
        return None
    path = (folder.joinpath(*CHANNELS[channel]) / url).resolve()
    return path if folder in path.parents else None


class Files:
    """A file is handed out only once its size and sha256 match the profile; the result is kept per (path, size, mtime)."""

    def __init__(self):
        self.good = {}

    def checked(self, path, size, sha256):
        try:
            stat = path.stat()
        except OSError:
            return False
        key = (str(path), stat.st_size, stat.st_mtime_ns, sha256)
        if key in self.good:
            return True
        if stat.st_size != size:
            return False
        digest = hashlib.sha256()
        with path.open('rb') as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b''):
                digest.update(chunk)
        if digest.hexdigest() != sha256:
            return False
        self.good[key] = True
        return True


def view(folder=None):
    """Both channels, for the editor's page; the rules from the code beside them, so it shows the same lists."""
    mine = core.APP_VERSION
    return {'channels': [load(channel, folder, mine) for channel in CHANNELS], 'manager': mine,
            'allowed': {board: list(names) for board, names in ALLOWED.items()}, 'never': list(NEVER)}


def routes(app, folder=None):
    files = Files()

    async def show(request):
        return web.json_response(view(folder))

    async def serve(request):
        channel, name = request.match_info['channel'], request.match_info['name']
        if channel not in CHANNELS:
            raise web.HTTPNotFound()
        loaded = load(channel, folder, core.APP_VERSION)
        profile = loaded['profile']
        if profile is None or loaded['problems']:
            raise web.HTTPConflict(text='profile not usable')
        entry = (profile.get('files') or {}).get(name)
        path = file_path(channel, profile, name, folder)
        if not entry or path is None or not files.checked(path, entry['size'], entry['sha256']):
            LOG.warning('Installer: %s of the %s profile does not match its size or sha256', name, channel)
            raise web.HTTPConflict(text='file does not match the profile')
        return web.FileResponse(path, headers={'Cache-Control': 'no-store'})

    app.router.add_get('/api/kachel/installer', show)
    app.router.add_get('/api/kachel/installer/{channel}/file/{name}', serve)
