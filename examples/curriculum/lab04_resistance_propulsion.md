# 实验四：船体阻力方法对比、机桨匹配、耐波性失速与快艇/操纵性专题

> **适用对象**：《船舶原理》（阻力与推进、耐波性、操纵性篇）课程综合实验  
> **公式出典**：`AGENTS.md §5`（Ayre 法、Holtrop-Mennen 1982、Wageningen B 系列螺旋桨与 Burrill 空泡、Kwon 失速、Mercier-Savitsky 1973 过渡型艇阻力、野本一阶 `K/T` 响应模型）

---

## 一、实验目的

1. 看清经验方法各自**适用域边界（§6 守卫）**：以 280 m 肥大型散货船 JBC 为例，观察传统 `Ayre` 法为什么在 $V/\sqrt{L} = 0.478 < 0.50$ 时主动拒算，而 `Holtrop-Mennen`（$F_r \le 0.55$）成功交付有效功率与空泡判定。
2. 掌握 B 系列螺旋桨图谱回归、机桨工况点匹配与推进效率拆分（$\eta_O, \eta_H, w, t$）。
3. 学会验证**过渡型方尾快艇阻力**（`mercier_savitsky`）与**船舶操纵性 `K/T` 指数**（`manoeuvring`，含“只给主尺度无法凭空编出导数”的显式拒算边界）。

## 二、实验步骤

### 步骤 1：对比同一条船 JBC 的两条阻力路径

```bash
# 路径 A：默认 Ayre 法（JBC 低速 14.5 kn 落出 Ayre 速度长度比下限 0.50 -> 触发 §6 拒算声明）
openhull run examples/taskbook_bulk_carrier.yaml --json out_ayre.json

# 路径 B：改用 Holtrop-Mennen 1982（Fr = 0.141 <= 0.55，正常算出裸船有效功率）
openhull run examples/taskbook_bulk_carrier_holtrop.yaml --json out_holtrop.json
```

对比两条输出文件里 `propeller_design` 字段：
- 在 `out_ayre.json` 中记录系统如何诚实声明阻力与螺旋桨设计被安全跳过，而**没有编造虚假功率或通过结论**。
- 在 `out_holtrop.json` 中读出：裸船总阻力 $R_T \approx 1,488.45\text{ kN}$、有效功率 $P_E \approx 11,103.0\text{ kW}$、形状因子 $(1+k_1) \approx 1.4359$，以及未申明附体时的显式默认声明（`defaults_applied`）。

### 步骤 2：探索过渡型高速方尾艇阻力与越界护栏

在命令行运行以下 Python 验算片段（采用 1973 原表数据与 `𝕄∈[4,9]`、`Fr∇∈[1,2]` 双守卫）：

```bash
python -c "
from openhull.mercier_savitsky import mercier_savitsky_resistance
r = mercier_savitsky_resistance(
    lpp_m=40.0, beam_m=8.0, draft_m=2.1, displacement_m3=320.0,
    speed_ms=11.0, half_entry_angle_deg=15.0,
    transom_area_m2=6.0, midship_section_area_m2=11.5,
)
print(f'Fr_nabla={r.froude_volumetric:.3f}, M={r.slenderness_m:.3f}, Rt={r.resistance_kn:.2f} kN')
"
```

实测基准参考：`Fr_nabla = 1.343`，瘦长比 $M = 5.848$，总阻力 $R_T = 225.42\text{ kN}$。尝试把航速降到 `5.0 m/s`（$F_{r\nabla} < 1.0$）或把瘦长比改出 $[4, 9]$，观察守卫报错如何给出违反的边界数值。

### 步骤 3：核对船舶操纵性 `K/T` 指数（正算 / 反算 / 显式拒算）

```bash
python -c "
import math
from openhull.manoeuvring import kt_from_measured, kt_plausibility, turning_diameter_m, kt_from_dimensions
res = kt_from_measured(
    k_per_s_per_rad=0.08, t_s=28.0, lpp_m=140.0, v0_ms=7.5,
)
plaus = kt_plausibility(k_prime=res.k_prime, t_prime=res.t_prime, lpp_m=140.0, ship_type='full_load_cargo')
diam = turning_diameter_m(k_per_s_per_rad=0.08, rudder_rad=math.radians(15.0), steady_speed_ms=7.5)
print('K_prime=', round(res.k_prime, 3), 'T_prime=', round(res.t_prime, 3),
      'D_turning=', round(diam, 1), 'verdict=', plaus['verdict'])
try:
    kt_from_dimensions(lpp_m=140.0, beam_m=22.0, draft_m=8.0)
except Exception as exc:
    print('Refused as expected:', exc)
"
```

## 三、思考题

1. 为什么在《船舶原理》下册第 293 页明确写着「响应模型参数 $K, T$ 一般由实船或自航模试验确定，不必通过主尺度硬凑经验式」，OpenHull 为此专门保留 `kt_from_dimensions` 主动拒算出口？
2. 在风浪中航行（如 `examples/curriculum/lab01_taskbook.yaml` 设置的蒲氏 6 级顶浪），Kwon 方法估算的航速损失如何影响机桨匹配储备功率？
