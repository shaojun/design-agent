"""Independently deployed peers using the customization API."""

from pathlib import Path

from fastapi.testclient import TestClient

from design_agent.config import Settings
from design_agent.surfaces.api.app import create_app


def test_separate_peer_configs(tmp_path: Path) -> None:
    settings = Settings(_env_file=None)
    roots = [tmp_path / name for name in ("a", "b")]
    for root in roots:
        (root / "config").mkdir(parents=True)
        (root / "skills").mkdir()
        (root / "instructions.md").write_text("initial")
    a, b = [TestClient(create_app(root, settings)) for root in roots]
    swagger = b.get("/docs")
    assert swagger.status_code == 200
    assert "/openapi.json" in swagger.text
    paths = b.get("/openapi.json").json()["paths"]
    assert paths["/threads/{thread_id}/updates"]["get"]["security"] == [{"AgentBearer": []}]
    url = "/api/customizations"
    assert b.put(url + "/prompt", json={"text": "B only"}).is_success
    assert a.put(url + "/mcp", json={"text": "# A only\n[servers]"}).is_success
    assert b.get(url).json()["prompt"] == "B only"
    assert b.get(url).json()["mcp"] == ""
    assert a.get(url).json()["prompt"] == "initial"
    assert a.get(url).json()["mcp"] == "# A only\n[servers]"
