# OpenHull 路线图 / Roadmap (v1.11.0 → 2.0)

> **终极使命**：让完全不懂的新手、高校学生与船厂实习生都能从零学会造船，同时让真正的船舶工程师直接用于生产级工程应用。  
> **竞争宣言**：别的软件有的，我们要有；别的软件没有的，我们也要有。

详细技术约束见 [AGENTS.md](AGENTS.md)（[中文版 AGENTS_zh.md](AGENTS_zh.md)），五层架构与数据契约见 [ARCHITECTURE.md](ARCHITECTURE.md)，AI 协议规范见 [docs/mcp-contract.md](docs/mcp-contract.md)。

---

## 1. 现状与 2.0 能力对标总表

> 下表严格区分 **当前 `v1.11.0` 已验证能力** 与 **OpenHull 2.0 分阶段目标能力**。

| 能力领域 | 当前状态 (`v1.11.0`) | OpenHull 2.0 目标能力 | 目标阶段 |
|---|---|---|---|
| **入口与交互形态** | `openhull` CLI (`run/check/optimize/rao`) + 5 工具 `openhull-mcp` + `SKILL.md` | **三位一体协同**：`MCP + Skills`（AI 第一驱动，不自研脆弱 Harness）+ `CLI` + **离线本地 Web GUI（`openhull gui`）**，通过共享 Workspace 句柄实时热同步 | Stage 1 |
| **使用模式** | 单一工程设计链输出 | 全栈双模式 `mode="teaching" \| "engineering"`（零基础从零造船引导 / 紧凑生产批处理） | Stage 1 & 4 |
| **3D 船体建模与变形** | 单值 `OffsetsTable`、双三次 `geomdl` 蒙皮、`Lackenby` 变换、单片 IGES-128 读写 | 多片 3D NURBS $P(u,v)$ + 硬折角/特征线、外部非均匀型值/折角/多片 IGES 导入（`C1`）、最小二乘稀疏逼近拟合（`C2`）、3D B 样条 FFD 变形（`C3`）、6 大船型参数化模板库（`C6`）、非对称与双体船 | Stage 2 |
| **型线图、CAD 与展板** | 通用平面求交 `intersections.py`（库层）、基础 DXF/SVG 型线 | CLI/MCP/GUI 全接入、独立多视图排版引擎（三视图投影+基准标注+图框）、生产级 DXF / IGES / STEP / CFD 水密 STL、可展曲面与 2D 外板展开 | Stage 1–3 |
| **船型覆盖范围** | 散货船主尺度/重量平衡（Series 60 / JBC 基准） | 扩展至集装箱船、油船、杂货/近海多用途船（含 93m 实船基准）、拖船/工作船、硬折角滑行艇与双体船 | Stage 2 |
| **浮态、稳性与舱室** | 正浮静水力与邦戎、定纵倾 `GZ`、IMO 2008 IS Code 与气象衡准（`attitude.py` B1 收口中） | 任意纵横倾 3D 体积与浮态平衡（`B1/B2`）、自由纵倾 `GZ`/`KN` 交叉曲线、3D 舱室液舱与测深表、标准装载工况配载、确定性破舱稳性 | Stage 0 & 3 |
| **阻力、推进、耐波与强力** | Ayre / Holtrop-Mennen 阻力、B 系螺旋桨与机桨匹配、Kwon 失速、固有周期 + 可选 `capytaine` RAO | 补齐滑行艇（Savitsky）/排水工作船阻力与空泡校核、基础操纵性指数、**船体梁总纵强度**（静水剪力/弯矩、波浪弯矩、剖面模数校核） | Stage 3 |
| **计算书与教学体系** | 中文 Markdown 初步设计报告（带出处与拒算说明） | 统一 `AuditTrace`、**教材级可溯源计算书（`calcbook`，MD/HTML/LaTeX）**、3D↔2D 双向高亮教学、高校实训实验包、商业软件外部精度对标榜 | Stage 4 |

---

## 2. 分阶段实施里程碑（Stage 0 → Stage 4）

### Stage 0 · 底座清债与洁净室锁定（当前优先）
- [x] 完成 `intersections.py` 镜像回路合并修复，让几何与切片测试套件全绿
- [x] 完成 `attitude.py`（任意纵倾水线面与多面体裁剪体积积分）修复，补齐 `tests/test_attitude.py` 解析真值（长方体/楔形体）与 Series 60 双路径互校测试
- [x] 彻底落实公开仓库洁净室 MIT 合规与三层验证基线

### Stage 1 · 点亮三位一体灵魂（Workspace + 双模式 MCP/CLI + 本地 Web GUI v0.1）
- [x] 上线共享本地 Workspace（`hull_id` 句柄机制 + 状态快照 + SSE/WebSocket 热刷新）
- [x] 打通 `cli.py` 与 `mcp_server.py` 几何/IGES/浮态指令，并引入 `mode="teaching" | "engineering"` 双模式输出
- [x] 发布可 100% 离线运行的 **OpenHull 本地 Web GUI v0.1（`openhull gui`）**：Three.js 3D 船体/切面/水线面 + 2D 三向型线与静水力曲线 + 外部 AI/MCP 改动实时刷新 + 单文件 HTML 3D 快照导出

### Stage 2 · 突破 3D 几何与单船型枷锁（“只要有数据，什么 3D 都能建”）
- [x] 落地多片 3D 船体模型 `HullModel`（兼容旧 `OffsetsTable`）
- [x] 实现 `C1` 外部非均匀型线/折角/多片 IGES 导入器 与 `C2` 最小二乘 B 样条逼近拟合
- [x] 实现 `C3` 3D FFD 变形格架、`C6` 6 大船型母型组装/统计建议与硬折角外板展开初版（`hull_templates.py`、`plate_unfold.py`）
- [x] 解除 `bulk_carrier` 单一船型限制，补齐多船型 §5 统计数据源与 §6 边界（`ship_types.py`，24 类船型建议与边界）
- [x] **关键里程碑验收（内核闭环）**：116.6 m / 94 m 实船重建、硬折角艇展开与多片非协调缝合引擎（`hull_stitch.py`：T 型节点剖分、窄缝拉链、平面封口与流形定向）已跑通验证；外部 45 片 JBC IGES 开放船壳保持 §6 显式拒算，93m 商业参考水密归档未随公开仓内置

### Stage 3 · 补齐商业级工程深水区
- [x] 任意浮态平衡迭代（`B2`）与自由纵倾/正浮 `KN` 交叉曲线（非零纵倾 KN 声明不做）
- [x] 3D 舱室/液舱划分、舱容测深表、标准装载工况配载与确定性破舱稳性
- [x] 船体梁总纵强度（重量/浮力分布积分、静水剪力与弯矩、规范波浪弯矩与剖面模数校核）
- [x] 多船型快速性、空泡校核与基础操纵性估算（`Holtrop-Mennen`、`Mercier-Savitsky`、`Nomoto K/T` 已全部入库验证并接入独立 CLI/MCP 子命令）
- [x] 专业多视图 CAD 型线排版引擎（`cad_layout.py`：ISO A3/A2/A1 统一比例三视图投影 12 图层 DXF、矢量 SVG、原生矢量 PDF 与可选 ODA/AutoCAD `.dwg` 转存桥接）与面向外部 CFD 的水密 STL 导出及参数化批导出（`cfd_export.py` + `hull-stl` + `cfd_batch_manifest.json`）
- [x] DELFTship 风格带折角 Catmull-Clark 细分建模核（`subdiv_hull.py` + `hull-subdiv` + 散点站线导入 `load_scattered_offsets` + 本地工作台拖拽上传、控制点捏型、离散高斯曲率光顺着色与一键下载 PDF/DXF/SVG/STL）
- [x] IMO 能效三件套（`energy_efficiency.py` + `energy-efficiency` + MCP `openhull_energy_efficiency`）：EEDI / EEXI attained vs required（MEPC.364(79) / 350(78) 公式与 MARPOL 附则六 Reg 24/25 削减率）与年度 CII 的 A–E 评级（G1–G4）；燃料 C_F、参考线与评级表全部自 IMO 决议原文转录入账，GT 口径船型与 2027–2030 CII 显式拒算；任务书可选 `energy:` 块接入 run 链与计算书

### Stage 4 · “零基础学会造船”教学学院与计算书引擎
- [x] 全链路 `AuditTrace` 与 `openhull calcbook` 教材级计算书引擎（Markdown / 纯离线独立 HTML / LaTeX）
- [x] GUI 教学模式：零基础 5 关通关引导、3D ↔ 2D 点击双向高亮、重心 `KG` 与稳性倾覆实时演练、只读原理问答词条速查侧栏
- [x] 5 套高校《船舶原理》/《船舶设计》与船厂实习生实训实验包（`examples/curriculum/`），发布公开精度对标榜 [`BENCHMARKS.md`](BENCHMARKS.md)

---

## 3. 欢迎共同共建（How to Contribute）

OpenHull 严格遵循 **“先入白名单、再写实现；洁净室 MIT 开源；数字验收说话”**（见 [CONTRIBUTING.md](CONTRIBUTING.md)）。我们尤其欢迎以下贡献：

- **新公式/新规范提案**：提交 [公式来源提案](.github/ISSUE_TEMPLATE/formula_source_proposal.md)，附公开教材、论文或国际公约/船级社公开条文及页码；
- **公开基准船与外部黑盒精度对标**：用公开船型验证 OpenHull 与教材真值或商业软件外部计算结果的一致性；
- **多船型参数模板与教学案例**：贡献经过物理验证的客滚、集装箱、拖船、工作艇、双体船公开型值算例与课程设计实验。
