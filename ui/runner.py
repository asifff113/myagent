"""Async bridge between Streamlit (sync) and main.handle() (async).

Approval is two-phase (docs/ARCHITECTURE.md §3.3): the first run denies all
checkpoints, so a gated task stops cheaply after routing; the UI then shows
Approve/Cancel, and approval re-runs with the checkpoint pre-approved. The
duplicated routing call costs ~$0.0002 by design (nano tier).
"""

from __future__ import annotations

import asyncio

from core.config import Settings
from main import RunReport, handle
from tools.budget_ledger import Ledger

APPROVAL_MARKER = "needs your approval"


def run_task(task: str, settings: Settings, ledger: Ledger, *, approved: bool = False) -> RunReport:
    return asyncio.run(
        handle(task, settings, ledger, approve=(lambda reason: True) if approved else (lambda reason: False))
    )


def needs_approval(report: RunReport) -> bool:
    return report.stopped is not None and APPROVAL_MARKER in report.stopped
