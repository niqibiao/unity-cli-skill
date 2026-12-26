---
name: unity-cli
description: Drive a live Unity Editor or running Unity Player (desktop, mobile phone, or remote build). Use when a task must inspect, control, or change live Unity state — check Unity Console, logs, compile errors, or readiness; refresh assets; enter or exit Play Mode; inspect or modify scenes, GameObjects, components, transforms, prefabs, materials, ScriptableObjects, or project assets; run Unity tests; take screenshots or Profiler captures; execute C# inside Unity; connect to a running Player for runtime state, device info, logs, or file pull; or handle setup, status, snippets, and custom commands. Do not use for offline coding, code review, Q&A, or other tasks that do not interact with a live Unity Editor or Player.
---

# Unity CLI

One CLI (`cs`) drives the Unity Editor/Player. The default authoring surface is
grouped into six agent-facing domains so only the relevant schema enters context;
control-plane and project custom commands use explicit views.
`cs list-commands` is a control-plane CLI discovery operation, not the canonical
package contract `command/list`. Its CLI flags are never `command/list` arguments,
and discovery invocations must not be represented as canonical command routes.
Only use `command/list` when the user explicitly requests that package contract.
The records returned by discovery carry authoring, custom, or control-plane tiers.

## Running `cs`

`cs` below means:

```bash
python "<SKILL_DIR>/scripts/cli/cs.py"
```

`<SKILL_DIR>` is this skill's absolute base directory, supplied when the skill loads (i.e., the absolute directory containing this `SKILL.md`, such as `<project>/.agents/skills/unity-cli` or `<project>/.claude/skills/unity-cli`). Expand `cs` to that absolute command on every call and run it without changing directory.

Do not enumerate other skill installations or run `cs --help` to rediscover this
documented surface; this file and its returned Route Cards are complete for
routing.

Do not pass `--project` during normal use. The CLI locates the Unity project by
walking up from both the working directory and its own committed location.
`--project <path>` is only for deliberately targeting a different project.

The CLI runs in place; there is no bootstrap or copy step. `cs setup` is a
convenience, not a gate. If the package is absent or `--update` is used, setup
writes the shared `Packages/manifest.json`. Before any write-producing setup,
state the exact source it will add and obtain the user's approval. See
`references/setup.md`.

**Security boundary:** the Unity-side HTTP service binds all network interfaces without authentication (a trusted-LAN design), and `cs pull` can read any path the target process can read. Never expose service ports to untrusted networks (see `references/player.md`).

## Passing inputs

Never pass C# code or structured command parameters inline through the shell.
Write a file, then pass its absolute path:

- Raw C# for `exec` goes in a `.cs` file via `--file`.
- Structured parameters for `command` and `batch` go in a JSON file via
  `--input`.

The mandatory scratch directory is:

```text
<project-root>/Temp/CSharpConsole/AgentScratch/
```

This is inside Unity's managed `Temp/`, is not imported, and is normally ignored
by git. Always use the full absolute path. Name files for the semantic task and
overwrite the same file when revising it serially; use a random suffix only when
another agent is known to work on the same Unity project concurrently.

Scratch payloads are one-shot. Put reusable C# in the snippet library. Clean only
`AgentScratch/`; never delete `Temp/CSharpConsole/`, which contains service state.
Never write REPL payloads under `Assets/`: importing them can break project
compilation and prevent the service from restarting.

```bash
cs exec --file "<project-root>/Temp/CSharpConsole/AgentScratch/inspect-camera.cs"
cs command --json --input "<project-root>/Temp/CSharpConsole/AgentScratch/req-create-cube.json"
cs batch --json --input "<project-root>/Temp/CSharpConsole/AgentScratch/req-batch.json"
```

## REPL sessions

Use the same 2.6.x line for the CLI, package, and running services. For runtime execution, rebuild the Player after upgrading the Editor package. On a mismatch, stop and align versions before starting a new session.

`cs exec` and `cs snippets` without `--session` use a fresh id and request stateless execution. They retain no server session.

Keep the default one-shot mode for self-contained code. When later submissions
intentionally depend on variables, `using`s, types, or helpers created earlier,
generate one opaque task-specific id and reuse it:

```bash
cs exec --session agent-a1b2c3 --file "<project-root>/Temp/CSharpConsole/AgentScratch/inspect-camera.cs"
cs exec --session agent-a1b2c3 --file "<project-root>/Temp/CSharpConsole/AgentScratch/use-camera.cs"
```

Never share a session between unrelated tasks or agents. Named `--session <id>`
contexts are retained subject to domain reloads and server idle TTL / LRU limits
(defaults: 6 hours idle, 1024 sessions). After `cs refresh`, or if a
runtime call fails with `[REPL SESSION EXPIRED]` after eviction or a Player
restart, rebuild the context explicitly from its first submission or choose a
new id. See `references/exec-code.md` for lifecycle and reset details.

## Routing

Use this canonical order for every task: **built-in command → project custom
command → snippet → raw exec**. Do not skip a matching built-in in favor of C#.
The package registry is the executable contract authority; the committed custom
catalog is only a shared shortlist.

For a structured Unity operation, finish discovery in two rounds (one Route Card query per non-empty tier, then one multi-ID exact query total) before loading execution details:

1. **Pick domains and tiers.** The Domain Index table below is complete for routine routing; skip an unfiltered index call. Select a domain/tier only for an affirmative operation the task requests (mutation, prerequisite, explicit invariant, or explicitly named read/proof). A possible later drill-down never widens the initial domain sets; omit any domain whose only possible use is a deferred drill-down until an upstream read requires it. Most operations are Core; Advanced holds direct `prefab/asset_*` editing, `prefab/unpack`, asset-folder creation, and Scene View capture (`prefab/create` and `prefab/instantiate` stay in `prefabs/core`; generic prefab enumeration stays in `assets/core`). One domain may belong to both tiers (for example, creating a folder is `assets/advanced` while material operations are `assets/core`); never let an Advanced intent drop a needed Core query in the same domain.
2. **Run the Route Card round.** Send one multi-domain query per non-empty tier. In a live workflow, run Core first when both tiers are needed (Advanced first only when Core is empty) and wait for that first live call to finish before any `--offline` query, because it performs the session's single fingerprint comparison. If it returns `source:"live"` with `cacheStored:false`, stop and report the persistence failure. Stale cache or generated fallback results are planning-only; execution requires a registry verified live in the current invocation. For an explicit offline or no-project dry-run, pass `--offline` and run both non-empty tier queries together; do not probe `status`, the filesystem, or cwd to reconfirm supplied context. If Core cards show an unresolved operation needs Advanced, make one Advanced query for all such operations.
3. **Run the exact round once.** Wait for all Route Card calls to finish, then issue one multi-ID exact query (never split into parallel or repeated calls) covering the union of every ID needed for mutations, producers, consumers, loop branches, invariants, and proofs, copying IDs only from returned cards. Do not exact-load a conditional drill-down whose necessity depends on a future read. Omit deferred drill-downs from both the exact selector set and the invocation plan; record only their trigger in prose until it fires, then combine genuinely new drill-down IDs into at most one narrow follow-up lookup. Runtime selector binding alone does not make a known consumer conditional; include its contract in the original closure. Treat `selected`, `related`, and `denied` as one closed result: `selected` and `related` are complete executable contracts (`related` is the direct prepare/read-back layer, so never re-query a `related` ID to promote it), while `denied` is a terminal policy block (stop and do not enter fallback). Contract evidence is closed-world for task-specific signals: if the bundle lacks a required capability or proof, record the capability gap instead of probing for another built-in. Returned contracts are capabilities, not mandatory calls.
4. **Plan concrete invocations.** Assign each postcondition to the smallest independent proof and drop redundant reads. An explicit verifier limitation is authoritative; another read closes it only when that read's own contract names the required postcondition, otherwise record a proof gap. Keep distinct argument branches (using the first member of each branch as its template) and every user-named read-back target explicit; a uniform generated series may stay one counted loop templated on its first item. When a producer can create an object under its requested known parent, create it at that parent directly; do not add a later reparent mutation. Skip speculative existence, conflict, or overwrite prechecks unless required by the task or contract. Still plan explicitly requested assignments even when the current/default value matches, and keep exact invariants (such as "exactly one `BoxCollider`" on a new Cube) as explicit proof obligations.
5. **Separate planning from execution.** A dry-run plans every supported requested mutation and states separately that nothing was executed. Static batches may use caller-defined deterministic paths; when Unity chooses an identity, execute the producer first and bind consumers to its returned selector. Discover repair commands only when a repair may execute; otherwise keep diagnosis read-only. On a transport failure after a mutation, state is uncertain: read back first and retry manually only for idempotent reads or when confirmed the request was never sent/executed (never blindly repeat non-idempotent create, duplicate, destroy, or import mutations).

**Session cache reuse and `--refresh`:** Keep an in-memory discovery ledger per session and project (never write a ledger file or query wall-clock time) keyed by selector kind (`domain` or `id`), normalized view, tier, sorted selectors, resolution mode (`live`, `offline`, or `refresh`), and detail mode (`compact` or `verbose`). Mark each signature in flight before launch and reuse or await any completed or in-flight identical lookup; never resend a successful lookup. Never let an `--offline` entry satisfy the first live fingerprint comparison; a completed live or refresh entry with `cacheStored:true` may satisfy the identical `--offline` lookup in the same project, ledger generation, and detail mode. Refresh is an exclusive barrier: wait for every in-flight lookup on that project, run `cs list-commands --refresh …` alone only when the user explicitly asks to update the command list, and launch no new lookup on that project until it finishes. Only a refresh returning `source:"live"` and `cacheStored:true` starts a new ledger generation and invalidates earlier entries; a stale-cache or fallback refresh changes nothing. Discard any late result from an older ledger generation instead of recording or using it. Never retry a live or refresh lookup after timeout or an unknown state (report it as uncertain); only an offline lookup with a confirmed non-zero exit and no result may be retried once. Do not load or print the unfiltered 62-command package registry during routine work.

```bash
cs list-commands [--offline] --domain scene --domain objects --tier core --json
cs list-commands --offline --id gameobject/create --id gameobject/get --json
```

In a returned contract, `arguments: []` means there are no named parameters; do not invent an argument named `args` (only an actual `command` request uses the outer `"args": {}` wrapper). Do not mix `--domain` with `--id`; use `--tier` only with domains, and preserve `--view control` or `--view custom` when exact-loading an ID from that view.

For planning or discovery only, do not load `references/commands.md`; these routing rules plus the returned Route Cards and Contract Bundle are complete. Before invoking `command` or `batch`, read `references/commands.md` completely once for the request, preflight, and retry protocol, then write `{"id":"<canonical-id>","args":{...}}` to the scratch JSON file and run `cs command --json --input <file>` (`args` is required even when empty). Discover contracts only through `list-commands`; never read or search `scripts/cli`, generated registry data, routing metadata, or Python implementation files.

Enter fallback only after the complete built-in plan has a concrete gap: run `cs catalog list`, exact-load any suggested custom contract (separate from the built-in exact round), then try `cs snippets search "<intent>"`, and finally raw `exec`. Do not return to built-in discovery for a requirement knowable before fallback; if no Unity project is available, mark custom and snippet stages unavailable without probing them. Load a fallback stage's reference only immediately before performing that stage's operation; a dry-run stopping before authoring raw C# records the `exec` decision without reading `references/exec-code.md`.

| Domain | Positive intent | Exclude / route elsewhere |
|---|---|---|
| `editor` | Editor state, play mode, test runs, console maintenance | Scene contents, object selection, asset files |
| `scene` | Scene listing/open/save and hierarchy-wide reads, including component summaries | Properties of an identified GameObject/component, prefab contents |
| `objects` | Operations on an explicitly identified scene GameObject, component, transform, or selection | Hierarchy-wide scans, unknown future targets, project assets, prefab-file editing |
| `assets` | Asset search/import/CRUD, materials, and ScriptableObjects | Scene hierarchy, prefab contents |
| `prefabs` | Create/instantiate/unpack or directly inspect/edit prefab contents | Generic prefab enumeration (`assets/core`) and unrelated asset paths |
| `capture` | Scene/Game screenshots and Profiler recording | Structured state inspection |

The six control-plane contracts are outside the default authoring view. Inspect
them only when the user's requested capability is itself control-plane, using
`--view control --domain control --tier control-plane`. Merely using
`cs list-commands` for discovery does not justify querying the control view or
loading or planning the `command/list` contract.

`editor/menu.open` and `editor/window.open` are deny-policy intents, not
executable contracts. An explicit `list-commands --id` lookup reports them under
`denied` with `invoke=false`; classify that result as blocked and stop. Never
route those intents to snippets or raw `exec` as an automatic fallback.

### Debugging a running player

When the question is about what a player actually does, open the runtime channel
before investigating anything else. `cs health --mode runtime` names the process
that answers. Follow the command-first routing order for state inspection; use
`cs exec --mode runtime --file <file>` for state the available commands cannot read.

Use the running process as the primary source for runtime state. If execution is
unavailable or the question concerns which code a build contains, inspect logs,
source and build artifacts as supporting evidence. Match build GUIDs where
available, distinguish current source from shipped code, and label inferences.
A substring hit or file timestamp alone does not establish which code executed.

A runtime submission is refused with `[REPL ALIGNMENT REQUIRED]` when the editor
holds no compile set for the build the player reports. Ask the user for that
build's compile-set ZIP at once, naming the build. By default it is exported as
`Library/CSharpConsoleCompileSet.zip` under the Unity project root on the build
machine; Project Settings > C# Console can set a project-relative path or disable
export. Ask whoever
built it for the matching ZIP. If a candidate is already available, checking its
build GUID is useful evidence; do not register it or choose skip without the
user's decision. File inspection does not bypass the runtime execution gate.

Read a player log by collecting it first: `cs logs --mode runtime --background`
returns the path of the file it writes, which can then be searched locally.
A foreground follow streams the whole log, shader chatter included.

### Other subcommands

| Task | Subcommand | Detail |
|---|---|---|
| Raw C# fallback | `cs exec --file` | `references/exec-code.md` |
| Reusable C# | `cs snippets …` | `references/snippets.md` |
| Snippet audit | `cs snippets doctor` / `stats` | `references/snippets-audit.md` |
| Refresh and compile | `cs refresh` | `references/refresh.md` |
| Readiness diagnosis / wait | `cs doctor` / `cs wait-ready` | `references/refresh.md` |
| Unity Test Framework runs | `cs test` | `references/tests.md` |
| Editor log inspection | `editor/console.mark` + local read | `references/logs.md` |
| A running player, and its files | `--mode runtime` / `cs pull` | `references/player.md` |
| Compiling for a player's build | `cs compile-set` | `references/player.md` |
| Watching a log as it is written | `cs logs` | `references/player.md` |
| Custom-command catalog | `cs catalog sync` / `list` | `references/catalog.md` |
| Package / connection state | `cs status` / `cs health` | `references/status.md` |
| Package setup | `cs setup` | `references/setup.md` |

## Output conventions

- Use `--json` on `command`, `list-commands`, and `batch`. In the default compact
  form, check `ok` and the CLI process exit status. Add `--verbose` only for
  diagnostics; its full envelope also exposes `exitCode`, which must agree with
  the process status.
- Other subcommands print a cheaper text form. Add `--json` to `exec` only when
  its structured envelope is specifically needed.
- A version mismatch means the installed package and CLI are on different
  `major.minor` lines, and every command that drives Unity is refused (exit 1)
  until they agree. `cs setup` and `cs status` are exempt so the mismatch can be
  fixed and seen. `cs doctor` and `cs wait-ready` still probe `/health` and
  report terminal `version.mismatch` (`ready=false`, exit 3) instead of passing;
  only pure offline commands that never reach Unity — such as
  `cs list-commands --offline` and `cs catalog list` — are unaffected. Follow
  `references/setup.md`.
- Expanded CLI commands and JSON payloads are agent-internal. When Unity must be
  opened or focused, tell the user what action is needed in plain language, then
  run `cs status` yourself to verify the result.
