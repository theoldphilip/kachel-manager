"""Kachel Manager: the Fire's `boot` image, read and built here (K3 of PLAN-installer-fire-echo.md, format v1 section F).

Kachel OS on the Fire HD 8 Plus (raspite, board fire8) starts with Amazon's kernel and Kachel's own ramdisk. Amazon's
kernel is in no release: it comes from the tablet's own `boot`, read over TWRP and kept in this app. `build` puts that
kernel and the release's ramdisk into a new image (Android boot header v3) and signs it the way the bootloader wants to
see it: an AVB hash footer, SHA256_RSA2048, with a key made for this one build and thrown away. The tablet's vbmeta does
not check who signed (flags 2, from the unlock); the footer only has to fit the image. The rollback index is always
ROLLBACK_INDEX and never higher: a higher one could move the tablet's anti-rollback counter for good.

`verify` reads a finished image back from its bytes and compares every part with what went in. `origin` says what a saved
`boot` is: only an intact image with Amazon's own fingerprint and without Kachel's files is a way back to Fire OS.

The command line and OS version are those of the image that runs on the tablet (kachel-fire m3/bauen-boot.sh; the profile's
`build.boot` names the same), not of the saved `boot`: Amazon's has an empty command line, and Kachel's Android init needs a
permissive one. The ramdisk goes in as it is in the release (gzip). Only a kernel Kachel has run with (KERNELS) is built from.

The layouts follow AOSP's mkbootimg (boot header v3) and avbtool (footer, vbmeta, descriptors); the code is our own.
"""
import hashlib
import os
import struct
import zlib

PAGE = 4096
PARTITION_SIZE = 33554432
ROLLBACK_INDEX = 10
CMDLINE = 'bootopt=64S3,32N2,64N2 androidboot.selinux=permissive enforcing=0 printk.devkmsg=on buildvariant=eng'
OS_VERSION = 0x2004063c
PROPS = (('com.android.build.boot.fingerprint', 'kachel/fire/raspite:16.1.0/kachel:eng/kachel-keys'),
         ('com.android.build.boot.os_version', '16.1.0'),
         ('com.android.build.boot.security_patch', '2099-12-31'))
# The bootloader's limits as found on the tablet (m3/bauen-boot.sh, m2/bauen.sh): image without footer, packed ramdisk.
MAX_IMAGE = 32000000
MAX_RAMDISK = 26214400
MAX_UNPACKED = 128 << 20
# Amazon's kernels Kachel OS is known to run with: sha256 of the kernel as it lies in `boot`, and where it is from. Kachel
# loads the tablet's own drivers, so another kernel is not a guess to make here.
KERNELS = {'ddbf19056ec48bc79c14606c423ed7d01b04eaeba4922d0e13c6fdacf5242c2a': 'Fire OS 8.3.3.8'}
AMAZON = 'Amazon/raspite/'

_HEADER = struct.Struct('<8s4I16sI1536s')
_FOOTER = struct.Struct('!4s2L3Q28x')
_VBMETA = struct.Struct('!4s2L2QL11Q2L47sx80x')
_HASH = struct.Struct('!QQQ32s4L60s')
_PROP = struct.Struct('!4Q')
SHA256_RSA2048 = 1
# DigestInfo and lengths of SHA256_RSA2048 (avbtool): 32 bytes hash, 256 bytes signature, 8 + 2 * 256 bytes key.
KEY_SIZE = 520


class BootError(ValueError):
    """An image that must not be used, or could not be built; the text says why."""


def _round(size, to):
    return (size + to - 1) // to * to


# --- reading ---------------------------------------------------------------------------------------------------------

def parse(data):
    """{kernel, ramdisk, os_version, cmdline, size} of a boot image with header v3; size: up to the ramdisk's padding."""
    if len(data) < PAGE or data[:8] != b'ANDROID!':
        raise BootError('no Android boot image')
    _, kernel_size, ramdisk_size, os_version, header_size, _, version, cmdline = _HEADER.unpack_from(data)
    if version != 3 or header_size != _HEADER.size:
        raise BootError(f'boot header version {version}, expected 3')
    start = PAGE + _round(kernel_size, PAGE)
    end = start + _round(ramdisk_size, PAGE)
    if not kernel_size or not ramdisk_size or end > len(data):
        raise BootError('kernel or ramdisk missing or cut short')
    return {'kernel': bytes(data[PAGE:PAGE + kernel_size]), 'ramdisk': bytes(data[start:start + ramdisk_size]),
            'os_version': os_version, 'cmdline': cmdline.rstrip(b'\0').decode('ascii', 'replace'), 'size': end}


def unpack(data, what):
    """A whole gzip stream unpacked, at most MAX_UNPACKED bytes; nothing may follow it."""
    stream = zlib.decompressobj(31)
    try:
        out = stream.decompress(data, MAX_UNPACKED)
    except zlib.error:
        raise BootError(f'{what} is damaged (gzip)') from None
    if not stream.eof or stream.unused_data.strip(b'\0'):
        raise BootError(f'{what} is cut short, too big or followed by something else (gzip)')
    return out


def cpio_names(data):
    """The names in a cpio archive (newc), as the kernel would read them."""
    names, at = [], 0
    while True:
        if data[at:at + 6] != b'070701' or at + 110 > len(data):
            raise BootError('ramdisk is no intact cpio archive')
        try:
            size, name_size = int(data[at + 54:at + 62], 16), int(data[at + 94:at + 102], 16)
        except ValueError:
            raise BootError('ramdisk is no intact cpio archive') from None
        name = data[at + 110:at + 110 + name_size].rstrip(b'\0').decode('utf-8', 'replace')
        if name == 'TRAILER!!!':
            return names
        names.append(name[2:] if name.startswith('./') else name.lstrip('/'))
        at = _round(_round(at + 110 + name_size, 4) + size, 4)


def check_kernel(kernel):
    """Refuse what is no whole arm64 Linux kernel (Amazon's is an Image packed with gzip)."""
    image = unpack(kernel, 'kernel') if kernel[:2] == b'\x1f\x8b' else kernel
    if image[0x38:0x3c] != b'ARMd' or b'Linux version ' not in image:
        raise BootError('no arm64 Linux kernel in the image')


def _public_key(n):
    """A public key as AVB writes it: bits, -1/n mod 2^32, n, 2^4096 mod n."""
    return struct.pack('!II', 2048, (1 << 32) - pow(n, -1, 1 << 32)) + n.to_bytes(256, 'big') \
        + pow(2, 4096, n).to_bytes(256, 'big')


def footer(data):
    """The AVB hash footer of a boot image, checked against the image: its hash, its own hash and its signature with the
    key it carries. {size, rollback_index, props}. BootError for none or one that does not fit."""
    if len(data) != PARTITION_SIZE:
        raise BootError(f'{len(data)} bytes, the boot partition has {PARTITION_SIZE}')
    magic, major, _, size, at, length = _FOOTER.unpack_from(data, len(data) - _FOOTER.size)
    if magic != b'AVBf' or major != 1:
        raise BootError('no AVB footer')
    if size > at or at + length > len(data) - _FOOTER.size or length < _VBMETA.size:
        raise BootError('AVB footer is damaged')
    vbmeta = data[at:at + length]
    (magic, _, _, auth, aux, algorithm, hash_at, hash_size, sig_at, sig_size, key_at, key_size, _, _, desc_at, desc_size,
     rollback, _, _, _) = _VBMETA.unpack_from(vbmeta)
    if magic != b'AVB0' or algorithm != SHA256_RSA2048 or _VBMETA.size + auth + aux != length or key_size != KEY_SIZE \
            or key_at + key_size > aux or desc_at + desc_size > aux or hash_at + hash_size > auth or sig_at + sig_size > auth:
        raise BootError('AVB vbmeta is damaged or of another kind')
    authentication = vbmeta[_VBMETA.size:_VBMETA.size + auth]
    auxiliary = vbmeta[_VBMETA.size + auth:]
    signed = vbmeta[:_VBMETA.size] + auxiliary
    if hashlib.sha256(signed).digest() != authentication[hash_at:hash_at + hash_size]:
        raise BootError('AVB vbmeta does not match its hash')
    key = auxiliary[key_at:key_at + key_size]
    _check_signature(key, authentication[sig_at:sig_at + sig_size], signed)
    props, hashed = {}, False
    position, end = desc_at, desc_at + desc_size
    while position < end:
        if position + 16 > end:
            raise BootError('AVB descriptors are damaged')
        tag, following = struct.unpack_from('!QQ', auxiliary, position)
        if following % 8 or position + 16 + following > end:
            raise BootError('AVB descriptors are damaged')
        one = auxiliary[position:position + 16 + following]
        if tag == 0 and len(one) >= _PROP.size:
            _, _, name_size, value_size = _PROP.unpack_from(one)
            name = one[_PROP.size:_PROP.size + name_size]
            value = one[_PROP.size + name_size + 1:_PROP.size + name_size + 1 + value_size]
            props[name.decode('utf-8', 'replace')] = value.decode('utf-8', 'replace')
        elif tag == 2 and len(one) >= _HASH.size:
            _, _, image_size, kind, name_size, salt_size, digest_size, _, _ = _HASH.unpack_from(one)
            rest = one[_HASH.size:]
            name, salt = rest[:name_size], rest[name_size:name_size + salt_size]
            digest = rest[name_size + salt_size:name_size + salt_size + digest_size]
            if hashed or name != b'boot' or kind.rstrip(b'\0') != b'sha256' or image_size != size:
                raise BootError('AVB hash descriptor is not the one of boot')
            if hashlib.sha256(salt + data[:image_size]).digest() != digest:
                raise BootError('the image does not match its AVB hash (changed or damaged)')
            hashed = True
        position += 16 + following
    if not hashed:
        raise BootError('no AVB hash of the image')
    return {'size': size, 'rollback_index': rollback, 'props': props}


def _check_signature(key, signature, signed):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    n = int.from_bytes(key[8:264], 'big')
    try:
        if _public_key(n) != key:
            raise BootError('AVB key is damaged')
        rsa.RSAPublicNumbers(65537, n).public_key().verify(signature, signed, padding.PKCS1v15(), hashes.SHA256())
    except (InvalidSignature, ValueError) as error:
        raise error if isinstance(error, BootError) else BootError('AVB signature does not fit') from None


def origin(data):
    """What a saved `boot` is: 'kachel' (Kachel's ramdisk or fingerprint: its kernel is Amazon's, but it is no way back),
    'fireos' (intact, Amazon's fingerprint, none of Kachel's or a rooting tool's files) or 'unknown'. BootError when the
    image is not intact, so nothing may be built from it. Also gives what the page shows: {origin, fingerprint, ...}."""
    image = parse(data)
    check_kernel(image['kernel'])
    signed = footer(data)
    if signed['size'] != image['size']:
        raise BootError('the AVB footer covers another size than the image has')
    fingerprint = signed['props'].get('com.android.build.boot.fingerprint', '')
    try:
        names = cpio_names(unpack(image['ramdisk'], 'ramdisk'))
    except BootError:
        names = None   # packed in a way we do not read: never taken for an original
    if fingerprint.startswith('kachel/') or (names and any(n == 'kachel' or n.startswith('kachel/') for n in names)):
        kind = 'kachel'
    elif names and fingerprint.startswith(AMAZON) and 'init' in names \
            and not any(n.startswith(('.backup', 'overlay.d', 'twres')) for n in names):
        kind = 'fireos'
    else:
        kind = 'unknown'
    kernel = hashlib.sha256(image['kernel']).hexdigest()
    return {'origin': kind, 'fingerprint': fingerprint[:200], 'kernel_sha256': kernel, 'kernel_known': kernel in KERNELS}


# --- building --------------------------------------------------------------------------------------------------------

def check_ramdisk(data):
    """The release's ramdisk goes into the image unchanged. It must be gzip, small enough and Kachel's: an init and
    /kachel/start.sh."""
    names = cpio_names(unpack(data, 'ramdisk'))
    if 'init' not in names or 'kachel/start.sh' not in names:
        raise BootError('the ramdisk of the release is not the one of Kachel OS')
    if len(data) > MAX_RAMDISK:
        raise BootError(f'the ramdisk is too big for the bootloader ({len(data)} bytes)')


def _descriptor(head, body):
    return head + body + b'\0' * (-(len(head) + len(body)) % 8)


def _vbmeta(image, rollback_index):
    """The signed vbmeta of the image, with an RSA-2048 key that exists only inside this call."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    salt = os.urandom(32)
    digest = hashlib.sha256(salt + image).digest()
    body = b'boot' + salt + digest
    descriptors = _descriptor(_HASH.pack(2, _round(_HASH.size - 16 + len(body), 8), len(image), b'sha256', 4, 32, 32, 0, b''), body)
    for name, value in PROPS:
        body = name.encode() + b'\0' + value.encode() + b'\0'
        descriptors += _descriptor(_PROP.pack(0, _round(_PROP.size - 16 + len(body), 8), len(name), len(value)), body)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    auxiliary = descriptors + _public_key(key.public_key().public_numbers().n)
    auxiliary += b'\0' * (-len(auxiliary) % 64)
    header = _VBMETA.pack(b'AVB0', 1, 0, 320, len(auxiliary), SHA256_RSA2048, 0, 32, 32, 256, len(descriptors), KEY_SIZE,
                          len(descriptors) + KEY_SIZE, 0, 0, len(descriptors), rollback_index, 0, 0, b'kachel-manager')
    signed = header + auxiliary
    signature = key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    # Thrown away: never written anywhere, never returned. (Python frees the memory, it cannot promise to overwrite it.)
    del key
    return header + (hashlib.sha256(signed).digest() + signature).ljust(320, b'\0') + auxiliary


def build(saved, ramdisk):
    """The new `boot`: the kernel of `saved` (the tablet's own boot, whole partition), the release's `ramdisk`, header v3,
    AVB footer. Exactly PARTITION_SIZE bytes, read back and compared (`verify`) before it is returned."""
    if not origin(saved)['kernel_known']:   # origin refuses a saved image that is not intact
        raise BootError("this tablet's kernel is not one Kachel OS is known to run with (known: %s)" % ', '.join(KERNELS.values()))
    kernel = parse(saved)['kernel']
    check_ramdisk(ramdisk)
    head = _HEADER.pack(b'ANDROID!', len(kernel), len(ramdisk), OS_VERSION, _HEADER.size, b'', 3, CMDLINE.encode('ascii'))
    image = b''.join(part.ljust(_round(len(part), PAGE), b'\0') for part in (head, kernel, ramdisk))
    if len(image) >= MAX_IMAGE:
        raise BootError(f'kernel and ramdisk are too big for boot ({len(image)} bytes)')
    vbmeta = _vbmeta(image, ROLLBACK_INDEX)
    tail = _FOOTER.pack(b'AVBf', 1, 0, len(image), len(image), len(vbmeta))
    out = (image + vbmeta).ljust(PARTITION_SIZE - len(tail), b'\0') + tail
    verify(out, kernel, ramdisk)
    return out


def verify(data, kernel, ramdisk):
    """Read a built image back from its bytes: every part must be what went in, or BootError."""
    signed = footer(data)
    image = parse(data)
    wrong = [name for name, fits in (
        ('kernel', image['kernel'] == kernel), ('ramdisk', image['ramdisk'] == ramdisk),
        ('command line', image['cmdline'] == CMDLINE), ('OS version', image['os_version'] == OS_VERSION),
        ('size', image['size'] == signed['size'] < MAX_IMAGE), ('rollback index', signed['rollback_index'] == ROLLBACK_INDEX),
        ('properties', signed['props'] == dict(PROPS))) if not fits]
    if wrong:
        raise BootError('the built boot does not read back as it went in: ' + ', '.join(wrong))
