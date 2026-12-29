from pathlib import Path

import pytest
from dotenv import dotenv_values

from content_factory import settings as config
from content_factory.settings import SettingsError, load_settings

SECRETS = (
    config.DATABASE_URL,
    config.POSTGRES_PASSWORD,
    config.ELEVENLABS_API_KEY,
    config.TELEGRAM_BOT_TOKEN,
    config.POSTIZ_API_KEY,
)


@pytest.mark.parametrize(
    "line",
    [
        r"DATA_DIR=D:\content data",
        r"DATA_DIR=D:\new\test $HOME ${USERNAME}",
        "\ufeff" + r"DATA_DIR=D:\content data",
    ],
)
def test_env_file_value_is_unchanged(line: str) -> None:
    Path(".env").write_text(line + "\n", encoding="utf-8")
    assert config._read_values()["DATA_DIR"] == line.split("=", 1)[1]


def test_blank_environment_value_does_not_hide_env_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    Path(".env").write_text("POSTIZ_URL=http://file\n", encoding="utf-8")
    monkeypatch.setenv("POSTIZ_URL", " ")
    assert load_settings(config.POSTIZ_URL)[config.POSTIZ_URL] == "http://file"


def test_env_file_that_is_not_utf8() -> None:
    Path(".env").write_bytes(b"POSTIZ_URL=\xff\n")
    with pytest.raises(SettingsError, match="UTF-8"):
        load_settings(config.POSTIZ_URL)


def test_one_error_names_all_missing_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_OWNER_ID", "1")
    Path(".env").write_text("POSTIZ_URL=\nPOSTIZ_API_KEY='  '\n", encoding="utf-8")
    with pytest.raises(SettingsError) as error:
        load_settings(
            config.TELEGRAM_OWNER_ID, config.POSTIZ_URL, config.POSTIZ_API_KEY
        )
    message = str(error.value)
    assert "POSTIZ_URL, POSTIZ_API_KEY" in message
    assert ".env.example" in message
    assert "TELEGRAM_OWNER_ID" not in message


@pytest.mark.parametrize(
    "variable",
    [
        config.ELEVENLABS_MONTHLY_CREDITS,
        config.VOICE_MAX_CREDITS_PER_TAKE,
        config.SFX_MAX_CREDITS_PER_EPISODE,
    ],
)
def test_credit_limits(
    variable: config.Variable[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    for value, expected in (("0", 0), ("1500", 1500)):
        monkeypatch.setenv(variable.name, value)
        assert load_settings(variable)[variable] == expected
    for value in ("abc", "-1", "1.5", "1_000", "+1", "²"):
        monkeypatch.setenv(variable.name, value)
        with pytest.raises(SettingsError) as error:
            load_settings(variable)
        assert str(error.value) == f"{variable.name} must be a non-negative integer"
        assert error.value.__suppress_context__


def test_secrets_stay_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    markers = {secret.name: f"marker-{secret.name.lower()}" for secret in SECRETS}
    for name, marker in markers.items():
        monkeypatch.setenv(name, marker)

    settings = load_settings(*SECRETS)
    for secret in SECRETS:
        assert settings[secret].get_secret_value() == markers[secret.name]
    shown = [str(settings), repr(settings)]
    shown += [f"{settings[secret]} {settings[secret]!r}" for secret in SECRETS]

    with pytest.raises(SettingsError) as missing:
        load_settings(*SECRETS, config.POSTIZ_URL)
    monkeypatch.setenv("DATA_DIR", "relative")
    with pytest.raises(SettingsError) as invalid:
        load_settings(*SECRETS, config.DATA_DIR)
    shown += [str(missing.value), str(invalid.value)]

    for text in shown:
        for marker in markers.values():
            assert marker not in text


@pytest.mark.parametrize("blank", [None, "", "  "])
def test_publishing_limits_have_defaults(
    monkeypatch: pytest.MonkeyPatch, blank: str | None
) -> None:
    variables = (config.PUBLISH_HOUR, config.MAX_UNPUBLISHED_DRAFTS)
    if blank is not None:
        for variable in variables:
            monkeypatch.setenv(variable.name, blank)

    settings = config.load_settings(*variables)

    assert [settings[variable] for variable in variables] == [18, 5]


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        (config.PUBLISH_HOUR, "24"),
        (config.PUBLISH_HOUR, "-1"),
        (config.PUBLISH_HOUR, "x"),
        (config.MAX_UNPUBLISHED_DRAFTS, "0"),
        (config.MAX_UNPUBLISHED_DRAFTS, "x"),
    ],
)
def test_a_bad_publishing_limit_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: config.Variable[int], value: str
) -> None:
    monkeypatch.setenv(variable.name, value)

    with pytest.raises(config.SettingsError, match=variable.name):
        config.load_settings(variable)


def test_env_example_matches_known_variables() -> None:
    example = Path(__file__).resolve().parents[1] / ".env.example"
    assert set(dotenv_values(example)) == {v.name for v in config.VARIABLES}
