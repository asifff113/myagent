"""Workspace/project scoping tests — offline."""

import dataclasses

import pytest
from pydantic_ai.models.test import TestModel

from core.config import PROJECT_ROOT, load_settings, workspace_path
from ui.guardrails import check_models_toml

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture()
def settings():
    return load_settings()


def test_default_workspace_resolves_inside_repo(settings):
    assert workspace_path(settings) == PROJECT_ROOT / "workspace"


def test_absolute_workspace_root_respected(settings):
    tweaked = dataclasses.replace(settings, workspace_root="D:/projects/other")
    assert str(workspace_path(tweaked)) == "D:\\projects\\other"


async def test_builder_scopes_to_project_dir(settings, tmp_path):
    from agents.builder import build_builder_agent

    project = tmp_path / "my-app"
    tm = TestModel(call_tools=[], custom_output_args={
        "summary": "s", "files_changed": [], "tests_run": False,
        "tests_passed": None, "follow_ups": [],
    })
    agent = build_builder_agent(settings, model=tm, project_dir=project)
    assert project.exists()  # created on scoping
    result = await agent.run("hello")
    assert result.output.summary == "s"


VALID = (PROJECT_ROOT / "config" / "models.toml").read_text(encoding="utf-8")


def test_drive_root_workspace_warns():
    tweaked = VALID.replace('root = "workspace"', 'root = "D:/"')
    findings = check_models_toml(tweaked)
    assert any(f.level == "warn" and "ENTIRE drive" in f.message for f in findings)


def test_home_dir_workspace_warns():
    from pathlib import Path

    tweaked = VALID.replace('root = "workspace"', f'root = "{Path.home().as_posix()}"')
    findings = check_models_toml(tweaked)
    assert any(f.level == "warn" and "home directory" in f.message for f in findings)


def test_external_absolute_workspace_hints():
    tweaked = VALID.replace('root = "workspace"', 'root = "D:/projects/some-folder"')
    findings = check_models_toml(tweaked)
    assert any(f.level == "hint" and "outside the repo" in f.message for f in findings)


def test_relative_workspace_no_findings():
    findings = check_models_toml(VALID)
    assert not any("workspace" in f.message.lower() for f in findings)
