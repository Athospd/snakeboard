"""The value pane's readers (snakeboard/previews.py + app._value_parts,
issue #5): classification of the new kinds, data-frame reading with and
without pandas, object summaries, the JSON tree, and the iframe sandbox
policy. The interactive widget path itself is browser scenario G.
"""
import importlib.util
import pickle
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard import app as board_app  # noqa: E402
from snakeboard import previews  # noqa: E402

HAVE_PANDAS = importlib.util.find_spec("pandas") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None


class TestClassifyAndDtypes(unittest.TestCase):
    def test_new_kinds(self):
        self.assertEqual(previews.classify("x.parquet"), "dataframe")
        self.assertEqual(previews.classify("x.feather"), "dataframe")
        self.assertEqual(previews.classify("x.pkl"), "object")
        self.assertEqual(previews.classify("x.npy"), "object")
        self.assertEqual(previews.classify("x.npz"), "object")
        self.assertEqual(previews.classify("nested.json"), "json")

    def test_infer_dtypes(self):
        rows = [["1", "2.5", "true", "abc"],
                ["-3", "4", "False", "d"],
                ["", "", "", ""]]
        self.assertEqual(previews.infer_dtypes(rows),
                         ["int", "float", "bool", "str"])


class TestReadDataframe(unittest.TestCase):
    def test_csv_with_and_without_pandas(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.csv"
            p.write_text('name,note,n\n"a,b","he said ""hi""",1\nb,plain,2\n',
                         encoding="utf-8")
            data = previews.read_dataframe(p)
            self.assertEqual(data["columns"], ["name", "note", "n"])
            self.assertEqual(data["total_rows"], 2)
            self.assertEqual(data["rows"][0][0], "a,b")
            self.assertTrue(data["dtypes"][2].startswith("int"),
                            data["dtypes"])
            if HAVE_PANDAS:
                self.assertIsNotNone(data["frame"])
            else:
                self.assertIsNone(data["frame"])

    def test_pickle_frame_and_object_summary(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "frame.pkl"
            p.write_bytes(pickle.dumps(
                [{"sample": "a", "value": 1}, {"sample": "b", "value": 2}]))
            summary = previews.summarize_object(p)
            self.assertIn(summary["type"], ("list", "DataFrame"))
            if summary["type"] == "list":
                self.assertEqual(summary["len"], 2)
                self.assertIn("sample", summary["head"])
            # a list pickle is an object, not a frame (read_dataframe
            # says so); a real DataFrame pickle reads back as a frame
            self.assertIsNone(previews.read_dataframe(p))
            if HAVE_PANDAS:
                import pandas as pd

                p2 = Path(td) / "df.pkl"
                p2.write_bytes(pickle.dumps(
                    pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})))
                data = previews.read_dataframe(p2)
                self.assertIsNotNone(data)
                self.assertEqual(data["total_rows"], 2)
                self.assertEqual(data["columns"], ["a", "b"])

    @unittest.skipUnless(HAVE_NUMPY, "numpy not installed")
    def test_npy_summary(self):
        import numpy as np

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "a.npy"
            np.save(p, np.arange(6).reshape(2, 3))
            summary = previews.summarize_object(p)
            self.assertIn("ndarray", summary["type"])
            self.assertEqual(summary["shape"], [2, 3])
            self.assertIn("0", summary["head"])


class TestValueParts(unittest.TestCase):
    def test_html_iframe_policy(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "page.html"
            p.write_text("<html><body><h1>x</h1></body></html>",
                         encoding="utf-8")
            parts, used = board_app._value_parts(p)
            self.assertFalse(used)
            markup = "".join(str(x) for x in parts)
            self.assertIn('sandbox="allow-scripts"', markup)
            self.assertNotIn("allow-same-origin", markup)
            self.assertIn("70vh", markup)

    def test_static_table_shape(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.csv"
            p.write_text("a,b\n1,x\n2,y\n", encoding="utf-8")
            parts, used = board_app._value_parts(p)
            self.assertFalse(used)
            markup = "".join(str(x) for x in parts)
            self.assertIn("sb-table", markup)
            self.assertIn("2 rows × 2 cols", markup)
            self.assertIn("a: int", markup)

    def test_json_tree(self):
        parts = board_app._json_tree(
            {"model": {"coef": [1.5, -2.0]}, "n": 3})
        markup = "".join(str(x) for x in parts)
        self.assertIn("<details", markup)
        self.assertIn("dict · 2 keys", markup)
        self.assertIn("coef", markup)

    def test_itables_iframe_when_stack_available(self):
        if not (board_app.HAVE_ITABLES and HAVE_PANDAS):
            self.skipTest("preview extra not installed")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.csv"
            p.write_text("a,b\n1,x\n2,y\n", encoding="utf-8")
            parts, used = board_app._value_parts(p, use_widget=True)
            self.assertTrue(used)
            markup = "".join(str(x) for x in parts)
            self.assertIn("allow-scripts", markup)
            self.assertIn("new ITable", markup)


if __name__ == "__main__":
    unittest.main()
