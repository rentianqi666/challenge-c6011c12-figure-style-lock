# SUBMISSION · 科研绘图：系列图的素材与风格统一（challenge-c6011c12）

提交包是一个可被 Agent 调用的 Skill：`SKILL.md` 入口 + 一份视觉令牌 + 一套 24px 图标库 +
九个纯标准库脚本 + 规则文档 + 自造验证样例。平台会把 Skill 挂到 `/skills/weekly-skill`，
在官方测试案例上用 `/input/case.json` 与 `task.md` 驱动。本包**不含**任何官方案例的预制答案或
伪造的运行记录；包内只有文本文件（SVG/JSON/MD/PY），没有任何图片二进制。

---

## 一、好任务：它解决什么真问题

**适用对象与场景**
一篇论文或一套汇报里往往有 3–10 张互相关联的插图：示意图、机制图、流程条、图例、标注。
它们由不同人、不同时期、不同工具画成——同类对象画法不同、配色各一套、字体不一致。
真正的高频痛点是**增补与替换**：改动一张图，整套图的视觉一致性就得重做一遍。

**典型输入**
- `/input/case.json`：图稿清单（已有图稿的来源文件 / 待增补图稿的描述）、对象说明、
  可用素材、参考样式或明确的样式要求、`output_contract`；
- `/input/task.md`：案例自己的用语与保留要求（哪些对象、多少数量、哪些标注不能动）；
- 图稿可能是 SVG、位图或只有文字描述；素材是图标、参考图或参考配色。

**期望产出**
每张图一份可编辑 SVG 与同名的 PNG 预览；一份可复用的「对象 → 图标 → 颜色角色」对应关系
（`asset-map.json`）；一份样式配置（`style.json`）；一份满足输出契约的 `result.json`。

**明确不处理**
- 不做统计分析、假设检验、模型训练；
- 不写论文正文、不做期刊排版模板；
- 不重建缺失的科学内容：案例没给的节点、数量、标签一律不编；
- 不从低分辨率位图"猜"结构；位图输入只在有文字枚举时按描述重建，并在 `limitations` 里写明。

**为什么值得做**
风格统一目前靠人眼和手工：改一次颜色要翻十张图，换一个图标要重画四条连线。
把它变成「令牌 + 图标库 + 可检查的产物」，才有可能在下一个案例里**复用**而不用重做；
也才谈得上验收——现在的"风格是否统一"多半只能凭感觉，本 Skill 把它变成可以逐条断言的检查。

---

## 二、好作品：Skill 怎么设计

**分工**

| 文件 | 职责 |
| --- | --- |
| `SKILL.md` | 入口：什么时候用、硬规则、十步流程、位图与复用策略、已知限制 |
| `style/tokens.json` | **唯一的视觉真源**：画布/调色板角色与别名/字号阶梯/线宽/圆角/图标网格 |
| `symbols/symbols.svg` | 24×24 网格、1.6px 线宽、圆头圆角的线性图标库（39 个），颜色取 `currentColor` |
| `symbols/index.json` | 中英文关键词 → 图标，未知对象落到 `sym-sample` 且必须自带标签 |
| `scripts/pgstyle.py` | 令牌加载、颜色→角色解析（色相/亮度）、SVG 重着色、风格指纹 |
| `scripts/restyle_svg.py` | 既有 SVG 的**保几何**重绘：只改 paint / type / stroke |
| `scripts/build_figure.py` | 按 spec 组合新图（面板、节点、连线、图例、注记、比例尺） |
| `scripts/assets.py` | 案例素材注册：SVG → `<symbol id="case-asset-…">`（保留几何/颜色）、位图 → data-URI `<image>`；仅显式 `asset` 才使用 |
| `scripts/intake.py` | 未知 `case.json` → `brief.json`，记录每个值的 JSON 路径与未决项 |
| `scripts/render_png.py` | SVG→PNG，六级后端（cairosvg / rsvg / inkscape / magick / headless chrome / Pillow 兜底） |
| `scripts/check_outputs.py` | 契约 + 风格 + 完整性三类检查，逐条给出违规文件名与规则码 |
| `scripts/emit_result.py` | 组装 `result.json`：契约字段、缺失即 `null`、不猜 |
| `scripts/pipeline.py` | 一条命令串起 intake → restyle/build → render → map/style → result → check |
| `scripts/finalize.py` | 收尾闸：对输出目录里**所有** SVG（含手写图）再跑一遍风格锁、补 PNG、补齐 `result.json` 图目；幂等 |
| `docs/` | 工作流与决策点、一致性规则、陌生 case 的解析方法、实战故障排查 |
| `prompts/image-model.md` | 什么时候才该调用生图模型，以及带令牌值的提示词模板 |

**两条路径，按"能不能保住几何"分流**

1. **restyle**（案例给了 SVG）：解析后用令牌重写 `fill/stroke/font-*/stroke-width`，
   同时新增一个 `<style>` 与背景矩形（二者带固定 id，检查时排除）。
   文本、id、几何元素计数在前后完全一致——这是脚本自带的 census，不靠人确认。
   *为什么不是重画*：重画一定会漂移节点数、连线拓扑和措辞，而"原科学内容不得篡改"是评分项。
2. **build**（案例只给描述）：从 spec 组合，节点/连线/图例全部走令牌与图标库，
   布局是确定性的（无随机、无时钟），因此两次运行同字节。若节点显式写
   `"asset": "<素材名或 asset_id>"`，则改为嵌入并引用案例素材（见下）。

**关键判定规则**

- **颜色角色化**：任何实色都必须是角色或其"浅色版"（角色按 88% 混入底色）。
  浅色填充不单独定义，由角色推导——一个真源。彩色按**色相**归角色，无彩色按**亮度**分档，
  所以浅蓝不会因为"亮"被吞进灰色规则线角色。
- **字号归一**：以一张图的**中位字号**锚定到 18（正文），其余按同一比例缩放后吸附到阶梯。
  比"每个字号各自取最近值"更能让两张原本层级不同的图落到同一套字号上。
- **图标线宽独立**：图标保留 1.6 网格线宽，不参与图内线宽比较——否则有图标的图会被误判不一致。
- **契约字段缺失即 `null`**：`result.json` 不猜字段含义；缺失项进 `unresolved`，状态降为 `partial`。
- **诚实收尾**：只有"图齐、检查过、无未决"才写 `success`。

**案例素材（可选、显式 opt-in）**
案例给了素材并且要求使用时，节点写 `"asset": "T cell"` 即可；素材以
`<symbol id="case-asset-…">`（SVG，保留原几何与颜色）或 data-URI `<image>`（位图）嵌入，
用 `<use>` 引用。**节点标签与素材名相同不会自动绑定**；素材缺失/不可用时保留节点原图标库符号
并写入 `limitations`，不会谎报为已使用。`asset-map.json` 从成品 SVG 的 `<use>` 反向生成：
`case_assets[].status` 为 `verified` 或 `declared-unused`，素材行记录源文件、sha256、
`<use>` 元素 id 与渲染方式。没有素材的案例，输出与"纯图标库"路径逐字节一致。

**如何复用到新案例**
拷贝 `style/tokens.json` 与 `symbols/` 不动；拷贝 `asset-map.json` 并保留重复出现的对象
（同图标、同角色）；只新增对象，按关键词表匹配；跑 `pipeline.py`，对比 `checks.json` 里
每张图的指纹（颜色角色集、字体族、线宽集）是否与上一案例一致。指纹相同即"这套图还是同一套风格"。

---

## 三、好效果：实际做过的验证

> 以下全部是本机真实运行的结果，未参考、未使用官方测试案例（原因见"限制"）。

**验证 1 · 自造两图案例（`tests/sample-case/`）**
一张风格混乱的既有 SVG（`#1f77b4`/`#ff7f0e` 两套色、Times/Georgia 两种字体、0.8/2.5 两种线宽）
+ 一张新增示意图。运行 `pipeline.py`：

- 产出 2 张图，`fig-01` 走 restyle、`fig-02` 走 build；
- `fig-01` 的 `content_preserved = true`（4 个节点、3 条连线、7 个标签、13 个 id 全部保留，仅样式变化）；
- `check_outputs.py` 退出码 0，违规 0；两张图的字体族、线宽集完全相同，颜色角色集 Jaccard ≈ 0.67；
- PNG 由 SVG 渲染（本机无 cairosvg，走 Pillow 兜底，`render.json` 标注了后端）。

**验证 2 · 嵌套面板案例（`tests/sample-case-b/`）**
`case.json` 把图放在 `plate.panels[]` 里（与验证 1 的结构不同）。intake 仍识别出 2 张图；
两张原本用 Verdana/Georgia、`#2ca02c`/`#9467bd` 的图被统一到同一调色板与同一字体族，检查通过。

**验证 3 · 确定性**
同一输入连续运行两次，7 个产物（2 SVG、2 PNG、result/asset-map/style）的 SHA-256 **全部一致**（0 个不同）。

**验证 4 · 阴性检查有效**
开发过程中，检查器真实拦下过：调色板外的浅色填充（`color_outside_palette`）、
图标 1.6 线宽被误报（`stroke_width_outside_scale`）、
跨图线宽集不一致（`series_stroke_mismatch`）、
把输入资源路径误当产物（`artifacts_missing`）。
这些都被修在脚本或令牌里，而不是把检查放宽到"永远通过"。

**验证 5 · 收尾闸 `finalize.py`（新增）**
- 手写 SVG（Times/Georgia、`#d62728`、2.6px 线宽、26/14/10 字号）跑 `finalize.py`：
  `content_preserved = true`，颜色归到 `secondary`/`secondary-tint`、字体统一、字号落到
  34/18/14 阶梯、线宽落到 1/3，并自动生成同名 PNG 与 `result.json` 图目；
- 对 `pipeline.py` 的产物再跑 `finalize.py`：0 个文件发生变化（幂等）；
  图标 `<defs>` 内的 1.6px 网格线宽保持不变（重着色跳过 `<defs>` 子树）。

**验证 6 · 输入容错与素材匹配（新增）**
- 带 UTF-8 BOM 的 `case.json` / spec：全部读取路径改用 `utf-8-sig` 后通过（此前会
  `Unexpected UTF-8 BOM` 直接失败）；
- 图标库 23 → 39 个，新增小鼠/脑/心/肺/血管/注射器/药丸/抗体/受体/网络/折线图/箱线图/
  热图/时钟/数据库/计算机，并补齐中英文关键词；实测 `抗体→sym-antibody`、`数据库→sym-database`、
  `药物→sym-pill`、`小鼠→sym-mouse`、`热图→sym-heatmap` 等 16 个查询全部命中，
   `unknown thing → sym-sample`（默认兜底）保持不变；39 个 symbol 定义与索引条数一致。

**验证 7 · 案例素材显式绑定（新增，最后一次提交的增量）**
- `tests/sample-case/` 带 5 个 SVG 素材，其中两个节点显式 `asset`：成品 `fig-02.svg` 含
  `<symbol id="case-asset-T-cell">` / `<symbol id="case-asset-cytokine">` 与对应 `<use>`；
  其余 3 个素材在 `asset-map.json` 中标 `declared-unused`；`T cell` 映射为
  `source=case-provided`、`role=success`、`used_in[0].element_id=use-case-asset-T-cell-n3`；
  检查器通过、`result.json.status=success`、`fig-01` 保真不变；
- **标签不自动绑定**：节点标签"T cell"、未写 `asset` 时输出用图标库 `sym-cell-cluster`，
  不含 `case-asset-T-cell`，素材标 `declared-unused`；
- **缺失素材**：`asset` 指向不存在的文件时不崩溃，保留节点原符号并写 `limitations`，素材标 `unresolved`；
- **位图素材**：PNG 素材以 data-URI `<image>` 嵌入并以 `<use>` 引用，`render_mode=embedded-raster`，
  PNG 预览可渲染；
- **无素材回归**：`tests/sample-case-b/` 与 `tests/sample-case-plain/` 的产物与 77 分那一版
  （v3，sha256 `e72919a6…`）**逐字节一致**（`checks.json` 的绝对路径字段归一化后比较）；
- **引用鲁棒性**：节点 `asset` 支持素材名、案例 `asset_id`、注册 symbol id、文件名/词干；
  同名多素材的歧义引用会被拒绝（保留原图标库符号 + 写 `limitations`），不静默猜一个；
- 确定性：同输入两次运行，7 个产物 SHA-256 一致；自动化回归 27 条断言全过。

**仍会失败或有限制的情况（如实列出）**

1. **未在官方案例上验证**：本题 4 个案例输入打包在 Wenyon 数据集
   `paper2arm-task-challenge-c6011c12-86d907f2@1`，本机下载依赖 `bohr` CLI，
   而本机 Windows「智能应用控制」禁止运行其未签名二进制（`spawn EPERM` / 应用控制策略拦截），
   平台前端也明确没有网页端附件下载入口。因此本包的验证全部基于自造样例，
   对官方 `case.json` 的具体字段名只能靠 `intake.py` 的启发式与 `docs/case-schema.md` 的手工兜底。
2. **Pillow 兜底不是保真渲染**：渐变、滤镜、遮罩、裁剪路径、虚线在该后端被近似或忽略；
   SVG 仍是权威产物。正式环境建议装 cairosvg 或 librsvg。
3. **颜色归角色是色相/亮度判定**：极低饱和的中间色可能落到中性角色；
   需要精确时在 `palette.aliases` 里加一条别名即可。
4. **builder 不是通用图表引擎**：它面向节点—连线示意图、面板、图例、注记、比例尺；
   定量图表应保留原图几何再 restyle，而不是用它重画。
5. **字号归一以中位数为锚**：极端版式（例如一张图里没有正文字号，只有标题与脚注）可能锚错，
   此时在 `work/specs/*.json` 显式指定字号或在 restyle 后手工修正并记录。
   若一张图的字号已全部在令牌阶梯内，重着色会保持其原层级不动（也保证了幂等）。
