#!/usr/bin/env python3
"""I/O regression checks using temporary files and the Python standard library."""
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import xlsx_writer


class IOTests(unittest.TestCase):
    def test_interrupted_zip_preserves_workbook(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / '已有 中文工作簿.xlsx'
            original = b'previous-user-artifact'
            target.write_bytes(original)
            write = zipfile.ZipFile.writestr
            calls = 0

            def interrupt(archive, *args, **kwargs):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError('simulated interruption after first ZIP member')
                return write(archive, *args, **kwargs)

            with patch.object(zipfile.ZipFile, 'writestr', interrupt):
                with self.assertRaises(OSError):
                    xlsx_writer.write_xlsx(str(target), self.sheets())
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(list(root.iterdir()), [target])

    def test_failed_replace_preserves_workbook(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / 'previous.xlsx'
            target.write_bytes(b'original')
            with patch.object(xlsx_writer.os, 'replace', side_effect=PermissionError('locked')):
                with self.assertRaises(PermissionError):
                    xlsx_writer.write_xlsx(str(target), self.sheets())
            self.assertEqual(target.read_bytes(), b'original')
            self.assertEqual(list(root.iterdir()), [target])

    def test_success_replaces_complete_workbook(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / '含 空格中文'
            target = root / '输出.xlsx'
            root.mkdir()
            target.write_bytes(b'previous')
            returned = Path(xlsx_writer.write_xlsx(str(target), self.sheets()))
            self.assertTrue(returned.is_absolute())
            self.assertTrue(returned.samefile(target))
            with zipfile.ZipFile(target) as archive:
                self.assertIsNone(archive.testzip())
                xml = archive.read('xl/worksheets/sheet1.xml').decode('utf-8')
                self.assertIn('虚构值', xml)
                self.assertNotIn('\ufffd', xml)
            self.assertEqual(list(root.iterdir()), [target])

    def test_invalid_utf8_document_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / '坏 文档.md'
            source.write_bytes(b'# Sample\ntext\xff\n')
            result = subprocess.run(
                [sys.executable, '-X', 'utf8', str(Path(__file__).with_name('proofread.py')),
                 '--text-files', str(source), '--allow-warnings'], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b'')
            self.assertIn('UnicodeDecodeError', result.stderr.decode('utf-8'))
            self.assertEqual(source.read_bytes(), b'# Sample\ntext\xff\n')

    @staticmethod
    def sheets():
        return [{'name': '测试用例', 'columns': ['用例标题'], 'rows': [['虚构值']]}]


if __name__ == '__main__':
    unittest.main()
