"""Teaching-mode annotations shared by the CLI and the local GUI.

Stage 1 (blueprint 2026-11-27, AGENTS.md section 7 dual modes): the
teaching payload attaches plain-language notes and the governing
whitelist sources to engineering results.  Infrastructure text only -
no formulas here, so no section 5 entry; the notes describe behaviour
that is ALREADY whitelisted and implemented.  Engineering mode never
reads this module.
"""

from __future__ import annotations

__all__ = ["TEACHING_NOTES"]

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
            "不归本命令（归既有大倾角稳性链）。",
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
}
