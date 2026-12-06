from repo.config_parser import get_all_keys
def test_get_all_keys():
    assert get_all_keys({"a": 1, "b": 2}) == ["a", "b"]
