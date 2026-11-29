# OpenHull 文档站

**Design the shell that carries it all.**

开源的、由 AI 智能体编排的参数化船舶初步设计工具链：从一份任务书出发，
自动完成主尺度、静水力、IS Code 稳性、阻力与推进、螺旋桨设计、耐波性、
失速估算、图纸与设计报告——**每一个数字都可溯源到公式白名单**。

> 🌐 English reference pages: [Validation](validation.md) ·
> [Changelog](changelog.md) · [Contributing](contributing.md)
> 🏠 官网主页：[openhull.pages.dev](https://openhull.pages.dev/)
> 📦 代码仓库：[github.com/5777-wq/OpenHull](https://github.com/5777-wq/OpenHull)

## 三步跑通

**① 写任务书** —— 一份 YAML（船型、载重吨、服务航速、航区），参考
仓库里的 [examples/taskbook_bulk_carrier.yaml](https://github.com/5777-wq/OpenHull/blob/main/examples/taskbook_bulk_carrier.yaml)。

**② 跑一条命令** ——

```bash
uv run openhull run examples/taskbook_bulk_carrier.yaml \
  --report design_report.md \
  --hydro-curve-chart curves.png \
  --arrangement-chart ga.png \
  --arrangement-dxf ga.dxf
```

**③ 拿成果** —— 设计报告（中文 Markdown）、静水力曲线图、总布置
简图、分层 DXF；样例输出已随仓库提交在
[examples/demo_outputs](https://github.com/5777-wq/OpenHull/tree/main/examples/demo_outputs)。

## 本站目录

- **[快速上手（中文）](quickstart-zh.md)** —— 安装、核心命令逐条讲解
- **[MCP 服务器（中文）](mcp.md)** —— 面向 Codex / Claude / Cursor 等智能体的当前安装与工具说明
- **[AI 与 MCP 协议契约（2.0 规范）](mcp-contract.md)** —— 句柄化 Workspace、`teaching`/`engineering` 双模式与自纠错协议
- **[方法与数据来源（中文）](methods-zh.md)** —— 每个模块用的公式、出处、验收数字
- **2.0 架构与路线图**：[ARCHITECTURE.md](https://github.com/5777-wq/OpenHull/blob/main/ARCHITECTURE.md) ·
  [ROADMAP.md](https://github.com/5777-wq/OpenHull/blob/main/ROADMAP.md)
- **英文参考页**：[Validation record](validation.md) ·
  [Changelog](changelog.md) · [Contributing](contributing.md)

## 当前状态

**v1.11.0 基线 → OpenHull 2.0 演进中**：在完成五阶段初步设计闭环基础上，
已扩展 `geomdl` B 样条曲面蒙皮、`IGES 128` 导出/读入与通用平面求交引擎，
主线共收编 676 项测试（详见仓库 [VALIDATION.md](https://github.com/5777-wq/OpenHull/blob/main/VALIDATION.md)）；
下一阶段目标（`Stage 1–4`：共享 Workspace、双模式 MCP、离线本地 Web 3D
GUI、多片 3D 船体内核与教学/生产双闭环）见
[ROADMAP.md](https://github.com/5777-wq/OpenHull/blob/main/ROADMAP.md)。
