import pytest

from picstead.service import accounts

# Taken before a fixture makes passwords quick for all tests.
REAL_COST = dict(accounts._COST)


def test_passwords_with_the_real_strength(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(accounts, "_COST", REAL_COST)
    stored = accounts.hash_password("correct horse")
    assert stored.startswith("scrypt$32768$8$3$")
    assert accounts.verify_password("correct horse", stored)
    assert not accounts.verify_password("wrong horse", stored)
