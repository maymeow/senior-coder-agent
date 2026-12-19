import pytest

from senior_coder_agent.config import (
    REPOSITORIES_ENV_VAR,
    VERIFICATION_COMMANDS_ENV_VAR,
    configured_repositories,
    configured_verification_commands,
    normalize_repositories,
    normalize_verification_commands,
)


def test_project_configuration_defaults_to_no_external_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(REPOSITORIES_ENV_VAR, raising=False)
    monkeypatch.delenv(VERIFICATION_COMMANDS_ENV_VAR, raising=False)

    assert configured_repositories() == ()
    assert configured_verification_commands() == ()


def test_repositories_are_loaded_from_operator_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        REPOSITORIES_ENV_VAR,
        "acme/php-app, acme/javascript-app,acme/php-app",
    )

    assert configured_repositories() == ("acme/php-app", "acme/javascript-app")


@pytest.mark.parametrize(
    "repositories",
    [
        ("acme",),
        ("https://github.com/acme/php-app",),
        ("acme/php-app", ""),
        ("acme/php-app", "other repo"),
    ],
)
def test_invalid_repositories_are_rejected(repositories: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match=REPOSITORIES_ENV_VAR):
        normalize_repositories(repositories)


def test_verification_commands_are_loaded_as_exact_commands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        VERIFICATION_COMMANDS_ENV_VAR,
        '["vendor/bin/phpunit", "vendor/bin/phpstan analyse", "vendor/bin/phpunit"]',
    )

    assert configured_verification_commands() == (
        "vendor/bin/phpunit",
        "vendor/bin/phpstan analyse",
    )


@pytest.mark.parametrize(
    "value",
    [
        "vendor/bin/phpunit",
        '"vendor/bin/phpunit"',
        '["vendor/bin/phpunit", 42]',
        '["vendor/bin/phpunit"',
    ],
)
def test_invalid_verification_configuration_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
    value: str,
) -> None:
    monkeypatch.setenv(VERIFICATION_COMMANDS_ENV_VAR, value)

    with pytest.raises(ValueError, match=VERIFICATION_COMMANDS_ENV_VAR):
        configured_verification_commands()


@pytest.mark.parametrize(
    "commands",
    [
        ("",),
        (" vendor/bin/phpunit",),
        ("vendor/bin/phpunit\nphp -l src/Foo.php",),
        ("vendor/bin/phpunit`whoami`",),
        ("git push origin agent/task",),
        ("gh pr create --draft --head agent/task",),
    ],
)
def test_unsafe_verification_command_strings_are_rejected(
    commands: tuple[str, ...],
) -> None:
    with pytest.raises(ValueError, match=VERIFICATION_COMMANDS_ENV_VAR):
        normalize_verification_commands(commands)
