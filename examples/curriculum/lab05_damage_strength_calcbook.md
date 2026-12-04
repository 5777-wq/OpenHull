# 实验五：分舱配载、确定性破舱稳性、船体梁总纵强度与工程计算书验收

> **适用对象**：《船舶设计》毕业设计 / 船厂实习生全链闭环结业实训  
> **配套文件**：`examples/curriculum/lab05_loading.yaml` + `examples/taskbook_bulk_carrier_holtrop.yaml`  
> **公式出典**：`AGENTS.md §5`（净舱容双路径积分、Eq. 4-38 自由液面修正、失浮法破舱平衡、IACS/CCS 总纵强度与张圣坤梯形分布；`ARCHITECTURE.md §3.3` `AuditTrace`）

---

## 一、实验目的

1. 把**舱室建模 → 装载配载 → 破舱浸水平衡 → 总纵强度**串成船厂工程实战闭环。
2. 直观看到液舱/半满舱**自由液面损失**对初稳性 $GM_0$ 的吞噬量（本算例半满舱群把 $12.61\text{ m}$ 压到 $2.76\text{ m}$）。
3. 学会用 `openhull calcbook` 一键导出可逐行溯源审计的 Markdown / 离线 HTML / LaTeX 计算书完成答辩或审图交卷。

## 二、全链实操步骤

### 步骤 1：登记母型并建立分舱测深与配载浮态

```bash
openhull hull-register --parent series60_digitised --hull-id s60_final --workspace lab05_ws.json
openhull hull-compartments s60_final --workspace lab05_ws.json
openhull hull-loading s60_final --condition examples/curriculum/lab05_loading.yaml --workspace lab05_ws.json
```

核对配载返回的关键实测数：
- 总排水量 `92,900.7 t`，中垂吃水平衡在 `9.487 m`，带轻微艉倾 `trim = -0.553°`（回读残差约 `6.45e-7`）。
- 自由液面损失极大：未修正初稳性 $12.610\text{ m}$ 被半满货舱与压载舱自由液面扣掉 $9.848\text{ m}$，实际修正 $GM_0 = 2.762\text{ m}$。

### 步骤 2：第三货舱破损进水后的残存浮态与破舱稳性校核

```bash
openhull hull-damage s60_final --condition examples/curriculum/lab05_loading.yaml --damage "Cargo Hold 3" --workspace lab05_ws.json
```

记录破损平衡结果：
- 第三货舱进水后，中站吃水下沉至 `10.503 m`（`+1.016 m`），残存干舷 `4.654 m`；
- 破舱 5 项准则（平衡横倾角、残存 $GM$ `11.01 m`、残存 $GZ_{\max}$ `2.98 m`、正稳性范围 `45.0°`、残存面积 `2.59 m·rad`）均标出明确判定 verdict。

### 步骤 3：船体梁总纵强度与许用应力校核

对比「不足剖面模数」与「足额剖面模数」两步计算：

```bash
# 足额中剖面模数（甲板 62.0 m^3 / 龙骨 72.0 m^3）：甲板应力 158.65 N/mm^2 <= 175.0 -> PASS
openhull hull-strength s60_final --weight 1669050 --cb 0.7985 --modulus-deck 62.0 --modulus-keel 72.0 --full-form --workspace lab05_ws.json

# 对比试验：若误把甲板模数降到 18.0 m^3，中拱应力暴涨到 546.47 N/mm^2 -> FAIL
openhull hull-strength s60_final --weight 1669050 --cb 0.7985 --modulus-deck 18.0 --modulus-keel 22.0 --full-form --workspace lab05_ws.json
```

### 步骤 4：一键生成三格式可溯源计算书（交卷验收）

```bash
# 教学展开版独立 HTML 计算书（不联网即可直接在任意电脑浏览器打印成 PDF）
openhull calcbook examples/taskbook_bulk_carrier_holtrop.yaml --format html --mode teaching --out lab05_calcbook.html

# 工程简洁版 Markdown 与学术排版 LaTeX 源码
openhull calcbook examples/curriculum/lab01_taskbook.yaml --format md --mode engineering --out lab01_calcbook.md
openhull calcbook examples/curriculum/lab01_taskbook.yaml --format tex --mode teaching --out lab01_calcbook.tex
```

打开生成的 `lab05_calcbook.html` 检查每章（主尺度、ICLL-1966 干舷、静水力、IS Code 稳性、Holtrop 阻力、B 系螺旋桨、耐波失速）是否都带有 `AuditTrace` 白名单依据、实际代入算式与守卫结论。
