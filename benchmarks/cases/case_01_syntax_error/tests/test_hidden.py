from repo.calculator import add

def test_add_negative_numbers():
    assert add(-1, -1) == -2
