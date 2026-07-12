"""Builder — writes/edits/tests code inside the scoped ./workspace directory.

Capability choices (v2.9, Windows-friendly — no Node/npx required):
- FileSystem (harness): read/write/edit/search, hard-rooted at ./workspace.
- Shell (harness): allowlisted commands only (git, python, pytest, uv),
  denied operators and timeouts enforced by the harness. `git push` stays a
  human action in v1.
- GitHub hosted MCP: attached only when GITHUB_PERSONAL_ACCESS_TOKEN is set.
- CodeMode: wraps every tool into one sandboxed `run_code` tool so the model
  chains N tool calls in one round trip — the biggest single token-saver here.
"""

from __future__ import annotations

import os

from pydantic_ai import Agent
from pydantic_ai.capabilities import MCP
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai_harness.code_mode import CodeMode
from pydantic_ai_harness.filesystem import FileSystem
from pydantic_ai_harness.shell import Shell
from pydantic_ai_skills import SkillsCapability

from pathlib import Path

from core.config import PROJECT_ROOT, Settings
from core.model_registry import resolve_tier
from core.schemas import BuildResult

SKILLS_DIR = PROJECT_ROOT / "skills"

GITHUB_MCP_URL = "https://api.githubcopilot.com/mcp/"


def build_builder_agent(
    settings: Settings,
    model: Model | str | None = None,
    project_dir: Path | None = None,
    with_memory: bool = False,
) -> Agent[None, BuildResult]:
    """project_dir scopes the agent to one project; with_memory adds the
    persistent project-memory block + remember tool (used by the Code page)."""
    root = project_dir if project_dir is not None else settings.workspace_path()
    root.mkdir(parents=True, exist_ok=True)

    capabilities = [
        FileSystem(root_dir=root),
        Shell(
            cwd=root,
            # strict allowlist (denied_commands must be cleared — the harness
            # rejects mixing an allowlist with its default denylist)
            allowed_commands=["git", "python", "pytest", "uv"],
            denied_commands=[],
            default_timeout=120.0,
        ),
        SkillsCapability(directories=[SKILLS_DIR / "builder"]),
    ]

    github_token = os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN")
    if github_token:
        capabilities.append(MCP(GITHUB_MCP_URL, authorization_token=github_token))

    # CodeMode last: it wraps the tools above into one sandboxed run_code tool.
    # `remember` stays a native tool — models call it directly, and a one-line
    # note doesn't need a sandbox round trip.
    capabilities.append(CodeMode(tools=lambda ctx, tool_def: tool_def.name != "remember"))

    instructions = settings.prompt_for("builder")
    if with_memory:
        from core.memory import memory_instructions

        instructions = f"{instructions}\n\n{memory_instructions(root)}"

    # The output tool is named 'json' deliberately: gpt-oss models emit their
    # final structured answer as a call to a tool named 'json' (harmony-format
    # quirk) with a correctly-shaped payload. Naming the output tool to match
    # turns that from a token-burning retry loop into a first-try success —
    # and the name is harmless on every other model.
    from pydantic_ai import ToolOutput

    output_type = ToolOutput(BuildResult, name="json")

    agent = Agent(
        model if model is not None else resolve_tier("mid", settings),
        output_type=output_type,
        model_settings=ModelSettings(temperature=0.2),
        instructions=instructions,
        capabilities=capabilities,
        # open-weight models occasionally emit a malformed/unknown tool call;
        # give them room to read the error and self-correct
        retries=3,
    )

    if with_memory:
        from core.memory import append_memory

        @agent.tool_plain
        def remember(note: str) -> str:
            """Save one durable fact about this project for future sessions —
            a convention, decision, or gotcha. Keep it to one sentence."""
            append_memory(root, note)
            return "saved to project memory"

    return agent
