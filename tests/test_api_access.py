"""Who may ask and who may write, and that the secret stays secret."""

import pytest

from content_factory.api.access import Headers, OwnerOnlyWrites, OwnOrigin
from content_factory.environment import filtered_environment
from content_factory.settings import (
    API_OWNER_SECRET,
    Secret,
    SettingsError,
    load_settings,
)

SECRET = "owner-secret-" + "x" * 32
PORT = 8765
HOST = (b"host", b"127.0.0.1:8765")


def bearer(value: bytes) -> Headers:
    return [(b"authorization", value)]


@pytest.mark.parametrize("name", [b"127.0.0.1:8765", b"localhost:8765"])
@pytest.mark.parametrize("site", [b"same-origin", b"none"])
def test_own_origins(name: bytes, site: bytes) -> None:
    headers = [
        (b"host", name),
        (b"origin", b"http://" + name),
        (b"sec-fetch-site", site),
    ]
    assert OwnOrigin(PORT).refusal(headers) is None
    assert OwnOrigin(PORT).refusal([(b"host", name)]) is None


@pytest.mark.parametrize(
    "headers",
    [
        [],
        [(b"host", b"evil.example:8765")],
        [(b"host", b"127.0.0.1:8766")],
        [(b"host", b"127.0.0.1")],
        [HOST, HOST],
        [HOST, (b"origin", b"http://evil.example")],
        [HOST, (b"origin", b"https://127.0.0.1:8765")],
        [HOST, (b"origin", b"null")],
        [HOST, (b"sec-fetch-site", b"cross-site")],
        [HOST, (b"sec-fetch-site", b"same-site")],
    ],
)
def test_foreign_requests(headers: Headers) -> None:
    assert OwnOrigin(PORT).refusal(headers) == 403


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
def test_writes_need_the_secret(method: str) -> None:
    writes = OwnerOnlyWrites(Secret(SECRET))
    assert writes.refusal(method, bearer(b"Bearer " + SECRET.encode())) is None
    for headers in (
        [],
        bearer(b"Bearer " + b"y" * 45),
        bearer(SECRET.encode()),
        bearer("Bearer пароль".encode()),
        bearer(b"Bearer \xff\xfe"),
    ):
        assert writes.refusal(method, headers) == 401


def test_nothing_is_written_without_a_configured_secret() -> None:
    writes = OwnerOnlyWrites(None)
    assert writes.refusal("POST", bearer(b"Bearer " + SECRET.encode())) == 403
    assert writes.refusal("GET", []) is None
    assert writes.refusal("HEAD", []) is None


def test_short_secret_is_refused_without_being_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("API_OWNER_SECRET", "s" * 31)
    with pytest.raises(SettingsError, match="at least 32") as error:
        load_settings(API_OWNER_SECRET)
    assert "s" * 31 not in str(error.value)


def test_secret_is_hidden_from_agents(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_OWNER_SECRET", SECRET)
    assert "API_OWNER_SECRET" not in filtered_environment()
    assert SECRET not in repr(load_settings(API_OWNER_SECRET))
