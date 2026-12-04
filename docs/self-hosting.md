# Self-hosting

Docker Compose runs Design Agent with its HTTP API and A2A, optional Slack and Feishu adapters,
Postgres for durability, and Docker for the sandbox computers.

## What you need

- A Linux host (or macOS with Docker Desktop) with Docker and Compose v2.24+.
- A model key ([Models](models.md)).
- For Slack: a Slack app you create (Socket Mode needs no public URL).

## Start

```bash
cp .env.example .env
uv run design-agent config set DESIGN_AGENT_MODEL=anthropic:claude-opus-5-5 ANTHROPIC_API_KEY
uv run design-agent config generate DESIGN_AGENT_ACCESS_TOKEN_CALLERS POSTGRES_PASSWORD
docker compose -f deploy/self-host/compose.yaml up -d --build
curl -s http://127.0.0.1:8080/health
```

Compose builds the sandbox image (`design-agent-sandbox:local`), starts Postgres, and runs the API
on `127.0.0.1:8080`. Put your brand pack in `workspace/brand/` and licensed fonts in
`private-fonts/`; both are mounted read-only.

`DESIGN_AGENT_ACCESS_TOKEN_CALLERS` is `token:caller,token:caller`. `config generate` writes one random token
for a caller named `me`; add one per person or service. Show your token with care: it is a
password. HTTP thread routes and A2A share the mapping by default. With an empty mapping, the
server still starts and serves health and the Agent Card. Protected requests return 401.

When upgrading, rename the former `DESIGN_AGENT_API_TOKENS` key to
`DESIGN_AGENT_ACCESS_TOKEN_CALLERS` in every loaded environment file and process environment
(including a separate `.env.a2a`). Keep the value unchanged. The old name is no longer read.
The example is organized into numbered groups; A2A and optional Nacos registration are separate.

## The API

| Request | Does |
| --- | --- |
| `POST /threads/{id}/messages` `{"text": "…"}` | runs one turn; returns `reply`, the thread's delivered `files`, and `working` (background work running) |
| `POST /threads/{id}/attachments` (multipart `files`) | puts up to 10 files (200 MiB each) in the thread's `/workspace/attachments/`; mention them in the next message |
| `GET /threads/{id}/updates?after=N` | what background work posted since cursor `N` (finished renders, check-ins) |
| `GET /threads/{id}/files/{name}` | downloads a delivered file |
| `GET /health` | liveness |

Ordinary thread routes need `Authorization: Bearer <token>`. A thread belongs to the caller who
started it; anyone else gets 404. A turn can take minutes (a render runs in the turn only when the
agent chose to wait); use a generous client timeout and poll `updates` for background work.

## A2A and Nacos

A2A 1.0 uses the same listener as the HTTP API. Set `DESIGN_AGENT_A2A_INSTANCE_URL` when clients need a
different origin, for example behind a reverse proxy or when registering with Nacos. Set
`DESIGN_AGENT_A2A_ALLOW_ANONYMOUS=true` together with an explicit `DESIGN_AGENT_A2A_INSTANCE_URL` to opt in
to a shared anonymous A2A identity, including its task space and output files. See [A2A and Nacos](a2a-nacos.md).

## Slack

Create a Slack app from `config/slack-manifest.example.yaml`, install it, and set
`SLACK_BOT_TOKEN` and `SLACK_APP_TOKEN` (Socket Mode) in `.env`. The next start picks up those
settings. For signed HTTP delivery, configure `SLACK_TRANSPORT=http` and `SLACK_SIGNING_SECRET`,
and route `/slack/events` to the Slack listener on `SLACK_HTTP_PORT` (8081 by default).
With Compose, include the signed HTTP override to publish that listener on loopback.

```bash
docker compose -f deploy/self-host/compose.yaml -f deploy/self-host/compose.slack-http.yaml up -d --build
```

When upgrading from separate Compose chat services, run Compose with `--remove-orphans` to
remove the old Slack and Feishu containers and keep one consumer per bot.

## Feishu

Set `FEISHU_APP_ID`, `FEISHU_APP_SECRET` and `FEISHU_TENANT_KEY` in `.env` to start the Feishu
adapter with the main service. See [飞书接入](feishu.md).

## Durability and restarts

- Conversations, the helper ledger, transcripts, check-ins, watches, pipeline memos, observations
  and delivery ledgers live in Postgres (`DATABASE_URL`, set by Compose).
- On start the server sweeps what a restart killed (helpers are reported interrupted on their
  thread's next turn and can be resumed from their saved transcripts) and re-arms check-ins; one
  that came due while it was down fires at once. The sweep repeats every 15 minutes.
- Sandbox containers and their per-thread volumes persist between turns; idle ones are stopped.
  By default, a 15-minute maintenance scan removes containers stopped for three days (using Docker's
  `State.FinishedAt`) and their workspaces. `DESIGN_AGENT_SANDBOX_RETENTION_SECONDS=0` disables removal. See
  [workspace retention](../OPERATIONS.md#the-sandbox-computer) for data loss and migration details.

## Security

- The agent starts sandbox containers through the host's Docker socket, which is root-equivalent on
  that host. Run the stack on a machine dedicated to it, or use LangSmith sandboxes instead
  (`DESIGN_AGENT_SANDBOX=langsmith`, `DESIGN_AGENT_SANDBOX_SNAPSHOT` from `sandbox publish`) and
  remove the socket mount.
- Sandbox containers run without network, with all capabilities dropped except file ownership,
  no new privileges, and CPU, memory and process limits.
- Keys stay in the agent process; the sandbox never receives credentials.
- The API binds to `127.0.0.1`. Put a TLS-terminating proxy in front of it before exposing it.

## Without Docker Compose

`uv sync --extra self-host --extra slack`, set `DATABASE_URL` (or leave it unset for SQLite files
in `workspace/state/`), build the sandbox image (`uv run design-agent sandbox build`), then run
`uv run design-agent serve`. Install `--extra feishu` as well if configuring a Feishu adapter.

## Local development

In VS Code, **Design Agent: Serve** runs the same entry point and its configured adapters.
Use `design-agent slack` or `design-agent feishu` to debug one adapter by itself. Stop the existing
consumer for the same app before starting another. See [.vscode/README.md](../.vscode/README.md).
