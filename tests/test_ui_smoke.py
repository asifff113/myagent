"""UI smoke tests via streamlit.testing AppTest — no browser, no API calls."""

import pytest
from streamlit.testing.v1 import AppTest

PAGES = [
    "ui/pages/dashboard.py",
    "ui/pages/models_config.py",
    "ui/pages/prompts_config.py",
    "ui/pages/skills.py",
    "ui/pages/code.py",
]


def test_app_entry_renders():
    at = AppTest.from_file("app.py", default_timeout=30).run()
    assert not at.exception


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_error(page):
    at = AppTest.from_file(page, default_timeout=30).run()
    assert not at.exception, f"{page} raised: {at.exception}"


def test_models_page_shows_editor_and_save():
    at = AppTest.from_file("ui/pages/models_config.py", default_timeout=30).run()
    assert len(at.text_area) == 1
    assert any(b.label == "Save" for b in at.button)


def test_prompts_page_has_all_agent_tabs():
    at = AppTest.from_file("ui/pages/prompts_config.py", default_timeout=30).run()
    # one text area per agent prompt
    assert len(at.text_area) >= 5


def test_breaking_models_config_disables_save():
    at = AppTest.from_file("ui/pages/models_config.py", default_timeout=30).run()
    at.text_area[0].set_value("not [ valid toml").run()
    assert not at.exception
    save = next(b for b in at.button if b.label == "Save")
    assert save.disabled
    assert at.error  # the block finding is displayed
