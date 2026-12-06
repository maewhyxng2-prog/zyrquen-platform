from repo.user_profile import get_username
def test_get_username():
    class User:
        name = "alice"
    assert get_username(User()) == "ALICE"
    assert get_username(None) == "GUEST"
