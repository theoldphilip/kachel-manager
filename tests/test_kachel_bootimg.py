"""Kachel Manager: the Fire's `boot` read and built (screen_manager/app/kachel_bootimg.py, K3): the kernel from the
tablet, the ramdisk from the release, header v3, an AVB footer with a throw-away key and rollback index 10."""
import gzip
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kachel_fire_parts as parts  # noqa: E402
from kachel_fire_parts import bi  # noqa: E402


class Build(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parts.KNOWN.start()
        cls.addClassCleanup(parts.KNOWN.stop)
        cls.amazon = parts.boot()
        cls.built = bi.build(cls.amazon, parts.RAMDISK)

    def test_is_the_tablets_kernel_with_the_releases_ramdisk(self):
        self.assertEqual(len(self.built), 33554432)
        image = bi.parse(self.built)
        self.assertEqual(image['kernel'], parts.KERNEL)
        self.assertEqual(image['ramdisk'], parts.RAMDISK)
        self.assertEqual((image['cmdline'], image['os_version']), (bi.CMDLINE, 0x2004063c))
        self.assertIn('androidboot.selinux=permissive', image['cmdline'])

    def test_footer_has_rollback_index_10_and_fits(self):
        signed = bi.footer(self.built)
        self.assertEqual((signed['rollback_index'], bi.ROLLBACK_INDEX), (10, 10))
        self.assertEqual(signed['props'], dict(bi.PROPS))

    def test_footer_bytes_lie_where_avbtool_puts_them(self):
        magic, major, minor, size, at, length = struct.unpack('!4s2L3Q28x', self.built[-64:])
        self.assertEqual((magic, major, minor, size % 4096, at), (b'AVBf', 1, 0, 0, size))
        vbmeta = self.built[at:at + length]
        self.assertEqual((vbmeta[:4], struct.unpack_from('!L', vbmeta, 28)[0], struct.unpack_from('!Q', vbmeta, 112)[0]), (b'AVB0', 1, 10))
        self.assertFalse(any(self.built[at + length:-64]))

    def test_every_build_has_its_own_key_and_gives_none_away(self):
        again = bi.build(self.amazon, parts.RAMDISK)
        keys = []
        for data in (self.built, again):
            at = bi.footer(data)['size']
            header = bi._VBMETA.unpack_from(data, at)
            start = at + 256 + header[3] + header[10]
            keys.append(data[start:start + 520])
            self.assertNotIn(b'PRIVATE KEY', data)
        self.assertNotEqual(keys[0], keys[1])

    def test_a_kernel_nobody_has_run_kachel_with_is_refused(self):
        self.assertIn('ddbf19056ec48bc79c14606c423ed7d01b04eaeba4922d0e13c6fdacf5242c2a', bi.KERNELS)
        other = parts.boot(kernel=gzip.compress(gzip.decompress(parts.KERNEL) + b'newer', mtime=0))
        self.assertFalse(bi.origin(other)['kernel_known'])
        with self.assertRaisesRegex(bi.BootError, 'Fire OS 8.3.3.8'):
            bi.build(other, parts.RAMDISK)

    def test_a_kachel_boot_gives_the_same_kernel(self):
        again = bi.build(self.built, parts.RAMDISK)
        self.assertEqual(bi.parse(again)['kernel'], parts.KERNEL)

    def test_damaged_images_are_refused(self):
        def changed(at):
            data = bytearray(self.amazon)
            data[at] ^= 1
            return bytes(data)
        size = bi.footer(self.amazon)['size']
        cases = {'kernel byte': changed(5000), 'ramdisk byte': changed(size - 4096 + 20), 'vbmeta byte': changed(size + 200),
                 'signature byte': changed(size + 256 + 40), 'footer magic': changed(len(self.amazon) - 64),
                 'cut': self.amazon[:-4096], 'empty': b'', 'zeros': bytes(33554432)}
        for what, data in cases.items():
            with self.assertRaises(bi.BootError, msg=what):
                bi.build(data, parts.RAMDISK)

    def test_what_is_no_kernel_or_no_kachel_ramdisk_is_refused(self):
        with self.assertRaisesRegex(bi.BootError, 'kernel'):
            bi.build(parts.boot(kernel=gzip.compress(b'no kernel' * 100)), parts.RAMDISK)
        for ramdisk in (gzip.compress(parts.cpio(['init', 'system'])), b'no cpio', parts.RAMDISK[:-9], gzip.decompress(parts.RAMDISK)):
            with self.assertRaises(bi.BootError):
                bi.build(self.amazon, ramdisk)

    def test_too_big_is_refused(self):
        with mock.patch.object(bi, 'MAX_IMAGE', 8192), self.assertRaisesRegex(bi.BootError, 'too big for boot'):
            bi.build(self.amazon, parts.RAMDISK)
        with mock.patch.object(bi, 'MAX_RAMDISK', 10), self.assertRaisesRegex(bi.BootError, 'bootloader'):
            bi.build(self.amazon, parts.RAMDISK)

    def test_a_built_image_that_reads_back_differently_is_refused(self):
        with self.assertRaisesRegex(bi.BootError, 'ramdisk'):
            bi.verify(self.built, parts.KERNEL, b'another')
        with self.assertRaisesRegex(bi.BootError, 'rollback index'):
            bi.verify(parts.boot(rollback=11), parts.KERNEL, parts.AMAZON_RAMDISK)


class Origin(unittest.TestCase):
    def setUp(self):
        parts.KNOWN.start()
        self.addCleanup(parts.KNOWN.stop)

    def test_only_amazons_own_image_is_a_fire_os_original(self):
        self.assertEqual(bi.origin(parts.boot())['origin'], 'fireos')
        self.assertEqual(bi.origin(bi.build(parts.boot(), parts.RAMDISK))['origin'], 'kachel')
        self.assertEqual(bi.origin(parts.boot(ramdisk=parts.RAMDISK))['origin'], 'kachel', "Kachel's files under Amazon's name")
        self.assertEqual(bi.origin(parts.boot(props=bi.PROPS))['origin'], 'kachel', "Kachel's name over other files")
        rooted = gzip.compress(parts.cpio(['init', '.backup', '.backup/.magisk']), mtime=0)
        self.assertEqual(bi.origin(parts.boot(ramdisk=rooted))['origin'], 'unknown')
        self.assertEqual(bi.origin(parts.boot(ramdisk=b'\x02\x21\x4c\x18 lz4, not read here'))['origin'], 'unknown')
        self.assertEqual(bi.origin(parts.boot(props=()))['origin'], 'unknown')


if __name__ == '__main__':
    unittest.main()
