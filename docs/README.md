# Documentation

Every guide, by what you're trying to do. Working in Claude Code, Codex or Cursor? Each job also has
a step-by-step skill in [.agents/skills/](../.agents/skills/), and [AGENTS.md](../AGENTS.md) says
which one fits.

For marketing designers: [中文图解指南](guides/marketing-designer-guide.zh-CN.html) — when to use
Design Agent alongside manual design, video models or coding assistants, with daily scenarios and
all 36 runtime skills explained in plain language. A self-contained HTML document for offline reading.

## Set it up and make it yours

| Guide | Covers |
| --- | --- |
| [README](../README.md#get-started) | the five-minute demo and your first request |
| [CLI](cli.md) | every `design-agent` command |
| [Models](models.md) | providers, the LangSmith Gateway, roles, effort, cost |
| [Customization](customization.md) | brand packs, instructions, runtime skills, learning, MCP servers |
| [Integrations](integrations.md) | Notion, Linear, GitHub, Figma and other MCP servers, per person or shared |
| [Paper](partners/paper.md) | the shared canvas: local, bridged and off |
| [HyperFrames](partners/hyperframes.md) | the video engine and its vendored skills |

## Run it for your team

| Guide | Covers |
| --- | --- |
| [Deploy with MDA](deploy-mda.md) | publishing the sandbox, what ships, deploying, verifying |
| [Self-hosting](self-hosting.md) | Docker Compose, the HTTP API, your own Slack app, security |
| [A2A 与 Nacos 接入](a2a-nacos.md) | A2A 1.0、异构 harness、注册与发现、鉴权、测试 |
| [实例 Web API 接入指南](instance-webapi.zh-CN.md) | 注册、动态表单、实例隔离和接口示例 |
| [飞书接入](feishu.md) | 企业自建应用、长连接、权限、消息与附件收发 |
| [Paper hosted worker](partners/paper-hosted-worker.md) | Paper Desktop on a server for a deployed agent |
| [Operations](../OPERATIONS.md) | configuration, the sandbox, costs, troubleshooting, upgrades, backups |

## Know it's working

| Guide | Covers |
| --- | --- |
| [Evals](evals.md) | the design set, behaviors, graders, reports |

## How it's built

| Guide | Covers |
| --- | --- |
| [Product spec](spec.md) | what it's for, how it should behave, and the acceptance criteria |
| [Architecture](architecture/README.md) | the assembly, the lead and helpers, context, the sandbox, checks, keys |
| [Orchestration](architecture/orchestration.md) | background helpers, wake-ups, restarts, pipelines |
| [Context and failures](architecture/context-and-failures.md) | what the model sees, caching, cost, failure boundaries |
| [Surfaces](architecture/surfaces.md) | Slack progress and steering, the API, the CLI |
| [Upstream](upstream.md) | seams we work around and what we've asked for |
| [Official links](sources/official-links.md) | primary documentation for every external contract |

## Contribute

[Contributing](../CONTRIBUTING.md) · [Agent instructions](../AGENTS.md) · [Security](../SECURITY.md) ·
[Changelog](../CHANGELOG.md)
