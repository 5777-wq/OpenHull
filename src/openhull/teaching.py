"""Teaching-mode annotations shared by the CLI and the local GUI.

Stage 1 (blueprint 2026-11-27, AGENTS.md section 7 dual modes): the
teaching payload attaches plain-language notes and the governing
whitelist sources to engineering results.  Infrastructure text only -
no formulas here, so no section 5 entry; the notes describe behaviour
that is ALREADY whitelisted and implemented.  Engineering mode never
reads this module.
"""

from __future__ import annotations

__all__ = [
    "BEGINNER_CURRICULUM",
    "CURVE_EXPLAINERS",
    "GLOSSARY_QA",
    "TEACHING_NOTES",
    "get_teaching_pack",
]

TEACHING_NOTES: dict[str, dict] = {
    "hull-lines": {
        "notes": [
            "站线/水线/纵剖线/斜剖线是型线图的四种真剖切线：把三维船壳按平面"
            "切开所得，不再是型值表的行列插值。",
            "mirror=True 会同时剖切 y->-y 的镜像船壳，并把左右两半在船中剖面"
            "处拼成整圈（水线类曲线通常闭合成一环）。",
            "斜剖线平面法向 (0, cos a, sin a)，夹角自中纵剖面量起；其'距离'"
            "值 = 平面与中线交点的高度（教材缺口已在 §5 声明）。",
        ],
        "sources": [
            "AGENTS.md §5 entry 2026-11-27 (lines-plan curves)",
            "Lorensen & Cline 1987, SIGGRAPH (edge-rule lineage)",
        ],
    },
    "hull-attitude": {
        "notes": [
            "船很少正浮：给定艏艉吃水差后水线面是斜的，本命令在斜水线面本身上"
            "量取面积、惯性矩与排水体积。",
            "排水体积由两条独立路径同时计算（逐站剖面辛普森积分 vs 三维封闭"
            "船壳直接裁剪），相对差超过 1e-3 时拒绝交付而不是硬给一个数。",
            "符号约定：trim>0 = 艏倾（艏吃水更深）；适用带 |trim|<=3°；横倾"
            "切面使用 B2 逐站裁剪路径（与大倾角稳性同一几何裁剪核）。",
        ],
        "sources": [
            "AGENTS.md §5 entry 2026-11-27 (trimmed waterplanes)",
            "Simpson's first rule - Ship Theory vol.1 ch.2 (whitelisted)",
            "Mirtich 1996, J. Graphics Tools (signed-tetrahedra lineage)",
        ],
    },
    "hydrostatics": {
        "notes": [
            "正浮静水力是所有后续计算的地基：排水体积 ∇ 决定吃水，方形系数 "
            "Cb 描述船的'胖瘦'，KB/BM 给出初稳性。",
            "拖动吃水滑块，静水力随吃水非线性变化——这就是静水力曲线的来源。",
            "每个数都可溯源：出处与拒算说明在 §5/§6，GUI 只展示、不复算。",
        ],
        "sources": [
            "AGENTS.md §5 (Ship Theory vol.1 ch.2/ch.3 even-keel chain)",
        ],
    },
    "stability": {
        "notes": [
            "初稳性高 GM = KB + BMT - KG（《船舶原理》上册式 4-19）：浮心高 KB "
            "与横稳心半径 BMT 决定几何稳心高度 KM，扣除重心高 KG 后才是正稳性储备。",
            "拖动重心 KG 高于 KM 时，GM 变为负值：微小横倾下浮心来不及移到重心外侧，"
            "复原力臂 GZ 在小倾角即变成倾覆力臂，船无法回正。",
            "IMO 2008 IS Code §2.2 不只看 GM >= 0.15 m，还同时校核 0~30°/40° "
            "GZ 曲线下面积与 30° 处最小力臂 >= 0.20 m（防止上甲板入水后急剧失稳）。",
        ],
        "sources": [
            "AGENTS.md §5 (Ship Theory vol.1 ch.4 Eq.4-19 & ch.5 sec.5-2 Eq.5-1)",
            "IMO 2008 IS Code Part A 2.2 (MSC.267(85))",
        ],
    },
}

CURVE_EXPLAINERS: dict[str, dict[str, str]] = {
    "stations": {
        "title": "横剖站线（Stations）",
        "meaning": "用垂直于船长方向（x = 常数）的平面把船切开得到的横断面轮廓；"
                   "横剖线图左边画船艉各站、右边画船艏各站。",
        "watch": "看每一站吃水附近的肥瘦变化、舭部圆角和平行中体范围；它直接决定各站浸水面积和邦戎曲线。",
        "whitelist_ref": "AGENTS.md §5 — Lines-plan plane slicing (station)",
    },
    "waterlines": {
        "title": "水线（Waterlines）",
        "meaning": "用水平面（z = 常数）把船削平后从上往下看的投影；半宽图只画右舷半宽 0~B/2。",
        "watch": "水线进水角尖不尖决定兴波阻力，水线面越饱满则横稳心半径 BMT 越大、每厘米吃水吨数 TPC 越大。",
        "whitelist_ref": "AGENTS.md §5 — Waterplane properties Aw / I_T",
    },
    "buttocks": {
        "title": "纵剖线（Buttocks）",
        "meaning": "用平行于中纵剖面（y = 常数）的竖平面把船纵着切开的轮廓，显示在纵剖线图里。",
        "watch": "主要看船艏外飘与船艉底部上升折线顺不顺，光顺的纵剖线能减少伴流扰动与拍击。",
        "whitelist_ref": "AGENTS.md §5 — Longitudinal section cuts (buttock)",
    },
    "diagonals": {
        "title": "斜剖线（Diagonals）",
        "meaning": "沿 45° 斜平面纵切船体舭部过渡区域的校验线，把三维扭曲的舭部拉平检查光顺性。",
        "watch": "若斜剖线平滑无鼓包/凹坑，说明船底板过渡与纵横两向型线已协调整体光顺。",
        "whitelist_ref": "AGENTS.md §5 — Diagonal fairness planes",
    },
}

BEGINNER_CURRICULUM: tuple[dict[str, str | int], ...] = (
    {
        "step_no": 1,
        "step_id": "dimensions",
        "title": "第 1 关：认识船体主尺度与胖瘦系数",
        "goal_zh": "先分清垂线间长 Lpp、型宽 B、吃水 T 与方形系数 Cb 各自控制什么。",
        "action_zh": "切换顶栏「正横」「侧视」「俯视」视角，观察船名旁的尺度条与 3D 红/灰双色吃水线分界。",
        "watch_zh": "散货船 Cb 通常在 0.80 以上、船底方正；高速窄船 Cb 小、两头尖细。吃水线以下红漆是水下排开水的区域。",
        "recommended_cam": "iso",
        "whitelist_ref": "AGENTS.md §1 & §5 (Main dimensions & Cb)",
    },
    {
        "step_no": 2,
        "step_id": "lines_3d_2d",
        "title": "第 2 关：用三把刀切开船体（3D ↔ 2D 联动高亮）",
        "goal_zh": "建立“三维曲面 ↔ 二维三视图型线”空间对应感。",
        "action_zh": "点击上方工具条开启「型线」或「透视」，然后在下方型线图或上方 3D 船壳上任意点击一条曲线。",
        "watch_zh": "点中一条横剖站线时，3D 船壳上的空间切片环会立刻点亮，下方横剖图/纵剖图/半宽图也同步高亮同一位置。",
        "recommended_cam": "body",
        "whitelist_ref": "AGENTS.md §5 (Exact plane-mesh intersection cuts)",
    },
    {
        "step_no": 3,
        "step_id": "hydrostatics",
        "title": "第 3 关：增减吃水与前后左右倾斜（静水力与浮心）",
        "goal_zh": "理解排水体积 ∇ 随吃水涨落、浮心 B 随船倾斜向浸水侧移动的规律。",
        "action_zh": "拖动右侧「吃水深度」「纵倾角」「横倾角」滑块，看浮态表与 3D 船壳吃水红线怎么动。",
        "watch_zh": "向右横倾时右舷沉入水下、浮心横向位置 TCB 变成正值；正是 B 点向右移动产生的水平距把船扶正。",
        "recommended_cam": "body",
        "whitelist_ref": "AGENTS.md §5 (Hydrostatics & B2 heeled sections)",
    },
    {
        "step_no": 4,
        "step_id": "stability_capsize",
        "title": "第 4 关：抬高重心看正稳性与倾覆演练",
        "goal_zh": "亲眼看到重心过高（KG > KM）如何让初稳性 GM 变负并引发倾覆风险。",
        "action_zh": "在右侧「稳性与倾覆演练」卡片拖动重心高 KG，或直接点「过高重心·倾覆」按钮与 GZ 曲线上的角度。",
        "watch_zh": "KG 低于 KM 时 GM > 0、GZ 曲线向上形成正向复原力臂；KG 超过 KM 时 GM < 0、曲线初始段沉到零线下方且 IMO IS Code 判不通过。",
        "recommended_cam": "body",
        "whitelist_ref": "AGENTS.md §5 — Eq.(4-19), Eq.(5-1) & IMO 2008 IS Code",
    },
    {
        "step_no": 5,
        "step_id": "calcbook",
        "title": "第 5 关：生成可逐行审计的设计计算书",
        "goal_zh": "学会把全部主尺度、干舷、静水力、稳性、阻力推进与耐波性步骤导出成规范计算书。",
        "action_zh": "在终端运行 `openhull calcbook examples/taskbook_bulk_carrier.yaml --format html --mode teaching`（支持 `.md` / 离线 `.html` / `.tex`）。",
        "watch_zh": "每条结论都附公式出典、实际代入数字与是否越界状态；缺少的参数会老实记作 SKIPPED，绝不编造通过结论。",
        "recommended_cam": "iso",
        "whitelist_ref": "ARCHITECTURE.md §3.3 & src/openhull/calcbook.py",
    },
)

GLOSSARY_QA: tuple[dict[str, str], ...] = (
    {
        "id": "gm_formula",
        "question": "GM = KB + BMT - KG 每一项到底在管什么？",
        "answer": "KB 是水下排开水体积的中心（浮心）离船底龙骨多高；BMT 取决于水线面有多宽（水线越宽，船略倾时浮心横移越大、BMT 越高）；二者相加得到几何稳心高度 KM；最后减去货和船加在一起的重心高度 KG，剩下的才是正的初稳性储备 GM。",
        "formula_hint": "GM = KB + BMT - KG（《船舶原理》上册式 4-19）",
        "whitelist_ref": "AGENTS.md §5 — Ship Theory Vol.1 §4-3",
        "related_cam": "body",
    },
    {
        "id": "capsize_high_kg",
        "question": "为什么重货堆在甲板上（KG 抬高）比满载更危险？",
        "answer": "吃水变深时虽然排开水多了，但船底更深且干舷变低；更重要的是把重货堆高会让全船重心 KG 上移。在小角度公式 GM = KM - KG 中 GM 立刻减小，在大倾角复原力臂 GZ(φ) = shape_arm(φ) - KG·sinφ 中扣减项会按 sinφ 随倾角放大，很容易把原本正的复原力臂抵消成负值（倾覆）。",
        "formula_hint": "l(φ) = (y_Bφ·cosφ + z_Bφ·sinφ) - KG·sinφ",
        "whitelist_ref": "AGENTS.md §5 — Ship Theory Vol.1 §5-2 Eq.(5-1)",
        "related_cam": "body",
    },
    {
        "id": "gz_vs_gm",
        "question": "为什么初稳性 GM 合格，还要看大倾角 GZ 曲线和面积？",
        "answer": "GM 只反映 0° 附近的斜率。如果一艘船干舷很低或上层进水口很低，哪怕正浮时很稳，只要稍微歪到甲板边入水，水线面宽度会突然损失、复原力臂迅速跌回零。IMO 2008 IS Code §2.2 因此同时考核 30° 前后曲线下面积（代表吸收风浪滚转能量的能力）以及 30° 时力臂 >= 0.20 m。",
        "formula_hint": "Area(0~30°) >= 0.055 m·rad；Area(0~40°) >= 0.090 m·rad；GZ(>=30°) >= 0.20 m",
        "whitelist_ref": "AGENTS.md §5 — IMO 2008 IS Code Part A 2.2",
        "related_cam": "body",
    },
    {
        "id": "three_views",
        "question": "横剖线、水线、纵剖线和斜剖线四组曲线怎么配合着看？",
        "answer": "横剖线沿船长一刀刀切开，左右两半分别放船艉和船艏，看横断面肥瘦与舭部圆角；水线从下到上一层层平切，半宽图看艏艉水线尖度和平行中体长度；纵剖线沿船宽纵向竖切，看船首柱/船尾底部曲线走势；斜剖线 45° 斜切舭部专门检查曲面光顺、有没有拧麻花或凹陷。",
        "formula_hint": "同一三维船壳被不同方向平面实切的投影：stations / waterlines / buttocks / diagonals",
        "whitelist_ref": "AGENTS.md §5 — Lines-plan plane slicing",
        "related_cam": "iso",
    },
    {
        "id": "cb_tradeoff",
        "question": "方形系数 Cb 选胖好还是选瘦好？",
        "answer": "Cb = 排水体积 / (Lpp·B·T)。选得胖（如大型散货船 Cb ≈ 0.82~0.86），同样主尺度能多装货、干舷和舱容富余；但船首太钝会让兴波阻力、粘压阻力飙升，还可能带来船艉伴流不均与螺旋桨空泡/振动问题。设计时要在航速目标与载重效率之间权衡。",
        "formula_hint": "Cb = ∇ / (Lpp · B · T)",
        "whitelist_ref": "AGENTS.md §1 & §5 (Hydrostatics & Resistance trade-off)",
        "related_cam": "plan",
    },
    {
        "id": "trim_heel_signs",
        "question": "纵倾角和横倾角的正负号代表哪边往下沉？",
        "answer": "OpenHull 全仓按《船舶原理》统一约定：纵向 x 从艉垂线向艏垂线为正，纵倾 trim > 0 表示艏倾（船头吃水加深、船尾抬高）；横向 y 向右舷为正，横倾 heel > 0 表示向右舷倾斜（右舷沉入水下，右侧 3D 视图同步顺势右倾，水下浮心向右移为正值 TCB > 0）。",
        "formula_hint": "x: AP->FP (+), y: Port(-)->Starboard(+), trim>0 艏倾, heel>0 右倾",
        "whitelist_ref": "AGENTS.md §1 & gui_server.py B2 section sign convention",
        "related_cam": "profile",
    },
    {
        "id": "freeboard_role",
        "question": "干舷 F = D - T 为什么不能随便压得很低？",
        "answer": "干舷是从设计水线面量到干舷甲板边线的垂直高度，相当于水线以上替船存着一圈“备用水密浮力库”。干舷太小时，船稍微横倾就会甲板上浪并让甲板边缘入水，G-Z 稳性曲线很快塌陷、抗沉性也急剧下降。ICLL 1966 国际载重线公约按船长和方形系数规定了最小允许干舷。",
        "formula_hint": "Actual Freeboard = D - T >= Required F_B (ICLL-1966)",
        "whitelist_ref": "AGENTS.md §5 — ICLL-1966 Type-B Freeboard",
        "related_cam": "profile",
    },
    {
        "id": "dual_path_and_refusal",
        "question": "为什么有时界面会弹窗拒算，而不像普通软件直接给个近似数？",
        "answer": "每个经验公式（如 Ayre、Holtrop、IMO 气象衡准）都有经教材或规范验证过的适用范围（AGENTS.md §6），超出区间强行外推的结果没有工程可靠性；同时带纵倾排水体积由“逐站剖面积分”和“封闭三角网格直接裁剪”两条独立算法互校，若互差超过千分之一就主动拒交付，宁可报清楚哪条界超了也不输出假数据。",
        "formula_hint": "|V_profile - V_mesh| / V <= 1e-3; Out-of-band inputs raise SpecValidationError",
        "whitelist_ref": "AGENTS.md §5, §6 & §8 Verification Ladder",
        "related_cam": "iso",
    },
)


def get_teaching_pack() -> dict:
    """Return offline beginner curriculum, curve guides, and Q&A glossary."""
    return {
        "notes": {k: dict(v) for k, v in TEACHING_NOTES.items()},
        "curriculum": [dict(step) for step in BEGINNER_CURRICULUM],
        "curve_explainers": {k: dict(v) for k, v in CURVE_EXPLAINERS.items()},
        "glossary_qa": [dict(item) for item in GLOSSARY_QA],
    }
