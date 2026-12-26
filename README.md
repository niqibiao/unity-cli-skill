<div align="center">

# unity-cli

**Zero-config AI coding agent skill & CLI for Unity Editor and Running Players**<br/>
**Built on the [Agent Skills](https://agentskills.io) standard — works with Claude Code, Codex, Cursor, GitHub Copilot, Antigravity, Gemini CLI, OpenCode, Windsurf, Cline & more**<br/>
**Powered by [unity-csharpconsole](https://github.com/niqibiao/unity-csharpconsole)**

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Unity](https://img.shields.io/badge/Unity-2022.3%20%2F%202023%20%2F%206000-black.svg?logo=unity)](https://unity.com/)
[![Agent Skills](https://img.shields.io/badge/Agent_Skills-agentskills.io-0ea5e9.svg)](https://agentskills.io)
[![Claude Code](https://img.shields.io/badge/Claude_Code-blueviolet.svg?logo=anthropic)](https://claude.ai/code)
[![Codex](https://img.shields.io/badge/Codex-black.svg?logo=openai&logoColor=white)](https://github.com/openai/codex)

62 package-owned built-ins (56 authoring commands across 6 domains + 6 control-plane commands), Unity Test Framework runner, live Player/IL2CPP debugging, and a full Roslyn C# REPL fallback — no MCP server config, no sidecar process, pure-stdlib Python.<br/>
Depends on **[unity-csharpconsole](https://github.com/niqibiao/unity-csharpconsole)** — a Roslyn-powered interactive C# REPL for Unity.

[Quick Start](#-quick-start) · [Compatible Agents](#-compatible-agents) · [Usage](#-usage) · [Commands](#-commands) · [Custom Commands](#-custom-commands) · [Architecture](#️-architecture)

English | [中文](README_zh.md)

</div>

---

```text
You:    "Create 10 cubes in a circle and add Rigidbody to each"
Agent:  Done. 10 cubes created at radius 5, each with a Rigidbody component.
```

### ⚡ Why CLI + Agent Skill (Zero-Config MCP Alternative)

`unity-cli` exposes Unity Editor and Player automation through the open `SKILL.md` standard and a pure-stdlib Python CLI instead of a persistent MCP server:

- **Zero-config & no sidecar.** No per-client MCP JSON setup, no `pip`/`uv` install, and no extra daemon process — the HTTP service runs directly inside Unity Editor/Player.
- **Token-efficient progressive discovery.** Domain Index → Route Cards → Contract Bundle keeps unrelated command schemas out of context instead of loading 50+ tool schemas upfront.
- **Package-aligned contracts.** One fingerprint comparison resolves package-owned built-in and project custom contracts into a per-project machine cache with local preflight validation.
- **Unrestricted Roslyn C# REPL fallback.** Falls back to a full [Roslyn C# REPL](https://github.com/niqibiao/unity-csharpconsole) whenever no structured command or reusable snippet fits.
- **Unity workflow-aware.** Handles asset refresh, script compilation, Play Mode transitions, Domain Reloads (`cs refresh --wait`, `cs doctor`, `cs wait-ready`), and Unity Test Framework runs (`cs test`).
- **Debug running Players (Desktop / Mobile / Remote / IL2CPP + HybridCLR).** `--mode runtime` targets a running Development Player — inspect scenes, capture screenshots, record on-device Profiler traces, stream logs (`cs logs --background`), align build symbols (`cs compile-set`), and retrieve remote files (`cs pull`).
- **Self-evolving snippet library.** Project-local C# snippets with a REPL validation gate, usage tracking, and anti-rot health checks (`cs snippets doctor`).

### 🤖 Compatible Agents

`unity-cli` uses only standard [Agent Skills](https://agentskills.io) frontmatter (`name` + `description`) and an agent-agnostic pure-stdlib Python CLI that locates your Unity project by walking up from its own installed path. Dot-prefixed skill folders (`.agents/`, `.claude/`, etc.) are ignored by Unity's AssetDatabase.

| Status | Agents | Project Skill Directory |
|---|---|---|
| **Primary / Verified** | **Claude Code**, **OpenAI Codex CLI** *(automated routing evals run on Codex)* | `.claude/skills/unity-cli/` (Claude Code), `.agents/skills/unity-cli/` (Codex) |
| **Standard-Compatible via `npx skills`** | **Cursor**, **GitHub Copilot**, **Antigravity**, **Gemini CLI**, **OpenCode**, **Windsurf**, **Cline**, **Roo Code**, **Kiro CLI**, **Trae**, **Amp**, **Goose**, **Kilo Code**, and any other [Agent Skills](https://agentskills.io)-compatible agent | `.agents/skills/unity-cli/` (or agent-specific folder such as `.trae/skills/unity-cli/`, managed automatically by `npx skills`) |

### 🚀 Quick Start

> [!IMPORTANT]
> **Install scope = the Unity project, not global (`-g`).** Never install into your home or global skills directory. The bundled CLI locates its Unity project by walking up from its own installed path.

**1 · Install the `unity-cli` skill into your Unity project:**

```bash
cd path/to/your/UnityProject
npx skills add niqibiao/unity-cli-skill --copy
# Optional: target specific agent(s) non-interactively, e.g. -a claude-code -a codex -a cursor -a antigravity
```

`--copy` writes real files instead of symlinks so Git commits stay portable across Windows/macOS/Linux and the CLI always resolves the owning Unity project root. Without Node.js, you can manually copy `skills/unity-cli/` from this repository into `<UnityProject>/.agents/skills/unity-cli/` (or `.claude/skills/unity-cli/` for Claude Code).

**2 · Initialize:**

Ask your AI agent in natural language: **`"Set up unity-cli"`** (or **`"Run unity-cli setup"`**). It will ask for your confirmation before adding `com.zh1zh1.csharpconsole` to `Packages/manifest.json`.

**Prerequisites:** any [Agent Skills](https://agentskills.io)-compatible coding agent (for example [Claude Code](https://claude.ai/code), [Codex CLI](https://github.com/openai/codex), Cursor, GitHub Copilot, Antigravity, Gemini CLI, OpenCode, Windsurf, or Cline), Node.js for `npx` (optional if copied manually), Unity 2022.3 / 2023 / 6000 (Unity 6; tested on 2022.3 and 6000.0), and Python 3.10+.

<details>
<summary><strong>Development Player startup note</strong> (Unity 2022.3 / 2023 / 6000.0.0f1–6000.0.30f1)</summary>

Automatic startup via `[RuntimeInitializeOnLoadMethod]` works on Unity `6000.0.31f1+` and `6000.1+`. On Unity `2022.3.x`, `2023.x`, and `6000.0.0f1`–`6000.0.30f1`, Unity skips startup scanning for `.asmdef` assemblies constrained by `DEVELOPMENT_BUILD` ([UUM-85476](https://issuetracker.unity3d.com/product/unity/issues/guid/UUM-85476); fixed via `UUM-84208` in [6000.0.31f1](https://unity.com/releases/editor/whats-new/6000.0.31f1) and [6000.1.0f1](https://unity.com/releases/editor/whats-new/6000.1.0f1), not backported to `2022.3.x`), so call `Zh1Zh1.CSharpConsole.RuntimeInitializer.ConsoleInitialize()` on the main thread inside `#if DEVELOPMENT_BUILD` (for example in `MonoBehaviour.Awake()`).

</details>

### 💬 Usage

Tell your agent what you want:

```text
> Add a directional light and rotate it 45 degrees on X
> Find all "Enemy" objects and list their components
> Take a screenshot of the Scene View
> Start profiler recording with deep profiling
> Connect to the running Player on 192.168.1.20, stream its logs in the background, and pull the profiler capture
```

The agent discovers the smallest relevant command contract, verifies mutations, and writes C# only when a structured route does not fit.

#### 🧩 One skill, many subcommands

Everything ships in one skill (`unity-cli`):

| Subcommand | Description |
|---|---|
| `cs setup` | Install/version-check the Unity package |
| `cs status` / `cs health` | Inspect package and service state |
| `cs doctor` | Read-only reliability diagnosis (project, package, versions, service) |
| `cs wait-ready` | Poll until Unity Editor is genuinely ready after compile/reload |
| `cs list-commands` | Progressively discover package-owned contracts |
| `cs command --input` | Preflight and run one canonical command |
| `cs batch --input` | Preflight and run a command workflow in one request |
| `cs exec --file` | Run raw C# as the final fallback |
| `cs refresh` | Refresh assets and wait for compilation |
| `cs test` | Run Unity Test Framework tests and wait for results |
| `cs compile-set <zip\|URL>` | Decide what a player build's submissions compile against |
| `cs pull <path>` | Retrieve a file from the process being addressed |
| `cs logs [path]` | Follow a log file on the process being addressed, foreground or detached |
| `cs catalog sync` / `cs catalog list` | Maintain the shared custom-command shortlist |
| `cs snippets …` | Browse and maintain reusable C# snippets |

### 📦 Commands

The Unity package is the executable schema authority. The CLI does not maintain a second built-in argument/result manifest. Instead it combines the current package Registry Snapshot with a small schema-free routing overlay.

Progressive discovery has three stages:

```bash
# 1. Optional Domain Index: skip when the relevant domains are already clear
cs list-commands --offline --json

# 2. First live discovery: scoped Route Cards, still no argument/result schemas
cs list-commands \
  --domain objects --domain assets --tier core --json

# 3. Contract Bundle: selected contracts + one direct relation layer
cs list-commands --offline \
  --id gameobject/create \
  --id gameobject/get \
  --json
```

The first live discovery in an agent session performs one fingerprint comparison. Later queries use `--offline` and the validated project cache. `--refresh` forces a complete snapshot only when the user explicitly asks to update the command list.

#### Default authoring domains

| Domain | Scope |
|---|---|
| `editor` | Editor readiness, play mode, test runs, and Console diagnostics |
| `scene` | Scene discovery, loading, saving, and hierarchy |
| `objects` | GameObjects, components, transforms, and selection |
| `assets` | Project assets, materials, and ScriptableObjects |
| `prefabs` | Prefab creation, instantiation, inspection, and direct editing |
| `capture` | Scene/Game View capture and Profiler recording |

The six registry/session commands are visible only through the explicit control view:

```bash
cs list-commands --offline \
  --view control --domain control --tier control-plane --json
```

Execute the stable canonical ID; the package contract owns its internal wire route:

```json
{"id":"gameobject/create","args":{"name":"Wall","primitiveType":"Cube"}}
```

Pass the JSON through `cs command --json --input <file>`. Built-in and custom commands use the same package-owned preflight. The CLI rejects stale execution contracts, unknown arguments, invalid types/ranges, ambiguous selectors, and unsafe empty mutations before Unity runs them.

Scene and prefab hierarchy results report their node count and any truncation, including the 5000-node and depth-128 safety limits. Returned component type names include their namespace and can be reused as `typeName`. See the [command reference](skills/unity-cli/references/commands.md) for details.

`editor/menu.open` and `editor/window.open` are deny-policy intents, not executable contracts. Exact-ID discovery returns them as non-executing `denied` decisions; the skill will not bypass them through snippets or raw C#.

#### Snippets

| Action | Description |
|---|---|
| `list` / `show` / `search` | Discover reusable snippets |
| `use` | Run a snippet |
| `add` / `update` | Validate and maintain snippets |
| `deprecate` / `prune` | Retire snippets |
| `stats` / `doctor` | Audit usage and library health |

### 🔧 Custom Commands

Custom commands use the same package registry, canonical-ID discovery, preflight, and execution path as built-ins:

```bash
cs list-commands --view custom --json
cs list-commands --offline --view custom --id teamtools/build_room --json
```

See [unity-csharpconsole](https://github.com/niqibiao/unity-csharpconsole) for defining and registering them.

`cs catalog sync` writes a deterministic, version-controlled shortlist from a registry verified during that invocation. `cs catalog list` reads the shortlist offline; the current package Registry Snapshot remains execution authority.

### 🏗️ Architecture

```text
AI Agent
  └─ unity-cli skill
      └─ pure-stdlib Python CLI
          ├─ schema-free routing overlay
          ├─ fingerprint resolver + machine-local Registry Snapshot cache
          ├─ progressive discovery + package-contract preflight
          └─ HTTP bridge
              └─ com.zh1zh1.csharpconsole in Unity Editor/Player
                  ├─ package-owned registry (56 authoring + 6 control)
                  ├─ command handlers
                  └─ Roslyn compiler / REPL executor
```

The CLI dynamically imports its client core from the installed Unity package, so client and service stay on the same `major.minor` line. Project root and service port are auto-detected.

### ❓ Troubleshooting

> [!WARNING]
> The Unity-side service binds all interfaces without authentication — a trusted-LAN design (reaching a teammate's Editor is a feature). Do not expose the port to untrusted networks.

| Problem | Solution |
|---|---|
| `service: UNREACHABLE` | Open Unity Editor with the project loaded |
| `package: NOT FOUND` | Run `cs setup`, then let Unity resolve the package |
| Port conflict | The service advances to a free port; inspect `Temp/CSharpConsole/refresh_state.json` |
| Custom unavailable offline | Run one live `cs list-commands --view custom --json` |
| Version mismatch | Use `cs status`, then align package and CLI `major.minor` |

---

## License

[Apache-2.0](LICENSE)

---

If this skill saves you time, consider giving it a star. It helps others find it.
