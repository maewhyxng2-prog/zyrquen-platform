from repo.user_profile import is_logged_in
def test_is_logged_in():
    assert is_logged_in(None) is False
