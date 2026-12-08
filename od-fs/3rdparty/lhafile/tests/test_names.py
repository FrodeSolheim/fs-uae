# -*- coding:utf-8 -*-
"""Tests of member names: like zipfile, lhafile separates directories with "/" on every platform."""
import io
import unittest
from unittest import mock

import lhafile
from test_attributes import DATA, info, level0, level1, level2

OS_ID_GENERIC = 0x00
OS_ID_MSDOS = ord("M")
OS_ID_UNIX = ord("U")
OS_ID_WINDOWS = ord("W")


class NameTest(unittest.TestCase):
    def test_level0_backslashes_are_slashes(self):
        self.assertEqual(info(level0(0x20, b"dir\\file")).filename, "dir/file")

    def test_level1_backslashes_are_slashes_from_ms_dos_windows_and_generic(self):
        for os_id in (OS_ID_MSDOS, OS_ID_WINDOWS, OS_ID_GENERIC):
            result = info(level1(0x20, os_id, name=b"dir\\sub\\file"))
            self.assertEqual(result.filename, "dir/sub/file", os_id)

    def test_backslashes_stay_from_amiga_and_unix(self):
        # There, a backslash is a character in the name, not a separator.
        for os_id in (lhafile.OS_ID_AMIGA, OS_ID_UNIX):
            result = info(level1(0x00, os_id, name=b"a\\b"))
            self.assertEqual(result.filename, "a\\b", os_id)

    def test_level2_directory(self):
        result = info(level2(0x20, OS_ID_UNIX, [(0x02, b"dir\xffsub\xff")]))
        self.assertEqual(result.filename, "dir/sub/file")
        self.assertEqual(result.directory, "dir/sub/")

    def test_directory_without_a_trailing_separator(self):
        result = info(level1(0x00, lhafile.OS_ID_AMIGA, [(0x02, b"dir\xffsub")]))
        self.assertEqual(result.filename, "dir/sub/file")

    def test_directory_with_backslashes_from_ms_dos(self):
        result = info(level2(0x20, OS_ID_MSDOS, [(0x02, b"dir\\sub\xff")]))
        self.assertEqual(result.filename, "dir/sub/file")
        self.assertEqual(result.directory, "dir/sub/")

    def test_names_do_not_depend_on_the_host_separator(self):
        with mock.patch("os.sep", "\\"):
            result = info(level2(0x20, OS_ID_UNIX, [(0x02, b"dir\xff")]))
        self.assertEqual(result.filename, "dir/file")

    def test_the_comment_keeps_its_backslashes(self):
        result = info(level1(0x20, OS_ID_MSDOS, name=b"dir\\file\x00C:\\notes"))
        self.assertEqual(result.filename, "dir/file")
        self.assertEqual(result.comment, "C:\\notes")

    def test_members_are_read_by_their_slash_names(self):
        archive = lhafile.LhaFile(io.BytesIO(level0(0x20, b"dir\\file") + b"\x00"))
        self.assertEqual(archive.namelist(), ["dir/file"])
        self.assertEqual(archive.read("dir/file"), DATA)


if __name__ == "__main__":
    unittest.main()
