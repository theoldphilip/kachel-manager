"""Stand-ins for the Fire's installer tests (test_kachel_bootimg.py, test_kachel_installer_fire.py): a small kernel, cpio
archives, whole boot images as Amazon's, Kachel's or a rooting tool's, cache.img and a signed install profile. No byte of
Amazon's is in here."""
import base64
import gzip
import hashlib
import struct
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager/app'))
import kachel_bootimg as bi  # noqa: E402

KERNEL = gzip.compress(b'\0' * 0x38 + b'ARMd' + b'Linux version 5.4.86 (test)' + bytes(range(256)) * 40, mtime=0)
# The tests' kernel counts as known, beside the real one.
KNOWN = mock.patch.dict(bi.KERNELS, {hashlib.sha256(KERNEL).hexdigest(): 'test'})
AMAZON_PROPS = (('com.android.build.boot.fingerprint', 'Amazon/raspite/raspite:11/RS8338/1:user/amz-p,release-keys'),)


def cpio(names):
    out = b''
    for name in list(names) + ['TRAILER!!!']:
        content = b'' if name == 'TRAILER!!!' else b'content of ' + name.encode()
        fields = [0, 0o100755, 0, 0, 1, 0, len(content), 0, 0, 0, 0, len(name) + 1, 0]
        out += b'070701' + b''.join(b'%08x' % f for f in fields) + name.encode() + b'\0'
        out += b'\0' * (-len(out) % 4) + content
        out += b'\0' * (-len(out) % 4)
    return out


RAMDISK = gzip.compress(cpio(['init', 'kachel', 'kachel/start.sh', 'kachel/bin/kachel-dm']), mtime=0)
AMAZON_RAMDISK = gzip.compress(cpio(['avb', 'debug_ramdisk', 'init', 'proc', 'sys']), mtime=0)


def boot(ramdisk=AMAZON_RAMDISK, props=AMAZON_PROPS, kernel=KERNEL, rollback=10):
    """A whole boot partition: header v3, kernel, ramdisk, signed AVB footer."""
    head = bi._HEADER.pack(b'ANDROID!', len(kernel), len(ramdisk), 0x16000199, 1580, b'', 3, b'')
    image = b''.join(p.ljust(bi._round(len(p), 4096), b'\0') for p in (head, kernel, ramdisk))
    with mock.patch.object(bi, 'PROPS', props):
        vbmeta = bi._vbmeta(image, rollback)
    return (image + vbmeta).ljust(bi.PARTITION_SIZE - 64, b'\0') + bi._FOOTER.pack(b'AVBf', 1, 0, len(image), len(image), len(vbmeta))


def cache(key, version='1.2.3', board='fire8', payload=None, kind=b'erofs'):
    """cache.img: the KACHEL-ERST header of format v1 (G), signed with `key`, and an EROFS-looking payload."""
    payload = payload if payload is not None else b'\0' * 1024 + b'\xe2\xe1\xf5\xe0' + b'system' * 1000
    head = b'KACHEL-ERST'.ljust(16, b'\0') + struct.pack('<IIQ', 1, 4096, len(payload)) + hashlib.sha256(payload).digest()
    head += board.encode().ljust(32, b'\0') + version.encode().ljust(32, b'\0') + kind.ljust(16, b'\0')
    head = head.ljust(256, b'\0')
    return (head + key.sign(head)).ljust(4096, b'\0') + payload + b'\0' * (-len(payload) % 4096)


def entry(data, url):
    return {'url': url, 'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)}


def profile(cache_img, ramdisk=RAMDISK, version='1.2.3'):
    """The Fire's install profile as format v1 describes it (C, D and F)."""
    at = f'../../download/v{version}/'
    return {
        'format': 'kachel-install-profile', 'format_version': 1, 'board': 'fire8', 'name': 'Fire HD 8 Plus', 'version': version,
        'protocol': 'fastboot', 'usb': [{'vid': '1949', 'pid': '0650'}],
        'match': {'fastboot': {'getvar': {'product': 'raspite', 'unlocked': 'yes'}, 'getvar_present': ['kaeru-version'],
                               'partition_size': {'boot': '0x2000000', 'cache': '0x21c00000'}}},
        'confirm': [{'id': 'wipe', 'text': 'Fire OS ist danach weg.'}], 'mode_entry': [{'text': 'Lauter halten.'}],
        'leave_mode': [{'text': 'Ein/Aus 15 Sekunden halten.'}],
        'files': {'cache.img': entry(cache_img, at + 'cache.img'), 'kachel-ramdisk.cpio': entry(ramdisk, at + 'kachel-ramdisk.cpio')},
        'write': [{'partition': 'cache', 'file': 'cache.img', 'max_size': 566231040},
                  {'partition': 'boot', 'file': 'boot.built', 'max_size': 33554432}],
        'never': ['preloader', 'lk', 'vbmeta', 'super', 'recovery', 'userdata'],
        'erst': {'header': 'KACHEL-ERST', 'header_version': 1, 'file': 'cache.img', 'max_payload': 566226944},
        'after': {'reboot': True, 'first_boot_minutes': 5, 'text': 'Das Tablet richtet sich ein.'},
        'prepare': {'protocol': 'adb', 'usb': [{'vid': '18d1', 'pid': 'd001'}], 'steps': ['check_model', 'battery', 'backup']},
        'build': {'boot': {'kernel_from': 'backup:boot', 'ramdisk': 'kachel-ramdisk.cpio', 'header_version': 3,
                           'avb': {'key': 'ephemeral-rsa2048', 'rollback_index': 10, 'partition_size': 33554432}}},
    }


def raw_public(key):
    from cryptography.hazmat.primitives import serialization
    return base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
