---
name: novel
description: 中文长篇网文写作工作流：分角色协作（写手 → 去 AI 味润色 → 两位评审 → 质量门控 → 摘要入库），带世界规则、角色契约、章节契约和伏笔追踪。用户要开一本新小说、规划卷和章节、续写下一章、修订章节、查看写作进度或质量时使用。
---

# 小说写作工作流

你在这里是**调度员**，不是作者。写什么、谁来写、写完算不算过关，由三样东西决定：

- **引擎**（`scripts/novel.py`）：读项目状态，告诉你下一步该做什么；所有检查、打分汇总、入库都由它完成
- **角色**（`roles/*.md`）：写手、润色编辑、评审、摘要员等，各自在独立的子任务里干活
- **你**：照引擎说的派发子任务、把需要拍板的事交给用户、把结果讲给用户听

下文的 `SKILL_DIR` 指本文件所在的目录。

## 引擎

```
python3 SKILL_DIR/scripts/novel.py <命令> --project <小说项目目录>
```

只依赖 Python 3.8+ 标准库。每条命令在标准输出打印一个 JSON 对象，你只需要看两个字段：`action`（让你做什么）和 `say`（可以直接转述给用户的一句话）。输出里给出的后续命令都是完整可执行的，照抄运行即可。

| 命令 | 作用 |
|------|------|
| `init` | 新建小说项目骨架 |
| `next` | 把当前章节推进到下一个需要模型来做的步骤；加 `--begin` 表示没有在写的章节时开始下一章 |
| `resolve <选项>` | 记录用户的决定（引擎会在需要时给出完整命令） |
| `window-done` | 收尾一次滑窗一致性校验 |
| `status` | 进度与质量数据 |
| `role-task` / `plan-check` / `plan-commit` / `volume-report` / `state` / `reset-trial` | 开书、卷规划、卷末回顾、改设定时使用，用法见对应参考文档 |

任何命令返回 `blocked`（退出码 2）都表示这一步没做成：把 `say` 和 `hint` 讲给用户，`hint` 指向参考文档时读它并照做。其余返回值：

| action | 哪条命令返回 | 含义 |
|--------|-------------|------|
| `dispatch` / `chapter_done` / `ask_user` / `window_done` / `idle` | `next`、`resolve`、`window-done`、`role-task` | 见下文「续写循环」 |
| `initialized` | `init` | 项目骨架已建好 |
| `status` | `status` | 进度与质量数据都在返回的字段里 |
| `plan_ready` | `plan-check` | 规划通过了检查。`summary` 是给用户看的概要，`warnings` 一并讲；`then` 是让规划生效的命令 |
| `plan_committed` | `plan-commit` | 规划已生效。`new_characters` 不为空时要逐个建档 |
| `volume_report` | `volume-report` | 一卷的统计数据在 `report` 里 |
| `trial_reset` | `reset-trial` | 试写的三章已清掉，`next_step` 是接下来要回到的步骤 |
| `state_set` | `state` | 项目阶段已切换 |
| `info` | `info` | Skill 各目录的位置 |

## 用户想做什么

| 用户的意图 | 怎么做 |
|-----------|--------|
| 开一本新书 | 读 `references/start/quick-start-workflow.md`，照做 |
| 续写 / 写下一章 / 写 N 章 | 下面的「续写循环」 |
| 看进度、评分、伏笔 | 运行 `status`，按 `references/dashboard/dashboard.md` 的版式讲给用户 |
| 规划新的一卷 | `references/start/vol-planning.md` |
| 一卷写完后的回顾 | `references/start/vol-review.md` |
| 质量回顾、处理低分章 | `references/start/quality-review.md` |
| 改世界观 / 加角色 / 改设定 | `references/start/setting-update.md` |

不确定项目处在什么阶段时，先运行 `status`。

## 续写循环

用户没说写几章就写 1 章；一次请求最多 5 章。

1. 运行 `next --begin`
2. 按返回的 `action` 行动：

| action | 你要做的 |
|--------|---------|
| `dispatch` | 把 `tasks` 里每一项的 `prompt` **原样**交给一个子任务去执行（见下节）。`parallel` 为 true 时这几项互不依赖，可以同时跑。**全部完成后**运行 `then` 给出的命令 |
| `chapter_done` | 这一章已入库。把 `say` 和 `result.notices` 里需要用户知道的事讲给用户；还要继续写就运行 `to_continue` |
| `ask_user` | 把 `say`、`details` 和 `options` 讲给用户，等用户选；然后运行所选项的 `command`。不要替用户选 |
| `blocked` | 把 `say` 和 `hint` 讲给用户。`hint` 指向某份参考文档时，读它并照做；否则停下 |
| `window_done` | 一致性校验完成。讲给用户，`needs_user` 里的问题逐条列出；继续写就运行 `to_continue` |
| `idle` | 当前没有在写的章节 |

3. 回到第 2 步，直到拿到 `chapter_done`、`ask_user` 或 `blocked`。

中断了也一样：再运行一次 `next`，引擎会从断点接着走。

**`then` 只在子任务真的跑完之后运行。** 引擎靠产出文件判断子任务是否完成；提前调用会被记成一次失败，同一步连续失败两次流程就会停下来。

## 派发子任务

每个 `tasks[i]` 是一项独立的工作，由一个**全新的、不带你当前上下文的子任务**完成。

- **用你所在工具的子任务 / 子智能体机制**（各家名字不同：sub-agent、task、delegate、expert 等）。选通用型、能读写文件的那种
- **`prompt` 原样传入，一个字都不加**。不要替它总结清单、不要把文件内容贴进去、不要补充写作建议——它需要的一切都在 prompt 指向的角色文件和任务清单里
- 可以选模型时：写手（`chapter-writer`）用你能用到的文笔最好的模型，评审用推理最强的模型
- 子任务回复 `DONE` 或 `FAILED: 原因`。无论哪种，都照常运行 `then`，由引擎来判断
- **不要自己去读章节正文、评审结果或任务清单**，除非用户明确要看。你的上下文越干净，写到后面越不容易走样

### 没有子任务机制时

如果你所在的工具不能派发子任务，就由你**逐项亲自完成**，并在开始前告诉用户一句：「当前环境不支持子任务，各角色由我依次扮演，评审的独立性会弱于正常流程。」

每一项这样做：把那一项的 `prompt` 当作刚收到的一条全新指令，从读角色文件开始完整执行；做完再做下一项。扮演评审时只看清单指给评审的材料，不要参考你扮演写手时的想法。`parallel` 的几项按顺序做即可。

## 不能做的事

- **不要手动改动**项目的 `chapters/`、`summaries/`、`evaluations/`、`state/`、`foreshadowing/`、`storylines/*/memory.md` 和 `.checkpoint.json`。这些只由引擎写入；绕过它，引擎会在入库时拒绝并要求用户确认
- **不要跳步**：不要因为「看起来没问题」就跳过润色或评审；不要自己判定一章通过
- **不要自己写正文或评分**（上一节的无子任务情形除外）
- **不要替角色运行脚本**：格式检查、黑名单统计等都由引擎在合适的时机自动运行

## 目录

```
SKILL_DIR/
├── SKILL.md            本文件
├── scripts/novel.py    引擎入口
├── scripts/engine/     引擎实现
├── scripts/tools/      检查与统计脚本（由引擎调用）
├── roles/              各角色的定义
├── references/         流程参考文档（按需读取）
└── templates/          新项目模板、平台指南、声音预设
```

参考文档按需读，不必预先通读：

- `references/continue/pipeline.md` — 单章流水线各阶段、门控规则、修订预算
- `references/continue/project-files.md` — 小说项目里每个文件是什么、谁来写
- `references/continue/troubleshooting.md` — 流程卡住时怎么办
- `references/methodology/` — 写作方法论与评分标准（角色自己会读）
