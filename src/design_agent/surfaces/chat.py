"""Run configured chat adapters alongside the self-hosted API."""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from design_agent.config import Settings
from design_agent.surfaces.slack.bolt_app import THREAD as SLACK_THREAD

_LOGGER = logging.getLogger(__name__)
_RESTART_DELAY_SECONDS = 30
_STOP_TIMEOUT_SECONDS = 10


def is_chat_thread(thread_id: str) -> bool:
    return thread_id.startswith("feishu:") or SLACK_THREAD.fullmatch(thread_id) is not None


async def _stop(name: str, process: asyncio.subprocess.Process) -> None:
    with suppress(ProcessLookupError):
        if process.returncode is None:
            process.send_signal(signal.SIGINT if os.name == "posix" else signal.SIGTERM)
    try:
        await asyncio.wait_for(process.wait(), timeout=_STOP_TIMEOUT_SECONDS)
    except TimeoutError:
        _LOGGER.warning("%s adapter did not stop in %s seconds", name, _STOP_TIMEOUT_SECONDS)
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()


async def _supervise(name: str, env: dict[str, str]) -> None:
    while True:
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "design_agent.cli",
                name,
                env=env,
                start_new_session=os.name == "posix",
            )
        except OSError as error:
            _LOGGER.warning("Could not start %s adapter (%s)", name, type(error).__name__)
        else:
            _LOGGER.info("Started %s adapter (pid %d)", name, process.pid)
            try:
                code = await process.wait()
            except asyncio.CancelledError:
                await _stop(name, process)
                raise
            if code == 0:
                _LOGGER.info("%s adapter stopped", name)
                return
            _LOGGER.warning("%s adapter exited (%d)", name, code)
        _LOGGER.info("Retrying %s adapter in %s seconds", name, _RESTART_DELAY_SECONDS)
        await asyncio.sleep(_RESTART_DELAY_SECONDS)


@asynccontextmanager
async def run_chat_adapters(settings: Settings) -> AsyncIterator[None]:
    supervisors: list[asyncio.Task[None]] = []
    slack_http = settings.slack_transport == "http"
    slack_credentials = settings.slack_signing_secret if slack_http else settings.slack_app_token
    feishu_credentials = (
        settings.feishu_app_id,
        settings.feishu_app_secret,
        settings.feishu_tenant_key,
    )
    try:
        for name, configured in (
            ("feishu", all(feishu_credentials)),
            ("slack", bool(settings.slack_bot_token and slack_credentials)),
        ):
            if not configured:
                continue
            env = os.environ.copy()
            if name == "feishu" and settings.feishu_workspace_root is not None:
                env["DESIGN_AGENT_WORKSPACE_ROOT"] = str(settings.feishu_workspace_root)
            if name == "slack" and slack_http:
                if settings.slack_http_port == settings.api_port:
                    _LOGGER.error(
                        "Slack HTTP requires SLACK_HTTP_PORT different from DESIGN_AGENT_API_PORT"
                    )
                    continue
                env["DESIGN_AGENT_API_PORT"] = str(settings.slack_http_port)
            supervisors.append(asyncio.create_task(_supervise(name, env), name=f"{name}-adapter"))
        yield
    finally:
        for supervisor in supervisors:
            supervisor.cancel()
        await asyncio.gather(*supervisors, return_exceptions=True)
