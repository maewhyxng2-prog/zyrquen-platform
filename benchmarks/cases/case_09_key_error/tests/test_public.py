from repo.config_parser import get_config
def test_get_config():
    assert get_config({"host": "localhost"}, "host") == "localhost"
    assert get_config({"host": "localhost"}, "port") is None # ต้องคืนค่า None ถ้าไม่เจอ
