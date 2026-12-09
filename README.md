<div align="center">

# OpenHull

**Design the shell that carries it all.**

面向 AI、白盒可溯源的开源船舶与海洋工程工具链（**v1.12.0：OpenHull
2.0 蓝图 Stage 0–4 已全部落地**——教学/工程双模式全能平台）：写一份
任务书，自动完成主尺度、静水力、IS Code 稳性、舱室与破舱、总纵强度、
阻力与推进、螺旋桨设计、耐波性、操纵性、EEDI/EEXI/CII 能效、
B 样条与细分船型、IGES/DXF/SVG/PDF 出图，直到中文设计报告与
教材级计算书；**每个数字都能溯源到公式白名单**。

[![tests](https://github.com/5777-wq/OpenHull/actions/workflows/tests.yml/badge.svg)](https://github.com/5777-wq/OpenHull/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/5777-wq/OpenHull)](https://github.com/5777-wq/OpenHull/releases)
[![license](https://img.shields.io/github/license/5777-wq/OpenHull)](LICENSE)
[![python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![docs](https://img.shields.io/website?url=https%3A%2F%2F5777-wq.github.io%2FOpenHull%2F)](https://5777-wq.github.io/OpenHull/)
[![官网（中文）](https://img.shields.io/badge/%E5%AE%98%E7%BD%91-%E4%B8%AD%E6%96%87-success)](https://openhull.pages.dev/)

**[English](README.en.md)** | 简体中文

<br/>

<a href="docs/assets/openhull_poster.jpg">
  <img src="docs/assets/openhull_poster.jpg" alt="OpenHull — 开源白盒船舶设计与水动力计算引擎" width="520" />
</a>

</div>

---

## 它做什么

写一份描述需求的**任务书**（YAML），OpenHull 跑完整条初步设计链，产出：

| 环节 | 交付物 |
|---|---|
| 主尺度与重量 | 诺曼系数迭代的重量浮力平衡、载重量比法估算 |
| 船型 | 母型可选（Series 60 数字化 / 解析 JBC）+ Lackenby 变换，真实型值表 |
| 静水力 | 静水力表、邦戎曲线、教材版式静水力曲线图 |
| 稳性 | 大倾角 GZ、IMO 2008 IS Code 2.2 六项衡准 + 恶劣风浪衡准 2.3 |
| 干舷 | 载重线公约 B 型夏季最小干舷校核（ICLL 1966 转录，任务书链内输出） |
| 性能 | 艾亚 / Holtrop-Mennen 双阻力法可选，推进因子、瓦根宁根 B 系列螺旋桨设计 |
| 设计空间 | 主尺度比网格扫描：逐级拒绝记录 + 帕累托前沿 |
| 耐波性 | 书内公式固有周期与谐摇判定；可选 capytaine 零航速 RAO |
| 失速 | Kwon 方法（蒲福风级、浪向、装载状态） |
| 交付物 | 型线图（B 样条曲面 + 通用平面求交）、IGES 128 读写、分层 DXF、图表、中文设计报告 |

样例成果（报告、曲线图、总布置图、DXF、CSV）已提交在
[examples/demo_outputs](examples/demo_outputs)——一条命令即可全部重新生成。

## 快速上手

安装命令行工具（锁定发布标签，可复现、可审计）：

```bash
uv tool install "git+https://github.com/5777-wq/OpenHull@v1.12.0"
```

跑通仓库自带的旗舰示例（JBC 基准船锚定的 15 万载重吨级 Capesize
散货船）：

```bash
openhull run examples/taskbook_bulk_carrier.yaml
# 跑全链之前，可先秒级预检 8 道适用域关卡：
openhull check examples/taskbook_bulk_carrier.yaml
```

> 注意：TB-001 是 JBC 在 14.5 kn 服务航速下的验证船，这个点落在
> 艾亚速度带之外（V/√L ≈ 0.48 < 0.50），所以示例的功率与螺旋桨段
> 会声明式跳过，主尺度、静水力、稳性、总布置照常产出。这是
> "拒绝优于外推"纪律的演示，不是故障。想先跑通含螺旋桨的完整
> 链条，用技能自带的 `minimal_taskbook.yaml`（45,000 t / 16 kn）。

带图纸与报告：

```bash
openhull run examples/taskbook_bulk_carrier.yaml \
  --report design_report.md \
  --hydro-curve-chart curves.png \
  --arrangement-chart ga.png \
  --arrangement-dxf ga.dxf
```

设计空间扫描与 RAO：

```bash
openhull optimize examples/taskbook_bulk_carrier.yaml   # 扫描 + 帕累托图
openhull rao examples/taskbook_bulk_carrier.yaml        # 零航速 RAO（可选扩展）
```

从源码开发：

```bash
git clone https://github.com/5777-wq/OpenHull.git
cd OpenHull
uv sync                        # 或：pip install -e .
uv run openhull run examples/taskbook_bulk_carrier.yaml
```

## 交给 AI 智能体

OpenHull 就是为智能体编排设计的。把下面这句话发给任何支持技能的
AI 智能体（ZCode、Claude Code 等），它会自己安装工具、写好任务书、
跑完整条设计链：

> 请安装并使用 OpenHull 技能
> （https://github.com/5777-wq/OpenHull/tree/main/skills/openhull），
> 然后帮我设计一条 5 万吨散货船，服务航速 14.5 节，出设计报告和
> 总布置简图。

技能文件在 [`skills/openhull/`](skills/openhull/SKILL.md)，内置最小
任务书模板；任何能读 SKILL.md 的智能体都能凭 URL 自行安装。

不用技能格式？v1.7.0 起还提供 **MCP 服务器**——Codex、ZCode、Claude、
DeepSeek 等任何支持 MCP 的 harness，把 `openhull-mcp` 注册成 stdio
服务器即可调用同一套工具（预检、全链设计、扫描、RAO）。安装与各
harness 的配置片段见 [docs/mcp.md](docs/mcp.md)，2.0 协议契约见
[docs/mcp-contract.md](docs/mcp-contract.md)。

## 工程纪律

1. **白名单先行。** 经验公式先在 [AGENTS.md §5](AGENTS.md) 立账，
   再动手实现；改章程在前、改代码在后，转录对照原书页面核验。
2. **三层验证、靠数字说话。** 解析闭式真值、双路径互检、公开基准船
   钉住每一个功能；当前主线已收编 859 项测试（未装可选扩展时个别
   用例自动跳过），逐条记录见 [VALIDATION.md](VALIDATION.md)。
3. **声明式近似与洁净室 MIT 合规。** 直壁甲板、阻尼区间、拟合容差等
   假定写明边界；公开代码严格遵守洁净室开源来源纪律。
4. **工具报告，工程师拍板。** 谐摇区是否规避、衡准是否否决方案，
   这是船舶工程师的专业判断，工具有意保留给人。

## 验证亮点

| 锚点 | 一致性 |
|---|---|
| NMRI JBC 基准船 | 排水体积 / Cb / Cm / LCB 复现 |
| DTMB 1712 报告（Series 60） | 按公开轴功率复算航速 ±0.32 kn |
| NMRI MP687 实测敞水数据 | B 系列 ηo 平均偏差 2.8 % |
| 书内算例（《船舶原理》下册） | 螺旋桨终局设计差 0.07 kn；横摇周期恒等式精确 |
| 面板网格 vs 站面积分 | 排水体积互差 0.1 % |
| KCS 波浪失速互检（公开对比） | 速比 f_w 0.929 vs 0.932 |
| Holtrop-Mennen 1982 论文算例 | 20 个印刷量全部逐位复现（总阻力 1793.26 kN、有效功率 23063 kW）|

## 走向 OpenHull 2.0（双模式与本地 3D 工作台）

OpenHull v1.12.0 已把 2.0 蓝图的 Stage 0–4 全部落地，成为覆盖教学与
生产全周期的 **AI 原生船舶工程平台**——同一套确定性内核驱动
`MCP + CLI + 离线本地 Web GUI（openhull gui）`，并支持
**教学/实训模式（从零学会造船）** 与 **工程/生产模式**。详见：

- [ROADMAP.md](ROADMAP.md) — Stage 0–4 分阶段路线图与商业能力对标总表
- [ARCHITECTURE.md](ARCHITECTURE.md) — 五层架构、`HullModel` 多片 3D 内核、Workspace 句柄与 `AuditTrace` 设计契约
- [docs/mcp-contract.md](docs/mcp-contract.md) — 面向外部 AI Harness 的 MCP 契约规范

## 文档与链接

- [官网（中文门户）](https://openhull.pages.dev/) — 项目主页
- [文档站](https://5777-wq.github.io/OpenHull/) — 快速上手、MCP 规范与方法说明
- [ARCHITECTURE.md](ARCHITECTURE.md) & [ROADMAP.md](ROADMAP.md) — 2.0 系统架构与路线图
- [VALIDATION.md](VALIDATION.md) — 完整验收记录，逐条含数字
- [CHANGELOG.md](CHANGELOG.md) — 版本历史

## 参与贡献

提 PR 前请先读 [CONTRIBUTING.md](CONTRIBUTING.md)：公式来源走白名单
流程、转录对照原书页核验、严守洁净室 MIT 合规、验收必须带数字。
缺陷报告与公式来源提案均有专用 Issue 模板。

## 许可证

[MIT](LICENSE)

## 引用

如果 OpenHull 对你的研究有帮助，请通过 [CITATION.cff](CITATION.cff) 引用：

```bibtex
@software{openhull,
  author       = {5777-wq},
  title        = {OpenHull: agent-orchestrated parametric ship
                  preliminary design},
  version      = {1.12.0},
  year         = {2026},
  url          = {https://github.com/5777-wq/OpenHull}
}
```
