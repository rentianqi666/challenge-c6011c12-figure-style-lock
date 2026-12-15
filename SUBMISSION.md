# SUBMISSION · 科研绘图：系列图的素材与风格统一（challenge-c6011c12）

提交包是一个可被 Agent 调用的 Skill：`SKILL.md` 入口 + 案例样式提取 + 案例素材嵌入 +
视觉令牌 + 39 个图标 + 13 个纯标准库脚本 + 规则文档 + 自造验证样例。平台会把 Skill 挂到
`/skills/weekly-skill`，在官方测试案例上用 `/input/case.json` 与 `task.md` 驱动。本包
**不含**任何官方案例的预制答案或伪造的运行记录；包内只有文本文件（SVG/JSON/MD/PY），
没有任何图片二进制。

---

## 一、好任务：它解决什么真问题

**适用对象与场景**
一篇论文或一套汇报里往往有 3–10 张互相关联的插图：示意图、机制图、流程条、图例、标注。
它们由不同人、不同时期、不同工具画成——同类对象画法不同、配色各一套、字体不一致。
真正的高频痛点是**增补与替换**：改动一张图，整套图的视觉一致性就得重做一遍；而题目给的
「可用素材」和「参考样式」经常没有被真正用进图里。

**典型输入**
- `/input/case.json`：图稿清单（已有 SVG / 待增补描述 / 只有位图）、对象说明、**可用素材**
  （SVG 或位图文件）、参考样式或明确样式要求、`output_contract`；
- `/input/task.md`：案例自己的用语与保留要求；
- 图稿可能是 SVG、位图或只有文字描述。

**期望产出**
每张图一份可编辑 SVG 与同名的 PNG 预览；一份可复用的「对象 → 图标/素材 → 颜色角色」对应
关系（`asset-map.json`，从成品 SVG 反向读取）；一份样式配置（`style.json`，记录每个覆盖值的
来源）；一份满足输出契约的 `result.json`。

**明确不处理**
- 不做统计分析、假设检验、模型训练；不写论文正文、不做期刊排版模板；
- 不重建缺失的科学内容：案例没给的节点、数量、标签一律不编；
- 不描摹、不用生图模型重画既有图：位图只做保真包装，按文字枚举时才重建并写明；
- 不把渐变/图案/滤镜粗暴压成单色（它们可能编码数据，保留并列为人工复核项）。

**为什么值得做**
风格统一目前靠人眼和手工：改一次颜色要翻十张图，换一个图标要重画四条连线。
把它变成「案例素材 + 案例样式 + 可检查的产物」，才可能在下一个案例里**复用**而不用重做；
才能把「风格是否统一」从感觉变成可以逐条断言的检查。

---

## 二、好作品：Skill 怎么设计

**原则：案例给的优先，默认令牌只是兜底。**
优先级：案例明确样式规则 > 参考图（SVG/位图）提取 > 多数既有图的风格 > 本包默认令牌。

| 文件 | 职责 |
| --- | --- |
| `SKILL.md` | 入口：硬规则、流程与退出码、案例素材/样式/位图的处理、限制 |
| `style/tokens.json` | 默认视觉令牌：调色板角色+别名、字号阶梯、线宽、圆角、图标网格 |
| `symbols/symbols.svg` | 39 个线性图标（24×24 网格、1.6px 线宽、`currentColor`） |
| `symbols/index.json` | 中英文关键词 → 图标，未知对象落到 `sym-sample` |
| `scripts/extract_style.py` | 案例明确规则 / 参考 SVG / 参考位图 → tokens 覆盖 + provenance + 置信度 |
| `scripts/assets.py` | 案例素材注册：SVG → `<symbol id="case-asset-...">`，位图 → data-URI `<image>` 符号 |
| `scripts/build_figure.py` | 按 spec 组合新图；**节点先解析案例素材，再解析图标库**；产物自身过一遍风格锁 |
| `scripts/restyle_svg.py` | 既有 SVG 保几何重着色 + 语义保真审计（文本/id/几何属性/文本坐标/布局） |
| `scripts/wrap_raster.py` | 位图保真包装：原像素嵌入，只统一画布/边距/标题/说明（不矢量化） |
| `scripts/intake.py` | 未知 `case.json` → `brief.json`（记录 JSON 路径与未决项） |
| `scripts/contract.py` | 契约解析：`required_fields/required/fields/properties/items`、点路径、类型、路径安全 |
| `scripts/check_outputs.py` | 契约 + 风格 + 绑定 + 完整性四类检查 |
| `scripts/emit_result.py` | `result.json`：契约字段、缺失即 `null`、`contract_report` |
| `scripts/pipeline.py` | 一条命令：intake → style → assets → figures → map → render → result → check |
| `scripts/finalize.py` | 只处理 `result.json` 列出的图：再走风格锁、补 PNG、同步清单（幂等） |
| `scripts/render_png.py` | SVG→PNG，六级后端（cairosvg/rsvg/inkscape/magick/headless chrome/Pillow） |
| `scripts/pgstyle.py` | 令牌、颜色→角色解析（色相/亮度）、风格指纹、字号归一 |
| `docs/` | 工作流、一致性规则、陌生 case（含素材/契约形态）、故障排查 |
| `prompts/image-model.md` | 何时才该调用生图模型，以及带令牌值的提示词 |
| `templates/` | spec 的 JSON Schema（含 `asset` 字段）+ 示例 |
| `tests/sample-case/` | 自造两图案例，**带 5 个 SVG 素材**（其中 2 个被节点使用、3 个 declared-unused） |
| `tests/sample-case-b/` | 自造嵌套面板案例（不同 `case.json` 结构） |

**两条路径，按"能不能保住几何"分流**

1. **restyle**（案例给了 SVG）：解析后用令牌重写 `fill/stroke/font-*/stroke-width`；
   文本、id、几何属性、文本坐标、根布局前后逐项一致才是 `content_preserved=true`。
2. **build**（案例只给描述）：节点优先使用案例素材（`"asset": "T cell"` 或节点标签等于素材名），
   没有匹配才用图标库；布局是确定性的。
3. **wrap_raster**（只有位图）：原图以 data-URI 嵌入 SVG，只统一画布、边距、标题、说明；
   `result.json.limitations` 写明科学内容是位图复制。

**关键判定规则**
- **素材是被渲染的，不是被登记的**：`asset-map.json` 从成品 SVG 的 `<use>` 反向读取；
  素材未使用就标 `declared-unused`；未观测到颜色角色就写 `null`（不再按调色板轮转兜底）。
- **同一对象跨图同图标同角色**：冲突即违规（除非列入 `deliberate_variants`）。
- **样式可追溯**：`style.json.override` 记录每个被改值的来源/方法/置信度；
  被当作 `font` 的散文句式会被拒绝。
- **保真审计升级**：从"元素计数"升级到"几何属性 + 文本坐标 + 布局 + id 序列"逐项比对；
  未支持的构造（gradient/pattern/filter/mask/image）保留不压平，并标 `manual_review_required`。
- **状态由证据决定**：`success` 需要"图齐 + PNG 齐 + 检查 0 违规 + 契约无缺 + unresolved 空"；
  否则 `partial`/`failed`，退出码 0/4/2/1/3 写在 SKILL.md 里。

**如何复用到新案例**
拷贝 `style/tokens.json`、`symbols/`、`scripts/` 不动；保留 `asset-map.json` 里重复出现的对象
（同图标、同角色）；只新增新对象；跑 `pipeline.py`，比对新旧 `checks.json` 的指纹一致。

---

## 三、好效果：实际做过的验证

> 以下全部是本机真实运行的结果；未使用官方测试案例（原因见"限制"）。

**验证 1 · 带素材的自造案例（`tests/sample-case/`，5 个案例 SVG 素材）**
一张风格混乱的既有 SVG + 一张新增示意图（两个节点分别用案例素材 `cytokine`、`T cell`）。运行 `pipeline.py`：

- 产出 2 张图：`fig-01` restyle、`fig-02` build；**成品 SVG 中嵌入 `<symbol id="case-asset-T-cell">` 与
  `<symbol id="case-asset-cytokine">`，并以 `<use href="#case-asset-...">` 引用**；
- `asset-map.json`：`T cell`/`cytokine` 为 `source=case-provided` 且 `status=verified`；
  `Macrophage`/`Fibroblast`/`ECM` 为 `declared-unused`；3 条映射全部由 `<use>` 反向生成；
- `fig-01` 的保真审计 6 项全 true（文本/id/几何属性/文本坐标/布局/计数）；
- `check_outputs.py` 退出 0、0 违规；`result.json.status = success` 且带 `contract_report`。

**验证 2 · 嵌套面板案例（`tests/sample-case-b/`）**
`case.json` 把图放在 `plate.panels[]`（不同结构）。识别 2 图；统一调色板/字体；检查通过。

**验证 3 · 确定性**
同一输入连续运行两次，7 个产物（2 SVG、2 PNG、result/asset-map/style）SHA-256 全部一致。

**验证 4 · 样式提取（显式规则与参考图）**
- 显式 `style.palette/font_family/stroke_width` → tokens 覆盖正确，provenance 记录来源；
- 参考 SVG（`#123456`×4、`#654321`×2、Verdana、1.8px）→ primary/secondary、字体、线宽被提取；
- 案例里把一句"one family for all labels…"放在 `font` 键下 → **被识别为散文并拒绝**，不会当字体。

**验证 5 · 契约与状态**
- 嵌套契约 `required/properties/items` + 点路径 `figures[].svg`：缺失能检出，`case_id` 类型错能检出，
  `../escape.svg` 路径不安全能检出；
- 案例要求一个无法填充的 `metrics` 字段 → `result.json` 写 `null`、进 `unresolved`，
  **状态降到 `partial`、退出码 4**（不再自报 success）。

**验证 6 · 保真审计能抓篡改**
把 restyle 产物里一条连线的 `x2` 改 5 像素 → 审计 `geometry_attributes_identical=false`、
`content_preserved=false`（旧版只数元素，抓不到）。

**验证 7 · finalize 只处理清单内的图**
输出目录里放一个 `nested/icon.svg` 干扰项：`finalize.py` 只处理 `result.json` 里的 1 张图
（`selection=manifest`），图标文件字节不变；对 pipeline 产物幂等（0 文件变化）。

**验证 8 · 位图包装**
生成 120×80 PNG → `wrap_raster.py` → SVG 内嵌 `data:image/png;base64`，`render_png.py` 能渲染预览。

**验证 9 · 阴性检查仍有效**
检查器真实拦下：调色板外颜色、图标线宽误报、跨图线宽不一致、输入路径误当产物、
映射不在图里（`mapping_not_in_figure`）、同对象映射冲突（`object_mapping_conflict`）。

**自动化回归**：37 条断言全部通过（素材/样式/契约/状态/篡改/finalize/位图/确定性/映射）。

**仍会失败或有限制的情况（如实列出）**

1. **未在官方案例上验证**：4 个案例输入打包在 Wenyon 数据集
   `paper2arm-task-challenge-c6011c12-86d907f2@1`，本机下载依赖 `bohr` CLI，
   而本机 Windows「智能应用控制」禁止运行其未签名二进制；平台前端也明确没有网页下载入口。
   因此对官方 `case.json` 的字段只能靠 `intake.py` 的启发式与 `docs/case-schema.md` 兜底。
2. **样式提取是测量，不是设计系统阅读**：位图参考只能采主色，不能恢复字体/线宽；
   参考 SVG 才能量字体族与线宽。
3. **位图/位图素材不做矢量化**：只保真嵌入 + 统一外围；`limitations` 如实写明。
4. **Pillow 兜底不是保真渲染**：渐变/滤镜/遮罩/裁剪/虚线在预览后端被近似或忽略；
   SVG 仍是权威产物（且不压平效果）。
5. **颜色归角色是色相/亮度判定**：极低饱和中间色可能落到中性角色；需要时加 `palette.aliases`。
6. **builder 不是通用图表引擎**：面向节点—连线示意图、面板、图例、注记、比例尺；
   定量图表应保留原图几何再 restyle。
7. **字号归一以中位数为锚**：若字号已全部在令牌阶梯内则保持原层级不动（保证幂等）；
   极端版式可能锚错，需在 spec 中显式指定。
