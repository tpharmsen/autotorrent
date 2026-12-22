import pytest
from conftest import PASSWORD

from autotorrent.auth import LoginLimiter, PasswordVerifier, SessionSigner


def test_password(password_hash: str) -> None:
    verifier = PasswordVerifier(password_hash)
    assert verifier.verify(PASSWORD)
    assert not verifier.verify("wrong")


@pytest.mark.parametrize(
    "value",
    ["", "plain", "pbkdf2_sha256$1000$YQ$YQ", "md5$600000$YQ$YQ", "pbkdf2_sha256$600000$YQ$"],
)
def test_bad_hash_is_rejected(value: str) -> None:
    with pytest.raises(ValueError):
        PasswordVerifier(value)


def test_session(monkeypatch: pytest.MonkeyPatch) -> None:
    signer = SessionSigner("secret", 60)
    token = signer.issue()
    assert signer.is_valid(token)
    assert not SessionSigner("other", 60).is_valid(token)
    for bad in (None, "", "x", "é.é", token + "x", "9" + token):
        assert not signer.is_valid(bad)
    monkeypatch.setattr("time.time", lambda: int(token.split(".")[0]) + 61)
    assert not signer.is_valid(token)


def test_limiter() -> None:
    limiter = LoginLimiter(limit=2, window_seconds=60)
    limiter.record_failure("a")
    assert limiter.allowed("a")
    limiter.record_failure("a")
    assert not limiter.allowed("a")
    assert limiter.allowed("b")
    limiter.reset("a")
    assert limiter.allowed("a")
