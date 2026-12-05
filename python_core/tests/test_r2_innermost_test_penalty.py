from pathlib import Path
from python_core.bug_localization import localize_bug

def _files(out):
    cands = out.get("candidates", []) if isinstance(out, dict) else out
    files = []
    for c in cands:
        if isinstance(c, str):
            files.append(c)
        elif isinstance(c, dict):
            files.append(c.get("file") or c.get("path") or c.get("rel") or str(c))
        else:
            files.append(str(c))
    return files

def test_innermost_test_not_top1(tmp_path):
    src = tmp_path / "src.py"
    test = tmp_path / "test_src.py"
    src.write_text("def add(a, b):\n    return a + b\n")
    test.write_text("from src import add\ndef test_add():\n    assert add(1, 2) == 4\n")
    stderr = f'Traceback (most recent call last):\n  File "{test}", line 3, in test_add\n    assert add(1, 2) == 4\nAssertionError\n'
    out = localize_bug(Path(tmp_path), stderr=stderr, failing_test=str(test), top_k=3)
    files = _files(out)
    assert files and files[0].endswith("src.py"), files

def test_innermost_impl_still_top1(tmp_path):
    src = tmp_path / "src.py"
    test = tmp_path / "test_src.py"
    src.write_text("def add(a, b):\n    return a + b\n")
    test.write_text("from src import add\ndef test_add():\n    assert add(1, 2) == 4\n")
    stderr = f'Traceback (most recent call last):\n  File "{test}", line 3, in test_add\n    assert add(1, 2) == 4\n  File "{src}", line 2, in add\n    return a + b\nTypeError\n'
    out = localize_bug(Path(tmp_path), stderr=stderr, failing_test=str(test), top_k=3)
    files = _files(out)
    assert files and files[0].endswith("src.py"), files
