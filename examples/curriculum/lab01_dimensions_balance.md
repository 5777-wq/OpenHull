# 实验一：主尺度估算、诺曼重量-浮力平衡与越界拒算守卫

> **适用对象**：《船舶设计原理》课程实验 / 船厂设计室新人第一课  
> **配套任务书**：`examples/curriculum/lab01_taskbook.yaml`（45,000 t 灵便型散货船）  
> **公式出典**：`AGENTS.md §5`（林焰《船舶设计原理》主尺度统计与谢云平诺曼重量迭代；ICLL-1966 B 型干舷）

---

## 一、实验目的

1. 理解初步设计阶段如何从「载重量与航速需求」反推出船长 $L_{pp}$、型宽 $B$、吃水 $T$、型深 $D$。
2. 看懂重量-浮力平衡迭代（诺曼系数循环 3 次以内将 $|W - \Delta| / W$ 收敛到 $\le 0.1\%$）。
3. 学会核对 ICLL-1966 国际载重线公约最小干舷要求，并亲手触发并读懂 OpenHull §6 越界拒算报错（四要素：`field / value / allowed / why`）。

## 二、操作步骤

### 步骤 1：秒级预检（先查输入是否合乎工程与物理边界）

```bash
openhull check examples/curriculum/lab01_taskbook.yaml
```

观察输出结果：`check` 会逐条检查载重量、航速、方形系数 $C_b$ 与干舷约束是否在白名单允许区间内。

### 步骤 2：运行全链初步设计

```bash
openhull run examples/curriculum/lab01_taskbook.yaml --json out_lab01.json
```

记录并对比下表实测计算输出：
- **垂线间长 / 型宽 / 型深 / 平衡吃水**：约 `188.58 m / 31.43 m / 16.84 m / 11.64 m`
- **排水量 $\Delta$ 与迭代次数**：`56,622.0 t`（3 次迭代收敛）
- **最小干舷 vs 实际干舷**：公约最小干舷 `4,409.2 mm` vs 实际干舷 `5,196.7 mm`（通过，余量 `+787.4 mm`）
- **正浮初稳性 $GM_0$ 与 Holtrop-Mennen 裸船体有效功率**：$GM_0 \approx 3.41\text{ m}$，$P_E \approx 5,848.85\text{ kW}$

### 步骤 3：对比不同母型（Series 60 vs 解析 JBC）

分别运行以下两条公开算例，比较同一套设计流程如何加载不同母型：

```bash
openhull run examples/taskbook_bulk_carrier.yaml
openhull run examples/taskbook_bulk_carrier_jbcparent.yaml
```

### 步骤 4：故意制造越界输入，检验 §6 拒算纪律

复制一份 `lab01_taskbook.yaml` 到临时目录，把 `constraints.block_coefficient_design` 改成 `0.95`（或把 `deadweight_t` 改成负数），执行：

```bash
openhull check temp_bad.yaml
```

观察系统如何**直接拒绝而不是强行外推**，并指出违背了哪条物理/统计边界与修改建议。

## 三、思考与实验报告要点

1. 为什么《船舶设计原理》主尺度迭代必须引入“诺曼系数（Norman coefficient）”，而不能直接用 $\Delta_{\text{new}} = \Delta_{\text{old}} + \delta W$？
2. 比较 `check` 与 `run` 返回的干舷与稳性数值：若把型深 $D$ 压低使实际干舷小于 `4,409 mm`，船在合规和稳性上面临什么风险？
3. 若想进一步用主尺度网格扫出可行帕累托前沿，请试跑 `openhull optimize examples/curriculum/lab01_taskbook.yaml`（注意缩小网格步长以观察可行域变化）。
