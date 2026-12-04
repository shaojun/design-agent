---
name: design-agent-customize
description: Change what Design Agent knows and does. Teach it a new deliverable with a runtime skill, change its instructions, design doctrine or checks, connect MCP servers and tools, or change models and cost caps. Use when someone wants it to make something new, follow a new rule, or use another tool.
---

# Customize Design Agent

Every kind of knowledge has one home. Find the owner before editing, so a fix lands once and every
asset after it follows:

| The change | Its home |
| --- | --- |
| Brand facts: colours, fonts, logos, voice, graphic language | `workspace/brand/` ([brand-onboarding](../brand-onboarding/SKILL.md)) |
| A deliverable or workflow the team asks for often | a runtime skill, `skills/<name>/SKILL.md` |
| Doctrine for every visual: hierarchy, type, colour, charts | `skills/design-wiki/references/` |
| Identity, delivery and approval rules, how it talks | `instructions.md` (a budget test fails past about 8k tokens) |
| A rule a machine can count | a check in `workspace/tools/` |
| A tool or data source | an MCP server in `config/mcp.toml` |
| A self-hosted chat client | `src/design_agent/surfaces/`; reuse the shared runtime and delivery adapter, as in [Feishu](../../../docs/feishu.md) |
| Which model plays which role, effort, budgets | `.env` settings; [Models](../../../docs/models.md) |

## Self-hosted management API

`design-agent serve` provides a [management API](../../../docs/customization.md#self-hosted-management-api)
that edits `instructions.md`, `config/mcp.toml`, `skills/<name>/` and the main model
settings in `.env` directly. A self-hosted skill ZIP can include scripts and binary assets.
The central admin portal authorizes operators and calls `/api/customizations` without an Agent
management token. Direct calls to `/api/customizations` and `/admin/customizations` are available
to clients on a trusted network.
For registered peers use the [Web API guide](../../../docs/instance-webapi.zh-CN.md) and target the Web API base URL of the selected runtime endpoint.
The model key is write-only in the API. If the deployment manager injects model settings into
the process environment, change them through that manager.
Schedule edits while the agent is idle. The deployment manager restarts the application and its
channel adapters after edits. Use a new thread to verify the updated skill catalog.

## Add a runtime skill

Feishu progress presentation lives in `surfaces/feishu/progress.py`: keep every lead tool call,
default-collapse the history, mark outcomes from tool results, and isolate card failures from
execution and delivery. Verify with `tests/unit/test_feishu_progress.py` and the Feishu contract
test before restarting an idle client. Whole-card updates can reset the local expanded state.

Start with the graphic the team asks for every week.

1. Read two skills close to it (`skills/stills/`, `skills/thumbnails/`) and `skills/design-wiki/SKILL.md`.
2. Create `skills/<name>/SKILL.md` as a real folder one level deep (MDA does not follow symlinks
   there). Frontmatter: `name` is the folder; `description` says when to use it, in the words
   people use when they ask. Body: what good looks like, sizes, steps, the checks to run. Put depth
   in `references/` and keep the body small. Text only: binary files (fonts, images) go in
   `skill-binaries/<name>/`, because Context Hub takes only UTF-8 text; the stager puts them back
   beside the skill in the sandbox.
3. No brand facts, colours or libraries from a CDN in the skill: the brand pack supplies them.
4. `uv run pytest -q tests/unit/test_taste_skills.py tests/unit/test_media_skills.py` checks
   frontmatter, size, links, and that every tool, script and check it names exists.
5. Try it with the request people actually send: `uv run design-agent ask "…"`. Look at the files.
6. Add an eval task if it matters ([design-agent-evals](../design-agent-evals/SKILL.md)), then
   redeploy ([design-agent-deploy](../design-agent-deploy/SKILL.md)).

Vendored skills (HyperFrames and LangSmith, listed in `skills-lock.json`) are never edited: override them in a
sibling skill of ours, or send the change upstream.

## Instructions, doctrine and checks

- Phrase rules as defaults with a reason, or as checks with evidence. A rule about the model is
  temporary; retest it when the model changes and delete what the new model outgrows.
- A rule a machine can count belongs in code, as a check, not in prose.
- After editing, run `uv run pytest -q`, then compare before and after with the evals.

## Tools

- **MCP servers:** copy `config/mcp.example.toml` to `config/mcp.toml` and declare servers. Locally,
  header values come from the environment (`headers_env`); on MDA a server that needs credentials
  names a workspace connection (`connection`), owned by the deployment or each person (`owner`).
  The example file has presets for Notion, Linear, GitHub, Figma and others
  ([integrations](../../../docs/integrations.md)). MDA serves HTTP and SSE only. Paper is configured
  with `PAPER_*`, not here ([Paper](../../../docs/partners/paper.md)).
- **Media keys:** `OPENAI_API_KEY` (images), `ELEVENLABS_API_KEY` (voice, music, sound effects),
  `GROQ_API_KEY` (transcription). For Alibaba images/voice/effects, set `DASHSCOPE_API_KEY`,
  `ALIYUN_OPENAI_BASE_URL`, `ALIYUN_DASHSCOPE_BASE_URL`, and explicitly select the media providers;
  see [Models](../../../docs/models.md). Chat model configuration does not configure media tools.
- **A new host tool** is code in `src/design_agent/tools/`: keys stay on the host and results drop
  into the sandbox as files. Follow the change discipline in `AGENTS.md`.

## A2A and service discovery

The self-hosted HTTP listener always mounts A2A 1.0. Override its advertised origin with
`DESIGN_AGENT_A2A_INSTANCE_URL`. Configure `DESIGN_AGENT_ACCESS_TOKEN_CALLERS` (`token:caller` pairs) for
authenticated A2A and HTTP calls and mask it in the configuration UI. Set both the advertised origin and
`DESIGN_AGENT_A2A_ALLOW_ANONYMOUS=true` to allow a shared anonymous A2A identity and output downloads.
When renaming an environment setting, update Settings, envfile generation/masking, doctor, examples,
clients and deployment files together; migrate loaded .env overrides before restarting an idle service.
Keep ordinary HTTP thread routes authenticated. Keep the adapter in `surfaces/a2a/`, reuse the shared runtime, and declare only
implemented input types and task behavior. Nacos 3.3 registration is optional; keep registry credentials
on the host, use an application account, and verify endpoint heartbeat and real SDK calls separately.
A2A progress lives in `surfaces/a2a/progress.py`: only expose tool names, lifecycle and elapsed time;
never arguments, raw tool results or exception bodies. Keep progress scoped to the active task thread
and isolate presentation failures. Card descriptions distinguish project surfaces from enabled instance
channels; `A2A_DOCUMENTATION_URL` can link deployment instructions. Explorer recovery must query or
subscribe to a known task id, never retry message submission automatically.
Run `tests/unit/test_a2a_progress.py`, `tests/contract/test_a2a_contracts.py` and `tests/unit/test_nacos_registry.py` after changes.
See [A2A and Nacos](../../../docs/a2a-nacos.md) for configuration and other harness adapters.

## Models and cost

`uv run design-agent config set DESIGN_AGENT_MODEL=provider:model`, then
`uv run design-agent test model`. `DESIGN_AGENT_JOB_BUDGET_USD` makes the agent ask before passing
a budget; `DESIGN_AGENT_HELPER_EFFORT_CAP` caps helpers' effort. More: [Customization](../../../docs/customization.md).

For DeepSeek or Alibaba Cloud Model Studio, use the exact registered `openai:` model id with
`DESIGN_AGENT_MODEL_BASE_URL` and `DESIGN_AGENT_MODEL_API_KEY_ENV`; see [Models](../../../docs/models.md).
Keep the named key on the host. A text ping does not verify vision or a tool-result round trip.
DeepSeek's adapter enables thinking and preserves/replays `reasoning_content` across tool calls,
streaming responses and saved history. Do not replace it with plain `ChatOpenAI`, which drops that
field. Effort defaults to `high`; the `look` role uses `low`, and `xhigh` maps to DeepSeek's `high`.
Do not substitute a Claude or GPT id to bypass the registry.

For OpenRouter Haiku, select `openai:anthropic/claude-haiku-5.5`, base URL
`https://openrouter.ai/api/v1`, and key variable `OPENROUTER_API_KEY`. This registry entry uses
Chat Completions and disables reasoning; do not claim native Anthropic features or enable
thinking without validating OpenRouter reasoning-history replay. See [Models](../../../docs/models.md).

When adding a chat model, update `config/prices.toml` with dated official sources and test token,
cache and context-tier estimates. Missing prices must remain visibly incomplete in cost summaries
and budget notices. The model meter excludes media and sandbox charges; never describe it as a
total-spend limit. DeepSeek peak rates and Qwen regional estimates are explained in Models.
