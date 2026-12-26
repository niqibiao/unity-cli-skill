<div align="center">

# unity-cli

**零配置的 Unity Editor 与运行中 Player AI 编程 Agent Skill & CLI**<br/>
**基于 [Agent Skills](https://agentskills.io) 开放规范 — 支持 Claude Code、Codex、Cursor、GitHub Copilot、Antigravity、Gemini CLI、OpenCode、Windsurf、Cline 等主流 Agent**<br/>
**基于 [unity-csharpconsole](https://github.com/niqibiao/unity-csharpconsole)**

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Unity](https://img.shields.io/badge/Unity-2022.3%20%2F%202023%20%2F%206000-black.svg?logo=unity)](https://unity.com/)
[![Agent Skills](https://img.shields.io/badge/Agent_Skills-agentskills.io-0ea5e9.svg)](https://agentskills.io)
[![Claude Code](https://img.shields.io/badge/Claude_Code-blueviolet.svg?logo=anthropic)](https://claude.ai/code)
[![Codex](https://img.shields.io/badge/Codex-black.svg?logo=openai&logoColor=white)](https://github.com/openai/codex)

62 个由 Unity 包提供的内置命令（6 个默认创作域 56 个 + 6 个控制面命令）、Unity Test Framework 测试执行、运行中 Player / IL2CPP 真机调试与完整 Roslyn C# REPL 兜底 —— 无需配置 MCP Server、无常驻 sidecar 进程、纯标准库 Python 零依赖。<br/>
依赖 **[unity-csharpconsole](https://github.com/niqibiao/unity-csharpconsole)** —— 基于 Roslyn 的 Unity 交互式 C# REPL。

[快速开始](#-快速开始) · [兼容 Agent](#-兼容-agent) · [使用方式](#-使用方式) · [命令](#-命令) · [自定义命令](#-自定义命令) · [架构](#️-架构)

[English](README.md) | 中文

</div>

---

```text
你：    “创建 10 个 Cube 围成一圈，每个加上 Rigidbody”
Agent： 完成。10 个 Cube 已在半径 5 处创建，均已添加 Rigidbody。
```

### ⚡ 为什么选择 CLI + Agent Skill（零配置替代传统 MCP）

`unity-cli` 通过开放的 `SKILL.md` 规范与纯标准库 Python CLI 暴露 Unity Editor 和 Player 自动化能力，无需搭建和维护独立的 MCP Server：

- **零配置、无需 sidecar。** 无需给每个客户端写 MCP JSON、无需 `pip`/`uv` 安装依赖、无额外常驻进程 —— HTTP 服务直接运行在 Unity Editor/Player 内部。
- **高 Token 效率的渐进发现。** Domain Index → Route Cards → Contract Bundle 三层发现，避免像传统 MCP 一样把几十个无关工具 schema 一次性塞进上下文。
- **与 Unity 包严格对齐。** 一次 fingerprint 比较即可将包内置与项目自定义契约解析到本机按项目隔离的缓存，并在发送前执行本地 preflight 校验。
- **Roslyn C# REPL 能力不封顶。** 没有结构化命令或可复用 snippet 能覆盖时，才回退到完整 [Roslyn C# REPL](https://github.com/niqibiao/unity-csharpconsole)。
- **理解 Unity 生命周期。** 原生处理资产刷新、编译、Play Mode 切换、Domain Reload（`cs refresh --wait`、`cs doctor`、`cs wait-ready`）以及 Unity Test Framework 自动化测试（`cs test`）。
- **调试运行中的 Player（桌面 / 移动真机 / 远程 / IL2CPP + HybridCLR）。** `--mode runtime` 直接寻址运行中的 Development Player —— 检视场景、截图、真机录制 Profiler、后台收集日志（`cs logs --background`）、对齐构建编译集（`cs compile-set`）并拉取远端文件（`cs pull`）。
- **可演进的 C# Snippet 库。** 项目级可复用 snippet，内置 REPL 验证门、使用统计与防腐健康检查（`cs snippets doctor`）。

### 🤖 兼容 Agent

`unity-cli` 仅使用 [Agent Skills](https://agentskills.io) 标准基础元数据（`name` + `description`），CLI 为完全与 Agent 解耦的纯标准库 Python 实现，通过自身安装路径向上定位所属 Unity 工程。隐藏目录（`.agents/`、`.claude/` 等）不会被 Unity AssetDatabase 导入。

| 支持状态 | Agent 列表 | 项目内 Skill 目录 |
|---|---|---|
| **主力验证** | **Claude Code**、**OpenAI Codex CLI** *（仓库路由评测默认运行于 Codex）* | `.claude/skills/unity-cli/`（Claude Code）、`.agents/skills/unity-cli/`（Codex） |
| **基于 `npx skills` 与规范原生兼容** | **Cursor**、**GitHub Copilot**、**Antigravity**、**Gemini CLI**、**OpenCode**、**Windsurf**、**Cline**、**Roo Code**、**Kiro CLI**、**Trae**、**Amp**、**Goose**、**Kilo Code** 及其他支持 [Agent Skills](https://agentskills.io) 规范的 Agent | `.agents/skills/unity-cli/`（或由 `npx skills` 自动投放至对应目录，如 `.trae/skills/unity-cli/`） |

### 🚀 快速开始

> [!IMPORTANT]
> **安装范围是 Unity 项目，不是全局（`-g`）。** 不要安装到用户主目录或全局 skills 目录。内置 CLI 会从自身安装位置向上查找所属 Unity 项目。

**1 · 将 `unity-cli` skill 安装到你的 Unity 项目：**

```bash
cd path/to/your/UnityProject
npx skills add niqibiao/unity-cli-skill --copy
# 可选：非交互指定目标 Agent，例如 -a claude-code -a codex -a cursor -a antigravity
```

`--copy` 会写入真实文件而非符号链接，避免 Windows/macOS/Linux 跨平台 Git 提交时软链失效，并保证 CLI 始终正确定位所属 Unity 工程根目录。若本地没有 Node.js，也可以直接把本仓库的 `skills/unity-cli/` 手动复制到 `<UnityProject>/.agents/skills/unity-cli/`（Claude Code 则复制到 `.claude/skills/unity-cli/`）。

**2 · 初始化：**

直接用自然语言告诉 AI Agent：**`“帮我初始化 unity-cli”`**（或 **`“运行 unity-cli setup”`**）。在向 `Packages/manifest.json` 写入 `com.zh1zh1.csharpconsole` 前，Agent 会先向你确认。

**前置条件：** 任意兼容 [Agent Skills](https://agentskills.io) 的编程 Agent（例如 [Claude Code](https://claude.ai/code)、[Codex CLI](https://github.com/openai/codex)、Cursor、GitHub Copilot、Antigravity、Gemini CLI、OpenCode、Windsurf 或 Cline）、用于 `npx` 的 Node.js（手动复制安装时可选）、Unity 2022.3 / 2023 / 6000（Unity 6，实测覆盖 2022.3 与 6000.0），以及 Python 3.10+。

<details>
<summary><strong>Development Player 启动说明</strong>（Unity 2022.3 / 2023 / 6000.0.0f1–6000.0.30f1）</summary>

通过 `[RuntimeInitializeOnLoadMethod]` 纯自动启动支持 Unity `6000.0.31f1+` 与 `6000.1+`。在 `2022.3.x`、`2023.x` 与 `6000.0.0f1`–`6000.0.30f1` 上，Unity 会跳过带有 `DEVELOPMENT_BUILD` 约束的 `.asmdef` 启动扫描（公开单 [UUM-85476](https://issuetracker.unity3d.com/product/unity/issues/guid/UUM-85476)；官方通过 `UUM-84208` 在 [6000.0.31f1](https://unity.com/releases/editor/whats-new/6000.0.31f1) 与 [6000.1.0f1](https://unity.com/releases/editor/whats-new/6000.1.0f1) 修复，未回移至 `2022.3.x`），只需在启动脚本（如 `MonoBehaviour.Awake()`）中通过 `#if DEVELOPMENT_BUILD` 在主线程显式调用 `Zh1Zh1.CSharpConsole.RuntimeInitializer.ConsoleInitialize()`。

</details>

### 💬 使用方式

直接告诉 Agent 你想做什么：

```text
> 在场景里添加一个方向光，X 轴旋转 45 度
> 找出所有标签为 “Enemy” 的对象，列出它们的组件
> 截取 Scene View
> 开始 Profiler 录制，启用深度分析
> 连接 192.168.1.20 上运行中的 Player，后台收集日志并拉取 Profiler 录制文件
```

Agent 会发现最小相关 command contract，验证 mutation，只有结构化路径不适用时才编写 C#。

#### 🧩 一个 skill，多个子命令

所有功能都在一个 skill（`unity-cli`）中：

| 子命令 | 说明 |
|---|---|
| `cs setup` | 安装或检查 Unity 包版本 |
| `cs status` / `cs health` | 查看包与服务状态 |
| `cs doctor` | 只读可靠性诊断（工程、包、版本与服务健康状态） |
| `cs wait-ready` | 轮询等待 Unity Editor 完成编译与域重载并真正就绪 |
| `cs list-commands` | 渐进发现包拥有的 contract |
| `cs command --input` | 预检并执行一个 canonical command |
| `cs batch --input` | 预检并在一次请求中执行 command workflow |
| `cs exec --file` | 以原始 C# 作为最终兜底 |
| `cs refresh` | 刷新资产并等待编译 |
| `cs test` | 运行 Unity Test Framework 测试并等待结果 |
| `cs compile-set <zip\|URL>` | 决定提交到某个 player 构建的代码按什么编译 |
| `cs pull <path>` | 从当前寻址的进程取回一个文件 |
| `cs logs [path]` | 持续跟随当前寻址进程的日志文件，可前台或后台收集 |
| `cs catalog sync` / `cs catalog list` | 维护共享的自定义命令候选目录 |
| `cs snippets …` | 发现和维护可复用 C# snippet |

### 📦 命令

Unity 包是唯一的可执行 schema 权威。CLI 不再维护第二份内置参数/结果 manifest，而是组合当前包的 Registry Snapshot 与一份很小的无 schema routing overlay。

渐进发现分三层：

```bash
# 1. 可选 Domain Index：相关 domain 已明确时跳过
cs list-commands --offline --json

# 2. 第一次 live discovery：限定范围的 Route Cards，仍不含参数/结果 schema
cs list-commands \
  --domain objects --domain assets --tier core --json

# 3. Contract Bundle：选中的 contract + 一层直接 relation
cs list-commands --offline \
  --id gameobject/create \
  --id gameobject/get \
  --json
```

Agent 会话中的第一次 live discovery 只比较一次 fingerprint。后续查询使用 `--offline` 和已验证的项目缓存。只有用户明确要求更新 command list 时才用 `--refresh` 强制获取完整 snapshot。

#### 默认创作域

| Domain | 范围 |
|---|---|
| `editor` | Editor 就绪状态、Play Mode、测试运行与 Console 诊断 |
| `scene` | 场景发现、加载、保存与层级 |
| `objects` | GameObject、组件、Transform 与选择 |
| `assets` | 项目资产、材质与 ScriptableObject |
| `prefabs` | Prefab 创建、实例化、检查与直接编辑 |
| `capture` | Scene/Game View 截图与 Profiler 录制 |

六个 registry/session 命令只在显式 control view 中出现：

```bash
cs list-commands --offline \
  --view control --domain control --tier control-plane --json
```

执行稳定的 canonical ID；包 contract 自己拥有内部 wire route：

```json
{"id":"gameobject/create","args":{"name":"Wall","primitiveType":"Cube"}}
```

通过 `cs command --json --input <file>` 传入 JSON。内置与自定义命令使用同一套 package-owned preflight。Unity 执行前，CLI 会拒绝过期 execution contract、未知参数、错误类型/范围、歧义 selector 和不安全的空 mutation。

场景和 Prefab 层级结果会报告节点数与截断原因，包括 5000 个节点和深度 128 的安全上限。返回的组件类型名包含命名空间，可直接复用于 `typeName`。详见[命令参考](skills/unity-cli/references/commands.md)。

`editor/menu.open` 与 `editor/window.open` 只是 deny-policy intent，不是可执行 contract。精确 ID 发现会把它们作为不可执行的 `denied` 决策返回；skill 不会用 snippet 或原始 C# 绕过它们。

#### Snippet

| Action | 说明 |
|---|---|
| `list` / `show` / `search` | 发现可复用 snippet |
| `use` | 运行 snippet |
| `add` / `update` | 验证并维护 snippet |
| `deprecate` / `prune` | 淘汰 snippet |
| `stats` / `doctor` | 审计用量和库健康状态 |

### 🔧 自定义命令

自定义命令与内置命令使用相同的 package registry、canonical-ID discovery、preflight 和 execution 路径：

```bash
cs list-commands --view custom --json
cs list-commands --offline --view custom --id teamtools/build_room --json
```

定义和注册方式请参考 [unity-csharpconsole](https://github.com/niqibiao/unity-csharpconsole)。

`cs catalog sync` 会从本次调用中已验证的 registry 生成确定性、可版本控制的候选目录。`cs catalog list` 可以离线读取候选；当前包的 Registry Snapshot 始终是执行权威。

### 🏗️ 架构

```text
AI Agent
  └─ unity-cli skill
      └─ 纯标准库 Python CLI
          ├─ 无 schema routing overlay
          ├─ fingerprint resolver + 机器本地 Registry Snapshot 缓存
          ├─ 渐进发现 + package-contract preflight
          └─ HTTP bridge
              └─ Unity Editor/Player 中的 com.zh1zh1.csharpconsole
                  ├─ package-owned registry（56 authoring + 6 control）
                  ├─ command handlers
                  └─ Roslyn compiler / REPL executor
```

CLI 从已安装的 Unity 包动态导入 client core，使 client 与 service 保持在同一 `major.minor` 版本线。项目根目录和服务端口会自动发现。

### ❓ 常见问题

> [!WARNING]
> Unity 侧服务监听所有网卡且不做鉴权，这是面向可信局域网的设计（连到同事机器上的 Editor 是功能的一部分）。请勿把端口暴露到不可信网络。

| 问题 | 解决方案 |
|---|---|
| `service: UNREACHABLE` | 打开 Unity Editor 并加载项目 |
| `package: NOT FOUND` | 运行 `cs setup`，再让 Unity 解析包 |
| 端口冲突 | 服务会改用空闲端口；查看 `Temp/CSharpConsole/refresh_state.json` |
| 离线 custom unavailable | 运行一次 live `cs list-commands --view custom --json` |
| 版本不匹配 | 用 `cs status` 查看，再对齐包与 CLI 的 `major.minor` |

---

## License

[Apache-2.0](LICENSE)

---

如果这个 skill 对你有帮助，请给个 Star，让更多人发现它。
