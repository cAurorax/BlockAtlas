"""Include the fast pytest policy and tooling checks in the normal verification run."""

from tests.support.paths import TESTS

if __name__ == "__main__":
    import pytest

    tests = TESTS / "unit"
    raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", str(tests)]))
