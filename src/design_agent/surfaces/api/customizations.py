"""Write the self-hosted agent's configuration files on behalf of its management system."""

from __future__ import annotations

import stat
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Lock
from typing import Annotated

import yaml
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from design_agent.config import Settings
from design_agent.skills_lock import load_lock
from design_agent.surfaces.api.model_customization import (
    ModelConfig,
    ModelUpdate,
    ModelUpdateRoute,
    read_model,
    update_model,
)
from design_agent.surfaces.api.skill_upload import (
    MAX_SKILL_BYTES,
    SKILL_NAME,
    extract_skill,
    skill_description,
)
from design_agent.tools.mcp import CONFIG, parse_servers
from design_agent.tools.paper import SERVER as PAPER_SERVER
from design_agent.workspace.manifest import SKILL_TEMP_PREFIX


class TextUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=1_048_576)


class CustomizationStatus(BaseModel):
    restart_required: bool


class SkillConfig(BaseModel):
    name: str
    description: str
    editable: bool


class CustomizationConfig(CustomizationStatus):
    prompt: str
    mcp: str
    skills: list[SkillConfig]
    model: ModelConfig


def _replace_text(path: Path, text: str) -> None:
    # Replace the target in its own directory so the rename stays on the same filesystem.
    path = path.resolve()
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        draft = Path(temporary.name)
    try:
        draft.write_text(text, encoding="utf-8")
        draft.chmod(mode)
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)


def customization_router(project_root: Path, settings: Settings) -> APIRouter:
    router = APIRouter(tags=["Agent customizations"])
    instructions = project_root / "instructions.md"
    mcp = project_root / CONFIG
    skills = project_root / "skills"
    env_file = project_root / ".env"
    lock = Lock()
    restart_required = False

    def status(*, changed: bool = False) -> CustomizationStatus:
        nonlocal restart_required
        restart_required |= changed
        return CustomizationStatus(restart_required=restart_required)

    def editable(path: Path) -> bool:
        lock_path = project_root / "skills-lock.json"
        vendored = load_lock(project_root).get("skills", {}) if lock_path.is_file() else {}
        return (
            path.name not in vendored
            and not (project_root / "skill-binaries" / path.name).exists()
            and not path.is_symlink()
        )

    def skill_destination(name: str) -> Path:
        if len(name) > 64 or not SKILL_NAME.fullmatch(name):
            raise HTTPException(422, "Skill names use lowercase letters, digits and hyphens")
        path = skills / name
        if not editable(path):
            raise HTTPException(409, "This skill is vendored, split into skill-binaries, or linked")
        if path.exists() and not path.is_dir():
            raise HTTPException(409, "The skill path is occupied by a file")
        return path

    @router.get("", operation_id="readCustomizations", summary="Read agent settings")
    def read_customizations() -> CustomizationConfig:
        with lock:
            listed = []
            for skill in sorted(skills.glob("*/SKILL.md")):
                name = skill.parent.name
                try:
                    description = skill_description(skill, name)
                except (ValueError, OSError, yaml.YAMLError):
                    description = ""
                listed.append(
                    SkillConfig(name=name, description=description, editable=editable(skill.parent))
                )
            return CustomizationConfig(
                **status().model_dump(),
                prompt=instructions.read_text(encoding="utf-8"),
                mcp=mcp.read_text(encoding="utf-8") if mcp.is_file() else "",
                skills=listed,
                model=read_model(env_file, settings),
            )

    def set_model(body: ModelUpdate) -> CustomizationStatus:
        with lock:
            update_model(env_file, settings, body)
            return status(changed=True)

    router.add_api_route(
        "/model",
        set_model,
        methods=["PUT"],
        operation_id="setModel",
        route_class_override=ModelUpdateRoute,
    )

    @router.put("/prompt", operation_id="setInstructions", summary="Replace agent instructions")
    def set_prompt(body: TextUpdate) -> CustomizationStatus:
        with lock:
            _replace_text(instructions, body.text)
            return status(changed=True)

    @router.delete("/prompt", operation_id="clearInstructions")
    def clear_prompt() -> CustomizationStatus:
        # Keep the root file so startup still finds the checkout.
        return set_prompt(TextUpdate(text=""))

    @router.put("/skills/{name}", operation_id="putSkill", summary="Upload a skill ZIP")
    def put_skill(name: str, file: Annotated[UploadFile, File()]) -> CustomizationStatus:
        with lock:
            destination = skill_destination(name)
            if file.size is None or file.size > MAX_SKILL_BYTES:
                raise HTTPException(413, "Skill ZIP exceeds 64 MiB")
            with TemporaryDirectory(prefix=SKILL_TEMP_PREFIX, dir=skills) as temporary:
                draft = Path(temporary) / "draft"
                draft.mkdir()
                try:
                    extract_skill(file.file, draft, name)
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                previous = Path(temporary) / "previous"
                if destination.exists():
                    destination.rename(previous)
                try:
                    draft.rename(destination)
                except OSError:
                    if previous.exists():
                        previous.rename(destination)
                    raise
            return status(changed=True)

    @router.delete("/skills/{name}", operation_id="deleteSkill")
    def delete_skill(name: str) -> CustomizationStatus:
        with lock:
            destination = skill_destination(name)
            if not destination.is_dir():
                raise HTTPException(404, "Unknown skill")
            with TemporaryDirectory(prefix=SKILL_TEMP_PREFIX, dir=skills) as temporary:
                destination.rename(Path(temporary) / "previous")
            return status(changed=True)

    @router.put("/mcp", operation_id="setMcp", summary="Replace MCP configuration (TOML)")
    def set_mcp(body: TextUpdate) -> CustomizationStatus:
        try:
            servers = parse_servers(body.text)
        except (ValueError, TypeError, AttributeError, OverflowError) as exc:
            raise HTTPException(422, "Invalid MCP TOML configuration") from exc
        if any(server.name == PAPER_SERVER for server in servers):
            raise HTTPException(422, "Paper is configured with PAPER_MODE")
        with lock:
            _replace_text(mcp, body.text)
            return status(changed=True)

    @router.delete("/mcp", operation_id="clearMcp")
    def delete_mcp() -> CustomizationStatus:
        with lock:
            mcp.resolve().unlink(missing_ok=True)
            return status(changed=True)

    return router
