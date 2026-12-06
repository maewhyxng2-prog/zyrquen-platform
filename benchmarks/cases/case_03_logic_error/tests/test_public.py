from repo.validator import is_adult

def test_is_adult():
    assert is_adult(18) == True
    assert is_adult(19) == True
