"""Write configuration through HTTP and restart the compiled agent against those files."""

from __future__ import annotations

import io
import shutil
import stat
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from fastapi.testclient import TestClient
from langchain_core.messages import BaseMessage
from pydantic import SecretStr
from pytest import MonkeyPatch

from design_agent.config import Settings
from design_agent.doctor import missing_model_key
from design_agent.models.factory import build_chat_model
from design_agent.runtime.local import LocalRuntime, build_local_runtime
from design_agent.runtime.sandbox import SandboxBinding, _with_skills
from design_agent.surfaces.api.app import create_app
from design_agent.testing.fakes import FolderSandbox, NullStaging
from design_agent.testing.scripted_model import RespondingChatModel, reply
from design_agent.tools.mcp import McpLoad, McpServer

ROOT = Path(__file__).resolve().parents[2]
MANAGEMENT = "/admin/customizations"
AUTH = {"Authorization": "Bearer test-token-for-customizations"}


def test_shared_prefix_and_legacy_alias_use_configured_management_bearer(tmp_path: Path) -> None:
    (tmp_path / "instructions.md").write_text("initial")
    canonical = "/api/customizations"
    assert (
        TestClient(create_app(tmp_path, Settings(_env_file=None))).get(canonical).status_code == 401
    )
    token = "fixture-management-token-for-customizations"
    client = TestClient(
        create_app(tmp_path, Settings(_env_file=None, customizations_token=SecretStr(token)))
    )
    headers = {"Authorization": f"Bearer {token}"}
    for prefix in (canonical, MANAGEMENT):
        assert client.get(prefix).status_code == 401
        rejected = client.put(f"{prefix}/prompt", headers=AUTH, json={"text": "shared"})
        assert rejected.status_code == 401
        assert rejected.headers["WWW-Authenticate"] == "Bearer"
        assert client.get(prefix, headers=headers).status_code == 200
        assert client.put(f"{prefix}/prompt", headers=headers, json={"text": "shared"}).json() == {
            "restart_required": True,
        }
    assert (
        client.get(canonical, headers=headers).json()
        == client.get(MANAGEMENT, headers=headers).json()
    )


def test_main_model_update_reloads_endpoint_and_write_only_key(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    for name in ("MODEL", "MODEL_BASE_URL", "MODEL_API_KEY", "MODEL_EFFORT"):
        monkeypatch.delenv(f"DESIGN_AGENT_{name}", raising=False)
    (tmp_path / "instructions.md").touch()
    env = tmp_path / ".env"
    env.write_text(
        "# Existing settings\nDEEPSEEK_API_KEY=legacy-test-key\n"
        "DESIGN_AGENT_MODEL_API_KEY_ENV=DEEPSEEK_API_KEY\n"
        "DESIGN_AGENT_MODEL=anthropic:claude-opus-5-5\n"
        "design_agent_model=anthropic:claude-sonnet-5-5\n"
    )
    client = TestClient(create_app(tmp_path))
    assert client.get(MANAGEMENT).json()["model"]["model"] == "anthropic:claude-sonnet-5-5"
    response = client.put(
        f"{MANAGEMENT}/model",
        json={
            "model": "openai:deepseek-flash",
            "base_url": "http://127.0.0.1:9999/v1",
            "api_key": "test-deepseek-key",
        },
    )
    assert response.json() == {"restart_required": True}
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    saved = Settings(_env_file=env)
    assert missing_model_key(saved) is None
    deepseek = build_chat_model(saved, project_root=tmp_path)
    assert deepseek.openai_api_base == "http://127.0.0.1:9999/v1"
    assert deepseek.openai_api_key.get_secret_value() == "test-deepseek-key"
    assert client.get(MANAGEMENT).json()["model"] == {
        "model": "openai:deepseek-flash",
        "base_url": "http://127.0.0.1:9999/v1",
    }
    assert "test-deepseek-key" not in client.get(MANAGEMENT).text

    restarted = TestClient(create_app(tmp_path))
    assert restarted.get(MANAGEMENT).json()["restart_required"] is False
    response = restarted.put(
        f"{MANAGEMENT}/model",
        json={"model": "anthropic:claude-opus-5-5", "api_key": "test-anthropic-key"},
    )
    assert response.json() == {"restart_required": True}
    saved = Settings(_env_file=env)
    assert saved.model_base_url is None
    anthropic = build_chat_model(saved, project_root=tmp_path)
    assert anthropic.model == "claude-opus-5-5"
    assert anthropic.anthropic_api_key.get_secret_value() == "test-anthropic-key"
    assert "DEEPSEEK_API_KEY=legacy-test-key" in env.read_text()


def test_main_model_rejects_invalid_or_overridden_updates_without_echoing_key(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setenv("DESIGN_AGENT_MODEL", "openai:deepseek-flash")
    client = TestClient(create_app(tmp_path))
    endpoint = f"{MANAGEMENT}/model"
    update = {"model": "anthropic:claude-opus-5-5", "api_key": "private-test-key"}
    assert client.put(endpoint, json=update).status_code == 409
    assert (
        client.put(endpoint, json={**update, "model": "openai:deepseek-flash"}).status_code == 422
    )
    malformed = client.put(endpoint, content='{"api_key":"private-test-key",')
    assert malformed.status_code == 422
    assert "private-test-key" not in malformed.text
    invalid = client.put(endpoint, json={**update, "api_key": ["private-test-key"]})
    assert invalid.status_code == 422
    assert "private-test-key" not in invalid.text
    assert not (tmp_path / ".env").exists()


def skill_zip(description: str, extra: str = "assets/sample.bin") -> bytes:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr(
            "demo-skill/SKILL.md", f"---\nname: demo-skill\ndescription: {description}\n---\n"
        )
        archive.writestr(f"demo-skill/{extra}", b"\x00\xff")
    return buffer.getvalue()


def test_customizations_persist_and_apply_to_existing_thread(
    tmp_path: Path, monkeypatch: Any
) -> None:
    shutil.copytree(ROOT / "examples/brands/example-studio", tmp_path / "brand")
    shutil.copytree(ROOT / "fonts", tmp_path / "fonts")
    (tmp_path / "instructions.md").write_text("Initial prompt marker", encoding="utf-8")
    (tmp_path / "skills" / "builtin-skill").mkdir(parents=True)
    (tmp_path / "skills" / "builtin-skill" / "SKILL.md").write_text(
        "---\nname: builtin-skill\ndescription: Repository skill\n---\n", encoding="utf-8"
    )
    (tmp_path / "skills" / "locked-skill").mkdir()
    (tmp_path / "skills" / "locked-skill" / "SKILL.md").write_text(
        "---\nname: locked-skill\ndescription: Vendored skill\n---\n", encoding="utf-8"
    )
    (tmp_path / "skills-lock.json").write_text('{"skills":{"locked-skill":{}}}', encoding="utf-8")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "mcp.toml").write_text(
        '[servers.docs]\nurl="https://docs.example/mcp"\ninclude_tools=["read", "search"]\n'
        '[servers.other]\nurl="https://other.example/mcp"\n',
        encoding="utf-8",
    )
    settings = Settings(
        _env_file=None,
        sandbox="host",
        workspace_root=tmp_path / "ws",
        brand_path=tmp_path / "brand",
        access_token_callers="test-token-for-customizations:tester",
    )  # type: ignore[call-arg]
    prompts: list[str] = []
    built: list[LocalRuntime] = []
    loaded: list[list[tuple[str, tuple[str, ...] | None]]] = []

    async def discover(servers: Sequence[McpServer]) -> McpLoad:
        loaded.append([(server.name, server.include_tools) for server in servers])
        return McpLoad([], {})

    monkeypatch.setattr("design_agent.surfaces.api.app.load_mcp_tools", discover)

    def model(messages: Sequence[BaseMessage]) -> Any:
        prompts.append(str(messages[0].content))
        return reply("ok")

    def build(settings_: Settings, root: Path, **kwargs: Any) -> LocalRuntime:
        sandbox = FolderSandbox(tmp_path / "sandbox")
        binding = SandboxBinding(
            name="folder",
            graph_backend=_with_skills(sandbox, root),
            sandbox=sandbox,
            staging=NullStaging(),
        )
        runtime = build_local_runtime(
            settings_,
            root,
            model=RespondingChatModel(respond=model),
            role_models={"helper": RespondingChatModel(respond=model)},
            binding=binding,
            **kwargs,
        )
        built.append(runtime)
        return runtime

    def client() -> TestClient:
        return TestClient(create_app(tmp_path, settings, build=build))

    def turn(api: TestClient, text: str, thread: str = "customization-thread") -> None:
        result = api.post(f"/threads/{thread}/messages", headers=AUTH, json={"text": text})
        assert result.status_code == 200, result.text

    with client() as api:
        assert MANAGEMENT in api.get("/openapi.json").json()["paths"]
        config = api.get(MANAGEMENT).json()
        assert {skill["name"]: skill["editable"] for skill in config["skills"]} == {
            "builtin-skill": True,
            "locked-skill": False,
        }
        turn(api, "First message")
        assert "Initial prompt marker" in prompts[-1]
        assert api.put(MANAGEMENT + "/prompt", json={"text": "Updated prompt marker"}).is_success
        assert (tmp_path / "instructions.md").read_text() == "Updated prompt marker"
        assert api.delete(MANAGEMENT + "/skills/builtin-skill").is_success
        assert api.delete(MANAGEMENT + "/skills/locked-skill").status_code == 409
        skill_dir = tmp_path / "skills" / "demo-skill"
        assert api.put(
            MANAGEMENT + "/skills/demo-skill",
            files={"file": ("skill.zip", skill_zip("Version one", "obsolete.txt"))},
        ).is_success
        assert (skill_dir / "obsolete.txt").is_file()
        assert api.put(
            MANAGEMENT + "/skills/demo-skill",
            files={"file": ("skill.zip", skill_zip("Version two"))},
        ).is_success
        assert not (skill_dir / "obsolete.txt").exists()
        assert (skill_dir / "assets" / "sample.bin").read_bytes() == b"\x00\xff"
        mcp_text = (
            '[servers.docs]\nurl="https://updated.example/mcp"\ninclude_tools=["search"]\n'
            '[servers.new]\nurl="https://new.example/mcp"\n'
        )
        result = api.put(MANAGEMENT + "/mcp", json={"text": mcp_text})
        assert result.json()["restart_required"]
        assert (tmp_path / "config" / "mcp.toml").read_text() == mcp_text
        for invalid in (
            "[servers.docs",
            "[servers]\ndocs=3",
            '[servers.paper]\nurl="https://paper.example/mcp"',
        ):
            assert api.put(MANAGEMENT + "/mcp", json={"text": invalid}).status_code == 422
        assert (tmp_path / "config" / "mcp.toml").read_text() == mcp_text
        assert (
            api.put(
                MANAGEMENT + "/skills/demo-skill",
                files={"file": ("skill.zip", skill_zip("Invalid", "../escape"))},
            ).status_code
            == 422
        )
        assert "Version two" in (skill_dir / "SKILL.md").read_text()
        assert loaded[0] == [("docs", ("read", "search")), ("other", None)]

    with client() as api:
        status = api.get(MANAGEMENT).json()
        assert not status["restart_required"]
        assert loaded[-1] == [("docs", ("search",)), ("new", None)]
        turn(api, "Same thread after restart")
        assert "Updated prompt marker" in prompts[-1]
        turn(api, "New thread after restart", thread="after-update")
        assert "Version two" in prompts[-1] and "Version one" not in prompts[-1]
        assert "builtin-skill" not in prompts[-1]
        manifest = built[-1].components.manifest
        asset = next(a for a in manifest.assets if a.destination.name == "sample.bin")
        assert str(asset.destination) == "/workspace/skills/demo-skill/assets/sample.bin"
        assert asset.source.read_bytes() == b"\x00\xff"
        assert api.delete(MANAGEMENT + "/skills/demo-skill").json()["restart_required"]
        assert not skill_dir.exists()
        assert api.delete(MANAGEMENT + "/prompt").is_success
        assert (tmp_path / "instructions.md").read_text() == ""
        assert api.delete(MANAGEMENT + "/mcp").is_success
        assert not (tmp_path / "config" / "mcp.toml").exists()

    with client() as api:
        turn(api, "New thread after deleting the configuration", thread="after-delete")
        assert "demo-skill" not in prompts[-1] and "Updated prompt marker" not in prompts[-1]
        assert not any(
            "demo-skill" in a.destination.parts for a in built[-1].components.manifest.assets
        )
        assert loaded[-1] == []
