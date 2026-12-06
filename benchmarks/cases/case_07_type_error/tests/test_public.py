from repo.string_ops import repeat_string
def test_repeat_string():
    assert repeat_string("a", 3) == "aaa"
    assert repeat_string("a", "3") == "aaa" # ต้องแปลง string เป็น int
