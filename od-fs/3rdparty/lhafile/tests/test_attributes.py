# -*- coding:utf-8 -*-
"""Tests of the attribute byte, the OS ID, the Amiga protection bits and directory members.

The archives are made here, with stored (-lh0-) members, so that each header has exactly the
fields a test needs.
"""
import io
import struct
import unittest

import lhafile

DATA = b"Amiga"
DOS_TIME = b"\x00\x00\x21\x00"  # 1980-01-01 00:00:00


def crc16(data):
    crc = 0
    for byte in bytearray(data):
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def ext_headers(headers):
    """Extended headers as (type, data) pairs, each with the size of the next one at its end."""
    sizes = [3 + len(data) for _, data in headers] + [0]
    out = b""
    for i, (kind, data) in enumerate(headers):
        out += struct.pack("<B", kind) + data + struct.pack("<H", sizes[i + 1])
    return struct.pack("<H", sizes[0]), out


def level0(attribute, name=b"file"):
    body = (b"-lh0-" + struct.pack("<II", len(DATA), len(DATA)) + DOS_TIME
            + struct.pack("<BBB", attribute, 0, len(name)) + name
            + struct.pack("<H", crc16(DATA)))
    return struct.pack("<BB", len(body), sum(bytearray(body)) & 0xFF) + body + DATA


def level1(attribute, os_id, headers=(), name=b"file", method=b"-lh0-", data=DATA):
    first_size, exts = ext_headers(list(headers))
    body = (method + struct.pack("<II", len(data) + len(exts), len(data)) + DOS_TIME
            + struct.pack("<BBB", attribute, 1, len(name)) + name
            + struct.pack("<HB", crc16(data), os_id) + first_size)
    return struct.pack("<BB", len(body), sum(bytearray(body)) & 0xFF) + body + exts + data


def level2(attribute, os_id, headers=(), name=b"file"):
    first_size, exts = ext_headers([(0x01, name)] + list(headers))
    size = 26 + len(exts)
    header = (struct.pack("<H", size) + b"-lh0-" + struct.pack("<III", len(DATA), len(DATA), 0)
              + struct.pack("<BBHB", attribute, 2, crc16(DATA), os_id) + first_size)
    return header + exts + DATA


def info(member):
    archive = lhafile.LhaFile(io.BytesIO(member + b"\x00"))
    (result,) = archive.infolist()
    assert archive.read(result.filename) == DATA
    return result


class AmigaProtectionTest(unittest.TestCase):
    def test_r_w_e_and_d_are_set_when_their_bits_are_clear(self):
        self.assertEqual(lhafile.amiga_protection(0x00), "----rwed")
        self.assertEqual(lhafile.amiga_protection(0x0F), "--------")

    def test_h_s_p_and_a_are_set_when_their_bits_are_set(self):
        self.assertEqual(lhafile.amiga_protection(0xF0), "hsparwed")
        self.assertEqual(lhafile.amiga_protection(0x42), "-s--rw-d")


class AttributeTest(unittest.TestCase):
    def test_level0_has_the_attribute_but_no_os_id_or_protection(self):
        result = info(level0(0x25))
        self.assertEqual(result.attribute, 0x25)
        self.assertIsNone(result.os_id)
        self.assertIsNone(result.amiga_protection)

    def test_level1_amiga(self):
        result = info(level1(0x20, lhafile.OS_ID_AMIGA))
        self.assertEqual(result.attribute, 0x20)
        self.assertEqual(result.os_id, lhafile.OS_ID_AMIGA)
        self.assertEqual(result.amiga_protection, "--p-rwed")

    def test_level1_other_os_has_no_protection(self):
        result = info(level1(0x20, ord("M")))
        self.assertEqual(result.attribute, 0x20)
        self.assertEqual(result.os_id, ord("M"))
        self.assertIsNone(result.amiga_protection)

    def test_level1_amiga_with_an_attribute_header(self):
        result = info(level1(0x00, lhafile.OS_ID_AMIGA, [(0x40, struct.pack("<H", 0x02))]))
        self.assertEqual(result.attribute, 0x02)
        self.assertEqual(result.amiga_protection, "----rw-d")

    def test_level2_amiga_with_an_attribute_header(self):
        result = info(level2(0x20, lhafile.OS_ID_AMIGA, [(0x40, struct.pack("<H", 0x42))]))
        self.assertEqual(result.filename, "file")
        self.assertEqual(result.attribute, 0x42)
        self.assertEqual(result.amiga_protection, "-s--rw-d")

    def test_level2_amiga_without_an_attribute_header_has_the_header_byte(self):
        result = info(level2(0x00, lhafile.OS_ID_AMIGA))
        self.assertEqual(result.attribute, 0x00)
        self.assertEqual(result.amiga_protection, "----rwed")

    def test_unix_attribute_header_does_not_replace_the_header_byte(self):
        result = info(level2(0x20, ord("U"), [(0x40, struct.pack("<H", 0x01))]))
        self.assertEqual(result.attribute, 0x20)
        self.assertEqual(result.os_id, ord("U"))
        self.assertIsNone(result.amiga_protection)


def directory_member():
    return level1(0x00, lhafile.OS_ID_AMIGA, [(0x02, b"dir")], name=b"", method=b"-lhd-",
                  data=b"")


class DirectoryTest(unittest.TestCase):
    def test_reading_a_directory_member_says_it_is_a_directory(self):
        archive = lhafile.LhaFile(io.BytesIO(directory_member() + b"\x00"))
        (result,) = archive.infolist()
        with self.assertRaisesRegex(RuntimeError, "name is directory"):
            archive.read(result.filename)

    def test_is_dir(self):
        archive = lhafile.LhaFile(io.BytesIO(directory_member() + level1(0x00, lhafile.OS_ID_AMIGA)
                                                + b"\x00"))
        directory, file = archive.infolist()
        self.assertTrue(directory.is_dir())
        self.assertFalse(file.is_dir())


if __name__ == "__main__":
    unittest.main()
