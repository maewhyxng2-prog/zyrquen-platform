from repo.calc import parse_number
def test_parse_number():
    assert parse_number("123") == 123
    assert parse_number("abc") == -1 # ต้องคืนค่า -1 ถ้าแปลงไม่ได้
