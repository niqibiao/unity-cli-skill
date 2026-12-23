# Debugging a Running Player

`--mode runtime` addresses the player instead of the editor. Use it when the
question is about a build that is running — on this machine, on a colleague's,
or on a device — rather than about the editor.

```bash
cs health --mode runtime               # is the player's service alive?
cs command --input "<project-root>/Temp/CSharpConsole/AgentScratch/request.json" --mode runtime --json
cs pull <path> --mode runtime -o out   # retrieve a file from the player
cs exec --mode runtime --file "<project-root>/Temp/CSharpConsole/AgentScratch/inspect-player.cs"
cs compile-set <zip|URL>               # what to compile that player's build against
```

Add `--ip <address>` for a player on another machine. Without `--port`, the CLI
probes 15500-15509 (all at once, 1s each) because a player writes no port file.
If nothing answers there, commands that need the player exit 3 and say so rather
than falling back to the editor.

Only a development build includes the runtime service. Automatic startup after the first scene loads works on Unity `6000.0.31f1+` and `6000.1+` unless the project defines `ZH1ZH1_CSC_DISABLE_AUTOSTART`.

On Unity `2022.3.x`, `2023.x`, and `6000.0.0f1`–`6000.0.30f1`, Unity skips `[RuntimeInitializeOnLoadMethod]` startup scanning for `.asmdef` assemblies constrained by `DEVELOPMENT_BUILD` ([UUM-85476](https://issuetracker.unity3d.com/product/unity/issues/guid/UUM-85476); fixed via `UUM-84208` in [6000.0.31f1](https://unity.com/releases/editor/whats-new/6000.0.31f1) and [6000.1.0f1](https://unity.com/releases/editor/whats-new/6000.1.0f1), not backported to `2022.3.x`). On these versions (or whenever `ZH1ZH1_CSC_DISABLE_AUTOSTART` is defined), call `Zh1Zh1.CSharpConsole.RuntimeInitializer.ConsoleInitialize()` on the main thread from a startup script (such as `MonoBehaviour.Awake()`) guarded by `#if DEVELOPMENT_BUILD`.

**The editor has to be running too**, except for `cs health` and `cs pull`.
Every canonical command is checked against the package-owned registry before it
is sent, and the editor is the registry's authority — with it closed, `cs
command` and `cs batch` refuse rather than dispatch against an unverifiable
contract. So debugging a player still means a live editor on the project.

## What the player answers

23 of the 62 commands. The rest need the editor and say so if asked:

- `runtime/info` — device, build, and where files live
- `scene/hierarchy`, `gameobject/*`, `transform/set`, `component/get|modify`
- `screenshot/game_view`, `profiler/start|stop|status`
- `session/*`, `command/*`

Two limits. A player has no undo stack, so `gameobject/destroy`, `transform/set`
and the other mutations **cannot be reversed** — be more careful than in the
editor, especially against someone else's machine. And `component/get|modify`
covers only components the project declares: built-in ones such as `Transform`
or `Renderer` keep their state in native properties rather than serialized
fields, so the player refuses them instead of reporting a different shape than
the editor does.

`cs batch --mode runtime` reaches the player as a single roundtrip, so
`command/list` and `command/registry.snapshot` — which the editor owns — are
refused inside one. Request those separately without `--mode runtime`.

`cs refresh`, `cs doctor`, `cs wait-ready` and `cs test` always target the
editor; `--mode runtime` does not change them, because compilation is the
editor's job. `cs exec --mode runtime` still compiles in the editor and executes
the result in the player, so both must be reachable.

## Reading state the player does not expose

`component/get` reports serialized fields of project components. Other state --
a nonserialized private field, a static manager, the value a system holds -- is
reached with `cs exec --mode runtime`. The compiler normally disables
accessibility checks, so access existing non-public members directly:

```csharp
Game.InventorySystem.s_Instance.m_Slots.Count
((PlayerController)go.GetComponent(typeof(PlayerController))).m_State
```

Prefer this to reflection when only accessibility is the obstacle. Player builds
can strip unused APIs, and IL2CPP limits some reflection operations. Direct access
avoids depending on reflection APIs, but cannot restore a stripped member.
An aligned compile set catches many missing members during compilation; its
unstripped `mscorlib` replacement is needed by Roslyn and can still hide BCL
stripping until execution. When a submission fails with `MethodNotFind` or a
missing-member compiler error, check the member name and target type, then consider
stripping. Use an API the build retained, or rebuild with the required member
preserved. These limits depend on the build's backend and stripping settings.

One trap. A submission's top-level variables become fields of its script class,
so binding a value whose **type** is non-public fails even though reading it is
allowed:

```csharp
var f = ConsoleHttpService.s_EnvelopeFactory;   // CS0052: Inconsistent accessibility
```

Use it inside an expression, or return a projection of it, and the same read
compiles:

```csharp
return ConsoleHttpService.s_EnvelopeFactory != null;
```

See `exec-code.md` for the visibility fallback that a symbol collision triggers.

## Compiling for the player's build

`cs exec --mode runtime` compiles in the editor and runs the result in the
player, so the editor has to compile against the same assemblies and defines the
build was made with. By default, a player build exports
`Library/CSharpConsoleCompileSet.zip` under the Unity project root. Project
Settings > C# Console can disable export or set another project-relative ZIP path;
ask the build producer for the matching file. Each export replaces the ZIP at its
configured path. The editor asks once per build which way to go:

```bash
cs compile-set /path/to/CSharpConsoleCompileSet.zip   # or an http(s) URL
cs compile-set --skip                                 # compile without aligning
```

It takes the same `--ip`/`--port` as any other player command and probes the
same range; `--mode runtime` is implied, because a compile set is always about a
build, and an explicit `--mode editor` is refused rather than reinterpreted. The
zip goes to the editor, which keeps the decision, so `--compile-ip` and
`--compile-port` name that editor exactly as for `cs exec --mode runtime`.

It runs against the local Unity project and its installed package, and fails
without either (exit 1). A zip that isn't where you said is exit 1; one that
cannot be read, a URL that cannot be fetched, and no player found to name are
exit 3. A zip the editor rejects — wrong build, no build GUID inside, the
player unreachable from the editor — is exit 1.

Until a build has a decision, `cs exec --mode runtime` against it is refused
(exit 1) with a summary starting `[REPL ALIGNMENT REQUIRED]` and the command to
run. **Ask the user for the zip, or for an explicit decision to skip — never
choose `--skip` for them.** Skipping is the right answer when the build is close
enough to the editor's own assemblies, and the wrong one when it is not; only
the user knows which.

The decision lives under the editor project's `Library/CSharpConsole/`, keyed by
build GUID. So it is answered once per build for every agent and client, it
survives an editor restart, and re-registering or re-skipping overwrites it.
Deleting `Library` forgets it, and the build is asked about again.

Code hot-reloaded into a running player after the build is not in that build's
compile set; update and re-register the set to expose those changes. A player
must report a valid build GUID. Rebuild older players with the matching package
version instead of silently compiling against the editor. `cs health --mode runtime`
shows the `buildGuid`.

`cs command` and `cs batch` are unaffected — they are dispatched, not compiled.

## Retrieving files

`cs pull` fetches a file from whichever process is being addressed — the player
under `--mode runtime`, otherwise the editor.

```bash
cs command --input "<project-root>/Temp/CSharpConsole/AgentScratch/runtime-info.json" --mode runtime --json
cs pull logs/game.log --mode runtime -o game.log
```

Path resolution, reported on every successful pull so it is never a guess:

- **relative** — resolved against the target's `persistentDataPath`. Use this
  form for a target on another machine or a device; on Android and iOS there is
  no absolute path to hold in the first place.
- **absolute** — a path on the target itself, used as given. It is never
  rewritten to point somewhere else, so a path under the player's own install
  directory works even when that directory is named after the product.

One response is capped at 32MB; `cs pull` requests successive ranges on its own,
so file size is not a limit.

## Getting a device's logs

`runtime/info` reports `consoleLogPath`, but **on Android and iOS it is empty**,
and that is correct: those platforms write no log file. Android sends output to
logcat and iOS to the device console. Standalone players (Windows, macOS, Linux)
do write `Player.log` and it can be pulled directly.

So on a device, ask the user where their project writes its own log, and pull
that. Do not report "no logs available" — report that the platform keeps none of
its own and ask what the project writes.

To watch a log as it is written rather than fetching a snapshot:

```bash
cs logs --mode runtime                       # the target's own consoleLogPath
cs logs logs/game.log --mode runtime --wait 120
cs logs --since-start > player.log           # from the beginning of the file
```

`cs logs` prints new bytes as they appear and returns when `--wait` expires
(default 60s, capped at 600s) — bound it deliberately, because an agent has no
Ctrl+C to press. Without a path it follows `consoleLogPath`, and on a platform
that reports none it says so instead of following nothing. When the file becomes
shorter than the read position — Unity rotates `Player.log` to `Player-prev.log`
at startup — it reports the restart on stderr and re-reads the new file from its
beginning, so nothing is silently skipped. Like `cs pull`, it reads bytes rather
than running a command, so it works with the editor closed.

## Collecting in the background

To keep watching while you carry on issuing commands:

```bash
cs logs --mode runtime --background     # prints the file it collects into
cs command -i - --mode runtime          # …other work, unaffected
cs logs --mode runtime --stop           # end it early
```

`--background` returns immediately with the path of a file under the system
temp directory, and a detached follower keeps appending to it. Read that file
whenever you want — it is an ordinary file. Collection runs until **the target
goes away**, so a player that runs for hours is covered for all of them; there
is no clock to re-arm. One dropped connection does not end it, because the
service drops one occasionally; only being unable to reach the target for 15
seconds straight does, and that is reported in the file.

Starting it twice for the same target returns the collection already running
rather than starting a second reader. Commands issued while it collects behave
as they do with no collection running.

## Recording a profile on a device

The one workflow that was previously impossible:

```bash
# 1. start recording into a file the device can write
cs command -i - --mode runtime   # profiler/start with logFile under persistentDataPath
# 2. exercise the build
# 3. stop, then bring the capture home
cs command -i - --mode runtime   # profiler/stop
cs pull <that logFile> --mode runtime -o capture.raw
```

Open `capture.raw` in the Profiler window. `profiler/save` stays editor-only —
it needs `ProfilerDriver` — but it is not needed here, because `profiler/start`
writes the binary log itself.

Recording only works in development builds; a release build ignores it.

## Trust model

The service binds all interfaces without authentication, by design, so that
teammates' editors and players can be reached across a trusted LAN. `cs pull`
reads any path the target can read, which grants nothing new — a session can
already read any file by executing C#. Do not expose these ports to untrusted
networks.
