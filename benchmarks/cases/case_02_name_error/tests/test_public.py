from repo.statistics import calculate_mean

def test_calculate_mean():
    assert calculate_mean([2, 4, 6]) == 4.0
