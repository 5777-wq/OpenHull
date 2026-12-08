# MCP 服务器（中文）

## 这是什么

MCP（Model Context Protocol，模型上下文协议）是 AI 编程工具之间的
"通用插座"标准：Codex、ZCode、Claude、DeepSeek 等 harness 只要支持
MCP，就能调用同一个服务器暴露的工具，不需要各自改造。

OpenHull 从 v1.7.0 起内置一个 MCP 服务器（`openhull-mcp`）。它**只做
包装、不碰数值内核**——当前版本每个工具调用都是在子进程里跑一次经过
全量测试的 `openhull` 命令行，再原样返回其 JSON 输出契约。项目宪法
（AGENTS.md §7–§8）把 MCP 定为面向 AI 的第一驱动接口；OpenHull 2.0 的
Workspace 句柄、`teaching`/`engineering` 双模式及本地 GUI 热同步规范详见
**[AI 与 MCP 协议契约（2.0 规范）](mcp-contract.md)**。

所有纪律原样生效：公式白名单溯源、拒绝式守卫（不适用域明确拒绝并给
出理由，绝不硬算）、"工具报告，工程师拍板"。

## 安装

需要 Python ≥ 3.11。从 GitHub 安装并带上 MCP 扩展：

```bash
# 方式一：uv tool（推荐，自动管理环境）
uv tool install "git+https://github.com/5777-wq/OpenHull@v1.12.0" --extra mcp

# 方式二：pip
pip install "openhull[mcp] @ git+https://github.com/5777-wq/OpenHull@v1.12.0"
```

装完验证：`where openhull-mcp`（Windows）或 `which openhull-mcp`
（Linux/macOS）能找到命令即可；`openhull --version` 显示 1.12.0。
（`openhull-mcp` 本身没有 `--help`——它启动后直接进入 stdio 服务，
由 harness 负责拉起。）

耐波性 RAO 需要再加 `--extra seakeeping`（capytaine 波浪计算库）。

## 注册到各 harness

服务器类型一律是 **stdio**，命令是 `openhull-mcp`。若 harness 找不到
该命令，先 `where openhull-mcp`（Windows）或 `which openhull-mcp`
（Linux/macOS）拿到绝对路径再填。

### ZCode

用户级（所有项目可用）：编辑 `~/.zcode/cli/config.json`；项目级：编辑
`<项目>/.zcode/config.json`。字段是 `mcp.servers`：

```json
{
  "mcp": {
    "servers": {
      "openhull": {
        "type": "stdio",
        "command": "openhull-mcp"
      }
    }
  }
}
```

注意：ZCode 的 MCP 配置 schema 是严格的（未知字段会导致整条服务器被
丢弃），配置文件里不展开 `${...}` 模板变量——用绝对路径。改完后在
Settings → MCP 里确认状态为 connected。

### Codex CLI

编辑 `~/.codex/config.toml`：

```toml
[mcp_servers.openhull]
command = "openhull-mcp"
args = []
```

### Claude Desktop

编辑 `claude_desktop_config.json`（设置 → 开发者 → 编辑配置）：

```json
{
  "mcpServers": {
    "openhull": {
      "command": "openhull-mcp"
    }
  }
}
```

### 其它 MCP 兼容 harness（DeepSeek 等）

任何支持 MCP 的 harness，找"MCP 服务器 / MCP Servers"设置，粘贴与
Claude Desktop 相同的 JSON（字段名以该 harness 文档为准；stdio +
`openhull-mcp` 这个组合不变）。

## 工具清单

| 工具 | 作用 | 耗时量级 |
|---|---|---|
| `openhull_version` | 版本与可选扩展（seakeeping/mcp）是否可用 | 秒 |
| `openhull_check` | 任务书预检：主尺度 + 守卫带秒级判定 | 秒 |
| `openhull_run` | 完整设计链：主尺度→重量→静水力→IS Code 稳性→阻力推进→螺旋桨→耐波性，默认随附报告/布置 DXF/静水力图与工程三视图 PDF+DXF | 分钟 |
| `openhull_optimize` | L/B × B/T × Cb 网格扫描找可行方案 | 分钟级，随网格立方增长 |
| `openhull_rao` | 零速刚体 RAO（需 seakeeping 扩展） | 分钟级，随周期数增长 |
| `openhull_hull_register` | 把一条船（型值表 CSV / 散点 XYZ TXT / 母型）登记进共享台账，发 `hull_id` 句柄；支持 `scattered=True` 宽容散点站线导入 | 秒级 |
| `openhull_hull_lines` | 按句柄切真型线（站线/水线/纵剖线/斜剖线，可镜像拼环）；支持 `cad_dxf`/`svg`/`pdf`/`dwg`/`sheet`/`scale_denom` 输出统一比例 ISO A3/A2/A1 三视图 12 图层 CAD 图纸；点数组只落文件不进上下文 | 秒~十秒级 |
| `openhull_hull_attitude` | 按句柄算带纵倾水线面的排水量/浮心/水线面要素（双路径互校） | 十秒级 |
| `openhull_hull_iges` | 按句柄导出曲面蒙皮 IGES 实体 128 | 秒~十秒级 |
| `openhull_hull_template` | 参数化造船：注册母型（series60/jbc）→母船缩放→Lackenby 调 Cb/LCB→入台账；可选船型统计适配建议（建议性） | 十秒级 |
| `openhull_hull_model` | 检视多片 IGES 模型：片数/按建模单位的包围盒/可选导出网格 JSON；支持 `diagnose_seams`/`stitch`/`weld_tol`/`gap_tol`/`cap_planar`/`stl_out` 多片缝合与 CFD STL 导出；`register` 参数可把模型登记进模型登记簿（`openhull gui` 页面可直视） | 秒~十秒级 |
| `openhull_hull_ffd` | 真 FFD 局部鼓包/收窄变形（余弦纵窗，比例增长：各站按自身半宽 ×(1+amp·窗)，中线层钉死=龙骨/艏艉柱永不离中线），变形结果入台账成新句柄——型线/浮态/GUI 全链可用 | 十秒级 |
| `openhull_hull_unfold` | 板材展开：取表内一块右舷板格做可展性判定并平铺（双曲率板带实测漂移角拒绝=答案），交付 1:1 米制板件 DXF | 秒~十秒级 |
| `openhull_hull_kn` | KN 交叉曲线（与重心高度无关的形状臂），任意排水量×横倾角网格；GZ = KN − KG·sinφ 随时组装。带纵倾的 KN 声明不做（经典组装在非零纵倾下不再精确） | 十秒级 |
| `openhull_hull_loading` | 标准装载工况：申报轻船 + 载项（工况以 **YAML 文本**传入，不是路径）→ 加权装配 → B2 平衡浮态 → Eq.4-38 自由液面修正初稳性 | 十秒~分钟级 |
| `openhull_hull_damage` | 确定性破舱稳性（损失浮力法）：`Name[=mu][@S]` 破口语法 → 破舱平衡 → 剩余 GZ 曲线（**按受伤侧复原为正报臂，其平衡点即曲线零点**）+ 衡准判定（GM≥0.05、横倾 7°/12°、剩余 GZ≥0.10 且 ≥15°、面积≥0.015 m·rad）。概率法 SOLAS 2009 声明不做 | 十秒~分钟级 |
| `openhull_hull_strength` | 总纵强度：静水剪力/弯矩链（重量梯形分布 − 船体浮力，含闭合修正）+ IACS/CCS 规则波浪弯矩 → 中剖面甲板/龙骨应力 vs 许用 175/K · 125/K。**两条波浪路线差 1.62 倍不可互验，只做规则路线**；真船闭合要求重量=浮力且重心=浮心 | 十秒~分钟级 |
| `openhull_calcbook` | 教材级工程计算书与统一 `AuditTrace` 导出（Stage 4）：读任务书并输出教学展开版或工程简洁版的 Markdown / 离线独立 HTML / LaTeX（`.md` / `.html` / `.tex`），可附加 `--json` 步级溯源台账 | 秒~十秒级 |
| `openhull_hull_stl` | 面向外部 CFD 的水密二进制/ASCII STL 导出与参数化批导出（`batch_cb` / `batch_lcb` / `scale_factor` / 可选 IGES，输出 `cfd_batch_manifest.json`；开放网格 §6 拒算） | 秒~十秒级 |
| `openhull_mercier_savitsky` | 方尾过渡/半滑行快艇阻力回归（Mercier–Savitsky 1973，$Fr_\nabla \in [1, 2]$、$\mathbb{M} \in [4, 9]$；已修正教材表 9-2 七处误印；真滑行域 §6 拒算） | 秒 |
| `openhull_manoeuvring` | 野本一阶操纵性 `K/T` 指数：10 导数 YAML Eq.(2-14) 正向计算或实船试验 `K/T` 反算 + Table 2-2 合理性校核；**仅给主尺度 L/B/T 显式 §6 拒算** | 秒 |
| `openhull_hull_subdiv` | DELFTship 风格带折角权重的 Catmull-Clark 细分建模核：从 `subdiv_chine` / `subdiv_bulbous` / `subdiv_barge` 预设或自定义控制网 YAML/JSON 直出闭环水密外壳、三视图矢量 PDF / DXF / CFD STL 并登记台账 | 秒~十秒级 |
| `openhull_hull_cage` | 型值表 → 可拖的稀疏对称 Catmull-Clark 控制网（余弦采样 + 均匀三次 B 样条反解；13×9 设计起点，17×11 过 AGENTS §4 静水力门限），登记进工作台侧车供 GUI 拖点重光顺；`report` 给笼面偏差与指示性静水力 | 秒~十秒级 |
| `openhull_hull_curvature` | 单站线曲率梳：船体有控制网时切笼面、否则切型值表；输出截面点/法向/曲率/梳齿 JSON 与 SVG 审图页（诊断用，公平性门仍归 `fairness`） | 秒 |
| `openhull_fbm_probe` | DELFTship `.fbm` 工程包只读检查：解开 magic / JPEG 预览 / zlib TFreeFileBuffer 流与 v9 元数据（类型标记 311/216、源路径、工程字符串）；几何/实体块未解码，**不是船型导入器** | 秒 |
| `openhull_tonnage` | ITC 1969 总吨/净吨计算器：GT=K1·V、NT=K2·Vc·(4T/3D)²+K3(N1+N2/10)，三条法定上下限（比值≤1、0.25GT 货舱地板、0.30GT 净吨地板）逐条报告；体积是申报值，不是丈量值 | 秒 |
| `openhull_inclining` | 倾斜试验约化：按 `P,L,HEEL` 移重表做最小二乘 GM=Σ(M·tanφ)/(Δ·Σtan²φ)、zG=KM−GM；给纵倾/xB 时出 xG；畸形/退化数据拒绝 | 秒 |
| `openhull_floodable_length` | 可浸长度（《船舶原理》6-4 切线极限破舱水线法）：限界线=甲板边线下 76 mm，式(6-2) 求损失浮力与形心，再解该体积的舱段；吃水线上部按申报甲板做直壁封闭；平甲板只出一条水平切线，舷弧剖面才出切线扇；μ 与法定分舱因数 F 可给 | 秒~十秒级 |
| `openhull_energy_efficiency` | IMO 能效三件套：EEDI / EEXI attained vs required（MEPC.364(79) / 350(78) 公式 + MARPOL 附则六 Reg 24/25 削减率）与年度 CII 的 A–E 评级（Reg 28 + G1–G4）；燃料 C_F 与参考线/评级表全部来自规范原文转录；GT 口径船型、2027–2030 CII、未转录船型的削减率均 §6 拒算 | 秒 |

> **版本提示**：`openhull_hull_*` 句柄工具（Stage 1 起）、
> `openhull_hull_template` / `openhull_hull_model`（Stage 2 接线轮
> 新增）、`openhull_hull_ffd` / `openhull_hull_unfold`（A 轮
> 新增）、`openhull_hull_kn` / `_loading` / `_damage` / `_strength`
> （Stage 3.7 新增）、`openhull_calcbook`（Stage 4.1 新增）、
> `openhull_hull_stl` / `openhull_mercier_savitsky` /
> `openhull_manoeuvring` / `openhull_hull_subdiv` 与
> `openhull_energy_efficiency`
> （工具面 **23** 项）**自 v1.12.0 起随版发布**——照上面安装命令装
> `@v1.12.0` 即全部可用。设计闭环三件（`openhull_hull_cage` /
> `openhull_hull_curvature` / `openhull_fbm_probe`）与法定输入三件
> （`openhull_tonnage` / `openhull_inclining` /
> `openhull_floodable_length`，main 合计 **29** 项）已进 main，
> 尚未打发布标签；从 `@main` 安装即可用。

另有一个资源 `openhull://taskbook-template`：JBC 锚定的任务书模板，
每个数量带溯源标签（[NMRI]/[DERIV]/[ASSUMED]）。

**句柄与台账（Stage 1）**：`openhull_hull_*` 工具共用一个台账文件
（参数 `workspace`）。同一次工作会话里，登记与后续调用必须传**同一个**
`workspace` 路径，句柄才能跨工具持久；不传 `workspace` 时台账只活本次
调用（返回体会标注 `workspace_ephemeral: true`）。重复句柄会拒绝并提示
改用新编号（如 `_rev2`），台账历史永不覆写。

## 给智能体的推荐工作流

1. `openhull_version` 先看装了哪些能力；
2. 取 `openhull://taskbook-template`，改数字写自己的任务书（保留溯源
   标注习惯）；
3. `openhull_check` 预检——被预警/拒绝就改任务书，**不要**绕守卫；
4. `openhull_run` 出全链结果与产物（JSON `artifacts` 里是真实存在的
   文件绝对路径），或 `openhull_optimize` 扫描主尺度空间；
5. 需要波浪试验级 RAO 时 `openhull_rao`；
6. 单船几何/浮态类作业走句柄链：`openhull_hull_register` 登记（支持
   自描述网格 CSV：station_m + wl_<高度> 列，尺度从数据推导）或
   `openhull_hull_template` 参数化造一条新船 →
   `openhull_hull_lines` / `openhull_hull_attitude` / `openhull_hull_iges`
   按句柄作业（教学出料加 `mode="teaching"`）；
7. 船型改一版走 `openhull_hull_ffd`（局部鼓包/收窄，结果成新句柄）；
   舾装件备料走 `openhull_hull_unfold`（可展性门禁 + 1:1 板件 DXF）；
   多片 IGES 想在本地工作台页面直视：`openhull_hull_model` 传
   `register` 把模型登记进登记簿，`openhull gui` 页面顶栏即出现
   多片模型下拉（按片一色 + 片界描边，按建模单位显示）；
8. 衡准是否否决方案：报告给船舶工程师，由人拍板。

## 工具输出的统一形状

每个工具返回一段 JSON 文本：

```json
{
  "ok": true,
  "exit_code": 0,
  "command": ["check", "taskbook.yaml", "--json"],
  "result": { "…CLI 的 JSON 原样结果…" },
  "stderr_tail": "…尾注/拒绝理由/安装提示…",
  "artifacts": { "design_report.md": "<工作目录>\\design_report.md" }
}
```

`artifacts` 只列真实存在的文件；`ok=false` 时 `stderr_tail` 携带原因
（任务书校验错误、守卫拒绝、缺扩展的安装提示等）。

## 已知边界

- MCP 握手默认超时 30 秒：`openhull-mcp` 启动只加载 SDK，秒级即可
  连上；长耗时在**工具调用**阶段，与握手超时无关。
- 默认产物目录是 MCP 服务器进程的当前工作目录下 `openhull_out/`，
  建议调用时显式传绝对路径 `output_dir`。
- 服务器通过 `python -m openhull.cli` 子进程调用 CLI，因此保证与
  `openhull-mcp` 同环境安装的 openhull 版本一致；不要混装多版本。
- Windows 上若客户端不解析 `.exe` 后缀，用绝对路径指向
  `openhull-mcp.exe`。
