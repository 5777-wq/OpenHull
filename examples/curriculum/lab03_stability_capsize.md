# 实验三：完整稳性、`KN`/`GZ` 曲线、重心倾覆演练与 IMO 风压衡准

> **适用对象**：《船舶原理》（稳性篇）核心实验 / 船员与设计人员稳性培训  
> **配套任务书**：`examples/taskbook_bulk_carrier.yaml`（安全工况）vs `examples/curriculum/lab03_high_kg_taskbook.yaml`（危险高重心工况）  
> **公式出典**：`AGENTS.md §5`（《船舶原理》上册式 4-19/4-38/5-1、IMO 2008 IS Code Part A 2.2 与 2.3）

---

## 一、实验目的

1. 验证**形稳臂 $KN(\varphi)$ 与重心分离律** $GZ(\varphi) = KN(\varphi) - KG\cdot\sin\varphi$。
2. 对比安全装载（$KG = 13.29\text{ m}$）与刻意把货物抬高导致稳性丧失（$KG = 18.60\text{ m}$）在 **IMO 2008 IS Code §2.2 六项衡准** 上的真实差异。
3. 在本地工作台的 **「重心与稳性倾覆演练」** 实时面板拖动 $KG$ 跨过 $KM$，观察 $GM < 0$ 时 $GZ(\varphi)$ 曲线坠落零线以下并出现自发横倾角（倾覆风险）。

## 二、命令行与工作台实操

### 步骤 1：用任务书运行正反两组装载稳性对比

```bash
# 正常满载基准（KG = 13.29 m）
openhull run examples/taskbook_bulk_carrier.yaml --json out_safe.json

# 刻意抬高重心（KG = 18.60 m，逼近 KM ≈ 18.69 m）
openhull run examples/curriculum/lab03_high_kg_taskbook.yaml --json out_highkg.json
```

核对以下实测数据差距：
- **安全算例（`TB-001`）**：$GM_0 \approx 5.400\text{ m}$，$0\text{--}30^\circ$ 面积 $0.718\text{ m}\cdot\text{rad}$，$0\text{--}40^\circ$ 面积 $1.074\text{ m}\cdot\text{rad}$，最大静稳性臂 $2.20\text{ m}$（全部 6 项通过）。
- **高重心算例（`LAB-03-HIGH-KG`）**：$GM_0 = 0.090\text{ m} < 0.15\text{ m}$（不通过），$0\text{--}30^\circ$ 面积仅 $0.0064\text{ m}\cdot\text{rad}$，$0\text{--}40^\circ$ 面积退化到 $-0.1684\text{ m}\cdot\text{rad}$，$30^\circ$ 附近力臂降至负值 $-0.458\text{ m}$，IMO 2008 IS Code **6 项衡准全部不通过**！

### 步骤 2：直接生成船体形稳性交叉曲线 `KN`

```bash
openhull hull-register --parent series60_digitised --hull-id s60_stab --workspace lab03_ws.json
openhull hull-kn s60_stab --displacements 60000,100000,150000 --angles 10,20,30,40,50,60 --workspace lab03_ws.json
```

用实测 $KN$ 数值手算验算一次：$GZ(30^\circ) = KN(30^\circ) - KG \cdot \sin(30^\circ)$。

### 步骤 3：在图形工作台完成第 4 关「倾覆实时演练」

```bash
openhull gui --workspace lab03_ws.json
```

在右侧 **「重心与稳性倾覆演练」** 面板：
1. 开启顶栏 **「教学模式」**，先点击 **「安全重心」** 按钮查看完整的正 $GZ(\varphi)$ 曲线和绿线标注的 IMO `0.20 m` 最低门限。
2. 点击 **「临界 GM≈0.1」**，再缓缓向右拖动 **重心高 $KG$ 滑块** 直到超过 $KM$ 或点击 **「过高·倾覆 (GM<0)」**：观察正上方 $GM$ 徽标变成「倾覆风险」，初始横摇曲线沉入零线以下（红色），上方 3D 船壳即时横倾示范失稳倾侧！
3. 点击 $GZ(\varphi)$ 曲线图上任意横倾角度，看上方 3D 船体实时倾侧到该角度。

## 三、思考题

1. 为什么在 $KG = 18.60\text{ m}$ 时，$GM_0 = +0.09\text{ m}$ 还是正的，船在小角度下没倒，却在 $30^\circ$ 处变成了 $-0.458\text{ m}$ 倾覆力臂？这解释了为什么国际海事规范不能只卡初稳性高 $GM$ 而必须考核全条 $GZ$ 曲线与风压衡准面积？
2. 液舱内部出现 50% 自由液面对 $GM_0$ 会造成多大额外损耗？写出修正项公式 $\delta GM_f = \sum w_1 i_x / \Delta$ 的物理含义。
