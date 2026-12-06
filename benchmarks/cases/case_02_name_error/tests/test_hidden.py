from repo.statistics import calculate_sum

def test_calculate_sum():
    assert calculate_sum([1, 2, 3]) == 6
