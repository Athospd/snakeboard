"""Preview helpers: classification, capped reads, honest truncation."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard.previews import (classify, image_data_uri, read_html,
                                 read_table, read_text_preview, text_note)


def write(td, name, content, binary=False):
    p = Path(td) / name
    if binary:
        p.write_bytes(content)
    else:
        p.write_text(content, encoding="utf-8")
    return p


class Classify(unittest.TestCase):
    def test_by_suffix(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(classify(write(td, "a.csv", "x")), "table")
            self.assertEqual(classify(write(td, "a.tsv", "x")), "table")
            self.assertEqual(classify(write(td, "a.html", "x")), "html")
            self.assertEqual(classify(write(td, "a.json", "{}")), "json")
            self.assertEqual(classify(write(td, "a.png", "x")), "image")

    def test_unknown_suffix_sniffs_binary(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(classify(write(td, "a.dat", b"\x00\x01", binary=True)), "binary")
            self.assertEqual(classify(write(td, "b.dat", "hello")), "text")


class ReadTable(unittest.TestCase):
    def test_quoted_commas_and_quotes_survive(self):
        with tempfile.TemporaryDirectory() as td:
            p = write(td, "q.csv", 'name,note\n"a,b","he said ""hi"""\nplain,simple\n')
            tab = read_table(p)
            self.assertEqual(tab["header"], ["name", "note"])
            self.assertEqual(tab["rows"], [["a,b", 'he said "hi"'], ["plain", "simple"]])
            self.assertEqual(tab["total_rows"], 2)
            self.assertFalse(tab["truncated"])

    def test_tsv_delimiter(self):
        with tempfile.TemporaryDirectory() as td:
            p = write(td, "t.tsv", "a\tb\n1\t2\n")
            self.assertEqual(read_table(p)["rows"], [["1", "2"]])

    def test_caps_rows_and_columns(self):
        with tempfile.TemporaryDirectory() as td:
            lines = ["h1,h2,h3"] + [f"{i},{i},{i}" for i in range(5)]
            p = write(td, "big.csv", "\n".join(lines))
            tab = read_table(p, max_rows=2, max_cols=2)
            self.assertEqual(tab["header"], ["h1", "h2"])
            self.assertEqual(tab["rows"], [["0", "0"], ["1", "1"]])
            self.assertEqual(tab["total_rows"], 5)
            self.assertTrue(tab["truncated"])

    def test_empty_and_header_only(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(read_table(write(td, "e.csv", ""))["total_rows"], 0)
            tab = read_table(write(td, "h.csv", "a,b\n"))
            self.assertEqual(tab["header"], ["a", "b"])
            self.assertEqual(tab["rows"], [])


class ReadTextPreview(unittest.TestCase):
    def test_caps_with_honest_total(self):
        with tempfile.TemporaryDirectory() as td:
            p = write(td, "big.txt", "x" * 9000 + "END")
            shown, total, truncated = read_text_preview(p, limit=100)
            self.assertEqual(len(shown), 100)
            self.assertEqual(total, 9003)
            self.assertTrue(truncated)
            self.assertNotIn("END", shown)

    def test_short_file_not_truncated(self):
        with tempfile.TemporaryDirectory() as td:
            shown, total, truncated = read_text_preview(write(td, "s.txt", "hello"))
            self.assertEqual((shown, total, truncated), ("hello", 5, False))

    def test_json_is_pretty_printed(self):
        with tempfile.TemporaryDirectory() as td:
            shown, total, truncated = read_text_preview(
                write(td, "d.json", '{"a": 1, "b": [1, 2]}'))
            self.assertIn('"a": 1', shown)
            self.assertIn("\n", shown)  # pretty-printed, not one line
            self.assertFalse(truncated)

    def test_malformed_json_falls_back_to_raw(self):
        with tempfile.TemporaryDirectory() as td:
            shown, _, _ = read_text_preview(write(td, "d.json", "{not json"))
            self.assertEqual(shown, "{not json")


class ImageAndHtml(unittest.TestCase):
    def test_image_data_uri(self):
        with tempfile.TemporaryDirectory() as td:
            p = write(td, "p.png", b"\x89PNG", binary=True)
            uri = image_data_uri(p)
            self.assertTrue(uri.startswith("data:image/png;base64,"))

    def test_image_too_large_or_unknown(self):
        with tempfile.TemporaryDirectory() as td:
            p = write(td, "p.png", b"x" * 100, binary=True)
            self.assertIsNone(image_data_uri(p, max_bytes=10))
            q = write(td, "p.bmp", b"x", binary=True)
            self.assertIsNone(image_data_uri(q))

    def test_html_cap(self):
        with tempfile.TemporaryDirectory() as td:
            p = write(td, "p.html", "<p>" + "y" * 100 + "</p>")
            shown, total, truncated = read_html(p, limit=10)
            self.assertEqual(len(shown), 10)
            self.assertEqual(total, len("<p>" + "y" * 100 + "</p>"))
            self.assertTrue(truncated)


class TextNote(unittest.TestCase):
    def test_note_only_when_truncated(self):
        self.assertIsNone(text_note(10, 10))
        self.assertEqual(text_note(10, 25), "Showing first 10 of 25 characters (truncated).")


if __name__ == "__main__":
    unittest.main()
