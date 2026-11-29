# Intent CLI

中文 | [English](../EN/cli.md)

Intent CLI 是 Intent 的本地 semantic-history CLI。它只管理三类对象：

- `intent`：可恢复的目标
- `snap`：语义快照 — 做了什么、为什么
- `decision`：跨 intent 持续生效的长期约束

命令面刻意保持很小：

- 恢复：`itt inspect`
- 诊断：`itt doctor`
- 浏览：IntHub

## 命令

### Global

| 命令 | 作用 |
|---|---|
| `itt version` | 输出 CLI 版本、出品方（Tenon AI）和官网；`itt --version` 输出相同内容 |
| `itt init [--host codex\|claude-code]` | 初始化 `.intent/`，默认开启项目级持续维护并为宿主安装本地 hooks。不指定 `--host` 时，依次使用：正在运行命令的 Agent、本机唯一安装的 Agent（`~/.codex` 或 `~/.claude`）、在终端中询问、默认 Codex。Git 可选；hooks 文件会从当前克隆的 Git 中排除。 |
| `itt inspect [--intent ID] [--history N]` | 恢复视图，返回目标原因、最新 Snap、可选的受限历史、有效 Decision 和完整图诊断 |
| `itt doctor` | 返回同一套完整对象图诊断，并显式给出 `healthy` 结果 |
| `itt log [--graph] [-n N \| --all]` | 按时间倒序列出修订，类似 `git log`；`--graph` 画出分支与合并（默认 20 条） |
| `itt log --snaps [--intent ID] [-n N \| --all]` | 按时间倒序列出检查点 |
| `itt show ID\|REV` | 显示一个 Intent、Snap、Decision 及其关联，或一个修订，类似 `git show` |
| `itt diff [A..B]` | 用语义比较两个修订；不带范围时显示最后一个修订的改动 |
| `itt migrate [--force]` | 把 Intent 7 项目转成仓库，保留所有 ID，并先做备份；`--force` 把有损的历史原样带过来，问题列为警告 |

### 分支与合并

| 命令 | 作用 |
|---|---|
| `itt branch [NAME [REV]]` | 列出分支，或创建分支 |
| `itt branch -d NAME` / `-D NAME` | 删除已合并的分支，或删除任意分支 |
| `itt branch -r` | 列出上次抓取时远端的分支 |
| `itt switch [-c] BRANCH [REV] [--force]` | 切换分支，工作副本随之变化。只有远端才有的分支从 `origin/BRANCH` 开始 |
| `itt merge BRANCH` | 把分支合并到当前分支，能快进时快进 |
| `itt resolve ID --ours\|--theirs\|--status S` | 合并时解决一个对象的冲突 |
| `itt merge --continue` / `--abort` | 完成合并，或放弃合并并恢复当前分支 |

`REV` 可以是 `HEAD`、`HEAD~2`、`HEAD^`、分支名、`origin/BRANCH` 或唯一的摘要前缀。Git worktree 共享这份历史，并有自己的分支。

### 项目级持续维护

| 命令 | 作用 |
|---|---|
| `itt maintenance status [--host H]` | 只读查询本项目开关与宿主的 hooks 配置；不指定 `--host` 时查看本项目已配置的宿主。不初始化，不假定宿主已经执行。没有 `.intent/` 时，`offer` 表示 Agent 是否应询问一次开启记录。 |
| `itt maintenance on / off [--host H] [--remove-hooks]` | 本项目开启/关闭；旧版历史需开启一次，新 init 默认开启。`on` 安装所选宿主的 hooks，`off` 同时移除 Intent 的 Claude Code 条目；不改全局设置。 |
| `itt maintenance decline` | 在用户配置目录记下所有者不想在此项目开启记录，`offer` 随之变为 false。不向项目写入任何内容，`itt init` 仍可使用。 |
| `itt maintenance close recorded --turn TOKEN [--objects ID ...]` | Agent 提交当前轮已验证变化的回执，ID 可从开头快照差异推导。 |
| `itt maintenance close no-op / failed --turn TOKEN --reason TEXT` | 零写入或失败如实收尾，不为回执制造 Snap。 |

持续维护遵循“开头读一次 → 过程保存关键里程碑 → 回复前收尾”。正常成功和 no-op 静默；可恢复错误经验证后继续，未解决错误只暂停相关历史操作。用户只读/本轮跳过优先。按独立目标拆 Intent，按已验证结论拆 Snap，无对象配额。

`.intent/maintenance.json` 保存本地开关和有界回执，不属于三类语义对象，不推送到 IntHub。新生成的 `.codex/hooks.json` 或 `.claude/settings.local.json` 本地 Git 忽略，保留已有其他 hooks 与设置；需在宿主的 `/hooks` 审核信任。Stop 最多补一次收尾，不保证崩溃/取消路径或语义质量；没有 hooks 的宿主仍只是 Skill 软契约。详见 [Codex](../../references/codex-hooks.md) 与 [Claude Code](../../references/claude-code-hooks.md) 的 hooks 实现与限制，及 [测试](../../tests/test_maintenance.py)。

### Intent

| 命令 | 作用 |
|---|---|
| `itt intent create WHAT [--why W] [关系参数]` | 创建 intent。自动挂载所有 active decision。关系参数见下文。 |
| `itt intent activate [ID]` | `suspend` → `active`。补挂 active decision。唯一候选时自动推断 ID。 |
| `itt intent suspend [ID]` | `active` → `suspend`。唯一候选时自动推断 ID。 |
| `itt intent done [ID] [--into OTHER]` | `active` → `done`（终态）。唯一候选时自动推断 ID。`--into` 记录由 OTHER 继承这个 intent。 |
| `itt intent cancel [ID] [--reason TEXT] [--into OTHER]` | `active` / `suspend` → `cancelled`（终态）。只有一个未结束 intent 时自动推断 ID。`--into` 同 `done`；两者之间若有对立关系，会转为继承。 |
| `itt intent relate ID --part-of/--derived-from/--succeeds/--depends-on/--conflicts-with OTHER` | 记录一条从 ID 指向 OTHER 的关系。 |
| `itt intent unrelate ID OTHER` | 撤回两个 intent 之间的有效关系，不论由哪一方声明。 |

### 关系

关系只存在于 intent 之间（[设计](intent-flow.md)）。`intent create` 接受 `--part-of ID` 或 `--derived-from ID`（最多一个上级），以及可重复的 `--succeeds`、`--depends-on`、`--conflicts-with`。

| 参数 | 含义 | 推算状态 |
|---|---|---|
| `--part-of A` | 组成：这个目标是 A 的一部分，A 要完成，它必须先完成或放弃 | `in_progress`、`done`、`dropped`、`orphaned`（A 先结束） |
| `--derived-from A` | 衍生：做 A 时产生的目标，A 不依赖它 | 无 |
| `--succeeds A` | 继承：接过 A 的目的（下一阶段、改换方案、合并重复） | `pending`（A 仍未结束）、`handed_over` |
| `--depends-on A` | 依赖：要等 A 完成才能推进 | `blocked`、`satisfied`、`broken`（A 被取消） |
| `--conflicts-with A` | 对立：与 A 不能都按现有表述达成 | `unresolved`、`resolved` |

一对 intent 之间最多一条有效关系；组成、衍生、继承、依赖都不能成环；已结束的 intent 不能新增组成部分。状态由两端状态推算，不单独存储。`inspect` 和 `show` 以 `{type, direction, intent, state}` 返回两个方向的有效关系。

### Snap

| 命令 | 作用 |
|---|---|
| `itt snap create WHAT [--why W] [--verified T] [--boundary T] [--next T] [--blocker T] [--constraints T]` | 创建语义快照。自动挂载到 active intent；多个时需指定 `--intent ID`。可选参数以结构化字段记录接续检查点。 |

检查点参数写入 Snap 的可选 `checkpoint` 对象：`verified`（当前已验证的事实及证据）、`boundary`（本次工作覆盖什么、哪些仍未验证）、`next`（下一步具体动作）、`blocker`（阻塞项，没有写 `none`）、`constraints`（下一个 Agent 必须遵守的约束）。只传该格正文，不加 `Next:` 一类标签。值会去除首尾空白，不能为空，每项最多 2000 个字符。未传的参数直接缺省而不是写空值；不带任何检查点参数创建的 Snap 保持旧结构。IntHub 直接展示已记录的格，只对没有 `checkpoint` 的旧 Snap 解析正文中的 `标签：`。

### Decision

| 命令 | 作用 |
|---|---|
| `itt decision create WHAT [--why W] [--from ID]` | 创建长期约束。自动挂载所有 active intent。`--from` 记录它出自哪个 intent；不写即为项目级决策。 |
| `itt decision deprecate ID [--reason TEXT]` | `active` → `deprecated`（终态）。保留历史，停止未来自动挂载。 |

### 共享语义历史

Git 可选。Intent 独立保存语义历史；代码仓库的 Git origin 不参与项目身份。

| 命令 | 作用 |
|---|---|
| `itt status [--local]` | empty / up_to_date / ahead / behind / diverged；--local 可离线使用。 |
| `itt remote [-v]` | 查看独立的 IntHub 地址和项目。 |
| `itt remote add origin URL --project NAME` | 设置唯一共享远端；项目名默认取语义根目录名。团队项目写 `团队/项目`。 |
| `itt push [--project NAME] [--api-base-url URL] [--dry-run] [--delete BRANCH]` | 把当前分支推到远端同名分支，只上传远端缺少的内容；预览不写远端。`--delete` 删除远端分支，`main` 不能删。 |
| `itt fetch [--project NAME] [--api-base-url URL]` | 把远端分支下载到 `origin/*`，不改动当前分支。 |
| `itt pull [--project NAME] [--api-base-url URL] [--dry-run]` | 先 fetch，再把 `origin/BRANCH` 合并到当前分支。有冲突时和 `itt merge` 一样停下。 |
| `itt clone PROJECT [--api-base-url URL] [--host HOST]` | 在没有 `.intent/` 的目录里初始化 Intent，并带回项目历史和分支。仅限成员。 |
| `itt auth login / status / logout` | 全局账户认证：终端显示代码，在浏览器里批准。令牌由 Git credential helper 保存；没有 helper 时存入配置目录下仅本人可读的 `credentials.json`。跨项目复用。 |
| `itt hub start` | 启动本地浏览器。 |

两个本地目录配置相同 remote/project 后共享同一历史，不创建 workspace。Intent、Snap、Decision 是修订里的内容。无需暂存区、手动 commit 或强制模式。

在 IntHub 上改名或转移的项目会被自动跟随：`status`、`push`、`pull` 按项目 ID 查找并返回 `renamed_from`，`push` 和 `pull` 会把新名字写入本地配置。itt 7.2 及更早版本按名称查找，会报 `REMOTE_CHANGED`，升级后恢复正常；团队项目需要 itt 7.5。在 IntHub 上删除的项目同样报 `REMOTE_CHANGED`，本地历史不受影响。

团队项目的管理员和成员可以推送，只读成员可以拉取。公开项目在网页上阅读：`pull` 只对成员开放，因为拉取内容带作者邮箱。

修订 ID 是修订内容的哈希，包括父修订、tree、作者和时间。IntHub 只从推送者看到的位置向前移动分支，所以并发推送不会互相覆盖，推送响应丢失时也能按内容收敛。`main` 上的对象仍遵守追加和生命周期约束，没有强制覆盖。访问 IntHub 的命令也接受 `--token TOKEN`。

旧 workspace 同步、导出和恢复协议已移除。Git origin 不影响同步；不同副本只需选择相同 remote/project。`hub sync`、`hub link/status` 仅委托同一共享主链，没有独立协议。

实现：[CLI](../../src/intent_cli/commands/sync.py)、[服务端](../../apps/inthub_api/repository.py)、[双客户端测试](../../tests/test_protocol3.py)。

## 对象模型

```mermaid
flowchart LR
  D1["🔶 Decision 1"]
  D2["🔶 Decision 2"]

  subgraph Intent1["🎯 Intent 1"]
    direction LR
    S1["📸 Snap 1"] --> S2["📸 Snap 2"] --> S3["📸 ..."]
  end

  subgraph Intent2["🎯 Intent 2"]
    direction LR
    S4["📸 Snap 1"] --> S5["📸 Snap 2"] --> S6["📸 ..."]
  end

  D1 -- auto-attach --> Intent1
  D1 -- auto-attach --> Intent2
  D2 -- auto-attach --> Intent2
```

### Snap：字段分工

```mermaid
flowchart LR
  W["what\n🤖 AI 做了什么"] --> Y["why\n💡 为什么"]
```

### 什么时候创建 snap

```mermaid
flowchart TD
  Q["项目已开启维护 / 明确要求记录"] --> C{有意义的里程碑？}
  C -->|是| B["✅ 创建 Snap\nwhat = 做了什么\nwhy = 为什么"]
  C -->|否| A["⏭️ 不创建\n粒度太细"]
```

### 状态机

```mermaid
stateDiagram-v2
  state Intent {
    [*] --> active
    active --> suspend
    suspend --> active
    active --> done
    active --> cancelled
    suspend --> cancelled
  }
  state Decision {
    [*] --> active2: active
    active2 --> deprecated
  }
  state Snap {
    [*] --> immutable
  }
```

## 对象 Schema

| 字段 | Intent | Snap | Decision | 说明 |
| --- | :---: | :---: | :---: | --- |
| `id` | ✓ | ✓ | ✓ | 12 位哈希，例如 `intent-3f9a2c1d5e6b`。Intent 7 的计数 ID（`intent-001`）继续有效 |
| `object` | ✓ | ✓ | ✓ | `"intent"`、`"snap"` 或 `"decision"` |
| `created_at` | ✓ | ✓ | ✓ | ISO 8601 UTC 时间戳 |
| `what` | ✓ | ✓ | ✓ | Intent/Decision: 简短主题。Snap: 做了什么（简洁行为描述）。 |
| `origin` | ✓ | ✓ | ✓ | 从环境自动检测（如 `claude-code`、`cursor`、`codex-desktop`） |
| `author` | ✓ | ✓ | ✓ | 可选的 `{name, email}`，记录者身份，取值方式与 Git 相同 |
| `why` | ✓ | ✓ | ✓ | Intent: 为什么要做。Snap: 为什么这么做。Decision: 为什么有这个约束。 |
| `status` | ✓ | | ✓ | Intent: `active` / `suspend` / `done` / `cancelled`。Decision: `active` / `deprecated`。 |
| `intent_id` | | ✓ | | 所属 intent |
| `checkpoint` | | ✓ | | 可选的接续检查点，由检查点参数写入：`verified`、`boundary`、`next`、`blocker`、`constraints` 中的任意项，每项为非空字符串且最多 2000 个字符；未记录时不存在该字段 |
| `git` | | ✓ | | 可选，记录 Snap 时所在的 commit：`{commit}`；已跟踪文件有未提交改动时加 `dirty: true` |
| `snap_ids` | ✓ | | | 有序子 snap 列表 |
| `decision_ids` | ✓ | | | 关联 decision（创建时自动挂载） |
| `intent_ids` | | | ✓ | 关联 intent（创建时自动挂载） |
| `reason` | ✓ | | ✓ | intent 取消或 decision 废弃的原因（通过 `--reason` 设置） |
| `relations` | ✓ | | | 可选，写在声明关系的 intent 上：只追加的 `{type, intent, created_at}` 记录；撤回时追加 `removed_at` |
| `source_intent_id` | | | ✓ | 可选，decision 出自的 intent（`--from`）；项目级决策没有该字段 |

通过 CLI 创建后，`what`、`why`、`origin`、`author`、`git`、`checkpoint`、`source_intent_id`、`created_at` 等描述性字段视为写一次。
后续命令可能推进 `status`，补充 `reason`，追加自动维护的关系字段（如 `snap_ids`、`decision_ids`、`intent_ids`），以及追加或撤回 `relations` 记录。

### Origin 检测

`origin` 从进程环境自动推断：

| 环境信号 | Origin 标签 |
|---|---|
| `ITT_ORIGIN` / `INTENT_ORIGIN` | *（自定义标签）* |
| `CURSOR_TRACE_ID` | `cursor` |
| `CODEX_INTERNAL_ORIGINATOR_OVERRIDE="Codex Desktop"` | `codex-desktop` |
| `CODEX_THREAD_ID` / `CODEX_SHELL` / `CODEX_CI` | `codex` |
| `TERM_PROGRAM=vscode` | `vscode` |
| Codespaces / GitHub Actions / Gitpod 环境变量 | `codespaces` / `github-actions` / `gitpod` |

优先级：显式 `--origin LABEL` > `ITT_ORIGIN` / `INTENT_ORIGIN` > 内置启发式。

### 作者与 commit

`author` 说明对象是谁记录的，`origin` 说明是哪个 Agent 写的，相当于 commit 的作者和 `Co-authored-by`。

| 来源（按顺序） | 说明 |
|---|---|
| `ITT_AUTHOR_NAME`、`ITT_AUTHOR_EMAIL` | Intent 专用 |
| `GIT_AUTHOR_NAME`、`GIT_AUTHOR_EMAIL` | 与 commit 相同 |
| Git 的 `user.name`、`user.email` | 先项目配置，后全局配置 |

没有身份不影响记录：字段留空，`itt init`、`itt status`、`itt doctor` 会提示。在 Git 仓库里记录的 Snap 还会写入 `git`。

`itt push` 会把同一身份作为声明的推送人发送。`origin` 远端在 github.com、gitlab.com 或 gitee.com 上时，还会发送它的链接（不含凭据），IntHub 用它打开 Snap 对应的 commit。

## JSON 输出

在终端中，`itt` 输出便于阅读的文本；当 stdout 不是终端（管道、脚本、Agent 工具）、检测到 Codex 或 Claude Code 等 Agent 宿主，或使用 `--json` / `ITT_FORMAT=json` 时，输出本节描述的 JSON；`ITT_FORMAT=text` 强制文本。文本模式下错误以 `error:` 与 `hint:` 行写到 stderr。遇到意外的 `INTERNAL_ERROR` 时设置 `ITT_DEBUG=1` 查看调用栈。

### 标准成功包

除 `inspect` 和宿主专用的 `maintenance hook` 外，成功响应统一为：

```json
{
  "ok": true,
  "action": "<command-name>",
  "result": {},
  "warnings": []
}
```

### `inspect`

`inspect` 返回接续已记录工作所需的上下文。`active_intents` 和 `suspended` 会包含目标的 `why`、存在时的完整最新 Snap 对象、`snap_count`、`has_more` 和 `checkpoint`：即最新 Snap 的结构化检查点，该 Snap 未记录时为 `null`（旧 Snap 仍可能把这些内容写在 `latest_snap` 正文中）。每个条目还有 `relations`：两个方向的有效关系，每条为 `{type, direction, intent: {id, what, status}, state}`（没有关系时为空列表）。`active_decisions` 也会包含每项 Decision 的 `why`。在默认视图中，若 `latest_snap` 之前还有更早的 Snap，`has_more` 为 true。

```json
{
  "ok": true,
  "active_intents": [
    {
      "id": "intent-001",
      "what": "收紧发布流程",
      "why": "部分发布会让工作区处于不一致状态",
      "snap_count": 3,
      "has_more": true,
      "checkpoint": {
        "verified": "发布测试通过；消费方只会看到完整产物",
        "boundary": "只改发布器；回滚工具未改动",
        "next": "把 staging 切换到原子发布器",
        "blocker": "none"
      },
      "latest_snap": {
        "id": "snap-003",
        "object": "snap",
        "created_at": "2026-07-30T08:00:00+00:00",
        "what": "将产物发布改为原子切换",
        "why": "消费方不应观察到部分发布结果",
        "intent_id": "intent-001",
        "origin": "codex",
        "checkpoint": {
          "verified": "发布测试通过；消费方只会看到完整产物",
          "boundary": "只改发布器；回滚工具未改动",
          "next": "把 staging 切换到原子发布器",
          "blocker": "none"
        }
      }
    }
  ],
  "active_decisions": [
    {
      "id": "decision-001",
      "what": "先完成构建，再切换当前发布",
      "why": "构建失败时必须保留现行版本"
    }
  ],
  "suspended": [
    {
      "id": "intent-002",
      "what": "替换旧发布器",
      "why": "旧链路难以恢复",
      "snap_count": 0,
      "has_more": false,
      "checkpoint": null,
      "latest_snap_id": null,
      "latest_snap": null
    }
  ],
  "warnings": []
}
```

使用 `itt inspect --intent intent-001` 可将恢复视图聚焦到一个 active 或 suspended Intent。再加正整数 `--history N` 时，响应会包含 `recent_snaps`，按记录顺序从旧到新返回最多最近 N 个完整 Snap 对象。为保持兼容，`latest_snap` 仍会保留；目标条目的 `has_more` 表示这次受限选择之前是否还有更早的 Snap。`--history` 必须与 `--intent` 同用；done 和 cancelled Intent 的历史仍通过 IntHub 浏览，不进入恢复视图。

```json
{
  "snap_count": 5,
  "has_more": true,
  "latest_snap": { "id": "snap-005" },
  "recent_snaps": [
    { "id": "snap-003" },
    { "id": "snap-004" },
    { "id": "snap-005" }
  ]
}
```

记录已开启但钩子从未运行时，`status` 会增加一条警告，`inspect` 会增加顶层 `notices` 列表，都写明修复步骤。脚本和 Intent 没有钩子支持的 Agent 不会看到它们。

`warnings` 包含对象图校验返回的全部结构化问题，不再只检查孤立 Snap。每项问题都含有 `code`、`object`、`id` 和 `message`；对象图健康时返回空列表。在接续已记录的工作或新增语义记录前运行 `itt inspect`。

### `doctor`

`doctor` 运行与 `inspect.warnings` 相同的校验，并用显式健康标记包装结果。与其他命令的严格读取不同，它会在记录结构化解析、schema 或完整性问题后跳过当前坏对象并继续扫描，因此第一处损坏不会遮住后续问题：

```json
{
  "ok": true,
  "action": "doctor",
  "result": {
    "healthy": true,
    "issues": []
  },
  "warnings": []
}
```

### 错误包

```json
{
  "ok": false,
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable explanation.",
    "details": {},
    "suggested_fix": "itt ..."
  }
}
```

## Error Code

| Code | 含义 |
| --- | --- |
| `NOT_INITIALIZED` | `.intent/` 不存在 |
| `MAINTENANCE_STATE_INVALID` | 本地维护元数据损坏；不会伪造闭环 |
| `MAINTENANCE_STATE_TOO_LARGE` | 有界回执元数据超出大小限制 |
| `MAINTENANCE_WRITE_FAILED` | 本地回执或开关写入失败 |
| `HOOK_CONFIG_INVALID` | 已有 hooks 格式损坏，原文件保留 |
| `HOOK_CONFIG_WRITE_FAILED` | 项目 hooks 无法写入，未声称安装成功 |
| `TURN_NOT_ACTIVE` | token 不属于当前已开启项目的有效轮次 |
| `HISTORY_UNHEALTHY` | 闭环校验发现对象图问题，需 doctor 诊断 |
| `RECORDING_UNVERIFIED` | recorded 未引用本轮可验证的变化对象 |
| `ALREADY_EXISTS` | 运行 `init`、`clone` 或 `maintenance decline` 时 `.intent/` 已存在 |
| `STATE_CONFLICT` | 状态流转非法 |
| `OBJECT_NOT_FOUND` | 找不到对应对象 ID |
| `INVALID_INPUT` | 参数非法或缺少必填输入 |
| `AUTH_REQUIRED` | IntHub 拒绝了请求：没有发送访问令牌或令牌无效；用 `itt auth login` 登录 |
| `AUTH_DENIED` / `AUTH_EXPIRED` / `AUTH_CANCELLED` | `itt auth login` 的代码被拒绝、过期或被 Ctrl-C 取消；重新运行即可 |
| `INVALID_RELATION` | 关系会让 intent 关联自己、与同一对 intent 的有效关系重复、出现第二个上级、形成环，或给已结束的 intent 新增组成部分 |
| `INVALID_OBJECT_ID` | 显式对象 ID 不是与类型匹配的本地 ID，或短 ID 匹配到多个对象 |
| `REPOSITORY_NOT_MIGRATED` | 项目还是 Intent 7 格式，请运行 `itt migrate` |
| `MIGRATION_BLOCKED` | 历史有问题需要先修复，没有做任何改动 |
| `UNKNOWN_REVISION` | 修订名称没有匹配，或匹配到多个修订 |
| `UNCOMMITTED_CHANGES` | 工作副本与 HEAD 不一致 |
| `BRANCH_EXISTS`、`BRANCH_NOT_FOUND`、`BRANCH_IN_USE`、`BRANCH_NOT_MERGED` | 分支命令无法继续 |
| `MERGE_CONFLICT` | 合并需要决定；`details.conflicts` 列出每个字段的两边取值 |
| `MERGE_IN_PROGRESS`、`NO_MERGE_IN_PROGRESS` | 有未完成的合并挡住了操作，或没有可继续的合并 |
| `UNSAFE_STORAGE` | `.intent/`、对象目录、锁或对象文件通过符号链接重定向，或越出存储边界 |
| `STORAGE_PARSE_ERROR` | 存储对象不是合法 UTF-8 JSON；`doctor` 会列出扫描到的全部解析失败 |
| `STORAGE_SCHEMA_ERROR` | 存储对象缺少必需字段，或字段类型不合法 |
| `STORAGE_INTEGRITY_ERROR` | 对象文件名与 JSON `id` 不一致；重试前需人工检查并修复报告的本地文件 |
| `STORAGE_WRITE_CONFLICT` | 创建目标已存在，或更新目标缺失、文件名不规范；不会覆盖已有对象 |
| `STORAGE_SECURITY_ERROR` | 其他存储安全不变量校验失败 |
| `NO_ACTIVE_INTENT` | `snap create`、`intent suspend` 或 `intent done` 在省略目标时，没有 `active` intent |
| `MULTIPLE_ACTIVE_INTENTS` | `snap create`、`intent suspend` 或 `intent done` 在省略目标时，存在多个 `active` intent |
| `NO_SUSPENDED_INTENT` | `intent activate` 在省略目标时，没有 `suspend` intent |
| `MULTIPLE_SUSPENDED_INTENTS` | `intent activate` 在省略目标时，存在多个 `suspend` intent |
| `NO_OPEN_INTENT` | `intent cancel` 省略目标，且没有 `active` 或 `suspend` intent |
| `MULTIPLE_OPEN_INTENTS` | `intent cancel` 省略目标，且存在多个 `active` 或 `suspend` intent |
| `WORKSPACE_BUSY` | 另一个 Intent 命令仍持有工作区写锁；可用时 details 会包含其 PID、操作和开始时间 |
| `GLOBAL_CONFIG_ERROR` | 用户级 IntHub 地址配置不合法或无法写入 |
| `CREDENTIAL_STORE_ERROR` | Git 已配置的 credential helper 无法保存或删除账户 token |
| `HUB_NOT_CONFIGURED` | 缺少 IntHub API base URL |
| `NOT_LINKED` | 远端共享项目尚未关联；正常 push 会按需自动关联 |
| `PERMISSION_DENIED` | 账号对这个团队项目只有只读权限 |
| `TEAM_NOT_FOUND` | 团队不存在，或账号不是它的成员 |
| `REMOTE_CHANGED` | 远端地址或项目身份变化；用 remote add 明确选择后再同步 |
| `NON_FAST_FORWARD` | 远端已变化，push 未覆盖。先运行 `itt pull`，再 push |
| `QUOTA_EXCEEDED` | 账号或团队达到 100 个项目或 1 GB 历史存储的上限 |
| `HUB_STATE_INVALID` | 本地 remote 或 baseline 状态格式损坏 |
| `INVALID_LOCAL_SNAPSHOT` | 本地 Intent 历史不是合法完整图；pull 前应运行 `itt doctor` |
| `INVALID_REMOTE_HISTORY` | IntHub 返回内容的身份、协议、摘要、schema 或对象图不合法 |
| `INCOMPLETE_HISTORY` | ref 指向的修订还没有全部到达。再运行一次 `itt push` |
| `INVALID_BLOB` | 上传的 blob 与摘要或结构不符 |
| `INVALID_HISTORY` | 推送的 tree 与其对象不一致 |
| `INVALID_SNAPSHOT` | 推送的修订里有无效或读不出的对象 |
| `HISTORY_CONFLICT` | 推送会从 `main` 删除内容或重开已结束的对象。按 `main` 的状态结束它，再推送 |
| `SNAPSHOT_NOT_FOUND` | 远端没有这个项目或分支的历史 |
| `TOKEN_ENDPOINT_MISMATCH` | `--token` 或 `INTHUB_TOKEN` 会发到你没有指定的地址 |
| `RATE_LIMITED` | 请求过多。IntHub 给了等待时间时，`details.retry_after` 是要等的秒数。不超过 5 秒的 `itt` 会等完再发一次，更长的立即报告 |
| `PULL_APPLY_FAILED` | 恢复 8.1 之前被中断的 pull 失败；`details.committed` 表示是否已到达 committed 状态，`details.recovery_required` 表示是否还需再次恢复 |
| `NETWORK_ERROR` | 无法连接 IntHub |
| `NETWORK_TIMEOUT` | IntHub 未在有界请求时间内响应；变更是否完成可能未知 |
| `SERVER_ERROR` | IntHub 返回错误或非法 JSON。IntHub 给了请求编号时，`details.request_id` 就是这个编号，报告故障时带上它 |

## 运行约束

- Git 可选；在 Git 仓库内 `itt init` 会将 `.intent/` 加入当前克隆的 `.git/info/exclude`，不修改团队共享的 `.gitignore`；写入失败会返回 warning
- 账户鉴权是全局的：默认服务地址属于用户级配置，token 交给 credential helper，项目级 `hub.json` 只保存地址和项目身份
- `itt remote` 独立于 Git origin；不同本地副本通过相同地址和项目名共享历史；旧 workspace 入口已移除
- 显式 `--token` 和 `INTHUB_TOKEN` 会覆盖已保存凭据，且绝不会持久化到 `hub.json`
- Pull 先抓取，校验远端最新修订，再合并；自动维护不会隐含 pull 授权
- IntHub Local 默认绑定 `127.0.0.1`，但当前 API 不强制校验 Bearer Token，且使用宽松 CORS；不要将它暴露到局域网或公网
- IntHub 生产配置使用 Tenon 统一登录和有时限的只读 HttpOnly Web 会话；CLI 写入使用当前账户签发的 access token（HTTP `Bearer`），项目读写按账号归属和团队角色授权，生产数据库使用 PostgreSQL
- 对象和 Hub 配置通过原子替换写入，变更命令使用带有界 owner 诊断的工作区级跨进程写锁；这会串行化 Intent CLI 写入，但不会把 `.intent/` 变成多用户数据库
- IntHub 请求每次尝试最多等待 15 秒、最多尝试两次；随附 argv 适配器具有 60 秒进程安全超时，并始终输出一个 JSON 文档
- 对象 ID 在路径 I/O 前校验，对象路径必须留在对应类型目录内，`.intent/` 对象存储拒绝符号链接重定向
- 描述性字段写一次；状态与自动维护的关系字段会随着后续命令推进
- 新 ID 是随机哈希，所以多份副本并行记录也不会冲突。文本输出显示 7 位，参数接受至少 4 位的唯一前缀

## 卸载

在每个项目里运行 `itt maintenance off --remove-hooks`，如果也想删除历史，再运行 `rm -rf .intent`。然后卸载 CLI：

- 在 macOS 或 Linux 上用安装脚本装的：`rm -rf ~/.local/share/intent ~/.local/bin/itt`。
- 在 Windows 上用安装脚本装的：删除 `%LOCALAPPDATA%\Intent`，并从用户 `PATH` 里去掉它的 `venv\Scripts` 目录。
- 用 pipx 或 uv 装的：`pipx uninstall intent-history` 或 `uv tool uninstall intent-history`。

用 `npx skills remove intent-cli -g` 卸载 Skill。IntHub 访问令牌在过期前一直有效，可以在 IntHub 的设置里作废。
