# Customization

The self-hosted management API writes the files that the agent normally reads at startup.

For a registered peer, use the origin of its Nacos A2A runtime endpoint. See the [instance Web API guide](instance-webapi.zh-CN.md).

## Self-hosted management API

`design-agent serve` exposes the management API at `/api/customizations` and retains the
`/admin/customizations` alias. The central admin portal authorizes operators and proxies calls
without an Agent management token. Both route prefixes also accept direct requests on a trusted
network. Use network or gateway access controls to keep these routes away from untrusted clients.
The agent process needs write permission on the files and their parent directories. See
`/openapi.json` for the request and response schemas or open Swagger UI at `/docs`.

| Method and path under `/api/customizations` | Operation |
| --- | --- |
| `GET` at the prefix | Read the current files and skill list |
| `PUT /prompt` | Replace `instructions.md` using JSON `{"text":"…"}` |
| `DELETE /prompt` | Clear `instructions.md` while keeping the file |
| `PUT /skills/{name}` | Add or replace `skills/<name>/` using a multipart `file` containing a complete ZIP |
| `DELETE /skills/{name}` | Remove `skills/<name>/` |
| `PUT /mcp` | Replace `config/mcp.toml` using JSON `{"text":"…"}` with the full TOML content |
| `DELETE /mcp` | Remove `config/mcp.toml` |
| `PUT /model` | Replace the lead model, endpoint and key in the project `.env` |

Send `model` as a registered `provider:model` ID and `api_key` as the key for that endpoint.
For example, use `{"model":"anthropic:claude-opus-5-5","base_url":null,"api_key":"YOUR_KEY"}`
for native Claude. For DeepSeek, use `openai:deepseek-flash` with
`"base_url":"https://api.deepseek.com"`. Omit `base_url` or send `null` to clear the previous
override. Every update requires a key, which is write-only. The read endpoint returns the saved
model ID and Base URL. The save checks model compatibility locally. It does not contact the provider.

The API writes `DESIGN_AGENT_MODEL`, `DESIGN_AGENT_MODEL_BASE_URL` and
`DESIGN_AGENT_MODEL_API_KEY`. The new key applies to the lead model and roles that use the
same model. Roles configured with different models retain their settings. Existing provider keys
and `DESIGN_AGENT_MODEL_API_KEY_ENV` still work when the direct key is unset. If a configured
`DESIGN_AGENT_MODEL_EFFORT` is incompatible with the new model, clear it to use the model's default
or choose an effort the new model supports.

Process environment values take precedence over `.env`. If the service manager supplies a
different value for one of these three settings, the API returns HTTP 409 and the manager
must update its own configuration. This includes Compose deployments using `env_file:` to
inject these settings. When updating the host-side Compose env file, recreate the service to
apply it. For API-managed model settings, let the application read them from its writable
project `.env`. The application replaces that file atomically, so mount a writable directory
when persisting it in a container.

A ZIP can contain `SKILL.md` at its root or inside one directory named for the skill.
Use matching `name` and `description` frontmatter. Include scripts, references, images and
fonts in the same ZIP for self-hosting. Replacing a skill removes files omitted by the new ZIP.
The API accepts up to 64 MiB compressed and unpacked, and up to 512 ZIP entries. The agent
discovers skills under `/skills/` and stages them under `/workspace/skills/<name>/`. Vendored
skills and skills with existing split binary assets are managed through the repository.

Use the [MCP TOML example](../config/mcp.example.toml) for server declarations. Add servers
with `[servers.<name>]`, set `include_tools` to restrict their tools, and remove a table to
delete its server. Keep credential values on the host and refer to them via `headers_env`.
Paper uses its own settings.

Schedule edits while the agent is idle. Skills are written to the live filesystem immediately.
After adding, updating or deleting content, restart the application and any enabled adapters
through your external system, using the procedure for your binary, Docker container or systemd
service. A new thread reads the updated skill catalog.
Existing threads can retain cached skill metadata in their checkpoints. Back up the files
before making changes when you need a rollback.

The bundled Compose image copies these files into the container and runs the agent as a
non-root user. To enable writes in Docker, the deployer needs to provide writable paths for
the files and directories above. If changes are saved only in the container's writable layer,
recreating the container from an image discards them. The bundled Compose configuration
leaves persistence of these paths to the deployer.

The [ARC test client](../scripts/arc-a2a-test-client/README.md) provides a local demo for this
API. The production management backend can call the same endpoints directly and relay
them to its browser console through its existing origin.

## Brand

`workspace/brand/` (Git-ignored) holds your pack: `brand.toml`, `tokens.json`, `fonts.toml`,
`voice.md`, `graphic-language.md`, `logos/`. The schema is `src/design_agent/brand/schema.py`; the
sample pack in `examples/brands/example-studio/` shows every field. `uv run design-agent brand
validate` checks it and `brand css` regenerates `tokens.css`. The [brand-onboarding
skill](../.agents/skills/brand-onboarding/SKILL.md) builds a pack from your sources.

Colour roles: `design.roles.light` and `design.roles.dark` in `tokens.json` name the token for each
role (`ground`, `ink`, `accent`, `muted`, `quiet`, `rule`, and a `series` list). Charts and diagrams
use them; a role you leave out is measured from the palette.

Fonts: each family in `fonts.toml` points at an open font in `fonts/` or a licensed file in
`private-fonts/` (Git-ignored), and `family` is the name inside the file (`fonts verify` checks it).
Web formats work: `tokens.css` declares `.woff2` and `.woff` faces with `@font-face`. Licensed fonts
reach the sandbox as deployment files (MDA) or a read-only mount (self-hosted), never through Git.

## Instructions and skills

Two folders hold skills. `.agents/skills/` is for coding agents working on this repo (onboarding,
brand setup, deploy, evals); `skills/` is what the agent itself reads at work.

- `instructions.md` is the always-loaded prompt: identity, how the agent works, delivery and
  approval rules, how it talks. Keep it short; the budget test fails past about 8k tokens.
- `skills/<name>/SKILL.md` are workflows the agent opens when a job needs them. Add one for a
  format your team makes often (a newsletter header, a conference kit): a one-line "when to use"
  description, steps, sizes, the gates to run, and links to `references/` for depth. Keep the
  folder to text for MDA. Context Hub takes only UTF-8, so for MDA place fonts and images in
  `skill-binaries/<name>/`. Self-hosted skills can carry binaries in their own folder.
- Rules come with evidence or are phrased as defaults; brand facts belong in the brand pack, not
  in skills.

## Learning

After a job the agent can save what it learned for the skill it used (`save_observations`), or
have a quick helper propose observations (`learn_from_job`). Before a similar job it reads them and
rates the ones that helped. Observations live in the deployment's store and are notes the agent
weighs, never rules. Turn it off with `DESIGN_AGENT_ENABLE_LEARNING=0`.

## Traces

The agent reads its own LangSmith traces: `list_traces` finds runs by time, thread, trigger or
failure, and `read_trace` writes one run tree to the workspace with its errors and slowest steps.
Ask it in the thread ("why did the last render fail?") and it can look. It reads only the project
its runs are traced to, but every thread in it: turn it off with `DESIGN_AGENT_ENABLE_TRACES=0`
where people must not see each other's requests ([SECURITY.md](../SECURITY.md#trace-access)).

## MCP servers

[Integrations](integrations.md) sets up the hosted ones (Notion, Linear, GitHub, Figma and more) in
a few commands. Copy `config/mcp.example.toml` to `config/mcp.toml` and declare servers there. Every runtime names
their tools `{server}_{tool}`; the agent discovers them on demand, so many servers do not crowd its
context. Locally, header values come from your environment (`headers_env`); on MDA a server that
needs credentials names a workspace connection (`connection`), owned by the deployment or by each
person (`owner`). A local app's own server can run
over stdio (`transport = "stdio"` with a `command`) locally and self-hosted; MDA serves HTTP and SSE
only and leaves it out. A server that fails to load or errors leaves the rest working. Paper is
configured with `PAPER_*` instead ([Paper](partners/paper.md)), so do not declare a `paper` server.

## Settings

`uv run design-agent config show` lists every setting with its current value (secrets as set or
unset); `.env.example` documents each one.
