# Voice Persona 预置包

每份 JSON 定义一套"声音基调"——叙述者态度 + 主角内心语气 + 对话标签 / 比喻 / 节奏词默认偏好。新建项目时可选一套作为起点，或选 `custom` 完全从自己的样本里提取。

## 4 套预置

| 预置 | 适合题材 | 叙述者 | 主角基调 |
|------|----------|--------|----------|
| [snarky-storyteller](snarky-storyteller.json) | 都市异能、轻科幻、穿越日常、带吐槽属性的玄幻 | 有态度的说书人，自带冷嘲热讽 | 贱嗖嗖的乐观实用主义 |
| [austere-narrator](austere-narrator.json) | 仙侠、悬疑、硬派玄幻、传统修真、冷色调末世 | 冷峻克制的观察者 | 沉静内敛的理性审视 |
| [empathetic-observer](empathetic-observer.json) | 都市言情、青春校园、家庭伦理、轻治愈、年代文 | 温情的共情旁白者 | 细腻共情的内省 |
| [epic-chronicler](epic-chronicler.json) | 宏大玄幻、洪荒、仙侠史诗、传统东方奇幻 | 史诗叙事者 | 宿命感浓重的自觉 |

## 如何使用

### 方式 A：新建项目时选择

开书流程会问"选择声音基调"，5 个选项（4 预置 + custom），随后用 `init --voice <预置名|custom>` 建项目。选预置后它的 `voice_persona` 会写进 `style-profile.json`。

### 方式 B：手动合并

1. 打开选中的预置 JSON，复制 `voice_persona` 对象
2. 粘贴到项目 `style-profile.json` 里，覆盖同名字段
3. 预置里的 `_preset_name` / `_description` / `_how_to_use` 等下划线开头字段是说明，不需要复制到 style-profile.json

### 方式 C：custom 模式

1. `init --voice custom`（等价于把 `style-profile.json.voice_persona.voice_lock` 设为 `true`）
2. 把你想要模仿的样本放进项目的 `research/` 目录
3. 走风格提取（`role-task world-builder --mode style-extract --input <样本>`），自动提取 voice_persona 各字段并写出 `style-samples.md`

## voice_lock 开关行为

| voice_lock | 字段行为 |
|------------|---------|
| `false`（默认） | 空着的字段用 `snarky-storyteller` 的值补上 |
| `true` | 缺省字段视为"无偏好，由模型从 style-samples 自行感受"——适合走 custom 路线的新项目 |

## 自定义预置

想做自己的预置？照 4 份预置的字段结构写一个 JSON，放到本目录即可（`init --voice` 按文件名识别）。预置只是方便复用，本质是 `voice_persona` 对象的初始化数据。
