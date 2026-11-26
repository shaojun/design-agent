"""The unified server starts only configured chat adapters and owns their lifetime."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from design_agent.config import Settings
from design_agent.surfaces.chat import run_chat_adapters


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({}, []),
        ({"feishu_app_id": "test-app", "slack_bot_token": "test-bot"}, []),
        (
            {
                "feishu_app_id": "test-app",
                "feishu_app_secret": "test-secret",
                "feishu_tenant_key": "test-tenant",
                "feishu_workspace_root": "workspace/feishu",
                "slack_bot_token": "test-bot",
                "slack_app_token": "test-socket",
            },
            ["feishu", "slack"],
        ),
        (
            {
                "slack_bot_token": "test-bot",
                "slack_signing_secret": "test-sign",
                "slack_transport": "http",
            },
            ["slack"],
        ),
    ],
)
async def test_start_and_stop_configured_adapters(
    monkeypatch: pytest.MonkeyPatch,
    config: dict[str, str],
    expected: list[str],
) -> None:
    processes = []

    async def launch(*_args, **_kwargs):
        done: asyncio.Future[int] = asyncio.get_running_loop().create_future()
        process = SimpleNamespace(pid=123, returncode=None)
        process.send_signal = lambda _signal: done.set_result(0)

        async def wait() -> int:
            return await asyncio.shield(done)

        process.wait = wait
        processes.append(done)
        return process

    spawn = AsyncMock(side_effect=launch)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    for name in (
        "FEISHU_APP_ID",
        "FEISHU_APP_SECRET",
        "FEISHU_TENANT_KEY",
        "SLACK_BOT_TOKEN",
        "SLACK_APP_TOKEN",
        "SLACK_SIGNING_SECRET",
        "SLACK_TRANSPORT",
        "SLACK_HTTP_PORT",
        "DESIGN_AGENT_API_PORT",
    ):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None, **config)
    async with run_chat_adapters(settings):
        await asyncio.sleep(0)
        assert [call.args[-1] for call in spawn.await_args_list] == expected
        for call in spawn.await_args_list:
            if call.args[-1] == "feishu":
                assert call.kwargs["env"]["DESIGN_AGENT_WORKSPACE_ROOT"] == "workspace/feishu"
            if call.args[-1] == "slack" and settings.slack_transport == "http":
                assert call.kwargs["env"]["DESIGN_AGENT_API_PORT"] == "8081"
    assert all(done.done() for done in processes)


async def test_failed_adapter_restarts_and_is_stopped_on_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from design_agent.surfaces import chat

    for name in ("FEISHU_APP_ID", "FEISHU_APP_SECRET", "FEISHU_TENANT_KEY", "SLACK_TRANSPORT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(chat, "_RESTART_DELAY_SECONDS", 0)
    restarted = asyncio.Event()
    shutdown: asyncio.Future[int] = asyncio.get_running_loop().create_future()

    async def wait_for_shutdown() -> int:
        return await asyncio.shield(shutdown)

    calls = 0

    async def launch(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return SimpleNamespace(pid=123, returncode=1, wait=AsyncMock(return_value=1))
        restarted.set()
        return SimpleNamespace(
            pid=124,
            returncode=None,
            wait=wait_for_shutdown,
            send_signal=lambda _signal: shutdown.set_result(0),
        )

    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    settings = Settings(_env_file=None, slack_bot_token="test-bot", slack_app_token="test-socket")
    async with run_chat_adapters(settings):
        await asyncio.wait_for(restarted.wait(), timeout=1)
        assert calls == 2
    assert shutdown.result() == 0
