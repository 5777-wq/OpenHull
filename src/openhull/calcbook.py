"""Textbook-traceable calculation book & unified AuditTrace engine (Stage 4).

Converts any validated OpenHull design-chain summary (``run_taskbook``)
into a self-contained :class:`CalcBook` carrying structured
:class:`AuditTraceStep` records matching ``ARCHITECTURE.md`` §3.3:
every calculation step pairs its formula, ``AGENTS.md`` §5 whitelist
citation, substituted input values, output quantity with units, §6 guard
verdict, and optional plain-language teaching note.

Supported exports:
  * JSON (``CalcBook.to_dict()``, schema ``openhull-calcbook-v1``)
  * Markdown (``render_calcbook_markdown``)
  * Standalone offline HTML5 (``render_calcbook_html`` — zero external CDN)
  * LaTeX (``render_calcbook_latex``)

Strict zero-hallucination rule: this module formats and traces ONLY the
numbers and guard verdicts already computed by the verified core chain;
it never invents or extrapolates physical quantities.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import html as _html
from pathlib import Path
from typing import Any

from .spec import require

__all__ = [
    "AuditTraceStep",
    "CalcBook",
    "build_calcbook",
    "build_calcbook_from_summary",
    "render_calcbook_html",
    "render_calcbook_latex",
    "render_calcbook_markdown",
    "write_calcbook",
]

_VALID_MODES = ("teaching", "engineering")
_VALID_FORMATS = ("md", "html", "tex")


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def _pkg_version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return f"openhull {version('openhull')}"
    except PackageNotFoundError:  # pragma: no cover - editable fallback
        return "openhull (source checkout)"


def _tex_escape(text: object) -> str:
    """Escape plain prose for LaTeX without breaking Unicode text."""
    s = str(text)
    repl = (
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("~", r"\textasciitilde{}"),
        ("^", r"\textasciicircum{}"),
    )
    for src, dst in repl:
        s = s.replace(src, dst)
    return s


@dataclass(frozen=True)
class AuditTraceStep:
    """Single auditable calculation step (``ARCHITECTURE.md`` §3.3)."""

    step_id: str
    section: str
    title: str
    algorithm_id: str
    whitelist_ref: str
    formula_latex: str
    substitution: str
    inputs: dict[str, Any]
    result: dict[str, Any]
    guard_status: dict[str, Any]
    teaching_note: str | None = None

    def to_dict(self, *, include_teaching: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "step_id": self.step_id,
            "section": self.section,
            "title": self.title,
            "algorithm_id": self.algorithm_id,
            "whitelist_ref": self.whitelist_ref,
            "formula_latex": self.formula_latex,
            "substitution": self.substitution,
            "inputs": dict(self.inputs),
            "result": dict(self.result),
            "guard_status": dict(self.guard_status),
        }
        if include_teaching and self.teaching_note:
            payload["teaching_note"] = self.teaching_note
        return payload


@dataclass(frozen=True)
class CalcBook:
    """Complete calculation book assembled from one design-chain run."""

    taskbook_id: str
    ship_type: str
    generated_at: str
    tool_version: str
    mode: str
    traces: tuple[AuditTraceStep, ...]
    summary: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        inc = self.mode == "teaching"
        return {
            "schema": "openhull-calcbook-v1",
            "taskbook_id": self.taskbook_id,
            "ship_type": self.ship_type,
            "generated_at": self.generated_at,
            "tool_version": self.tool_version,
            "mode": self.mode,
            "step_count": len(self.traces),
            "traces": [t.to_dict(include_teaching=inc) for t in self.traces],
            "principals": {
                "lpp_m": self.summary.get("lpp_m"),
                "beam_m": self.summary.get("beam_m"),
                "depth_m": self.summary.get("depth_m"),
                "draft_m": self.summary.get("draft_m"),
                "displacement_t": self.summary.get("displacement_t"),
                "deadweight_t": self.summary.get("deadweight_t"),
                "lightship_t": self.summary.get("lightship_t"),
            },
            "hydrostatics": list(self.summary.get("hydrostatics") or ()),
        }


# ---------------------------------------------------------------------------
# Trace builders (purely restating verified summary outputs + §5 citations)
# ---------------------------------------------------------------------------

def _trace_dimensions(s: dict[str, Any], out: list[AuditTraceStep]) -> None:
    lpp = float(s["lpp_m"])
    beam = float(s["beam_m"])
    depth = float(s["depth_m"])
    draft = float(s["draft_m"])
    disp = float(s["displacement_t"])
    dw = float(s["deadweight_t"])
    lw = float(s["lightship_t"])
    cb_target = float(s["cb_target"])
    dw_ratio = float(s["deadweight_ratio_achieved"])
    vol = disp / 1.025

    mismatch = s.get("draft_mismatch_m")
    draft_status = "WARN" if mismatch is not None else "PASS"
    guard_band = (
        "draft_is_hard converged <= 0.01 m; balance |W - B|/W <= 0.1%"
        if s.get("draft_is_hard")
        else "|W - B|/W <= 0.1%; declared draft vs balance reported if > 0.05 m"
    )

    out.append(AuditTraceStep(
        step_id="dimensions.weight_balance",
        section="1. 主尺度与重量排水量平衡",
        title="诺曼重力-浮力迭代平衡与排水体积",
        algorithm_id=str(s.get("algorithm_id") or "norman_weight_balance"),
        whitelist_ref=(
            "AGENTS.md §5 — Lin Yan (4th ed.) §4.3.4; "
            "Zhang & Zhang (2024) §3.2.2 Eq.(3-27)"
        ),
        formula_latex=(
            r"\Delta = DW + LW, \quad \nabla = \frac{\Delta}{\rho}, "
            r"\quad |W - B|/W \le 0.1\%"
        ),
        substitution=(
            f"Δ = {dw:,.1f} + {lw:,.1f} = {disp:,.1f} t；"
            f"∇ = {disp:,.1f} / 1.025 = {vol:,.1f} m³；"
            f"Lpp/B/D/T = {lpp:.2f}/{beam:.2f}/{depth:.2f}/{draft:.3f} m"
            f"（{s.get('iterations', '?')} 次收敛，载重量比 {dw_ratio:.4f}）"
        ),
        inputs={
            "deadweight_t": dw,
            "lightship_t": lw,
            "cb_target": cb_target,
            "lpp_m": lpp,
            "beam_m": beam,
            "depth_m": depth,
            "draft_declared_m": s.get("draft_declared_m"),
        },
        result={
            "displacement_t": disp,
            "volume_m3": round(vol, 2),
            "draft_m": draft,
            "deadweight_ratio": dw_ratio,
            "norman_coefficient": s.get("norman_coefficient"),
            "unit": "t / m",
        },
        guard_status={
            "in_range": mismatch is None,
            "status": draft_status,
            "band": guard_band,
            "draft_mismatch_m": mismatch,
        },
        teaching_note=(
            "船舶初步设计必须先把载重量加空船重等于海水排水量；每增减一吨载荷，"
            "船壳钢料与吃水也会联动变化（诺曼系数 N 衡量这种放大效应）。"
        ),
    ))


def _trace_freeboard(s: dict[str, Any], out: list[AuditTraceStep]) -> None:
    fb = s.get("freeboard")
    if not isinstance(fb, dict):
        return
    if fb.get("skipped"):
        out.append(AuditTraceStep(
            step_id="freeboard.icll_type_b",
            section="2. 载重线干舷校核",
            title="B 型夏季最小干舷",
            algorithm_id="icll_1966_type_b",
            whitelist_ref="AGENTS.md §5 — ICLL 1966; Lin Yan §3.4.2 Eq.(3-15), Table 3-9",
            formula_latex=r"F = F_0 + f_1 + f_2 + f_3 + f_4 + f_5",
            substitution=f"未运行：{fb.get('reason')}",
            inputs={"lpp_m": s.get("lpp_m"), "depth_m": s.get("depth_m")},
            result={"value": None, "unit": "mm"},
            guard_status={"in_range": False, "status": "SKIPPED", "band": "24 <= L <= 365 m"},
            teaching_note="干舷决定甲板以上储备浮力；超出规范表船长范围时不作外推。",
        ))
        return

    f0 = float(fb["f0"])
    req = float(fb["minimum_freeboard_mm"])
    act = float(fb["actual_freeboard_mm"])
    margin = float(fb["margin_mm"])
    corr = req - f0
    passed = fb.get("verdict") == "PASS"
    out.append(AuditTraceStep(
        step_id="freeboard.icll_type_b",
        section="2. 载重线干舷校核",
        title="B 型夏季最小干舷",
        algorithm_id="icll_1966_type_b",
        whitelist_ref=(
            "AGENTS.md §5 — ICLL 1966 (1988 Prot.); "
            "Lin Yan (4th ed.) §3.4.2 Eq.(3-15), Eqs.(3-16)-(3-20), Table 3-9"
        ),
        formula_latex=r"F_{\min} = F_0 + \sum_{i=1}^{5} f_i, \quad F_{\text{act}} = (D - T) \times 1000",
        substitution=(
            f"F_min = {f0:,.0f} + ({corr:+,.0f}) = {req:,.0f} mm；"
            f"实际 F_act = {act:,.0f} mm；裕量 = {margin:+,.0f} mm（{fb['verdict']}）"
        ),
        inputs={
            "lpp_m": s.get("lpp_m"),
            "depth_m": s.get("depth_m"),
            "draft_m": s.get("draft_m"),
            "f0_mm": f0,
            "corrections_mm": round(corr, 1),
        },
        result={"minimum_freeboard_mm": req, "actual_freeboard_mm": act, "margin_mm": margin, "unit": "mm"},
        guard_status={
            "in_range": passed,
            "status": "PASS" if passed else "FAIL",
            "band": "actual_freeboard_mm >= minimum_freeboard_mm",
        },
        teaching_note=(
            "干舷是从吃水线到干舷甲板上缘的垂直高度，确保大浪中船体有足够储备浮力和甲板防上浪高度。"
        ),
    ))


def _trace_hydrostatics(s: dict[str, Any], out: list[AuditTraceStep]) -> None:
    hydro = s.get("hydrostatics") or ()
    if not hydro:
        return
    d = hydro[-1]
    out.append(AuditTraceStep(
        step_id="hydrostatics.kb_bmt_km",
        section="3. 静水力计算（设计吃水）",
        title="浮心高 KB、横稳心半径 BMT 与横稳心高 KM",
        algorithm_id="simpson_hydrostatics_v1",
        whitelist_ref=(
            "AGENTS.md §5 — Sheng & Liu, Ship Theory Vol.1 (2nd ed.) "
            "Ch.2-3, §4-2 Eqs.(4-7)/(4-8)/(4-9), §4-4 Eqs.(4-15)/(4-16)"
        ),
        formula_latex=(
            r"\nabla = \int_0^T A_w(z)\,dz, \quad BM_T = \frac{I_T}{\nabla}, "
            r"\quad KM = KB + BM_T"
        ),
        substitution=(
            f"T = {d['draft_m']:.3f} m 下：∇ = {d['displacement_volume_m3']:,.1f} m³（Cb = {d['cb']:.4f}），"
            f"KM = {d['kb_m']:.3f} + {d['bmt_m']:.3f} = {d['km_m']:.3f} m；"
            f"TPC = {d['tpc_t_per_cm']:.2f} t/cm；LCB = {d['lcb_pct_lpp']:+.4f}%Lpp"
        ),
        inputs={
            "draft_m": d["draft_m"],
            "volume_m3": d["displacement_volume_m3"],
            "waterplane_area_m2": d["waterplane_area_m2"],
            "kb_m": d["kb_m"],
            "bmt_m": d["bmt_m"],
            "bml_m": d["bml_m"],
        },
        result={
            "km_m": d["km_m"],
            "tpc_t_per_cm": d["tpc_t_per_cm"],
            "mtc_tm_per_cm": d["mtc_tm_per_cm"],
            "cb": d["cb"],
            "cw": d["cw"],
            "unit": "m / t·cm^-1",
        },
        guard_status={"in_range": True, "status": "PASS", "band": "within tabulated hull offsets span"},
        teaching_note=(
            "KM = KB + BMT 只由船体水下几何形状决定，与船上装了多少货、货物放高放低无关；"
            "稳性高低还要再减去重心高 KG 才得到初稳性高 GM。"
        ),
    ))


def _trace_stability(s: dict[str, Any], out: list[AuditTraceStep]) -> None:
    crit = s.get("stability_criteria")
    gz = s.get("gz_curve")
    if not crit or not gz:
        out.append(AuditTraceStep(
            step_id="stability.intact_is_code",
            section="4. 完整稳性与气象衡准",
            title="初稳性高 GM0 与 IMO 2008 IS Code 大倾角稳性",
            algorithm_id="imo_is_code_2008_part_a_2_2",
            whitelist_ref="AGENTS.md §5 — Ship Theory Vol.1 §4-3 Eq.(4-19), Ch.5 Eq.(5-1); IMO MSC.267(85) §2.2",
            formula_latex=r"GM_0 = KB + BM_T - KG - \delta GM_{fs}, \quad l(\phi) = l_s(\phi) - KG\sin\phi",
            substitution="未运行：任务书未声明重心高 requirements.kg_m。",
            inputs={},
            result={"value": None, "unit": "m"},
            guard_status={"in_range": False, "status": "SKIPPED", "band": "requires requirements.kg_m"},
            teaching_note="大倾角稳性与初稳性高都离不开重心垂向位置 KG。",
        ))
        return

    hydro_design = (s.get("hydrostatics") or [{}])[-1]
    km_val = hydro_design.get("km_m")
    kg = float(crit["kg_m"])
    fsc = float(crit.get("free_surface_correction_m") or 0.0)
    gm0 = float(crit["gm0_m"])
    gm_raw = km_val - kg if km_val is not None else gm0 + fsc
    crit_txt = "；".join(
        f"{c['criterion_id']}: {c['actual']:.4f} vs >= {c['required']:.3f} {c['unit']} "
        f"({'PASS' if c['passed'] else 'FAIL'})"
        for c in crit["criteria"]
    )
    all_ok = bool(crit["all_passed"])
    vanish = gz.get("angle_vanishing_deg")
    vanish_txt = f"{vanish:.1f}°" if vanish is not None else "> 80°"
    out.append(AuditTraceStep(
        step_id="stability.intact_is_code",
        section="4. 完整稳性与气象衡准",
        title="初稳性高 GM0、等排水量 GZ 曲线与 IMO 2008 IS Code §2.2",
        algorithm_id="imo_is_code_2008_part_a_2_2",
        whitelist_ref=(
            "AGENTS.md §5 — Ship Theory Vol.1 §4-3 Eq.(4-19), §4-7 Eqs.(4-35)-(4-38), "
            "Ch.5 Eq.(5-1)/§5-2; IMO Res. MSC.267(85) Part A §2.2"
        ),
        formula_latex=(
            r"GM_0 = KM - KG - \delta GM_{fs}, \quad "
            r"GZ(\phi) = (y_{B\phi}\cos\phi + z_{B\phi}\sin\phi) - KG\sin\phi"
        ),
        substitution=(
            f"GM0 = ({_fmt(km_val, 3)} - {kg:.2f}) - {fsc:.3f} = {gm0:.3f} m"
            f"（未修正 {gm_raw:.3f} m）；max GZ = {gz['gz_max_m']:.3f} m @ {gz['angle_max_deg']:.1f}°，"
            f"稳性消失角 {vanish_txt}；衡准：{crit_txt}"
        ),
        inputs={
            "km_m": km_val,
            "kg_m": kg,
            "free_surface_correction_m": fsc,
            "displacement_t": gz["displacement_t"],
        },
        result={
            "gm0_m": gm0,
            "gz_max_m": gz["gz_max_m"],
            "angle_max_deg": gz["angle_max_deg"],
            "angle_vanishing_deg": vanish,
            "all_passed": all_ok,
            "unit": "m / deg",
        },
        guard_status={
            "in_range": all_ok,
            "status": "PASS" if all_ok else "FAIL",
            "band": "IS Code Part A §2.2 (area, GZ_30, angle_max, GM0 >= 0.15 m)",
        },
        teaching_note=(
            "横倾时水下排水体积保持不变、水线不断绕船侧摆动；GZ 曲线下的面积代表风浪翻船前"
            "船舶能吸收的横倾功（动稳性臂），所以既看最大复原力臂高度，也看曲线包络面积。"
        ),
    ))

    w = s.get("weather_criterion")
    if w:
        w_ok = bool(w["all_passed"])
        out.append(AuditTraceStep(
            step_id="stability.weather_criterion",
            section="4. 完整稳性与气象衡准",
            title="恶劣风浪衡准（IMO 2008 IS Code §2.3）",
            algorithm_id="imo_is_code_2008_part_a_2_3",
            whitelist_ref="AGENTS.md §5 — IMO Res. MSC.267(85) Part A §2.3 & Res. A.562(14)",
            formula_latex=(
                r"l_{w1} = \frac{P \cdot A \cdot Z}{1000\,g\,\Delta}, \quad "
                r"l_{w2} = 1.5\,l_{w1}, \quad b \ge a"
            ),
            substitution=(
                f"lw1 = {w['lw1_m'] * 1000:.1f} mm，lw2 = {w['lw2_m'] * 1000:.1f} mm；"
                f"T = {w['roll_period_s']:.2f} s，φ1 = {w['phi1_deg']:.2f}°，φ0 = {w['phi0_deg']:.3f}°；"
                f"能量面积 b = {w['area_b_mrad']:.4f} vs a = {w['area_a_mrad']:.4f} m·rad"
            ),
            inputs={
                "windage_area_m2": w["windage_area_m2"],
                "windage_lever_z_m": w["windage_lever_z_m"],
                "wind_pressure_pa": w["wind_pressure_pa"],
            },
            result={
                "lw1_m": w["lw1_m"],
                "lw2_m": w["lw2_m"],
                "area_a_mrad": w["area_a_mrad"],
                "area_b_mrad": w["area_b_mrad"],
                "all_passed": w_ok,
                "unit": "m·rad",
            },
            guard_status={
                "in_range": w_ok,
                "status": "PASS" if w_ok else "FAIL",
                "band": "b >= a and phi0 <= min(16 deg, 0.8 * deck_edge_angle)",
            },
            teaching_note=(
                "气象衡准检验船舶先受定常横风偏斜、向迎风侧横摇 φ1° 后突遇 1.5 倍阵风时，"
                "下风侧剩余复原能量 b 是否足以抵消阵风冲击功 a。"
            ),
        ))


def _trace_propulsion(s: dict[str, Any], out: list[AuditTraceStep]) -> None:
    prop = s.get("propeller_design")
    if prop is None:
        out.append(AuditTraceStep(
            step_id="propulsion.propeller",
            section="5. 快速性与螺旋桨初步设计",
            title="阻力与 B 系列螺旋桨机桨匹配",
            algorithm_id="unrequested",
            whitelist_ref="AGENTS.md §5 — Ship Theory Vol.1 §7-1 / Vol.2 §5, §8-2",
            formula_latex=r"P_D = \frac{P_E}{\eta_o\,\eta_H\,\eta_R}, \quad \eta_H = \frac{1-t}{1-w}",
            substitution="未请求：任务书未包含 propeller 块。",
            inputs={},
            result={"value": None, "unit": "kW"},
            guard_status={"in_range": False, "status": "SKIPPED", "band": "optional propeller block"},
            teaching_note="添加转速、叶数、盘面比后可自动走通有效功率、敞水效率与空泡校核。",
        ))
        return
    if prop.get("skipped"):
        out.append(AuditTraceStep(
            step_id="propulsion.propeller",
            section="5. 快速性与螺旋桨初步设计",
            title="阻力与 B 系列螺旋桨机桨匹配",
            algorithm_id=str(prop.get("stage") or "resistance_propulsion"),
            whitelist_ref="AGENTS.md §5 & §6 Applicability guards",
            formula_latex=r"P_D = \frac{P_E}{\eta_o\,\eta_H\,\eta_R}",
            substitution=f"守卫拒绝（{prop.get('stage')}）：{' '.join(str(prop.get('reason', '')).split())}",
            inputs={"lpp_m": s.get("lpp_m"), "displacement_t": s.get("displacement_t")},
            result={"value": None, "unit": "kW"},
            guard_status={"in_range": False, "status": "SKIPPED", "band": "applicability guard triggered"},
            teaching_note="落出回归模型速度或肥瘦比适用带时主动拒算，避免误把外推误差带入主机选型。",
        ))
        return

    res = prop.get("resistance") or {}
    method = res.get("method", "ayre")
    res_latex = (
        r"P_E = \frac{\Delta^{2/3}\,V^3}{C_0} \cdot K, \quad P_D = \frac{P_E}{\eta_o\,\eta_H\,\eta_R}"
        if method == "ayre"
        else r"R_{\text{total}} = R_F(1+k_1) + R_{APP} + R_W + R_B + R_{TR} + R_A, \quad P_D = \frac{R_{\text{total}} V}{\eta_o\,\eta_H\,\eta_R}"
    )
    out.append(AuditTraceStep(
        step_id="propulsion.power_and_propeller",
        section="5. 快速性与螺旋桨初步设计",
        title=f"有效功率（{method}）与 Wageningen B 系列最佳螺旋桨",
        algorithm_id=f"{method}_b_series_propeller",
        whitelist_ref=(
            f"AGENTS.md §5 — {res.get('citation', 'resistance whitelist')}; "
            "Ship Theory Vol.2 §5-2/5-3 Eqs.(5-38)-(5-52) & §8-2; "
            "Bernitsas et al. (1981) Michigan Report No.237"
        ),
        formula_latex=res_latex,
        substitution=(
            f"Vs = {prop['service_speed_kn']} kn 下：光体有效功率 PE = {res.get('pe_bare_kw')} kW；"
            f"{prop['series']}（Z={prop['blades_z']}, D={prop['diameter_m']} m, P/D={prop['pitch_ratio']}）"
            f"在 w={prop['wake_fraction']}, t={prop['thrust_deduction']}, ηo={prop['eta_open_water']} 下："
            f"PD = {prop['delivered_power_kw']:,.1f} kW，轴功率 PS = {prop['shaft_power_kw']:,.1f} kW"
        ),
        inputs={
            "service_speed_kn": prop["service_speed_kn"],
            "rpm": prop["rpm"],
            "blades_z": prop["blades_z"],
            "pe_bare_kw": res.get("pe_bare_kw"),
            "wake_fraction": prop["wake_fraction"],
            "thrust_deduction": prop["thrust_deduction"],
        },
        result={
            "diameter_m": prop["diameter_m"],
            "pitch_ratio": prop["pitch_ratio"],
            "eta_open_water": prop["eta_open_water"],
            "eta_hull": prop["eta_hull"],
            "delivered_power_kw": prop["delivered_power_kw"],
            "shaft_power_kw": prop["shaft_power_kw"],
            "unit": "m / kW",
        },
        guard_status={"in_range": True, "status": "PASS", "band": res.get("applicability", "in-band")},
        teaching_note=(
            "船舶前进时船尾伴流让螺旋桨迎流变慢（伴流分数 w），螺旋桨抽吸也会增加船体阻力（推力减额 t）；"
            "因此推进功率要依次经过船身效率 ηH、桨敞水效率 ηo 与相对旋转效率 ηR 的换算。"
        ),
    ))

    cav = prop.get("cavitation")
    unchk = prop.get("cavitation_unchecked")
    if cav is not None:
        cav_ok = bool(cav["ok"])
        out.append(AuditTraceStep(
            step_id="propulsion.burrill_cavitation",
            section="5. 快速性与螺旋桨初步设计",
            title="Burrill 空泡包线校核（0.7R 剖面）",
            algorithm_id="ship_theory_burrill_eq_6_14_6_16",
            whitelist_ref="AGENTS.md §5 — Ship Theory Vol.2 §6-5 Eqs.(6-14)-(6-16), Tables 6-2/8-29",
            formula_latex=(
                r"\sigma_{0.7R} = \frac{p_0 - p_v}{\frac{1}{2}\rho V_{0.7R}^2}, \quad "
                r"\tau_c = \frac{T}{A_P \cdot \frac{1}{2}\rho V_{0.7R}^2}"
            ),
            substitution=(
                f"σ0.7R = {cav['sigma_0_7r']} -> τc 上限 {cav['tau_c_limit']}；"
                f"所需最小盘面比 AE/A0 = {cav['aeao_required']} vs 可用 {cav['aeao_available']}（{cav['verdict']}）"
            ),
            inputs={"sigma_0_7r": cav["sigma_0_7r"], "aeao_available": cav["aeao_available"]},
            result={"aeao_required": cav["aeao_required"], "tau_c_limit": cav["tau_c_limit"], "ok": cav_ok, "unit": "-"},
            guard_status={
                "in_range": cav_ok,
                "status": "PASS" if cav_ok else "FAIL",
                "band": "aeao_available >= aeao_required within verified Burrill band",
            },
            teaching_note="空泡数 σ0.7R 反映桨叶 0.7R 半径处的局部静压裕量；盘面比不足会在桨叶背面产生空泡剥蚀与噪声。",
        ))
    elif unchk is not None:
        band = unchk.get("band") or [None, None]
        out.append(AuditTraceStep(
            step_id="propulsion.burrill_cavitation",
            section="5. 快速性与螺旋桨初步设计",
            title="Burrill 空泡包线校核（未校核状态）",
            algorithm_id="ship_theory_burrill_eq_6_14_6_16",
            whitelist_ref="AGENTS.md §5 — Ship Theory Vol.2 §6-5 Eqs.(6-14)-(6-16)",
            formula_latex=r"\sigma_{0.7R} = \frac{p_0 - p_v}{\frac{1}{2}\rho V_{0.7R}^2}",
            substitution=(
                f"σ0.7R = {unchk.get('sigma_0_7r')} 落在已页核包线 "
                f"[{band[0]}, {band[1]}] 外（{unchk.get('side')} side），按未校核处理。"
            ),
            inputs={"sigma_0_7r": unchk.get("sigma_0_7r")},
            result={"value": None, "unit": "-"},
            guard_status={"in_range": False, "status": "UNCHECKED", "band": f"[{band[0]}, {band[1]}]"},
            teaching_note="空泡极限包线在已核样本带外时严禁当作通过，尤其偏低侧代表更高的空泡风险。",
        ))


def _trace_energy(s: dict[str, Any], out: list[AuditTraceStep]) -> None:
    """IMO energy-efficiency traces (EEDI / EEXI / CII, 2026-12-05)."""
    en = s.get("energy")
    section = "7. 能效（IMO EEDI / EEXI / CII）"
    if en is not None and en.get("skipped"):
        out.append(AuditTraceStep(
            step_id="energy.imo_indices",
            section=section,
            title="IMO EEDI / EEXI / CII（声明式跳过）",
            algorithm_id="applicable_guard",
            whitelist_ref="AGENTS.md §5 — MARPOL Annex VI 船型类别；§6 guards",
            formula_latex=(
                r"\mathrm{index} = \frac{(\prod f_j)\,P_{ME}\,C_{FME}\,SFC_{ME}"
                r" + P_{AE}\,C_{FAE}\,SFC_{AE}}"
                r"{f_i\,f_c\,f_l\,Capacity\,f_w\,V_{ref}\,f_m}"),
            substitution=" ".join(str(en.get("reason")).split()),
            inputs={},
            result={"value": None, "unit": "-"},
            guard_status={"in_range": False, "status": "SKIPPED",
                          "band": "ship type outside MARPOL Annex VI"},
            teaching_note=(
                "能效规范只覆盖 MARPOL 附则六的船型类别；类别之外的船"
                "（拖船、驳船、工作船等）没有 required 值，工具如实跳过。"),
        ))
        return
    if en is None:
        out.append(AuditTraceStep(
            step_id="energy.imo_indices",
            section=section,
            title="IMO EEDI / EEXI / CII",
            algorithm_id="unrequested",
            whitelist_ref=(
                "AGENTS.md §5 — MEPC.364(79) / MEPC.350(78) / "
                "MEPC.352(78) / MEPC.353(78) / MEPC.354(78) / "
                "MEPC.338(76); MARPOL Annex VI Reg 24/25/28"),
            formula_latex=(
                r"\mathrm{EEDI} = \frac{(\prod f_j)\,P_{ME}\,C_{FME}\,SFC_{ME}"
                r" + P_{AE}\,C_{FAE}\,SFC_{AE}}"
                r"{f_i\,f_c\,f_l\,Capacity\,f_w\,V_{ref}\,f_m}"),
            substitution="未请求：任务书未包含 energy 块。",
            inputs={},
            result={"value": None, "unit": "g/(t·nm)"},
            guard_status={"in_range": False, "status": "SKIPPED",
                          "band": "optional energy block"},
            teaching_note=(
                "能效指数把'烧多少油、跑多远、装多少货'合成一个强度指标；"
                "给出主机 MCR、SFC、燃料与年度航程后自动计算 EEDI/EEXI 对"
                "规范限值的余量，以及营运碳强度 CII 的 A-E 评级。"),
        ))
        return

    common_prefix = (
        "AGENTS.md §5 — MEPC.364(79) §2.1 / MEPC.350(78) §2.1; "
        "MARPOL Annex VI Reg 24 (X) / Reg 25 (Y)")
    formula = (
        r"\mathrm{index} = \frac{(\prod f_j)\,P_{ME}\,C_{FME}\,SFC_{ME}"
        r" + P_{AE}\,C_{FAE}\,SFC_{AE}}"
        r"{f_i\,f_c\,f_l\,Capacity\,f_w\,V_{ref}\,f_m}")
    for key, name in (("eedi", "EEDI"), ("eexi", "EEXI")):
        block = en.get(key) or {}
        if block.get("skipped"):
            out.append(AuditTraceStep(
                step_id=f"energy.{key}",
                section=section,
                title=f"{name} 声明式拒绝",
                algorithm_id="applicable_guard",
                whitelist_ref=common_prefix + " & §6 guards",
                formula_latex=formula,
                substitution=" ".join(str(block.get("reason")).split()),
                inputs={"capacity_t": en.get("capacity_t"),
                        "v_ref_kn": en.get("v_ref_kn")},
                result={"value": None, "unit": "g/(t·nm)"},
                guard_status={"in_range": False, "status": "SKIPPED",
                              "band": "declared refusal"},
                teaching_note=(
                    "出适用带或规范未覆盖时，工具给拒绝理由而不是编造一个"
                    "看似合理的指数。"),
            ))
            continue
        out.append(AuditTraceStep(
            step_id=f"energy.{key}",
            section=section,
            title=f"{name}：attained vs required（{block.get('label')}）",
            algorithm_id=f"imo_{key}_mePC",
            whitelist_ref=common_prefix,
            formula_latex=formula,
            substitution=(
                f"P_ME = {block['declarations']['p_me_kw']:,.1f} kW"
                f"（{block['declarations']['p_me_rule']}）；"
                f"C_F = {block['declarations']['c_f']:.3f}；"
                f"attained = {block['attained_g_per_t_nm']:.3f} vs "
                f"required = {block['required_g_per_t_nm']:.3f} g/(t·nm)"
                f"（削减率 {block['reduction_percent']:.0f}%，"
                f"参考线 {block['reference_line_g_per_t_nm']:.3f}）"),
            inputs={
                "capacity_t": en.get("capacity_t"),
                "v_ref_kn": en.get("v_ref_kn"),
                "fuel": block["declarations"].get("fuel_key"),
            },
            result={
                "attained_g_per_t_nm": block["attained_g_per_t_nm"],
                "required_g_per_t_nm": block["required_g_per_t_nm"],
                "compliant": block.get("compliant"),
                "unit": "g/(t·nm)",
            },
            guard_status={
                "in_range": bool(block.get("compliant")),
                "status": "PASS" if block.get("compliant") else "FAIL",
                "band": f"attained <= required (reduction {block['reduction_percent']:.0f}%)",
            },
            teaching_note=(
                "EEDI 是新船的设计能效，EEXI 是现役船的能效门槛；两者用同一"
                "套公式骨架，差别在规范要求的削减率与功率取值规则。"),
        ))

    cii_block = en.get("cii")
    if cii_block and not cii_block.get("skipped"):
        out.append(AuditTraceStep(
            step_id="energy.cii",
            section=section,
            title=f"CII 营运碳强度与评级（{cii_block['year']} 年）",
            algorithm_id="imo_cii_g1_g4",
            whitelist_ref=(
                "AGENTS.md §5 — MEPC.352(78) G1 §4 / MEPC.353(78) G2 / "
                "MEPC.354(78) G4 / MEPC.338(76) G3; MARPOL Annex VI Reg 28"),
            formula_latex=(
                r"\mathrm{attained\ CII} = \frac{M}{W},\quad M = FC \cdot C_F,"
                r"\quad W = Capacity \cdot D_t"),
            substitution=(
                f"M = {cii_block['terms']['co2_g']:.4g} g CO2；"
                f"W = {cii_block['terms']['transport_work_t_nm']:.4g} t·nm；"
                f"attained = {cii_block['attained_g_per_dwt_nm']:.3f} vs "
                f"required = {cii_block['required_g_per_dwt_nm']:.3f}"
                f"（Z = {cii_block['z_percent']:.0f}%）→ 评级 "
                f"{cii_block['rating']}"),
            inputs={"year": cii_block["year"],
                    "fuel": cii_block["declarations"].get("fuel_key")},
            result={
                "attained_g_per_dwt_nm": cii_block["attained_g_per_dwt_nm"],
                "required_g_per_dwt_nm": cii_block["required_g_per_dwt_nm"],
                "rating": cii_block["rating"],
                "unit": "g/(dwt·nm)",
            },
            guard_status={
                "in_range": cii_block["year"] in (2023, 2024, 2025, 2026),
                "status": "RATED",
                "band": f"Z = {cii_block['z_percent']:.0f}% (2023-2026 set by the Organization)",
            },
            teaching_note=(
                "CII 算的是营运中每吨载重每海里排多少碳，评级 A-E 由规范"
                "分位边界给出；EEDI/EEXI 是设计值，与营运值是两本账。"),
        ))
    elif cii_block and cii_block.get("skipped"):
        out.append(AuditTraceStep(
            step_id="energy.cii",
            section=section,
            title="CII 营运碳强度（声明式拒绝）",
            algorithm_id="applicable_guard",
            whitelist_ref="AGENTS.md §5 — MEPC.352(78) G1 / MEPC.338(76) G3; §6 guards",
            formula_latex=r"\mathrm{attained\ CII} = \frac{M}{W}",
            substitution=" ".join(str(cii_block.get("reason")).split()),
            inputs={},
            result={"value": None, "unit": "g/(dwt·nm)"},
            guard_status={"in_range": False, "status": "SKIPPED",
                          "band": "declared refusal"},
            teaching_note="GT 口径船型或 2027 年以后的 Z 因子未定，工具拒绝而不是假设。",
        ))


def _trace_seakeeping(s: dict[str, Any], out: list[AuditTraceStep]) -> None:
    sk = s.get("seakeeping")
    if not sk:
        return
    res_bad = [c for c in (sk.get("resonance_checks") or ()) if c.get("in_resonance_band")]
    status = "WARN" if res_bad else "PASS"
    out.append(AuditTraceStep(
        step_id="seakeeping.natural_periods",
        section="6. 耐波性固有周期与谐摇校核",
        title="横摇/纵摇/垂荡固有周期与谐摇区判定",
        algorithm_id="ship_theory_vol2_part4_stage1",
        whitelist_ref=(
            "AGENTS.md §5 — Ship Theory Vol.2 Part 4: Eqs.(3-27)/(3-39)/(3-49)/(3-48) [roll], "
            "Eqs.(4-55)/(4-60) [pitch/heave], Eq.(3-3) [K], Eq.(3-29) [resonance]"
        ),
        formula_latex=(
            r"T_\phi = 0.58\sqrt{\frac{B^2 + 4 z_g^2}{GM}}, \quad "
            r"T_\theta \approx T_z = 2.8\sqrt{C_{vp} d}, \quad "
            r"\Lambda = \frac{T_{\text{ship}}}{T_{\text{wave}}}"
        ),
        substitution=(
            f"Tφ = {sk['roll_period_s']:.2f} s（简式 {sk['roll_period_simple_s']:.2f} s），"
            f"Tθ = {sk['pitch_period_s']:.2f} s，Tz = {sk['heave_period_s']:.2f} s；"
            f"有效波倾系数 K = {sk['effective_wave_slope_k']:.3f}，谐摇放大 1/(2μ) = {sk['roll_amplification_resonant']:.1f}"
        ),
        inputs={"roll_mu": sk["roll_mu"]},
        result={
            "roll_period_s": sk["roll_period_s"],
            "pitch_period_s": sk["pitch_period_s"],
            "heave_period_s": sk["heave_period_s"],
            "resonance_hits": len(res_bad),
            "unit": "s",
        },
        guard_status={
            "in_range": len(res_bad) == 0,
            "status": status,
            "band": "avoid 0.7 < Lambda < 1.3 resonance band",
        },
        teaching_note=(
            "当船舶固有周期接近海浪遇波周期（调谐因数 Λ 在 0.7–1.3 之间）时会发生谐摇放大；"
            "此节按规范不计自由液面修正的 GM 计算横摇周期。"
        ),
    ))

    loss = sk.get("speed_loss")
    if isinstance(loss, dict) and not loss.get("skipped"):
        out.append(AuditTraceStep(
            step_id="seakeeping.kwon_speed_loss",
            section="6. 耐波性固有周期与谐摇校核",
            title="Kwon 规则波浪失速估算",
            algorithm_id="kwon_1981_cheng_2025",
            whitelist_ref="AGENTS.md §5 — Cheng et al. (2025) JMSE 13(1):42 §2.2; Kwon (1981)",
            formula_latex=r"\frac{\Delta V}{V_1}\,(\%) = C_\mu \cdot \Delta R \cdot C_F",
            substitution=(
                f"蒲氏风级 BN {loss['beaufort']:.0f}（{loss['direction']}）下："
                f"ΔV/V1 = {loss['delta_v_percent']:.2f}%（V2/V1 = {loss['speed_ratio_v2_v1']}，"
                f"失速 {loss['speed_loss_kn']:.2f} kn）"
            ),
            inputs={"beaufort": loss["beaufort"], "direction": loss["direction"]},
            result={
                "delta_v_percent": loss["delta_v_percent"],
                "speed_ratio_v2_v1": loss["speed_ratio_v2_v1"],
                "speed_loss_kn": loss["speed_loss_kn"],
                "unit": "% / kn",
            },
            guard_status={"in_range": True, "status": "PASS", "band": "0.55 <= Cb <= 0.85, 0.05 <= Fr <= 0.30"},
            teaching_note="风浪会引发兴波增阻和航态下降；该失速百分比给出静水设计航速在特定海况下的折减量。",
        ))


def build_calcbook_from_summary(
    summary: dict[str, Any],
    *,
    mode: str = "teaching",
) -> CalcBook:
    """Assemble a :class:`CalcBook` from a ``run_taskbook`` summary dict.

    Args:
        summary: Summary mapping produced by :func:`openhull.chains.run_taskbook`.
        mode: ``"teaching"`` (includes plain-language physical notes) or
            ``"engineering"`` (compact formula/guard trace only).
    """
    require(
        mode in _VALID_MODES, "mode", mode, "one of: teaching, engineering",
        "calcbook only supports teaching (with plain explanations) or "
        "engineering (compact traceability).",
    )
    traces: list[AuditTraceStep] = []
    _trace_dimensions(summary, traces)
    _trace_freeboard(summary, traces)
    _trace_hydrostatics(summary, traces)
    _trace_stability(summary, traces)
    _trace_propulsion(summary, traces)
    _trace_seakeeping(summary, traces)
    _trace_energy(summary, traces)
    return CalcBook(
        taskbook_id=str(summary.get("taskbook_id") or "(unnamed)"),
        ship_type=str(summary.get("ship_type") or "bulk_carrier"),
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        tool_version=_pkg_version(),
        mode=mode,
        traces=tuple(traces),
        summary=dict(summary),
    )


def build_calcbook(
    taskbook_path: str | Path,
    *,
    mode: str = "teaching",
    hydro_step: float = 0.1,
) -> CalcBook:
    """Run ``taskbook_path`` through the design chain and build its CalcBook."""
    from .chains import run_taskbook

    summary = run_taskbook(str(taskbook_path), hydro_step=hydro_step)
    return build_calcbook_from_summary(summary, mode=mode)


# ---------------------------------------------------------------------------
# Renderers: Markdown / Offline HTML / LaTeX
# ---------------------------------------------------------------------------

def _grouped_sections(book: CalcBook) -> list[tuple[str, list[AuditTraceStep]]]:
    groups: dict[str, list[AuditTraceStep]] = {}
    for step in book.traces:
        groups.setdefault(step.section, []).append(step)
    return list(groups.items())


def render_calcbook_markdown(book: CalcBook) -> str:
    """Render a :class:`CalcBook` as Markdown with LaTeX equation blocks."""
    inc_teach = book.mode == "teaching"
    lines: list[str] = [
        f"# OpenHull 船舶初步设计计算书 — {book.taskbook_id}",
        "",
        f"- **船型**：`{book.ship_type}` ｜ **模式**：`{book.mode}`",
        f"- **生成时间**：{book.generated_at} ｜ **工具版本**：{book.tool_version}",
        "",
        "## 总览核对清单（§5 溯源与 §6 守卫）",
        "",
        "| 步骤 | 标题 | 算法标识 | 状态 | 白名单依据 |",
        "|---|---|---|---|---|",
    ]
    for step in book.traces:
        st = step.guard_status.get("status", "PASS")
        lines.append(
            f"| `{step.step_id}` | {step.title} | `{step.algorithm_id}` "
            f"| **{st}** | {step.whitelist_ref} |"
        )
    lines.append("")

    for section, steps in _grouped_sections(book):
        lines += [f"## {section}", ""]
        for step in steps:
            st = step.guard_status.get("status", "PASS")
            lines += [
                f"### {step.title}（`{step.step_id}` · **{st}**）",
                "",
                f"- **依据**：{step.whitelist_ref}",
                f"- **判据带宽**：`{step.guard_status.get('band', '')}`",
                "",
                "$$",
                step.formula_latex,
                "$$",
                "",
                f"- **数值代入**：{step.substitution}",
            ]
            if inc_teach and step.teaching_note:
                lines.append(f"- **原理说明**：{step.teaching_note}")
            lines.append("")

    hydro = book.summary.get("hydrostatics") or ()
    if hydro:
        lines += [
            "## 附表：静水力计算表",
            "",
            "| 吃水 T (m) | 排水量 Δ (t) | 水线面积 Aw (m²) | KB (m) | BMT (m) | KM (m) | Cb | TPC (t/cm) |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for r in hydro:
            lines.append(
                f"| {r['draft_m']:.3f} | {r['displacement_t']:,.1f} | {r['waterplane_area_m2']:,.1f} "
                f"| {r['kb_m']:.3f} | {r['bmt_m']:.3f} | {r['km_m']:.3f} "
                f"| {r['cb']:.4f} | {r['tpc_t_per_cm']:.2f} |"
            )
        lines.append("")
    return "\n".join(lines)


def render_calcbook_html(book: CalcBook) -> str:
    """Render a 100% offline, self-contained HTML calculation book (no CDN)."""
    inc_teach = book.mode == "teaching"
    esc = _html.escape

    summary_rows = "".join(
        f"<tr><td><code>{esc(st.step_id)}</code></td>"
        f"<td>{esc(st.title)}</td>"
        f"<td><span class='badge badge-{esc(str(st.guard_status.get('status', 'PASS')).lower())}'>"
        f"{esc(str(st.guard_status.get('status', 'PASS')))}</span></td>"
        f"<td>{esc(st.whitelist_ref)}</td></tr>"
        for st in book.traces
    )

    sections_html: list[str] = []
    for section, steps in _grouped_sections(book):
        cards: list[str] = []
        for st in steps:
            status = str(st.guard_status.get("status", "PASS"))
            teach_p = (
                f"<p class='teach'><strong>原理说明：</strong>{esc(st.teaching_note)}</p>"
                if (inc_teach and st.teaching_note)
                else ""
            )
            cards.append(
                "<article class='step'>"
                f"<div class='step-head'><h3>{esc(st.title)}</h3>"
                f"<span class='badge badge-{esc(status.lower())}'>{esc(status)}</span></div>"
                f"<p class='meta'><code>{esc(st.step_id)}</code> · {esc(st.whitelist_ref)}</p>"
                f"<div class='formula'>{esc(st.formula_latex)}</div>"
                f"<p class='sub'><strong>数值代入：</strong>{esc(st.substitution)}</p>"
                f"<p class='band'><strong>守卫带宽：</strong><code>{esc(str(st.guard_status.get('band', '')))}</code></p>"
                f"{teach_p}"
                "</article>"
            )
        sections_html.append(f"<section><h2>{esc(section)}</h2>{''.join(cards)}</section>")

    hydro = book.summary.get("hydrostatics") or ()
    hydro_html = ""
    if hydro:
        rows = "".join(
            f"<tr><td>{r['draft_m']:.3f}</td><td>{r['displacement_t']:,.1f}</td>"
            f"<td>{r['waterplane_area_m2']:,.1f}</td><td>{r['kb_m']:.3f}</td>"
            f"<td>{r['bmt_m']:.3f}</td><td>{r['km_m']:.3f}</td>"
            f"<td>{r['cb']:.4f}</td><td>{r['tpc_t_per_cm']:.2f}</td></tr>"
            for r in hydro
        )
        hydro_html = (
            "<section><h2>附表：静水力计算表</h2><table><thead><tr>"
            "<th>吃水 T (m)</th><th>排水量 Δ (t)</th><th>Aw (m²)</th>"
            "<th>KB (m)</th><th>BMT (m)</th><th>KM (m)</th>"
            "<th>Cb</th><th>TPC (t/cm)</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></section>"
        )

    return (
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
        f"<title>OpenHull 计算书 — {esc(book.taskbook_id)}</title>"
        "<style>"
        "body{font-family:-apple-system,'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;"
        "max-width:960px;margin:2rem auto;padding:0 1.25rem;color:#1f2328;background:#fafafa;line-height:1.6}"
        "header{border-bottom:2px solid #111;padding-bottom:.8rem;margin-bottom:1.5rem}"
        "h1{margin:0 0 .35rem;font-size:1.55rem}h2{border-left:4px solid #111;padding-left:.6rem;font-size:1.2rem;margin-top:1.8rem}"
        ".meta{color:#57606a;font-size:.88rem;margin:.2rem 0}"
        ".step{background:#fff;border:1px solid #d0d7de;border-radius:8px;padding:1rem 1.1rem;margin:.85rem 0}"
        ".step-head{display:flex;justify-content:space-between;align-items:center;gap:.75rem}"
        ".step-head h3{margin:0;font-size:1.05rem}"
        ".formula{font-family:Cambria,Georgia,'Times New Roman',monospace;background:#f4f6f8;"
        "border:1px solid #e1e4e8;border-radius:6px;padding:.65rem .85rem;margin:.6rem 0;overflow-x:auto}"
        ".sub,.band,.teach{margin:.35rem 0;font-size:.93rem}"
        ".teach{background:#f6f8fa;border-left:3px solid #57606a;padding:.45rem .7rem}"
        ".badge{font-size:.75rem;font-weight:600;padding:.15rem .5rem;border-radius:999px;border:1px solid #999}"
        ".badge-pass{background:#dafbe1;border-color:#1a7f37;color:#116329}"
        ".badge-fail{background:#ffebe9;border-color:#cf222e;color:#82071e}"
        ".badge-warn,.badge-unchecked{background:#fff8c5;border-color:#9a6700;color:#6e4600}"
        ".badge-skipped{background:#eaeef2;border-color:#6e7781;color:#24292f}"
        "table{width:100%;border-collapse:collapse;background:#fff;margin:.8rem 0;font-size:.88rem}"
        "th,td{border:1px solid #d0d7de;padding:.45rem .6rem;text-align:left}"
        "th{background:#f0f2f4}"
        "@media print{body{background:#fff;margin:0}.step{break-inside:avoid}}"
        "</style></head><body>"
        f"<header><h1>OpenHull 船舶初步设计计算书 — {esc(book.taskbook_id)}</h1>"
        f"<p class='meta'>船型：{esc(book.ship_type)} ｜ 模式：{esc(book.mode)} ｜ "
        f"生成：{esc(book.generated_at)} ｜ 工具：{esc(book.tool_version)}</p></header>"
        "<section><h2>总览核对清单</h2><table><thead>"
        "<tr><th>步骤</th><th>标题</th><th>状态</th><th>白名单依据</th></tr></thead>"
        f"<tbody>{summary_rows}</tbody></table></section>"
        f"{''.join(sections_html)}{hydro_html}"
        "</body></html>"
    )


def render_calcbook_latex(book: CalcBook) -> str:
    """Render a standalone compilable LaTeX calculation book."""
    inc_teach = book.mode == "teaching"
    lines: list[str] = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage[utf8]{inputenc}",
        r"\usepackage{amsmath,amssymb,booktabs}",
        r"\title{OpenHull Calculation Book --- " + _tex_escape(book.taskbook_id) + "}",
        r"\author{" + _tex_escape(book.tool_version) + "}",
        r"\date{" + _tex_escape(book.generated_at) + "}",
        r"\begin{document}",
        r"\maketitle",
        r"\noindent Ship type: \texttt{" + _tex_escape(book.ship_type) + r"} \quad Mode: \texttt{" + _tex_escape(book.mode) + r"}.",
        "",
    ]
    for section, steps in _grouped_sections(book):
        lines += [r"\section*{" + _tex_escape(section) + "}", ""]
        for st in steps:
            status = str(st.guard_status.get("status", "PASS"))
            lines += [
                r"\subsection*{" + _tex_escape(st.title) + r" [\textbf{" + _tex_escape(status) + "}]}",
                r"\noindent\textit{Source:} " + _tex_escape(st.whitelist_ref) + r"\\",
                r"\[" + st.formula_latex + r"\]",
                r"\noindent\textbf{Substitution:} " + _tex_escape(st.substitution) + r"\\",
                r"\noindent\textbf{Guard:} \texttt{" + _tex_escape(st.guard_status.get("band", "")) + r"}",
            ]
            if inc_teach and st.teaching_note:
                lines.append(r"\\\noindent\textbf{Note:} " + _tex_escape(st.teaching_note))
            lines.append("")

    hydro = book.summary.get("hydrostatics") or ()
    if hydro:
        lines += [
            r"\section*{Hydrostatics Table}",
            r"\begin{tabular}{rrrrrrrr}",
            r"\toprule",
            r"$T$ (m) & $\Delta$ (t) & $A_w$ ($\text{m}^2$) & $KB$ (m) & $BM_T$ (m) & $KM$ (m) & $C_b$ & $TPC$ \\",
            r"\midrule",
        ]
        for r in hydro:
            lines.append(
                f"{r['draft_m']:.3f} & {r['displacement_t']:.1f} & {r['waterplane_area_m2']:.1f} & "
                f"{r['kb_m']:.3f} & {r['bmt_m']:.3f} & {r['km_m']:.3f} & "
                f"{r['cb']:.4f} & {r['tpc_t_per_cm']:.2f} \\\\"
            )
        lines += [r"\bottomrule", r"\end{tabular}", ""]

    lines.append(r"\end{document}")
    return "\n".join(lines) + "\n"


def write_calcbook(
    book: CalcBook,
    path: str | Path,
    *,
    fmt: str = "auto",
) -> Path:
    """Write ``book`` to ``path`` in ``md``, ``html``, or ``tex`` format."""
    target = Path(path)
    chosen = target.suffix.lstrip(".").lower() if fmt == "auto" else fmt.lower()
    if chosen == "latex":
        chosen = "tex"
    require(
        chosen in _VALID_FORMATS, "format", fmt,
        "one of: md, html, tex (or auto from suffix)",
        "calcbook only exports Markdown (.md), offline HTML (.html), or LaTeX (.tex).",
    )
    renderers = {
        "md": render_calcbook_markdown,
        "html": render_calcbook_html,
        "tex": render_calcbook_latex,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(renderers[chosen](book), encoding="utf-8")
    return target
