from repo.array_ops import get_first_item
def test_get_first_item():
    assert get_first_item([1, 2, 3]) == 1
    assert get_first_item([]) is None
