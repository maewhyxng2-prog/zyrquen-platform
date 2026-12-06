from repo.math_ops import safe_divide

def test_safe_divide():
    assert safe_divide(10, 2) == 5.0
    # โจทย์กำหนดว่า ถ้าหารด้วย 0 ให้คืนค่า 0
    assert safe_divide(10, 0) == 0 
