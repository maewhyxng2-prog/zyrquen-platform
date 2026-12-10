import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "python_core")]
import repo_multifile_repair as mf  # noqa: E402
from repo_depgraph import build_dependency_graph  # noqa: E402


def _w(root: Path, name: str, text: str) -> None:
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


class MultiFileRepairTests(unittest.TestCase):
    def test_cycle_blocker_needs_failure_and_cycle(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            _w(r, "pkg/__init__.py", "")
            _w(r, "pkg/a.py", "from pkg.b import fb\n")
            _w(r, "pkg/b.py", "from pkg.a import fa\n")
            g = build_dependency_graph(r)
            msg = mf.circular_import_blocker(g, "ImportError: cannot import name 'fa' from partially initialized module 'pkg.a' (circular import) pkg/a.py")
            self.assertIn("DEPENDENCY_CYCLE", msg or "")
            self.assertIsNone(mf.circular_import_blocker(g, "NameError: name 'x' is not defined"))

    def test_no_cycle_no_blocker(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            _w(r, "a.py", "import b\n")
            _w(r, "b.py", "x = 1\n")
            g = build_dependency_graph(r)
            self.assertIsNone(mf.circular_import_blocker(g, "circular import in a.py"))

    def test_import_name_rename_unique_match(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            _w(r, "pkg/__init__.py", "")
            _w(r, "pkg/b.py", "def calc_total(x):\n    return sum(x)\n")
            _w(r, "pkg/a.py", "from pkg.b import compute_total\ndef f(x):\n    return compute_total(x)\n")
            c = mf.interface_mismatch_candidates(r, "ImportError: cannot import name 'compute_total' from 'pkg.b' (x)")
            self.assertEqual(len(c), 1)
            self.assertNotIn("compute_total", c[0]["edits"]["pkg/a.py"])
            self.assertIn("compute_total", (r / "pkg/a.py").read_text())  # original untouched

    def test_import_name_ambiguous_no_candidate(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            _w(r, "b.py", "def zzz():\n    pass\n")
            _w(r, "a.py", "from b import compute_total\n")
            self.assertEqual(mf.interface_mismatch_candidates(r, "cannot import name 'compute_total' from 'b'"), [])


if __name__ == "__main__":
    unittest.main()
