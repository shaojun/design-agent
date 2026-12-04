"""`design-agent config`: known keys only, secrets never shown, other lines kept, mode 0600."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from design_agent.envfile import EnvFileError, generate, known_keys, read_env, view, write_env

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    shutil.copy(ROOT / ".env.example", tmp_path / ".env.example")
    return tmp_path


def test_every_setting_the_code_reads_is_documented() -> None:
    from design_agent.config import Settings

    documented = set(known_keys(ROOT))
    for name, field in Settings.model_fields.items():
        alias = field.validation_alias if isinstance(field.validation_alias, str) else None
        env = alias or f"DESIGN_AGENT_{name.upper()}"
        if name in {"live_tests", "runtime"} or env in {"DESIGN_AGENT_PROJECT_ROOT"}:
            continue
        aliases = getattr(field.validation_alias, "choices", None) or [env]
        assert any(str(a) in documented for a in aliases), f"{name} is not in .env.example"


def test_set_keeps_other_lines_masks_secrets_and_is_private(project: Path) -> None:
    (project / ".env").write_text("# mine\nUNRELATED=keep\nANTHROPIC_API_KEY=old\n")
    write_env(
        project, {"ANTHROPIC_API_KEY": "sk-new", "DESIGN_AGENT_MODEL": "anthropic:claude-opus-5-5"}
    )
    text = (project / ".env").read_text()
    assert text.startswith("# mine\nUNRELATED=keep\nANTHROPIC_API_KEY=sk-new\n")
    assert read_env(project)["DESIGN_AGENT_MODEL"] == "anthropic:claude-opus-5-5"
    if sys.platform != "win32":
        assert (project / ".env").stat().st_mode & 0o077 == 0
    rows = {row["name"]: row for row in view(project)}
    assert rows["ANTHROPIC_API_KEY"]["value"] == "set" and rows["ANTHROPIC_API_KEY"]["secret"]
    assert rows["DESIGN_AGENT_MODEL"]["value"] == "anthropic:claude-opus-5-5"
    assert "sk-new" not in str(view(project))


def test_unknown_keys_and_multiline_values_are_refused(project: Path) -> None:
    with pytest.raises(EnvFileError, match="not a setting"):
        write_env(project, {"SOMETHING_ELSE": "x"})
    with pytest.raises(EnvFileError, match="one line"):
        write_env(project, {"DESIGN_AGENT_MODEL": "a\nEVIL=1"})


def test_generate_fills_secrets_once(project: Path) -> None:
    assert generate(project, ["PAPER_BRIDGE_TOKEN"]) == ["PAPER_BRIDGE_TOKEN"]
    first = read_env(project)["PAPER_BRIDGE_TOKEN"]
    assert len(first) >= 32 and generate(project, ["PAPER_BRIDGE_TOKEN"]) == []
    assert read_env(project)["PAPER_BRIDGE_TOKEN"] == first


def test_a_comment_after_an_empty_value_is_not_the_value(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("A=            # what A is for\nB=#hex\nC=v # note\n")
    assert read_env(tmp_path) == {"A": "", "B": "#hex", "C": "v"}


def test_access_token_mapping_is_generated_once_and_never_displayed(project: Path) -> None:
    name = "DESIGN_AGENT_ACCESS_TOKEN_CALLERS"
    assert generate(project, [name]) == [name]
    first = read_env(project)[name]
    token, caller = first.split(":")
    assert len(token) >= 32 and caller == "me"
    assert generate(project, [name]) == []
    assert read_env(project)[name] == first
    row = next(row for row in view(project) if row["name"] == name)
    assert row["secret"] and row["value"] == "set"
    assert token not in str(view(project))


def test_detailed_comments_do_not_replace_config_groups() -> None:
    keys = known_keys(ROOT)
    assert keys["DESIGN_AGENT_ACCESS_TOKEN_CALLERS"].group.startswith("15. inbound")
    assert keys["DESIGN_AGENT_A2A_INSTANCE_URL"].group.startswith("16. a2a")
    assert keys["DESIGN_AGENT_A2A_VERSION"].group == keys["DESIGN_AGENT_A2A_INSTANCE_URL"].group
    assert keys["DESIGN_AGENT_NACOS_URL"].group.startswith("17. nacos")


def test_a2a_instance_urls_load_new_names_and_legacy_aliases(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from design_agent.config import Settings

    old = {
        "DESIGN_AGENT_A2A_URL": "http://old-peer.example:8080",
        "DESIGN_AGENT_NACOS_CARD_URL": "https://old-shared.example",
    }
    new = {
        "DESIGN_AGENT_A2A_INSTANCE_URL": "http://peer.example:8080",
        "DESIGN_AGENT_NACOS_AGENT_CARD_URL": "https://shared.example",
    }
    for key in old | new:
        monkeypatch.delenv(key, raising=False)

    path = project / ".env"
    path.write_text("".join(f"{key}={value}\n" for key, value in old.items()))
    legacy = Settings(_env_file=path)
    assert (legacy.a2a_instance_url, legacy.nacos_agent_card_url) == tuple(old.values())

    write_env(project, new)
    settings = Settings(_env_file=path)
    assert (settings.a2a_instance_url, settings.nacos_agent_card_url) == tuple(new.values())


def test_access_token_mapping_loads_from_env_file(project: Path) -> None:
    from design_agent.config import Settings

    (project / ".env").write_text(
        "DESIGN_AGENT_ACCESS_TOKEN_CALLERS=secret-a:alice, secret-b:bob\n"
    )
    settings = Settings(_env_file=project / ".env")
    assert settings.access_token_callers_map() == {"secret-a": "alice", "secret-b": "bob"}
    assert "secret-a" not in repr(settings)


@pytest.mark.parametrize("value", ["secret", "secret:", ":alice", "a:alice,a:bob", "a:b:c"])
def test_malformed_access_token_mapping_is_rejected_without_secrets(value: str) -> None:
    from design_agent.config import Settings

    settings = Settings(_env_file=None, access_token_callers=value)
    with pytest.raises(ValueError, match="requires unique token:caller pairs") as error:
        settings.access_token_callers_map()
    assert value not in str(error.value)
