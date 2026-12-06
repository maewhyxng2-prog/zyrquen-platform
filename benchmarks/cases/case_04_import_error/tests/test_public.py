from repo.app import greet

def test_greet():
    assert greet("  alice  ") == "Hello Alice"
