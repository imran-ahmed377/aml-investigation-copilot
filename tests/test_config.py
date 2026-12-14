"""Settings and .env. The model SDK and LangSmith read os.environ, not Settings, so .env has to
reach os.environ too, or a key put in .env would never be used."""

import os

import pytest

from copilot.config import get_settings

# Stands in for ANTHROPIC_API_KEY or LANGSMITH_API_KEY, so the tests never touch a real key.
KEY = "COPILOT_TEST_PROVIDER_KEY"


# tmp_path is an empty temporary folder from pytest. monkeypatch changes things (folder,
# environment variables) and undoes them after the test. cache_clear() makes get_settings()
# read the settings again instead of returning the cached ones.
@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    """An empty working directory and fresh settings. load_dotenv writes straight into
    os.environ, which monkeypatch does not track, so the environment is restored by hand."""
    saved = dict(os.environ)
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()
    os.environ.clear()
    os.environ.update(saved)


# A value only in .env must reach BOTH os.environ (for libraries) and Settings.
def test_dotenv_reaches_the_environment(project_dir, monkeypatch):
    monkeypatch.delenv(KEY, raising=False)
    monkeypatch.delenv("REAL_AGENTS", raising=False)
    (project_dir / ".env").write_text(f"{KEY}=from-dotenv\nREAL_AGENTS=all\n")

    settings = get_settings()

    assert os.environ[KEY] == "from-dotenv", "libraries that read os.environ see .env"
    assert settings.real_agents == "all", "Settings still reads .env"


# A value set in the shell must win over the same value in .env.
def test_the_shell_wins_over_dotenv(project_dir, monkeypatch):
    monkeypatch.setenv(KEY, "from-shell")
    monkeypatch.setenv("REAL_AGENTS", "none")
    (project_dir / ".env").write_text(f"{KEY}=from-dotenv\nREAL_AGENTS=all\n")

    settings = get_settings()

    assert os.environ[KEY] == "from-shell"
    assert settings.real_agents == "none"
