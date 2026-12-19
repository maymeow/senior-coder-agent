import base64
from importlib import resources

import pytest
from mistralai import agents

from senior_coder_agent.agent import SKILL_NAMES, load_skills


@pytest.fixture(scope="module")
def bundles() -> tuple[agents.LocalSkillBundle, ...]:
    return load_skills()


def skill_text(bundle: agents.LocalSkillBundle) -> str:
    entry = next(file for file in bundle.files if file.path == "SKILL.md")
    return base64.b64decode(entry.content_base64).decode("utf-8")


def test_skill_bundles_match_registered_names(
    bundles: tuple[agents.LocalSkillBundle, ...],
) -> None:
    assert len(bundles) == len(SKILL_NAMES)
    for name, bundle in zip(SKILL_NAMES, bundles, strict=True):
        text = skill_text(bundle)
        assert text.startswith(f"---\nname: {name}\ndescription: ")
        assert len(text) > 500


def test_skill_descriptions_are_unique(
    bundles: tuple[agents.LocalSkillBundle, ...],
) -> None:
    descriptions = {
        line
        for bundle in bundles
        for line in skill_text(bundle).splitlines()
        if line.startswith("description: ")
    }
    assert len(descriptions) == len(SKILL_NAMES)


def test_skill_files_are_package_resources() -> None:
    root = resources.files("senior_coder_agent").joinpath("skills")
    for name in SKILL_NAMES:
        skill_file = root.joinpath(name).joinpath("SKILL.md")
        assert skill_file.is_file()
        text = skill_file.read_text(encoding="utf-8")
        assert text.startswith(f"---\nname: {name}\ndescription: ")


def test_test_strategy_does_not_assume_a_toolchain(
    bundles: tuple[agents.LocalSkillBundle, ...],
) -> None:
    bundle = bundles[SKILL_NAMES.index("test-strategy")]
    text = skill_text(bundle)

    assert "Do not assume a language or toolchain" in text
    assert "uv run" not in text
