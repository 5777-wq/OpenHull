---
name: openhull
description: 用 OpenHull 做船舶初步设计。当用户要求做船舶初步设计/方案设计/主尺度/静水力/稳性校核（IMO IS Code）/阻力与推进估算/螺旋桨设计/耐波性/波浪失速/总布置简图/设计报告，或提到 OpenHull、要"设计一条散货船/油船/集装箱船"、要从任务书出设计方案时使用。技能会自动安装 openhull 命令行工具，按项目章程（公式白名单、拒绝式守卫）运行并把结果解释给用户。Use whenever the user mentions OpenHull, ship preliminary design, principal dimensions, hydrostatics, IS Code stability, resistance/propulsion, propeller design, seakeeping, speed loss, general arrangement, or wants a ship designed from a task book.
---

# OpenHull — 船舶初步设计工具链

OpenHull 是开源的参数化船舶初步设计 CLI（`openhull`）。它从一份任务书
（YAML）出发，自动完成：主尺度与重量平衡 → 参数化船型（Series 60 母型 +
Lackenby 变换）→ 静水力 → 大倾角稳性与 IMO IS Code 2.2/2.3 衡准 →
艾亚阻力与 Holtrop 推进因子 → B 系列螺旋桨设计 → 耐波性（书内公式 + 可选
capytaine RAO）→ Kwon 失速估算 → 总布置简图（DXF）→ 中文设计报告。

**v1.12.0 起（2.0 蓝图 Stage 0–4 全部落地）**，同一套内核还提供：多片
3D 船体内核与 IGES 读写（`hull-*` 句柄工具）、舱室/液容测深表、标准装载
工况、确定性破舱稳性、总纵强度（IACS/CCS 规则波浪弯矩）、KN 交叉曲线、
操纵性 K/T、Mercier–Savitsky 过渡艇阻力、Catmull-Clark 折角细分建模、
ISO 三视图 DXF/矢量 SVG/PDF 出图、水密 CFD STL 批导出、教材级计算书
（`calcbook`，Markdown/HTML/LaTeX）、**IMO 能效三件套（EEDI / EEXI / CII
评级，`energy-efficiency`）**，以及离线本地 Web 工作台（`openhull gui`，
3D 船体 + 教学五关）。

**核心纪律（解释结果时必须遵守）**：每个数字都溯源到公式白名单；工具遇到
不适用域会"声明式跳过/拒绝"，绝不编数；谐摇区、衡准或能效是否否决方案
属于船舶工程师的专业判断——工具只报告，不替用户拍板。

项目主页：https://openhull.pages.dev/ ·
文档站：https://5777-wq.github.io/OpenHull/ ·
仓库：https://github.com/5777-wq/OpenHull

## 第一步：安装（一条命令）

```bash
UV_DEFAULT_INDEX=https://pypi.org/simple   uv tool install "git+https://github.com/5777-wq/OpenHull@v1.12.0"
# 没有 uv 时：
pip install "git+https://github.com/5777-wq/OpenHull@v1.12.0"
```

**MCP 形态**（v1.7.0 起；当前 main 29 项，v1.12.0 发布时 23 项）：若所在
harness 支持 MCP（Codex、ZCode、Claude、DeepSeek 等），可加 `--extra mcp`
安装，再把 `openhull-mcp` 注册为 stdio 服务器（配置片段见仓库
`docs/mcp.md`）——工具名 `openhull_check / openhull_run / openhull_optimize /
openhull_rao / openhull_version / openhull_calcbook /
openhull_energy_efficiency` 与全部 `openhull_hull_*` 句柄工具
（注册/型线/浮态/IGES/模板/模型/FFD/展开/KN/装载/破舱/强度/STL/细分/
可拖网笼/曲率梳/吨位/倾斜试验/可浸长度），另加 `openhull_fbm_probe`
（.fbm 容器只读检查），
资源 `openhull://taskbook-template`。注册后本章其余内容（任务书格式、
纪律、解读规则）同样适用于 MCP 工具的返回值。

**主命令自带官方源覆盖**：`uv tool install` 会按本机配置的镜像源解析
依赖，而部分国内镜像对个别 wheel 返回 403（已在真机复现）；显式指定
官方源可在任何环境一次装成。本机 uv 已默认官方源时可省略该前缀。
网络受限时给 uv 配置代理（`HTTPS_PROXY=http://host:port`）。

**安装应急两则**（round-5 核查补充）：
①重装若报 `failed to remove directory … os error 5`——那是 uv 自身的
毛病，装出来的环境会残缺（`uv tool list` 显示 malformed tool；症状是
`run` 正常、`optimize` 画图时才报缺依赖）。先 `uv tool uninstall
openhull`，删残留 `%APPDATA%\uv\tools\openhull`（含 `.lock`）再装，
**不要先怀疑产品**；
②网络慢时 git+ 安装可能挂住数分钟不报错——超过 2-3 分钟改走兜底：
从 Release 页取 `openhull-vX.Y.Z.tar.gz` 解压后
`uv tool install <本地目录>`。

**锁定版本安装**（`@v1.12.0`）：可复现、可审计；需要跟踪最新修复时
换成 `@main` 或具体 commit。安装后验证：

```bash
openhull --version        # 应输出 openhull 1.12.0
```

耐波性 RAO 是可选扩展（capytaine），主流程不需要；需要时：
`uv tool install "git+https://github.com/5777-wq/OpenHull[seakeeping]"`。

## 第二步：拿一份可用的任务书

最快路径：用本技能的模板 `assets/minimal_taskbook.yaml`（45,000 t
散货船，16 kn——刻意选在全部适用带之内，首次运行即可跑通含螺旋桨的
完整链条），复制到工作目录后按用户需求改数字。任务书**仅四个字段
必需**：

```yaml
schema_version: 1
taskbook_id: MIN-45000
ship_type: bulk_carrier          # 当前唯一已校准船型；其他值会被拒绝
                                 # （统计母型按散货船校准，拒绝错标）
requirements:
  deadweight_t: 45000            # 载重量
  service_speed_kn: 16.0         # 服务航速
  kg_m: 9.5                      # 可选：装载重心高，填了才有稳性/耐波性
  drafts:
    design_draft_m: 11.6         # 设计吃水（声明值；全链按平衡吃水计算）
constraints:
  block_coefficient_design: 0.80 # 方形系数（方案阶段按母型/统计取值）
propeller:                       # 可选：填了才有螺旋桨设计与功率
  blades_z: 4
  expanded_area_ratio: 0.55
  rpm: 100
  shaft_immersion_m: 6.0
```

（上面这段与随技能提供的 `assets/minimal_taskbook.yaml` 一致——刻意选
在全部适用带之内，首次运行即可跑通含螺旋桨的完整链条。）

可选块（详见仓库 `examples/taskbook_bulk_carrier.yaml`）：
`stability.weather_criterion:`（受风面积等）、`arrangement:`（总布置分舱表）。

**任务书键契约（v1.4.0 起）**：只认文档里的键——未知/拼错的键会被
**拒绝并给拼写建议**（"did you mean 'kg_m'?"），绝不静默忽略；YAML
重复键会被拒绝并给行号；数字字段填了字符串（如 `kg_m: thirteen`）
会被拒绝并指认字段；文件必须 UTF-8（GBK 编码会被拒绝并给另存指引）；
输出路径的父目录不存在时自动创建。如实转述这些拒绝——它们都在替
用户拦截"看起来正常但悄悄少了半页结论"的输出。

**适用域关卡表**（任何一项不满足，对应模块声明式拒绝，报告会给出
结构化中文说明；如实转述，不要换方法硬凑）：

| 关卡 | 约束 | 触发时的表现 |
|---|---|---|
| 艾亚速度带 | V/√L ∈ [0.50, 1.20] kn/√ft | 螺旋桨块跳过（stage=ayre） |
| C₀ 谱系带 | L/Δ^(1/3) ∈ [4.88, 6.41]（Δ 以吨计；图 7-3 目前只录入中间谱系） | 螺旋桨块跳过（stage=ayre） |
| B 系列包线 | 叶数 2–7 / 盘面比 0.30–1.05 / P/D 0.50–1.40 | 螺旋桨块跳过（stage=propeller） |
| 梢隙 | 桨径 D ≤ 0.75 T | 螺旋桨块跳过（stage=propeller） |
| ηo 合理域 | 敞水效率 0.40–0.85 | 螺旋桨块跳过（stage=propeller） |
| Burrill 空泡带 | σ0.7R ∈ [0.387, 0.483]（四锚点限界线） | 空泡校核**未校核（非通过）**——不是通过；低侧（σ 偏小）是空泡风险更高方向，报告会给方向提示 |
| C₀ 峰区（方法敏感性，不拒绝） | V/√L 落在数字化 C₀ 族自身峰值 ±0.05~+0.10（族峰值 ≈0.70） | 不拒绝；报告/控制台出敏感性声明：单点功率不宜直接用于主机选型，建议扫描查看趋势（诊断只加文字不改数字） |
| 重量平衡 | 诺曼迭代收敛 | 整轮拒绝（weight_balance） |
| IS Code 衡准 | 六项 + 恶劣风浪 | 稳定段拒绝或整体 FAIL 判定 |

（v1.4.0 起 `check` 把统计常数关标为 `PASS (statistical constant)`：
L/B、L/D 由算法构造恒定，软模式下的 B/T 也是——真正的关卡是弗劳德
数、吃水声明与艾亚两道；解读 8/8 PASS 时以这个信息量为准。）

**任务书吃水说明**：全链只用一个设计吃水——重量平衡吃水；任务书里
声明的 `design_draft_m` 若与平衡吃水相差超过 5 cm，报告会显式声明
（"已按平衡吃水完成计算"），不是错误，如实转述即可。

## 第三步：常用命令

```bash
# 预检（秒级：主尺度 + 全部守卫带；exit 0 可跑 / 1 预计拒绝。先 check 再 run）
openhull check 任务书.yaml            # 加 --json 出机器可读的门列表

# 完整设计链（终端报告；--json / --csv 均可带路径写文件，且可同时给）
openhull run 任务书.yaml
openhull run 任务书.yaml --json summary.json --csv table.csv

# 一条命令出齐成果物（报告/曲线图/总布置图+DXF）
openhull run 任务书.yaml \
  --report design_report.md \
  --hydro-curve-chart curves.png \
  --arrangement-chart ga.png \
  --arrangement-dxf ga.dxf

# 静水力表步长（默认 0.1T = 10 行，与曲线图对齐；0.25 = 旧 4 行）
openhull run 任务书.yaml --csv 表.csv --csv-step 0.25

# 方案空间扫描（L/B × B/T × Cb 网格 → 可行方案 + 帕累托前沿 + 图）
openhull optimize 任务书.yaml --out optimize_out

# 零航速 RAO（需 [seakeeping] 扩展）
openhull rao 任务书.yaml --periods 6,8,12,16,20

# IMO 能效三件套（EEDI/EEXI vs 规范限值 + 年度 CII 评级）
openhull energy-efficiency --ship-type bulk_carrier --capacity-dwt 45000 \
  --v-ref-kn 14 --mcr-kw 9000 --sfc-g-per-kwh 175 --fuel hfo \
  --auxiliary-kw 250 --annual-fuel-t 5000 --annual-distance-nm 60000

# 教材级计算书（Markdown / 离线 HTML / LaTeX，带逐步溯源）
openhull calcbook 任务书.yaml --out 计算书.md

# 本地 3D 工作台（离线，浏览器打开；教学五关 + 实时联动）
openhull gui

# 多片船体 / 细分 / 出图（句柄工具，仅列入口；完整清单见 docs/mcp.md）
openhull hull-register 型值.csv --hull-id MYSHIP
openhull hull-cage MYSHIP --report          # 型值表 → 可拖的稀疏网笼（13×9，注册进工作台）
openhull hull-curvature MYSHIP --station 140 --svg comb.svg
openhull hull-lines MYSHIP --cad-dxf lines.dxf --pdf lines.pdf
openhull hull-stl MYSHIP --out hull.stl
openhull hull-subdiv --preset subdiv_bulbous --pdf bulb.pdf --stl bulb.stl
openhull fbm-probe project.fbm --preview preview.jpg --stream stream.bin

# 法定输入三件（体积是申报值，不是丈量值；可浸长度按限界线法）
openhull tonnage --volume 256847 --cargo-volume 100000 --draft 16.5 --depth 24.75
openhull inclining --displacement 10000 --km 8 --shift 100,10,5.71 --shift 100,-10,-5.71
openhull floodable-length MYSHIP --draft 16.5 --depth 24.75 --permeability 0.85
```

**机器可读字段的嵌套路径速查**（--json 时别按顶层找）：
`propeller_design.resistance_sensitivity`（C₀ 峰区诊断，v1.2.0 起，
**在 propeller_design 里不在顶层**）；`cavitation_unchecked`（空泡出带
的结构化说明，此时顶层 `cavitation` 为 null）；`propeller_design.
feasibility_hint`（可行域提示）；`seakeeping.speed_loss`（Kwon，域外时
`skipped: true` 带 `reason`）；`freeboard`（载重线干舷校核，
2026-09-30 起并入 run 链；出 24–365 m 表范围时 `skipped: true` 带 `reason`）。

**可选图表的降级契约**（v1.3.2 起）：静水力曲线图 / 总布置图 / 扫描图
出不了（绘图依赖残缺）时**链条不中止**——图表路径字段置空或不出现，
`chart_notes`（run，stderr 同步一行）/ `outputs.chart_note`（optimize）
给一句声明带补救指引，报告与数据产物照常完整；outputs 里列出的文件
必定真实写盘（幻影路径不存在）。`check` 在绘图依赖缺失时加一行提示，
**不参与退出码**（0/1 只关于设计，不关于环境），--json 不含该提示。

**任务书可选块（v1.3.0 起）**：

- `constraints.stability.weather_criterion: default` —— 不想手工推导
  受风面积时用它：按 [ASSUMED] 几何默认（Lpp×干舷，**忽略上层建筑——
  偏不保守方向**；力臂 = 型深/2；舵龙骨 0）自动运行风浪衡准，报告 §4
  写明全部推导，总布置细化后回填实测值；
- `seakeeping.wave_periods: [5, 7]` —— 换掉默认的两个参考海区
  （东海短波 6 s / 洋涌 8 s）；
- `seakeeping.speed_loss: {beaufort: 6, direction: head}` —— 接入
  Kwon 波浪失速（库层已白名单化并测试）；**出数域有限**（Cb/Fr 越界
  即诚实拒绝，肥大低速船常在域外），拒绝时如实转述。未提供海况时
  报告明示"所有功率均为静水值"。
- `energy: {engine_mcr_kw, engine_sfc_g_per_kwh, fuel, auxiliary_kw,
  annual_fuel_t, annual_distance_nm, cii_year}` —— v1.12.0 起接入
  IMO EEDI/EEXI/CII。**不填则 run 输出与报告和 v1.11 完全一致**；
  填了但缺必需字段按输入错误拒绝并点名缺项；GT 口径船型、
  2027–2030 CII、未转录船型的削减率、柴电/汽轮机/混合推进与双燃料
  按声明式跳过/拒绝。给齐年度油耗与航程才出 CII 评级。

## 第四步：把结果讲给用户

- `run` 输出按节解读：主尺度与重量 → 静水力 → GZ 与 IS Code 逐条判定
  （PASS/FAIL）→ 恶劣海况 → 耐波性（谐摇判定）→ **快速性与螺旋桨段**
  （v1.2.0 起 stdout 末尾固定输出：成功给 D/P/D/ηo/功率/空泡状态，
  拒绝给 stage 与一行原因，未请求给"not requested"；空泡出带时显示
  UNCHECKED 而非通过，C₀ 峰区时附敏感性一行）；
- 出现"声明式跳过/拒绝"时，按上方关卡表核对 `stage`（例如
  stage=ayre 常见原因是 L/Δ^(1/3) 落在已数字化谱系带之外），原样转述
  工具给出的原因，并说明这是白名单纪律——工具宁可拒绝也不给不可信的数；
- 生成的 `design_report.md` 是中文报告，可直接交付给用户；
- 方案扫描的结论应连同"逐级拒绝直方图"一起讲：被拒的每一点都有阶段和
  原因记录（零外推）。

## 常见追问的答法

- "能算波浪失速吗？" → **已接入 `run`**（v1.3.0 起）：任务书写
  `seakeeping.speed_loss: {beaufort: 6, direction: head}` 即自动运行；
  出数域有限（Cb/Fr 越界**诚实拒绝**，肥大低速船常在域外），拒绝时
  如实转述原因；未给海况时报告明示所有功率均为**静水**值；
- "这个数靠谱吗？" → 指路验证记录：公开基准船（JBC / DTMB 1712 /
  NMRI MP687）+ 书内算例 + 全量测试（当前 **859 项**；未装 seakeeping
  可选扩展时个别用例自动跳过），见仓库 VALIDATION.md；
- "任务书里的 length_waterline_m 影响功率吗？" → 分两处说清：单船
  `run` 一次运行一个水线值（任务书声明了就用声明的，否则 Ayre 标准
  1.025×Lpp，PE 与螺旋桨因子同值）；设计空间扫描的候选船统一用各自
  的 1.025×Lpp——任务书的水线长属于任务书那艘船，不随候选缩放，只喂
  波浪衡准。将来若需按 L_WL/Lpp 比值缩放，属方法学变更需另行审批；

- "任务书里写的设计吃水算不出来怎么办？" → 报告会给出反算提示：按声明
  吃水设计所需的 B/T、当前 B/T、是否落在守卫带 [2.00, 3.50] 之内。
  转述时必须带上提示里的两条限制：①是一次估算，未计入重量再平衡（按
  该值实算的吃水与声明值还差 1% 量级）；② **B/T 是算法的统计参数，
  任务书没有这个字段**——可执行的动作是调整声明吃水/载重量/Cb 后重跑，
  或用 Python API 的 `RatioParameters(b_over_t=...)` 做 what-if（已验证
  可行）。**若用户确实要把船设计到声明吃水**：任务书在
  `requirements.drafts` 下加 `draft_is_hard: true`（v1.1.0 起）——声明
  吃水成为硬约束，程序对 B/T 二分并把平衡吃水收敛到声明值 ±1 cm；
  守卫带够不到的吃水会被拒绝并给出带端点数字，如实转述该拒绝。提示值
  出带时说明该吃水下统计链路不自洽，不要自行外推；
- "能不能算 XX 船型/XX 衡准？" → 先查仓库 AGENTS.md §5 白名单与 §7 红线：
  白名单外的方法不能实现，如实说明并建议走 Issue 提案流程。**船型**：
  `run` 链当前只接受散货船（`ship_type: bulk_carrier`，唯一已校准的
  重量平衡链；其他值会被拒绝并说明原因）；多船型统计（24 类，
  `ship_types.py` / `hull-template`）只提供主尺度建议，不替换重量链。
  能效模块的船型映射覆盖 MARPOL 类别（供 CII 参考线），但 required
  EEDI/EEXI 的削减率 v1 只转录了散货船行，其他船型会声明式拒绝；
- "能效过不过 EEDI / EEXI / CII？" → v1.12.0 起用 `energy-efficiency`
  子命令或任务书 `energy:` 块：EEDI/EEXI 共用一份公式骨架
  （MEPC.364(79) / MEPC.350(78)），规范限值取 MARPOL 附则六
  Reg 24/25；CII 出 attained/required 与 A–E 评级（G1–G4，Z 2023-26 =
  5/7/9/11%）。系数表全部转录自 IMO 决议原文。**声明式拒绝**：GT 口径
  船型（无 GT 链）、2027–2030 的 CII（Z 未定）、未转录船型的削减率、
  柴电/汽轮机/混合推进、双燃料——如实转述，不要换方法硬凑；
- "怎么出图纸/计算书？" → 出图：`hull-lines <handle> --cad-dxf/--svg/
  --pdf`（ISO 三视图，11 张以内秒级）；计算书：`openhull calcbook
  任务书.yaml`（Markdown/HTML/LaTeX，每步带公式与代入值）；
- "能把型值表变成可拖的网笼吗？" → 先 `hull-register` 注册，再
  `hull-cage <handle>`：把型值表反解成稀疏、对称的 Catmull-Clark
  半边网笼（默认 13×9，余弦采样 + 三对角反解），写入工作台细分
  侧车，`openhull gui` 里即可拖点改型；`--report` 给出与型值表
  的偏差和指示性静水力。**网笼是设计起点，生产静水力仍用原始
  型值表**——转述这个边界；17×11 才达到 §4 静水力门限；
- "型线光不顺，哪里弯得不对？" → `hull-curvature <handle>
  --station X --svg comb.svg`：输出该站曲率梳（诊断用）；真正的
  验收门仍是 `fairness.py`，不要把梳子当合格证；
- "能读 DELFTship 的 .fbm 吗？" → `fbm-probe project.fbm
  --preview p.jpg --stream s.bin` 只读容器/预览/元数据；**几何
  块尚未解**（逆向 D.5），不要承诺能导入船体几何；
- "子进程读到乱码 / JSON 解析失败？" → 现行 main 上 CLI 在入口把
  stdout/stderr 钉成 UTF-8，中文 Windows 的 cp936 管道也不会再
  破坏 JSON 契约（第三方审核 P0-1，2026-12-08）；调用方仍应按
  UTF-8 解码管道；
- "总吨 / 净吨怎么算？" → `tonnage --volume V --cargo-volume Vc
  --draft T --depth D`：ITC 1969 公式，三条法定上下限逐条报告。
  **V/Vc 是申报的围蔽/货舱容积，不是丈量值**；国内航行吨位规则
  是另一套，声明式拒绝；给 `--hull-id` 时水线以上按申报甲板做
  直壁封闭，结果里会标明近似体积；
- "倾斜试验数据怎么出 GM / 重心？" → `inclining --displacement Δ
  --km KM --shift P,L,HEEL ...`：最小二乘 GM，zG=KM−GM；再给
  `--trim`/`--xb` 出 xG。KM 或 zB+BM 必须给，畸形/零横倾数据拒绝；
- "可浸长度 / 分舱够不够？" → `floodable-length <handle> --draft T
  --depth D [--permeability μ] [--subdivision-factor F]`：按限界线
  （甲板边线下 76 mm）切线法求可浸长度；**平甲板只有一条水平切线**，
  舷弧剖面才出曲线；许用舱长 = l·F，F 是法定输入，模块不推导；
- "能交叉验证阻力吗？" → v1.9.0 起**双阻力法可选**：任务书键
  `performance.resistance_method` 选 `ayre`（默认，链条与 v1.8 逐字节
  一致）或 `holtrop_mennen`（`openhull.holtrop.holtrop_mennen_power`，
  v1.5.0 起论文算例全量逐位锚定；注册适用带 Fr ≤ 0.55 on LWL，越带
  拒绝；零附体等代默认值全在 `propeller_design.resistance.
  defaults_applied` 里声明）。设计空间扫描暂只支持 ayre——声明
  holtrop 的任务书送 scan 会被拒绝并说明原因，如实转述；主链默认
  仍是艾亚法；
- 用户想调参数重跑 → 改任务书 YAML 再跑，不要手改 Python。
