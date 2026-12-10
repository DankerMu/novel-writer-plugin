# 开书：从零到黄金三章

从一个想法出发，建好设定、角色和风格，规划并写出前 3 章（黄金三章），让用户看到成品再决定后续。全程约需一小时，其中大部分是三章的写作与评审。

下文的命令都是 `python3 SKILL_DIR/scripts/novel.py <命令> --project <项目目录>` 的简写。向用户提问时用你所在工具提供的提问方式；没有专门的提问机制就直接在对话里问，并等用户回答。

**随时可以中断。** 回来后运行 `status`：返回的 `quick_start_next` 说明下一步是什么（它是根据项目里已有的文件判断的），从对应的 Step 接着做。

| `quick_start_next` | 接下来做 |
|--------------------|---------|
| `D:world` | Step D 第 1 步 |
| `D:characters` | Step D 第 2 步 |
| `E:style` | Step E |
| `F0:mini-plan` | Step F0 |
| `F:trial-chapters` | Step F |
| `G:style-from-trial` | Step G 第 1 步 |
| `G:wrap-up` | Step G 第 2 步 |

## Step A：收集最少输入

一次问完三件事：

1. **题材**（玄幻 / 都市 / 科幻 / 历史 / 悬疑 / 言情 / 其他）
2. **主角概念**：一句话，谁 + 起始处境
3. **核心冲突**：一句话，主角要克服什么

题材涉及需要查证的领域（历史、硬科幻、军事、医学、法律、古代制度等）时，提醒用户一句：有背景资料的话可以放进项目的 `research/` 目录（`.md` 文件），设定会更扎实；没有也可以直接开始。

## Step B：风格、平台、声音

**风格来源**（选一个，并当场把所需材料收齐，不要拖到后面再问）：

| 选项 | `source_type` | 需要收集 |
|------|---------------|---------|
| 提供自己写的样本（推荐） | `original` | 用户粘贴 1-3 章自己的文字 |
| 参考某位作者 | `reference` | 作者名 |
| 用预置风格方向 | `template` | 用户想要的风格方向（一句话描述即可） |
| 先写后提 | `write_then_extract` | 无。先按题材默认风格写三章，再从成品里提取 |

**目标平台**：

| 选项 | `platform` |
|------|------------|
| 番茄小说：免费、短章、快节奏 | `fanqie` |
| 起点中文网：付费长章 | `qidian` |
| 晋江文学城：女性向，文笔要求高 | `jinjiang` |
| 不针对特定平台 | `general` |

用户说了别的平台，就用用户给的名字（没有对应的平台指南时按 `general` 的标准评审）。

**声音基调**（决定叙述者的态度和主角内心的语气）：

| 选项 | 适合 |
|------|------|
| `snarky-storyteller`：有态度的说书人 + 嘴贱乐观的实用主义主角 | 都市异能、轻科幻、穿越日常、带吐槽的玄幻 |
| `austere-narrator`：冷峻克制的观察者 + 沉静内敛的主角 | 仙侠、悬疑、硬派玄幻、传统修真 |
| `empathetic-observer`：温情共情的旁白 + 细腻的主角 | 都市言情、青春校园、家庭伦理、轻治愈 |
| `epic-chronicler`：史诗叙事者 + 宿命感主角 | 宏大玄幻、洪荒、仙侠史诗 |
| `custom`：不用预置，完全从用户样本里提取 | 用户提供了自己的样本且风格鲜明 |

只接受这五个值。用户的回答对不上就再问一次，**不要替用户挑一个默认值**。

## Step B.5：确认创作纲领

把已经收集到的信息整理成预览给用户看，并请用户补充三项（可留空）：**书名**、**基调**（轻松幽默 / 热血 / 暗黑压抑 / 细腻温暖……）、**节奏**（快节奏爽文 / 慢热 / 张弛交替）。

```
创作纲领预览（留空的项稍后由设定阶段补全）：
- 书名：…
- 题材：…
- 主角：…
- 核心冲突：…
- 基调：…        节奏：…
- 风格来源：…    平台：…    声音：…
```

用户确认后再往下走。**没有经过用户确认的纲领不要交给任何角色。**

## Step C：创建项目

```
init --platform <platform> --voice <声音基调>
```

然后：

1. 把确认过的内容填进项目的 `brief.md`（替换模板里的占位符；用户没给的项保留占位，设定阶段会补）。`每卷章数` 用户没说就填 `30-60`
2. 把 `style-profile.json` 的 `source_type` 改成 Step B 选定的值
3. `original`：把用户粘贴的样本原样存成 `research/style-sample-1.md`（多份依次编号）

## Step D：世界观、角色、故事线

1. **世界观**：`role-task world-builder --mode world-init`，按返回的 `dispatch` 派发子任务（派发规矩见 SKILL.md）。产出精简设定、不超过 3 条核心硬规则、1 条主线故事线
2. **角色**：`role-task world-builder --mode character-create --request "创建主角和核心配角，共不超过 3 人：<主角概念>……"`，派发
3. 如果出现了 `world/research-suggestions.json`：把建议列给用户，问是继续还是先去补资料。选补资料就在这里停下，用户回来后从 `status` 继续
4. 角色建好后，把 `brief.md` 里还空着的「世界观一句话」「主角姓名 / 目标 / 内在矛盾」按设定补上

子任务回复里如果有「需要用户决定」的事项（比如规则冲突），讲给用户，拿到决定后带着 `--request` 重新派发。

## Step E：风格提取

| `source_type` | 命令 |
|---------------|------|
| `original` | `role-task world-builder --mode style-extract --set source_type=original --input research/style-sample-1.md`（多份样本就多个 `--input`） |
| `reference` | `role-task world-builder --mode style-extract --set source_type=reference --set reference_author=<作者名>` |
| `template` | `role-task world-builder --mode style-extract --set source_type=template --set style_template=<风格方向>` |
| `write_then_extract` | 跳过这一步 |

产出 `style-profile.json`（风格指纹 + 声音设定）和 `style-samples.md`（分场景的风格样本）。这一步不再向用户提问。

## Step F0：规划黄金三章

1. 看一眼题材和平台的组合是否少见（`references/methodology/golden-chapter-criteria.md` 末尾列了无效和少见的组合）。命中就提醒用户一句，不阻塞
2. `role-task plot-architect --mode mini`，派发。规划师产出前 3 章的大纲、章节契约、伏笔计划和故事线调度
3. 运行返回的 `then`（`plan-check`）：
   - `plan_ready` → 运行它给的 `then`（`plan-commit`），规划生效。这一步不需要用户审核
   - `blocked` → `errors` 列出了问题。带着 `--request "修正：<errors>"` 重新派发规划师
4. `plan-commit` 的结果里 `new_characters` 不为空时，逐个建档：`role-task world-builder --mode character-create --request "<name>：<brief>，首次出场第 <first_chapter> 章"`

## Step F：写黄金三章

按 SKILL.md 的「续写循环」写 3 章。与平时写作完全是同一条流水线：写手 → 润色 → 两位评审 → 门控 → 摘要入库。

第 3 章入库时 `result.notices` 里会有 `trial_done`，表示三章写完了。

## Step G：看结果，定去向

1. **先写后提的情况**（`quick_start_next` 为 `G:style-from-trial`）：`role-task world-builder --mode style-extract --set source_type=write_then_extract`，派发。从写出来的三章里提取风格
2. 运行 `status`，把三章的结果讲给用户：每章标题、字数、评分、门控结论、修订次数。告诉用户正文在 `chapters/chapter-001.md` 到 `003.md`
3. 问用户下一步：

| 选项 | 做法 |
|------|------|
| 进入卷规划（推荐） | `state --set VOL_PLANNING --volume 1`，然后按 `references/start/vol-planning.md` 把第 1 卷剩下的章节规划出来 |
| 调整风格再看 | 收集新的样本或要求，回到 Step E 重新提取；之后可以让用户决定是否重写 |
| 推倒重写这三章 | `reset-trial`（清掉三章和它们的规划，设定和风格保留），回到 Step F0 |
