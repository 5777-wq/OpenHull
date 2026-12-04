# OpenHull 船舶工程与《船舶原理》实训实验包（5 套全链课程）

> 面向 **零基础自学者 / 高校《船舶原理》《船舶设计》实验课 / 船厂新入职工程师**  
> 所有实验 100% 离线可运行，每项公式可追溯至 [`AGENTS.md §5`](../../AGENTS.md)，每条参数越界均按 `§6` 诚实拒算。

---

## 实验地图总览

| 实验编号 | 课程主题 | 核心命令与接口 | 配套输入与实验指导书 |
|---|---|---|---|
| **Lab 1** | 主尺度反演、诺曼重量平衡与越界守卫 | `openhull check` / `openhull run` | [lab01_dimensions_balance.md](lab01_dimensions_balance.md) · [`lab01_taskbook.yaml`](lab01_taskbook.yaml) |
| **Lab 2** | 三维蒙皮、3D↔2D 联动型线、静水力、纵横倾与可展板件 | `hull-register` / `hull-template` / `hull-attitude` / `hull-ffd` / `hull-unfold` / `gui` | [lab02_hydrostatics_trim_heel.md](lab02_hydrostatics_trim_heel.md) |
| **Lab 3** | 形稳臂 `KN`/`GZ` 曲线、高重心倾覆实时演练与 IMO 稳性衡准 | `hull-kn` / `gui` 稳性演练 / `run` | [lab03_stability_capsize.md](lab03_stability_capsize.md) · [`lab03_high_kg_taskbook.yaml`](lab03_high_kg_taskbook.yaml) |
| **Lab 4** | Ayre vs Holtrop 阻力对比、B 系桨匹配、过渡型快艇与操纵性 `K/T` | `run` / `mercier_savitsky` / `manoeuvring` | [lab04_resistance_propulsion.md](lab04_resistance_propulsion.md) |
| **Lab 5** | 分舱测深、装载自由液面、破舱平衡、总纵强度与可溯源计算书 | `hull-compartments` / `hull-loading` / `hull-damage` / `hull-strength` / `calcbook` | [lab05_damage_strength_calcbook.md](lab05_damage_strength_calcbook.md) · [`lab05_loading.yaml`](lab05_loading.yaml) |

---

## 快速验收脚本运行

仓库内附带自动验收测试 [`tests/test_curriculum.py`](../../tests/test_curriculum.py)，高校助教或学员可直接一键跑通全部 5 套实验包核对数据：

```bash
pytest -q tests/test_curriculum.py
```
