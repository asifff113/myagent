"""Project registry + memory layer tests — offline."""

import pytest
from pydantic_ai.models.test import TestModel

import core.memory as memory
import core.projects as projects
from core.config import load_settings

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture()
def settings():
    return load_settings()


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    """Redirect registry + sessions DB away from the real files."""
    monkeypatch.setattr(projects, "REGISTRY_PATH", tmp_path / "projects.toml")
    monkeypatch.setattr(memory, "SESSIONS_DB", tmp_path / "sessions.sqlite3")


# --- project registry --------------------------------------------------------

def test_add_and_list_external_folder(settings, tmp_path):
    proj = tmp_path / "my-app"
    proj.mkdir()
    name, error = projects.add_project(proj)
    assert error is None and name == "my-app"
    listed = projects.list_projects(settings)
    assert listed.get("my-app (external)") == proj.resolve()


def test_add_is_idempotent(tmp_path):
    proj = tmp_path / "repeat"
    proj.mkdir()
    first, _ = projects.add_project(proj)
    second, error = projects.add_project(proj)
    assert error is None and second == first
    assert len(projects.registered_projects()) == 1


def test_add_rejects_bad_paths(tmp_path):
    assert projects.add_project("relative/path")[1] is not None
    assert projects.add_project(tmp_path / "missing")[1] is not None
    import pathlib

    drive_root = pathlib.Path(tmp_path.anchor)
    assert "drive root" in projects.add_project(drive_root)[1]
    assert "home directory" in projects.add_project(pathlib.Path.home())[1]


def test_remove_project(tmp_path):
    proj = tmp_path / "gone"
    proj.mkdir()
    name, _ = projects.add_project(proj)
    projects.remove_project(name)
    assert projects.registered_projects() == {}


# --- project memory ------------------------------------------------------------

def test_memory_append_and_read(tmp_path):
    assert memory.read_memory(tmp_path) == ""
    memory.append_memory(tmp_path, "uses uv, not pip")
    memory.append_memory(tmp_path, "tests live in tests/")
    content = memory.read_memory(tmp_path)
    assert "uses uv, not pip" in content and "tests live in tests/" in content
    assert (tmp_path / ".myagent" / "memory.md").exists()


def test_memory_append_is_deduplicated(tmp_path):
    memory.append_memory(tmp_path, "uses uv, not pip")
    memory.append_memory(tmp_path, "uses uv, not pip")
    assert memory.read_memory(tmp_path).count("uses uv, not pip") == 1


def test_memory_instructions_embed_content(tmp_path):
    memory.append_memory(tmp_path, "never touch legacy/ folder")
    block = memory.memory_instructions(tmp_path)
    assert "never touch legacy/" in block and "remember" in block


def test_empty_memory_instructions_prompt_tool_use(tmp_path):
    assert "remember" in memory.memory_instructions(tmp_path)


# --- session persistence ---------------------------------------------------------

async def test_session_roundtrip_survives_restart(settings, tmp_path):
    from agents.builder import build_builder_agent

    tm = TestModel(call_tools=[], custom_output_args={
        "summary": "done", "files_changed": [], "tests_run": False,
        "tests_passed": None, "follow_ups": [],
    })
    project = tmp_path / "proj"
    agent = build_builder_agent(settings, model=tm, project_dir=project)
    result = await agent.run("first message")

    display = [{"role": "user", "text": "first message"}, {"role": "assistant", "text": "done"}]
    memory.save_session(project, result.all_messages(), display, 123)

    restored = memory.load_session(project)
    assert restored is not None
    assert restored["display"] == display
    assert restored["last_input_tokens"] == 123
    assert len(restored["messages"]) == len(result.all_messages())

    memory.clear_session(project)
    assert memory.load_session(project) is None


# --- builder memory wiring --------------------------------------------------------

async def test_builder_with_memory_injects_and_exposes_remember(settings, tmp_path):
    from agents.builder import build_builder_agent

    project = tmp_path / "proj"
    project.mkdir()
    memory.append_memory(project, "the API client retries twice")

    tm = TestModel(call_tools=[], custom_output_args={
        "summary": "s", "files_changed": [], "tests_run": False,
        "tests_passed": None, "follow_ups": [],
    })
    agent = build_builder_agent(settings, model=tm, project_dir=project, with_memory=True)
    result = await agent.run("hi")

    # remember is deliberately NOT wrapped by CodeMode — models call it directly
    tool_names = [t.name for t in tm.last_model_request_parameters.function_tools]
    assert "run_code" in tool_names
    assert "remember" in tool_names

    from pydantic_ai.messages import ModelRequest

    instructions = "\n".join(
        m.instructions for m in result.all_messages() if isinstance(m, ModelRequest) and m.instructions
    )
    assert "the API client retries twice" in instructions
