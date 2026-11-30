from scripts.check_development_environment import python_version_issues


def test_python_311_is_minimum_supported():
    assert python_version_issues((3, 11, 0)) == []
    assert python_version_issues((3, 10, 99))


def test_strict_latest_requires_python_3152():
    assert python_version_issues((3, 14, 99), strict_latest=True)
    assert python_version_issues((3, 15, 1), strict_latest=True)
    assert python_version_issues((3, 15, 2), strict_latest=True) == []
    assert python_version_issues((3, 16, 0), strict_latest=True) == []
