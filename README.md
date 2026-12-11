# novel — 中文网文多角色协作写作 Skill

一个可移植的 Agent Skill：把长篇网文写作拆成分工明确的角色（写手 → 去 AI 味润色 → 两位评审 → 质量门控 → 摘要入库），配上世界规则、角色契约、章节契约和伏笔追踪，产出接近人类写手的长篇中文网络小说。

整个 Skill 就是 `novel/` 这一个目录：一份 `SKILL.md`、一组角色定义、一个纯 Python 标准库写的引擎。不依赖任何特定工具的插件机制、钩子或专有 API，凡是支持 `SKILL.md` 格式、能跑 Python、能读写文件的通用 Agent 工具都可以用。

## 它是怎么工作的

```
你（或你的 Agent）           引擎 scripts/novel.py             角色 roles/*.md
─────────────────           ──────────────────────           ────────────────
「写下一章」        ──►      读项目状态，组装任务清单
                   ◄──      「派发写手，prompt 如下」   ──►   写手写初稿
「写完了」          ──►      跑格式 / 用语 / 统计检查
                   ◄──      「派发润色编辑」            ──►   润色
                    …        汇总评审分数，按固定规则判定
                   ◄──      「第 12 章已入库，4.3 分」
```

- **引擎**决定下一步做什么，并完成所有能用程序完成的事：组装每个角色的输入、格式与用语检查、分数汇总与门控判定、状态与伏笔的入库、定期一致性校验的调度
- **角色**各自在独立的子任务里工作，只拿到自己需要的材料。写手看不到评分标准和黑名单；评审看不到写手的思路
- **调度方**（宿主 Agent）只做三件事：照引擎说的派发子任务、把需要拍板的事交给用户、把结果讲给用户

## 安装

要求：Python 3.8+（只用标准库），以及一个支持 `SKILL.md` 的 Agent 工具。

把 `novel/` 整个目录放进你所用工具的 skills 目录即可：

```bash
git clone https://github.com/DankerMu/novel-writer-plugin.git
# Claude Code（已实测）：个人级
cp -r novel-writer-plugin/novel ~/.claude/skills/novel
# 或项目级
mkdir -p <你的小说目录>/.claude/skills && cp -r novel-writer-plugin/novel <你的小说目录>/.claude/skills/novel
```

其他工具（Open WebUI、WorkBuddy、Kimi Work、Antigravity 等）的 skills 目录位置和导入方式各不相同，以各自文档为准；有的支持直接上传整个目录或 zip。目前**只在 Claude Code 里实测过**，见下方「已知限制」。

宿主需要具备：

| 能力 | 用途 | 没有会怎样 |
|------|------|-----------|
| 读写本地文件 | 角色读素材、写稿 | 无法使用 |
| 执行 `python3` | 运行引擎 | 无法使用 |
| 子任务 / 子智能体 | 各角色隔离运行 | 可降级：由主 Agent 依次扮演各角色，评审独立性变弱（`SKILL.md` 里有说明） |
| 并行子任务 | 两位评审同时跑 | 顺序执行，慢一些 |

## 使用

装好后直接用自然语言说：

| 你说 | 发生什么 |
|------|---------|
| 「我想开一本新小说」 | 收集题材 / 主角 / 冲突 → 建世界观、角色、风格 → 规划并写出前 3 章 |
| 「续写下一章」「写 3 章」 | 单章流水线，一次最多 5 章 |
| 「看看进度」 | 进度、评分走势、伏笔状态 |
| 「规划下一卷」「做卷末回顾」「质量回顾」 | 对应流程 |
| 「加一个反派角色」「把这条规则改一下」 | 更新设定 |

也可以直接调用引擎看它在想什么：

```bash
python3 novel/scripts/novel.py status --project <小说目录>
python3 novel/scripts/novel.py next --begin --project <小说目录>
```

## 单章流水线

```
写手初稿 → 脚本检查 → 润色 → 脚本复查 → [质量评审 ∥ 内容评审] → 门控
                                                                  ├─ 通过 → 摘要 → 入库
                                                                  ├─ 润色后通过
                                                                  ├─ 修订（定向 1 轮 / 全量最多 2 轮）
                                                                  └─ 暂停，交给作者决定
```

- **质量评审**：合规检查（世界规则 / 角色契约 / 章节契约 / 故事线规范 / 平台硬门）+ 5 个维度评分（情节逻辑、角色塑造、节奏、风格自然度、语域方差）
- **内容评审**：读者参与度 + 内容实质（信息密度、剧情推进、对话效率）+ 视角越界 + 跨章逻辑
- **门控**：综合分 ≥ 4.0 通过，3.5–3.9 追加润色，3.0–3.4 修订，更低交给作者；任一硬门槛不过至少修订
- **格式硬门槛**：破折号、非直角引号、正文里漏出的伏笔代号或模型标签，润色两遍仍在就停下，不评审也不入库
- 第 10 章起每 5 章做一次最近 10 章的一致性校验，完成前不能写下一章

详见 [`novel/references/continue/pipeline.md`](novel/references/continue/pipeline.md) 和 [`novel/references/methodology/quality-rubric.md`](novel/references/methodology/quality-rubric.md)。

## 目录结构

```
novel/                      ← 整个 Skill
├── SKILL.md                入口：调度方读它
├── roles/                  8 个角色定义
│   ├── chapter-writer.md       写手
│   ├── style-refiner.md        去 AI 味润色
│   ├── quality-judge.md        质量评审
│   ├── content-critic.md       内容评审
│   ├── summarizer.md           摘要与状态记录
│   ├── continuity-checker.md   跨章一致性校验
│   ├── world-builder.md        世界观 / 角色 / 风格
│   └── plot-architect.md       卷大纲与章节契约
├── scripts/
│   ├── novel.py            引擎入口（命令行）
│   ├── engine/             状态机、任务清单、门控、入库、规划
│   └── tools/              格式 / 用语 / 术语 / 统计检查脚本
├── references/             流程与方法论文档（按需读取）
└── templates/              新项目模板、平台指南、声音预设

tests/                      引擎单元测试 + 测试用的示例项目
eval/ scripts/ docs/        历史评估工具与设计文档（见「已知限制」）
```

小说项目本身是另一个目录，目录和文件都用中文命名（`创作纲领.md`、`正文/第001章.md`、`卷/第01卷/大纲.md` 等），完整清单见 [`novel/references/continue/project-files.md`](novel/references/continue/project-files.md)。

## 开发

```bash
python3 -m unittest discover -s tests          # 引擎测试，全部离线、不调用模型
python3 tests/fixture.py /tmp/demo-novel       # 生成一个示例小说项目
python3 novel/scripts/novel.py next --begin --project /tmp/demo-novel
```

改角色文件里的 JSON 示例时注意：测试会把示例喂给引擎的校验器，示例与引擎不一致会直接失败。

## 已知限制

- **只在 Claude Code 里跑通过**：开书流程（建世界观、角色、风格，规划前三章）一次，完整的单章流水线（写手 → 润色 → 双评审 → 摘要 → 入库）两次；修订回环、滑窗校验、卷规划、卷末回顾只有离线测试覆盖，没有用真实模型跑过。Open WebUI、WorkBuddy、Kimi Work、Antigravity 尚未实测；设计上只依赖「读写文件 + 跑 Python + 子任务」，但各家子任务机制的细节可能需要微调 `SKILL.md` 的措辞
- **评分权重和阈值未经校准**。从 9 维度精简到 5 维度后，权重是按原比例重新归一的，门控阈值沿用旧值，没有用人工标注数据重新验证
- `eval/`、`scripts/`（校准与回归工具）是为旧的 9 维度评分写的，**尚未适配**新的评分结构，目前不可用
- `docs/dr-workflow/`、`openspec/`、`plugin-patch-plan.md` 是历史设计记录，描述的是旧的 Claude Code 插件形态

## 许可

见 [LICENSE](LICENSE)。
