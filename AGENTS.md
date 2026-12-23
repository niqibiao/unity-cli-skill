# AGENTS.md

Cross-agent guidance for working in this repository. This is the canonical project
instruction file for Codex and other coding agents; `CLAUDE.md` imports it so shared
rules are maintained in one place.

## Project overview

`unity-cli` is a pure skill containing a thin, pure-stdlib Python CLI for driving the
Unity Editor/Player through the C# Console HTTP service
(`com.zh1zh1.csharpconsole`). There are no external dependencies or build step. It is
installed with `npx skills add niqibiao/unity-cli-skill --copy`; the bundled CLI runs
in place from `skills/unity-cli/scripts/cli/`.

## Invoking the CLI

Every skill invokes the CLI at the skill's own base directory. Run this form without
changing directory:

```bash
python "<SKILL_DIR>/scripts/cli/cs.py" <command> [args]
```

`<SKILL_DIR>` is the absolute base directory supplied when the skill loads. Do not
pass `--project` for normal use: `find_project_root()` walks up from both the current
working directory and the CLI's committed location (`__file__`) to find an `Assets/`
+ `ProjectSettings/` root. `--project <path>` is only an explicit override.

Use `--json` on `command`, `list-commands`, and `batch`, whose useful payload is
structured data. Other subcommands print an equivalent text form; add `--json` to
`exec` only when its structured envelope is specifically needed.

C# code for `exec` goes in a raw `.cs` file via `--file`. Structured parameters for
`command` and `batch` go in a JSON file via `--input`; never pass either inline.
Follow `skills/unity-cli/SKILL.md` for the mandatory scratch-file location and full
operational rules.

### Lifecycle and setup

- **Pre-setup:** `setup` and `status` use only the bundled stdlib CLI.
- **Post-setup:** the full CLI is available after
  `com.zh1zh1.csharpconsole` is installed and Unity resolves it.

`cs setup` writes the shared, version-controlled `Packages/manifest.json` when the
package is missing or `--update` is used. Explain the exact source and obtain user
approval before running a write-producing setup. When the package is already present,
setup only checks the CLI/package `major.minor` versions. Other commands locate and
cache the resolved package lazily, so setup is a convenience rather than a gate.

### Command-first principle

Prefer `cs command` whenever a built-in framework command covers the task. Use
`cs list-commands --domain <domain> --tier core --json` for the first discovery in
an agent session. This performs one live fingerprint comparison and fetches only a
missing or changed package-owned registry partition. Use `--offline` for subsequent
domain or exact-ID queries in the same agent session, and query `advanced` only
when needed. Use `--refresh` only when the user explicitly asks to update the
command list. Then check project custom commands and the snippet library before
falling back to ad-hoc `cs exec`.

Built-in and custom requests are preflighted from the resolved package-owned
contract before HTTP dispatch. Unknown arguments, missing requirements, invalid
types/ranges, ambiguous selectors, empty mutations, deny-policy actions, and
missing explicit session ids fail without executing Unity.

### Command map

| Command | Phase | Purpose |
|---------|-------|---------|
| `cs setup` | pre | Install/version-check the Unity package |
| `cs status` | pre | Package, connection, and version status |
| `cs exec --file FILE` | post | Execute raw C# as a fallback |
| `cs command --input FILE --json` | post | Run one framework command |
| `cs batch --input FILE --json` | post | Run multiple commands in one request |
| `cs health` | post | Check service health |
| `cs doctor` | pre/post | Read-only reliability diagnosis with findings |
| `cs wait-ready [--timeout N]` | pre/post | Wait until the service is genuinely ready |
| `cs refresh [--wait TIMEOUT] [--exit-playmode]` | post | Refresh assets and compile |
| `cs test [playmode] [--filter NAME] [--wait TIMEOUT]` | post | Run Unity Test Framework tests and wait for results |
| `cs compile-set <ZIP\|URL>` / `--skip` | post | Decide what a player build's submissions compile against |
| `cs pull PATH [--mode runtime] [-o FILE]` | post | Retrieve a file from the process being addressed |
| `cs logs [PATH] [--mode runtime] [--background]` | post | Follow a log file on the process being addressed; `--background` collects to a file until the target exits |
| `cs list-commands --offline … --json` | pre/post | Discover the validated cache or generated built-in fallback |
| `cs list-commands … --json` | post | Compare and progressively inspect the installed package registry |
| `cs catalog sync` / `cs catalog list` | post | Maintain the custom-command catalog |
| `cs snippets …` | post | Browse, run, and maintain reusable snippets |

## Architecture

```text
Agent harness
  └─ skills/unity-cli/SKILL.md (routing and operating rules)
      └─ scripts/cli/cs.py (argparse and handlers)
          ├─ registry_resolver.py (fingerprint, cache, generated fallback)
          ├─ command_discovery.py / command_preflight.py
          └─ core_bridge.py (dynamic csharpconsole_core import)
              └─ HTTP service in Unity Editor/Player
```

The CLI does not bundle `csharpconsole_core`. It resolves it from the installed Unity
package so client and service versions stay aligned:

1. A `file:` dependency in `Packages/manifest.json`.
2. `Library/PackageCache/com.zh1zh1.csharpconsole@*/Editor/ExternalTool~/console-client/`.

`ConsoleSession` wires the core client, command protocol, configuration, output, response parser, and HTTP transport into the CLI operations. To tolerate Unity domain reloads without duplicating mutations, `core_bridge.py` auto-retries once after one second **only** on confirmed pre-connect failures (`ConnectionRefusedError` / `ECONNREFUSED` / WinSock `10061`) where the request never reached Unity; timeouts, resets, and other post-connect transport failures are never auto-retried, and manual retries are safe only for idempotent reads or after confirming the request was never executed.

### Version and machine-local state

- The version source is `skills/unity-cli/scripts/cli/VERSION`; keep it in lockstep
  with release tag `vX.Y.Z`.
- `version_check.py` only checks compatibility. `cs.py` pins a plain git package
  source to the newest tag on the CLI's `major.minor` line when setup writes the
  manifest; `file:` sources, explicit fragments, and failed tag queries are left
  unpinned.
- **Future compatibility relaxation:** `version_check.is_aligned()`, `cs._exit_on_version_mismatch()`, and `reliability.py` currently hard-gate on `major.minor` (locked by `VersionGateTests` and `OfflineCheckTests`) because `core_bridge.py` dynamically imports `csharpconsole_core` from the installed package. Relaxing this smoothly to **major-version contract compatibility + capability-discovery degradation** requires: (1) keeping a stable `major` + `/health` `protocolVersion` hard gate while guaranteeing backwards-compatible `csharpconsole_core` imports across minor versions (`test_core_contract.py`), (2) degrading minor mismatches to a warning and relying on the live Registry Snapshot and `/health` fields for capability detection, and (3) updating `version_check.py`, `_pin_source_tag`, `reliability.py`, and the corresponding unit tests together.
- Package path, Registry Snapshot/fingerprints, and snippet usage statistics live
  in a per-project user cache
  (`%LOCALAPPDATA%\unity-cli\<project-key>\` on Windows or
  `$XDG_CACHE_HOME/unity-cli/<project-key>/` elsewhere), never in the project tree.
- The committed custom-command catalog and snippet audit remain project state; see
  the skill references for their exact locations.

## Repository structure

```text
skills/unity-cli/SKILL.md                 Skill entry and routing
skills/unity-cli/references/*.md          Topic-specific operating guidance
skills/unity-cli/scripts/cli/cs.py        CLI dispatcher
skills/unity-cli/scripts/cli/command_discovery.py
skills/unity-cli/scripts/cli/command_preflight.py
skills/unity-cli/scripts/cli/catalog_store.py
skills/unity-cli/scripts/cli/registry_*.py
skills/unity-cli/scripts/cli/routing_overlay.json
skills/unity-cli/scripts/cli/core_bridge.py
skills/unity-cli/scripts/cli/paths.py     Per-project cache paths
skills/unity-cli/scripts/cli/VERSION      Release version

dev/tests/*.py                            Unit suite
dev/tests/_paths.py                       Where the skill sits, stated once
dev/evals/                                Routing eval harness and oracles
dev/fixtures/                             Pinned registry snapshot the suite reads
dev/refresh_local_fixture.py              Regenerates that snapshot
```

Everything under `skills/unity-cli/` ships; there are no slash commands.
`npx skills add` copies that directory verbatim and honours no ignore file, so
the suite, the evals and their fixtures live in `dev/` instead, and nothing
shipped may name them -- `dev/tests/test_shipped_tree_is_self_contained.py`
holds that line.

## Testing

Run the pure-stdlib unit suite after CLI changes:

```bash
python -B -m unittest discover -s dev/tests -p "test_*.py" -v
```

There is no build or dependency-install step.

The suite stubs `csharpconsole_core`, so it cannot see the package's API move.
`test_core_contract.py` closes that seam by binding every call `core_bridge.py`
makes against a real core, and skips when it cannot find one. Point it at a
package to keep the gate live while working on both repositories:

```bash
export UNITY_CLI_CORE_DIR=/path/to/com.zh1zh1.csharpconsole/Editor/ExternalTool~/console-client
```

## Release process

For a requested `X.Y.Z` release:

1. Rename the pending `CHANGELOG.md` section to
   `## [X.Y.Z] - YYYY-MM-DD`, then add a fresh `## [Unreleased]` above it.
2. Set `skills/unity-cli/scripts/cli/VERSION` to bare `X.Y.Z`.
3. Commit the release changes.
4. Create local tag `vX.Y.Z`.

`.github/workflows/release.yml` extracts the matching changelog section for release
notes. Never push commits or tags without explicit user confirmation.

## Conventions

- Preserve pure stdlib Python; do not add dependencies or a build step.
- Prefer focused changes and keep agent-facing instructions concise.
- Machine-local state must never be written into the project tree.
- Never use `git push` without explicit user confirmation.
- Future long-running async editor operations (such as Player builds or UPM package operations) should reuse the existing `--wait` + operation/status polling pattern (`cs refresh --wait` / `cs wait-ready`, `cs test` / `editor/test.status`) rather than inventing ad-hoc polling flows.
