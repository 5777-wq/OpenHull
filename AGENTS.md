# OpenHull — AGENTS.md (Project Constitution)

> Chinese version: [AGENTS_zh.md](AGENTS_zh.md). The English version is
> canonical; the two are kept in sync — report a discrepancy as an issue.

Binding technical conventions for humans and AI agents working on OpenHull.
Any code, test, or document that contradicts this file is wrong by definition.
All reports, questions, and reviews sent to the project owner must obey
§10 (naval-architecture perspective first, plain language, zero naked CS
jargon).

**Amendment rule:** every change to this file requires explicit owner
approval and is recorded in the internal work log. Version history is kept
in git once this file is committed.

---

## 1. Units

- Internal computation is strict SI: **metres, cubic metres, metric tonnes
  (t), kilowatts, seconds**. Speeds are computed in m/s.
- Task books and console/CSV output may accept or display **knots**;
  conversion happens only at input/output boundaries, never inside
  calculation modules.
- **Angles are in degrees everywhere**, including function interfaces.
  Convert to radians only at the trigonometric call site.
- Constants: seawater density ρ = 1.025 t/m³ (fresh water 1.000 unless a
  task book says otherwise), gravitational acceleration g = 9.81 m/s².
  Any other value must come from the task book.

## 2. Symbols

| Symbol | Meaning | Code identifier |
|---|---|---|
| L | length between perpendiculars (Lpp) | `lpp` |
| B | moulded beam | `beam` |
| D | moulded depth | `depth` |
| T | moulded draft (Chinese texts also use d) | `draft` |
| ∇ | displacement volume, m³ | `displacement_volume` |
| △ | displacement mass, t | `displacement` |
| DW | deadweight, t | `deadweight` |
| LW | lightweight, t | `lightweight` |
| Cb, Cm, Cw, Cp | block / midship / waterplane / prismatic coefficient | `cb`, `cm`, `cw`, `cp` |
| LCB, LCF | longitudinal centre of buoyancy / flotation, % Lpp, forward positive | `lcb`, `lcf` |
| KB, KM | centre / metacentre of transverse stability above keel | `kb`, `km` |
| BMT, BML | transverse / longitudinal metacentric radius | `bmt`, `bml` |
| GM | metacentric height (KG + GM = KM) | `gm` |
| TPC | tonnes per centimetre immersion, t/cm | `tpc` |
| MTC | moment to change trim one centimetre, t·m/cm | `mtc` |
| Fn | Froude number, V/√(g·L) | `fn` |

Module and variable names follow design-stage vocabulary (`main_dimensions`,
`hydrostatics`, `linesplan`, `resistance`, `propeller`, `stability`,
`drawing`) so that a naval architect can navigate without a glossary.

## 3. Validation benchmarks

- Validation ships: **JBC** (primary) and **Series 60 Cb = 0.80**
  (secondary / mother hull). Sources and anchors:
  `examples/data/DATA_SOURCES.md`.
- First design task book: `examples/taskbook_bulk_carrier.yaml`.
  Every quantity there carries a provenance tag — `[NMRI]` (official),
  `[DERIV]` (formula stated inline), or `[ASSUMED]` (owner-approved).
  `[DIGITIZED]` (added at task 3.3) marks a quantity read off a printed
  chart by programmatic digitisation with a declared tolerance; the
  source book's own worked-example readings bound the reading error.
- **No test asserts a number without a published source or an owner-approved
  anchor.** Estimated values are never used as validation targets.

## 4. Acceptance tolerances

Central table; per-task acceptance criteria defer to it.

| Quantity | Benchmark | Tolerance |
|---|---|---|
| Displacement volume at design draft | JBC | ±1 % |
| Block coefficient at design draft | JBC | ±0.005 |
| KM = KB + BMT | JBC design draft | ±2 % |
| TPC | JBC design draft | ±3 % |
| GM | JBC full load | ±5 % or 0.05 m, whichever is larger |
| Bonjean section areas | published values if available | ±2 % |
| Effective power (Holtrop–Mennen) | JBC / Series 60 published curves | +10…15 % |
| Service speed reproduction | benchmark ship | ±0.5 kn |
| GZ curve maximum point | published curve | angle within ±5° |
| Freeboard check | benchmark ship actual freeboard | reproduce value, identical verdict |
| Weight–buoyancy iteration | convergence | Δdisplacement < 0.1 % between iterations |
| Main dimensions back-estimate | benchmark ship | L, B, D within ±5 %; Cb within ±0.02 |

Report each quantity separately; never merge tolerances or hide a miss
inside an aggregate.

## 5. Formula whitelist

A formula may be implemented **only if its source is listed here**. Each
implementation carries a citation comment (source + equation number or
page, verified against the physical/PDF source at implementation time —
no page numbers from memory).

**Main dimensions**
- Watson, D.G. & Gilfillan, A.W. (1977), "Some Methods of Estimating
  Merchant Ship Powers", Trans. RINA, vol. 119 — deadweight/displacement
  ratio method, Cb–Fn statistical relations.
- Schneekluth, H. & Bertram, V., *Ship Design for Efficiency and Economy*
  (2nd ed., Butterworth-Heinemann) — statistical ranges of principal
  dimension ratios for merchant ships.
- C0-peak sensitivity diagnostics (2026-09-25, product review round 6,
  owner-directed): **no new empirical source** — the peak-zone flag and
  the local-slope figure are computed from the ALREADY-WHITELISTED
  digitised C0 family (figure 7-3 above) itself: the family's own peak
  station (argmax over the digitised stations) and its local change per
  0.05 of V/sqrt(L).  The Admiralty coefficient
  Ac = Delta^(2/3)*V^3/PE is the same whitelisted quantities
  rearranged and is DISPLAYED as a diagnostic corridor only — it never
  enters any numeric result, correction or gate.  Diagnostics add text,
  never numbers.

- Draft-declaration back-solve hint (2026-09-24, owner-approved Plan 0
  of the R2 decision): **no new source** — Archimedes' relation
  ∇ = L·B·T·Cb (already listed through the chain-solve) rearranged at
  another draft with ∇, Cb and L/B held fixed, i.e. B/T ∝ T^-1.5.  The
  rule is printed with the number and the one-shot limit is declared.
- Converged variant, `draft_is_hard` (2026-09-25, owner-approved R2-A
  of the same decision): the declared design draft becomes the
  CONSTRAINT and B/T is the solved variable — bisection on B/T over the
  guard band, each trial a full Norman weight balance, converged when
  the balance draft meets the declared draft within 1 cm.  Same rule as
  the hint (L/B and Cb held), no new source.  Acceptance anchors the
  quantities the solver ACTUALLY determines (amended 2026-09-28,
  round-7 OH-09): the solved B/T vs the JBC actual 45/16.5 = 2.727
  (±5 %) and the draft residual (±1 cm) — NOT the solved L alone,
  whose deviation from the NMRI 280 m is dominated by the held
  L/B = 6.0 vs the JBC actual 6.222 (a declared rule calibre, −3.57 %
  by construction, which a ±5 % L test would pass even without the
  solver).  A draft the band cannot reach is refused
  with the endpoint numbers, never extrapolated.

**Weight estimation (lightweight) and weight-buoyancy balance**
- Xie Yunping, Chen Yue, Zhang Ruirui & Liu Kefeng, *Ship Design
  Principles* (National Defense Industry Press) — section 2.2.2:
  Eqs.(2-3)/(2-4) deadweight-ratio method; Eq.(2-5) bulk-carrier
  eta_DW regression (applicable DW 5,000–60,000 t only); Table 2-3
  component shares of lightweight; Table 2-4 bulk-carrier steel-weight
  exponents; Eqs.(2-13)/(2-22) cubic-modulus and exponent steel-weight
  forms; Eq.(2-42) outfit area modulus; section 2.2.2 worked example
  (35,000 t bulk carrier) used as the zero-circularity validation
  anchor.
- Lin Yan (ed.), *Ship Design Principles*, 4th ed. (Dalian University
  of Technology Press) — section 2.1.3: Eqs.(2-6)/(2-7) deadweight-ratio
  method (cross-checked against Xie, identical), Eqs.(2-11)/(2-29)
  cubic-modulus steel/outfit weights, displacement margin 2–5 % of
  lightweight (large ships take the low end); section 4.3.3 Table 4-3
  eta_DW statistics (double-hull bulk carrier 0.78–0.86); section 4.3.4
  gravity-buoyancy balance and the Norman coefficient (delta-Delta =
  N * delta-DW).
- Zhang Jian & Zhang Jing (eds.), *Ship Structural Strength* (National
  Defense Industry Press, 2024) — section 3.2.2, Eq.(3-27) static
  balance convergence criterion |W − B|/W ≤ (0.1–0.5) %, lower bound
  adopted.

**Tonnage (ITC 1969)**
- Lin Yan (ed.), *Ship Design Principles*, 4th ed., section 3.5.1
  (book pp.67–69, formulas visually verified against the scan
  2026-12-09): Eqs.(3-30)/(3-31) GT = K1·V with K1 = 0.2 + 0.02·lg V
  (V = total moulded enclosed volume after the convention's
  exemptions); NT = K2·Vc·(4T/3D)^2 + K3·(N1 + N2/10) with
  K2 = 0.2 + 0.021·lg Vc and K3 = 1.25·(GT + 10000)/10000, subject to
  (4T/3D)^2 ≤ 1, K2·Vc·(4T/3D)^2 ≥ 0.25·GT and NT ≥ 0.3·GT;
  N1 + N2 < 13 zeroes both passenger counts.  The domestic-rule
  variant §3.5.2 is NOT implemented (a different statutory regime).

**Hydrostatics / stability geometry**
- Sheng Zhenbang & Liu Yingzhong, *Ship Theory*, vol. 1, 2nd ed.
  (Shanghai Jiao Tong University Press) — ch. 2: numerical integration
  (trapezoidal rule Eqs.(2-8)/(2-14); Simpson's first rule, n even;
  second rule, n a multiple of 3; integrand conventions y, y*x, y^3/3,
  y*x^2); ch. 3: even-keel buoyancy by the vertical method
  (∇ = ∫Aw dz, KB = ∫z·Aw dz/∇, Aw, centre of flotation xF, Cwp);
  section 4-2: Eqs.(4-7)/(4-8)/(4-9) transverse and longitudinal
  metacentric radii BMT = I_T/∇, BML = I_LF/∇, I_LF = I_L − Aw·xF²;
  section 4-4: Eqs.(4-15)/(4-16) MTC = Δ·GML/(100·L) ≈ Δ·BML/(100·L).
- Principles of Naval Architecture (SNAME), numerical-integration
  chapters — Simpson's-rule integration conventions.
- Simpson's 1st/2nd-rule integration implemented in-package (no
  black-box quadrature).

**Initial stability / floating attitude**
- Sheng Zhenbang & Liu Yingzhong, *Ship Theory*, vol. 1, 2nd ed. —
  section 4-3: Eqs.(4-10)/(4-11) initial-stability formula
  (M_R = Δ·GM·sinφ ≈ Δ·GM·φ); Eqs.(4-19)/(4-20) GM = KB + BM − KG,
  GM_L = KB + BM_L − KG; section 4-7: Eqs.(4-35)–(4-38) free-surface
  corrections GM_1 = GM − Σw1·i_x/Δ (and Eq. 4-37 with i_y).
- Zhang Jian & Zhang Jing (eds.), *Ship Structural Strength* (2024) —
  also supplies the floating-attitude iteration of section 3.2.2:
  Eqs.(3-25)/(3-26) successive approximation of the fore/aft drafts,
  with the Eq.(3-27) balance criteria on both |W − B|/W and
  |xg − xb|/L.

**Subdivision, floodable length and the inclining experiment**
- Sheng Zhenbang & Liu Yingzhong, *Ship Theory*, vol. 1, 2nd ed. —
  section 4-11 (book pp.80–82, formulas visually verified against the
  scan, 2026-12-09): Eq.(4-49) GM = p·l/(Δ·tanφ); Eq.(4-50)
  zG = (zB + BM) − GM; Eq.(4-51) xG = xB + (zG − zB)·tanθ; and the
  least-squares GM = (1/Δ)·Σ M_i·tanφ_i / Σ tan²φ_i.
- Sheng Zhenbang & Liu Yingzhong, *Ship Theory*, vol. 1, 2nd ed. —
  sections 6-4/6-5 (book pp.133–137, margin line and Eq.(6-2) visually
  verified against the scan, 2026-12-09): the margin line (bulkhead
  deck edge minus 76 mm); Eq.(6-2) v_i = ∇1 − ∇, x_i = (M1 − M)/v_i;
  the tangent limit-damage waterlines; permissible length = l·F.
  F itself is a statutory input (the book only gives the
  one/two/three-compartment ranges), so the module accepts it and
  never derives it.
- Owner approval: "还缺什么功能没做一起补齐" (2026-12-09) → this
  statutory-breadth batch: ITC 1969 tonnage, floodable length, and the
  inclining experiment.

**Large-angle stability (static stability curve)**
- Sheng Zhenbang & Liu Yingzhong, *Ship Theory*, vol. 1, 2nd ed. —
  chapter 5: Eq.(5-1) l = l_s − l_g = (y_Bφ·cosφ + z_Bφ·sinφ) − KG·sinφ
  (l_s the shape arm, l_g the weight arm); section 5-2 the
  equal-displacement (direct) method and its computer procedure —
  equal-volume heeled waterline per heel angle by iteration on the
  centreline crossing z_i (initial value = the even-keel draft) with
  the update z_i ← c·(z_i + dΔ/(w·A_Wφ)), c = 1, convergence
  |Δ − Δ_φ| ≤ ε with ε = 0.1 % of Δ, heel sequence 10°…80° (pages
  88–91 visually verified against the scanned original, 2026-09-20);
  section 3-5 Eq.(3-41) the Vlasov per-station integrals
  a = ∫y dz, b = ½∫y² dz, c = ∫zy dz — realized by direct polygon
  clipping of the tabulated sections (the book's own sanction of
  numerical integration, p. 46); section 5-5 Eqs.(5-15)/(5-16) the
  origin slope of the GZ curve equals GM (used as a test identity);
  section 5-6 dynamic stability T_R = Δ·∫l dφ; section 5-4 free-surface
  influence δl = M_H/Δ with the 50 %-fill rule (implemented in task 3.5
  for prismatic rectangular tanks).
- Hussain, Md Daluar & Amin, Osman Md (2021), "A Comprehensive Analysis
  of the Stability and Powering Performances of a Hard Sail-Assisted
  Bulk Carrier", Journal of Marine Science and Application, vol. 20,
  no. 3 — published JBC full-load GZ analysis (MAXSURF model of the
  plain hull, before sail installation; their Table 7): angle of
  maximum GZ 40.9° (acceptance anchor, tolerance ±5° per section 4)
  and maximum GZ 3.309 m (loose demonstration band only — the paper's
  KG is unpublished; OpenHull runs the NMRI KG 13.29 m).

**Lines plan**
- Lin Yan (ed.), *Ship Design Principles* (船舶设计原理), 4th ed.
  (Dalian University of Technology Press), chapter 5 lines design,
  "②勒根贝尔(Lackenby)法" pp. 211–212 — the Lackenby transform as
  transcribed in the textbook: Eq.(5-35) quadratic transform function
  dx = c(1−x)(x+d); Eq.(5-36) boundary conditions dx(l_pf) = dl_pf,
  ∫dx·dy = dCp; Eq.(5-37) explicit dx; Eqs.(5-40)–(5-43) moment arms
  h = B − C·dl/dCp with B, C and the second-moment arm K² = ∫x²y dx/Cp
  (plain dx integral — pinned by the parabolic closure check Cp = 2/3,
  x_bf = 3/8, K² = 1/5, B_f = 3/5); Eqs.(5-44)/(5-45) fore/aft split
  with parallel-body changes, (5-46)/(5-47) the dl = 0 case;
  Eqs.(5-31)–(5-34) buoyancy/moment balance. OCR of every formula
  visually verified against the scanned pages 211–212.
- Lackenby, H. (1950), "On the systematic geometrical variation of ship
  forms", Trans. INA, vol. 92 — original method (optional cross
  reference; not required for implementation).
- Todd, F.H. & Frick, C.A., DTMB Report 1712, "Series 60 — Methodical
  Experiments with Models of Single-Screw Merchant Ships" — offsets and
  form coefficients of the mother hull.
- Analytic fitted parent, JBC family (registry id `jbc_analytic`,
  declared 2026-10-04, owner-approved multi-parent task): **a declared
  CONSTRUCTION, not a book formula** — the plan-form taper
  y = (B/2)·g(x)^u(z) with u = 1 + k(1−ζ) over a circular-bilge
  half-breadth base (bilge radius back-solved from the Cm deficit:
  2r²(1 − π/4) section-area loss), the (p_a, p_f) taper parameters
  Simpson-fitted to the Cb and LCB targets, and an optional KM fit by
  bisection on k.  It carries no statistical regression: every target
  number it hits must be pinned by the task book or declared as a
  default in the run summary (`parent_hull.defaults_applied`).
  Acceptance anchors: the NMRI JBC values (Cb 0.8580, Cm 0.9981,
  LCB +2.5475 %Lpp, KM 18.59 m = KG 13.29 + GM 5.30).  Applicability:
  full forms, Cb ≈ 0.80–0.87 — beyond the digitised Series 60
  mother's family.

**Resistance**
- Ayre method as transcribed in Ship Theory vol. 1 (Sheng Zhenbang &
  Liu Yingzhong, 2nd ed.), section 7-1, pp. 291–296 — Eqs.(7-21)–(7-27)
  effective power of the standard form and its corrections; tables
  7-5 (standard Cbc and LCB), 7-6 (Kbc), 7-7(a)/(b) (Kxc), figure 7-3
  (C₀ chart, digitised for L/Δ^(1/3) = 4.88–6.41) and the worked
  example of table 7-8 (acceptance anchor).  Units trap pinned by the
  example: V/√L is knots over √feet, L/Δ^(1/3) and Fr are SI.
  Printed-source defect (declared 2026-09-30 read-through): table
  7-7(a) row V/√L = 0.60, column 1.2 prints Kxc = 1.0 where the
  plateau of the four rows above (0.50–0.58) and the row's own
  neighbours print 1.6 — suspected misprint in the book itself
  (re-verified against the rendered scan, book p.305, PDF p.318).
  Transcribed as printed per the charter; a transcription-fidelity
  pin in the tests freezes the printed cell.
  Owner approval: task 3.1 implementation plan (2026-09-21).
  Amendment-order note: implemented and whitelisted in the same
  session, whitelist commit immediately following — recorded here
  for transparency.
- ITTC 1957 model–ship correlation line — frictional resistance.
- Holtrop, J. & Mennen, G.G.J. (1982), "An Approximate Power Prediction
  Method", International Shipbuilding Progress, vol. 29 — residual
  resistance, appendage/air corrections, propulsion factors.
- **Holtrop–Mennen effective-power (resistance) method — transcription
  declared 2026-09-28, implemented same session (owner directed the
  backlog cleared per charter).**  Source archived and PAGE-VERIFIED:
  the 1982 paper (pp. 166–170, formulae read from rendered page
  images, all cross-checked against the paper's own §5 numerical
  example: S 7381.45 m², 1+k₁ 1.156, C_A 0.000352, i_E 12.08°,
  m₁ −2.1274, m₂ −0.17087, λ 0.6513, R_W 557.11 kN, R_T 1793.26 kN,
  P_E 23063 kW — reproduced to 4 digits WITH ZERO declared defects
  (every printed component, R_B 0.049 kN included, reproduces).  Transcribed formula
  inventory: R_total = R_F(1+k₁) + R_APP + R_W + R_B + R_TR + R_A;
  form factor 1+k₁ = c₁₃(0.93 + c₁₂(B/L_R)^0.92497 (0.95−C_p)^−0.521448
  (1−C_p+0.0225·lcb)^0.6906); L_R/L = 1−C_p+0.06C_p·lcb/(4C_p−1);
  c₁₂/c₁₃ piecewise; wetted area S (C_M/C_B/C_WP/B/T and bulb terms);
  R_W = c₁c₂c₅∇ρg·exp{m₁Fn^d + m₂cos(λFn⁻²)}, d = −0.9, with
  c₁/c₇/λ/m₁/c₁₆/m₂/c₁₅ piecewise as printed and i_E by regression
  (the paper's own replacement for the negative-i_E [1] equation);
  bulb R_B via P_B/F_ni, transom R_TR via c₆/F_nT, correlation
  C_A = 0.006(L+100)^−0.16 − 0.00205 + 0.003√(L/7.5)C_B⁴c₂(0.04−c₄).
  **Transcription-fidelity notes (implementation-verified)**: the
  form factor uses (1−Cp+0.0225·lcb) while the i_E regression uses
  (1−Cp−0.0225·lcb) — the sign GENUINELY DIFFERS between the two
  printed formulae (both verified against the example: 1+k₁ 1.156
  needs the plus, i_E 12.08° needs the minus); the paper computes Cp
  on a length between Lpp and LWL (example Cp 0.5833 while
  ∇/(L·B·T) = 0.5716), so the module ACCEPTS declared Cp/C_B and
  otherwise derives on LWL, stating the calibre in the output.
  **Conventions declared**: Holtrop's lcb is % of the WATERLINE length,
  datum ½L (NOT ½Lpp) — verified against the example (2.02 %Lpp aft of
  ½Lpp ↔ lcb −0.75 %L); the module converts from the task book's
  %-Lpp-forward declaration and states the conversion.  A_BT, A_T,
  S_APP, C_stern optional; undeclared ⇒ 0 / normal stern, an
  [ASSUMED] simplification stated in output.  **Applicability**: hulls
  resembling the average ship of the regression sample (the paper's
  own limitation); used here as a validation/cross-check method, not
  wired into the default chain.  **Registered, not implemented**:
  Holtrop (1984) "A Statistical Re-Analysis" (archived with the same
  PDF, pp. 1–4 of the reprint) — the 334-model update; its wake/thrust
  constants and Fn > 0.55 wave formula are transcribed in the archive
  for a future increment.  **Anchor status**: the paper's worked
  example is the acceptance anchor (published worked example = the
  charter's own anchor class); the JBC-band ±10–15 % row (planned-
  acceptance table) stays OPEN pending secured proceedings EFD tables
  — declared, not silently dropped.
- **Transition-craft / planing-hull resistance — Mercier–Savitsky
  regression (Stage 3 last item; transcription 2026-12-02,
  PAGE-VERIFIED against the rendered scan).**  Source: Sheng Zhenbang
  & Liu Yingzhong, *Ship Theory* vol. 1 (2nd ed.), section 9-2 §5
  "应用回归分析法估算过渡型快艇的阻力", book p. 341 (rendered page
  image read directly; every cell of Table 9-2 re-read at 4× zoom).
  The book's own framing: Mercier & Savitsky regressed 118 model
  resistance tests (UK NPL, Swedish SSPA, US series 62/63/64, Dutch
  round-bilge) to cover the TRANSITIONAL regime and the pre-planing
  part of planing hulls.
  - Eq.(9-5), the 14-term unit-displacement total resistance:
    R_t/Δ = A₁ + A₂X + A₄U + A₅W + A₆XZ + A₇XU + A₈XW + A₉ZU
    + A₁₀ZW + A₁₅W² + A₁₈XW² + A₁₉ZX² + A₂₄UW² + A₂₇WU²
    with X = ∇^(1/3)/L, Z = ∇/B³ (static load coefficient),
    U = √(2·i_e) (half-entry angle), W = A_t/A_m.
  - Table 9-2: all 14 coefficient rows × **eleven** Fr_∇ columns
    (1.0 … 2.0 in 0.1), transcribed verbatim.  Standard condition
    Δ = 45.45 t, water 15 °C — the printed A_i belong to it.
  - Eq.(9-6), correction off the standard condition:
    (R_t/Δ)_corr = (R_t/Δ)_std
    + [(C'_f + ΔC_f) − C_f,std]·½·(S/∇^(2/3))·Fr_∇².
  - Eq.(9-7): Re = Fr_∇·(L/∇^(1/3))·55.342×10⁶.
  - Eq.(9-8a) regression / Eq.(9-8b) Marwood–Silverleaf, wet area:
    S/∇^(2/3) = 2.262·√(L/∇^(1/3))·[1 + 0.046·B/T + 0.00287·(B/T)²];
    S/∇^(2/3) = (L/∇^(1/3))²·(1.7·(B/L)·(T/B) + (B/L)·C_b).
  - **Applicability, declared:** the source scopes this formula to
    过渡型快艇 (Fr_∇ ≈ 1.0–3.0) and the pre-planing portion; true
    planing (Fr_∇ > 3.0, §9-5) is described QUALITATIVELY only and
    prints NO resistance formula — that regime is OUT OF SCOPE here
    and must not be extrapolated into.
  - **RESOLVED 2026-12-03 — the textbook table is the defective one.**
    The primary source was obtained: **Mercier, J.A. & Savitsky, D.
    (1973), "Resistance of Transom-Stern Craft in the Pre-Planing
    Regime", Davidson Laboratory, Stevens Institute of Technology,
    Report SIT-DL-73-1667 (DTIC AD-764 958)** — standard condition
    Delta = 100 000 lb = 45.36 t, 15 C, 1947 ATTC / Schoenherr line.
    Comparing the 2nd-edition transcription against it cell by cell
    found **SEVEN literal misprints**, not three, and all of them are
    glyph-level (transposition, dropped leading zero, `0.` printed as
    `1.`, a `4` printed as `1`, a sign flip):

        A1  @ 1.0    0.0467  -> 0.06473   digits transposed
        A5  @ 1.0   -0.649   -> -0.06490  leading zero dropped (10x)
        A6  @ 1.8   -1.1781  -> -0.17813  "0." printed as "1."
        A7  @ 2.0    0.0165  -> 0.04645   "4" printed as "1"
        A15 @ 1.8    1.1493  -> 0.14928   "0." printed as "1."
        A19 @ 1.6   -1.1812  -> +1.18119  sign flipped
        A19 @ 1.9    0.7841  -> 0.88414   digit error

    Every remaining cell agrees to the last printed decimal (the book
    prints four, the report five).
  - **WHICH TABLE SHIPS, decided by measurement.**  Run through one
    NPL-shaped hull (L/B 5.41, M = L/nabla^(1/3) = 6.5):
    the textbook table gives a NEGATIVE R_t at Fr_∇ = 1.0, spikes at
    1.8, and its second difference across 1.0..2.0 peaks at 0.1033;
    the 1973 table gives all-positive, monotone values with a second
    difference peaking at **0.0036** (a factor ~29 smoother).  The
    module therefore RUNS the 1973 coefficients and records the seven
    textbook values in `_BOOK_MISPRINTS` for traceability only.
  - **INDEPENDENT REFEREE — figure 9-9, same abscissa both sides.**
    The same chapter's figure 9-9 (book p. 338, "NPL 系列的剩余阻力
    图谱", Marwood & Bailey round-bilge series, L/B = 5.41) was read
    by PIXEL: axis calibration by least squares over the detected
    gridlines (M(x) = 0.00505x + 2.568, checking x=777 -> 6.491 and
    x=878 -> 7.001; R(y) = -0.0009949y + 1.166), curve crossings by
    column scan just clear of each gridline.  The figure plots
    RESIDUAL resistance R_r/Δ in kN/t; the regression returns TOTAL,
    so the friction term is added back before comparing.  At M = 6.5
    the 1973 coefficients land within **-3.3 % .. +1.6 %** of the
    figure.  (A first attempt compared the two at DIFFERENT abscissae
    and saw +15..26 %; that was a reading error, corrected here.)
  - **EIGHTH printing defect — Eq.(9-7)'s constant.**  The page prints
    Re = Fr_∇·(L/∇^(1/3))·**55.342×10⁶**.  Physically Re = V·L/ν with
    V = Fr·√(g·∇^(1/3)) and L = M·∇^(1/3) gives the constant
    = ∇^(2/3)·√g/ν = **3.30×10⁷** for the standard condition at 15 °C —
    the printed value is high by √10.  Used AS PRINTED here (its effect
    is confined to the Eq.(9-6) friction-correction term, a few percent
    of the total) and flagged, not silently rescaled.
  - **Geometry guard, declared:** the 118-model basis sits around
    L/nabla^(1/3) 4.2..8.3, so the module REFUSES M outside 4..9 as
    well as Fr_∇ outside 1..2, and refuses a non-positive fitted
    resistance.
  - Owner approval: "先开吧" (2026-12-02) — the Stage 3 last item;
    whitelist amended before implementation.

**Freeboard**
- International Convention on Load Lines, 1966, as amended by the 1988
  Protocol and subsequent IMO resolutions — Type B tabular freeboard.
- Lin Yan, *Ship Design Principles*, 4th ed., section 3.4.2 — the
  ICLL computation as transcribed in a textbook: Eq.(3-15)
  F = F0 + f1 + ... + f5; Table 3-9 standard-ship basic freeboard
  (L = 24-365 m, types A/B; transcribed values visually verified
  against the scanned original, PDF part 1 page 71 / book page 60);
  Eqs.(3-16)-(3-20) the f1...f5 corrections with Tables 3-10/3-11/3-12.
  The domestic-rules variant (Xie Yunping section 2-9, Tables 2-7/2-8)
  is transcribed in the knowledge base but not implemented - its
  length range (20-230 m) does not reach the benchmark ships, and its
  Table 2-8 carries known OCR-suspect values pending visual check.

**Intact stability criteria**
- IMO Resolution MSC.267(85), International Code on Intact Stability,
  2008 (IS Code) — general stability criteria, Part A section 2.2
  (text verified verbatim against a public reproduction of the code,
  imorules.com, fetched 2026-09-21): 2.2.1 area under the GZ curve
  not less than 0.055 m·rad up to 30°, not less than 0.09 m·rad up to
  40° or the down-flooding angle if less, not less than 0.03 m·rad
  between 30° and 40° (or the down-flooding angle); 2.2.2 static lever
  at least 0.2 m at an heel of 30° or greater; 2.2.3 maximum GZ at an
  angle of at least 25°; 2.2.4 initial GM0 at least 0.15 m.
  Cross-checked against Xie Yunping *Ship Design Principles* (domestic
  rule: cargo ships GM >= 0.15 m) and the Ship Theory vol. 1 worked
  example table 4-5 (requirements column).
- IMO Resolution MSC.267(85), 2008 IS Code, Part A section 2.3
  (severe wind and rolling criterion) — implemented in task 3.5b.
  Text and coefficient tables verified verbatim against a public
  reproduction of the code (imorules.com, formula images read
  individually, 2026-09-21) and cross-checked table-by-table against
  IMO Resolution A.562(14) (official IMO CDN copy): l_w1 =
  P·A·Z/(1000·g·Δ) with P = 504 Pa (A.562: 0.0514 t/m², same value),
  l_w2 = 1.5·l_w1; roll angle phi_1 = 109·k·X1·X2·sqrt(r·s) degrees
  with r = 0.73 + 0.6·OG/d, OG = KG − d, k = 1.0 round bilge without
  keels / 0.7 sharp bilges / table of A_k·100/(Lwl·B), and the X1
  (B/d), X2 (Cb), s (rolling period) tables with linear interpolation;
  rolling period T = 2·C·B/sqrt(GM) with C = 0.373 + 0.023·(B/d) −
  0.043·(Lwl/100), GM free-surface corrected.  Areas per the
  normative figure (both reproductions agree): a = ∫(l_w1 − GZ)dθ
  from the roll-back angle θ1 = φ0 − phi_1 to the steady-wind
  equilibrium φ0 (GZ extended to negative heel by odd symmetry);
  b = ∫(GZ − l_w2)dθ from the rising intercept of l_w2 with the GZ
  curve to θ2 = min(down-flooding angle, 50°, falling intercept);
  criterion b ≥ a, plus φ0 ≤ 16° or 80 % of the deck-edge immersion
  angle.  Applicability (2.3.5): B/d < 3.5, (KG/d − 1) in −0.3…0.5,
  T < 20 s — outside it the module refuses (MSC.1/Circ.1200 model
  tests are the alternative).  Note: the imorules X1 table omits the
  B/d = 3.3 row; the A.562 original carries 3.3 → 0.84 and the
  implementation follows A.562.

**Damage stability (deterministic, Stage 3.5; amended 2026-12-01,
pages verified before implementation per the standing rule)**
- Sheng Zhenbang & Liu Yingzhong (eds.), *Ship Theory*, vol. 1, 2nd
  ed., ch. 6 (damage stability / unsinkability):
  - Table 6-1 volume permeabilities (book p.127, visually verified
    against the rendered scan, PDF p.140, 2026-12-01; the table cites
    China's statutory rules 《船舶与海上设施法定检验技术规则》):
    accommodation spaces 0.95; machinery spaces 0.85; cargo, coal or
    stores spaces 0.60; liquid-loading spaces 0 or 0.95 (whichever
    leads to the more severe consequence).
  - The deterministic damage criteria (book p.138, visually verified
    against the rendered scan, PDF p.151, 2026-12-01; the statutory
    rules' requirements for an international-voyage single-hull
    passenger ship, final stage, asymmetric flooding assumed
    counter-balanced): (1) initial GM by the LOST-BUOYANCY (fixed
    displacement) method >= 0.05 m; (2) one-compartment heel
    <= 7 deg, two-or-more-adjacent-compartments heel <= 12 deg;
    (3) the final damage waterline never above the margin line;
    (4) positive residual GZ >= 0.10 m with a minimum 15 deg range
    beyond the equilibrium angle; (5) area under the positive
    residual GZ curve from the equilibrium angle to the down-flooding
    or vanishing angle (lesser) >= 0.015 m-rad.  IMPLEMENTED in v1:
    (1), (2), (4), (5); (3) declared out - the checker reports the
    residual freeboard to the deck line instead of building the
    margin-line curve.  The 20 deg intermediate-stage heel limit
    (statutory, book p.140 area) applies to the un-balanced transient
    and is declared out with instantaneous flooding to the final
    equilibrium.  The passenger GM formula set (Eq. 6-3/6-4, book
    p.140, verified) needs the passenger counts N1/N2 and the
    effective damage freeboard F1 - passenger-specific, NOT
    implemented.  The probabilistic SOLAS 2009 s-factor method is
    explicitly out of scope (the Stage 3 plan declaration).
  - The damaged equilibrium is Eq.(3-2)/(3-4) IN FULL: the free-flood
    re-balance solves `y_B - y_G = (z_G - z_B) tan(phi)` on the
    EFFECTIVE buoyancy centre (book p.23-24; restated for damage as
    F3 in ch. 6-3, book p.133 per the OCR table of contents).  AMENDED
    2026-12-01: B2's first
    version balanced `y_B = TCG` alone, which on the flat barge put
    the "equilibrium" at atan(TCG/BM) = 7.04 deg while the module's
    own GZ curve crossed zero at 15.08 deg (a -0.170 m arm left
    unaccounted).  Consequence, now a declared property: the reported
    damage equilibrium IS the zero of its own residual GZ curve, and
    the residual arms are reported RESTORING-POSITIVE along the
    injury side (a port-heeled case's world-frame arm is negative at
    its restoring side; the reported arm multiplies by -1).
    The residual-range figure is flagged
    `range_truncated_at_grid_edge` when the curve is still positive
    at the last computed angle - a grid edge is not a down-flooding
    angle.

**Propulsion factors (wake, thrust deduction, rotative efficiency)**
- Ship Theory vol. 2 (Sheng Zhenbang & Liu Yingzhong), section 5-2/5-3
  (book pages 58-61) — the Holtrop correlation as transcribed:
  Eqs.(5-38)/(5-39) wake fraction with the auxiliary chain CV=(1+k)Cf+CA,
  CA, C2..C4, C8/C9, C11, Cp1 and the wetted-surface S formula;
  Eqs.(5-48)/(5-49) thrust deduction; Eqs.(5-50)/(5-51)/(5-52)
  relative rotative efficiency (5-50, eta_R = 1.0, the sanctioned
  no-data fallback, is the v1 default).  Every formula visually
  verified against the scanned original pages (2026-09-21).
  Transcription correction (2026-09-30 read-through): the
  wetted-surface S formula prints sqrt(Cm) (vol. 2, book p.59,
  re-verified against the rendered scan, PDF p.68) — the 2026-09-21
  pass missed the radical and the implementation carried a linear Cm
  until then; the code now follows the printed form, agreeing with
  the independent holtrop module (the 1982 paper's own worked
  example) and the paper.  The
  textbook transcription diverges from other published renderings of
  the Holtrop correlation (reciprocal instead of ratio form of two
  wake terms; twin-screw Cb unsquared; Cb exponent printed as 4 in
  CA) — the whitelisted textbook form is implemented and the
  divergences declared.  Owner approval: task 3.2 implementation
  plan (2026-09-21).

**Waterline convention (one value per run; declared 2026-09-24, review round 5)**
- Every effective-power and propulsion-factor call of one `run` uses the
  SAME waterline length: the task book's declared `length_waterline_m`
  when it carries one, else Ayre's standard 1.025*Lpp.
- In the design-space scan the candidates are RESCALED, so the task
  book's absolute waterline does not travel with them: every candidate
  uses its own 1.025*Lpp.  The declared task-book L_WL feeds only the
  weather criterion (a task-book-level input by design).
- Do not expect the task-book L_WL to move a scan's propulsion numbers.
  If a future task book's L_WL genuinely belongs to its own dimensions
  (L_WL/Lpp well above 1.02), the faithful option is to scale the
  declared RATIO with the candidates — recorded as an open direction,
  deliberately not implemented.

**Propeller (preliminary design: open-water series, chart design, cavitation check)**
- Wageningen B-series open-water regression — the implemented
  open-water model (owner delegated the route choice to a documented
  experiment between this regression and a digitisation of the
  textbook's AU5-50 chart, 2026-09-22; the regression won on
  verification, coverage and reproducibility):
  Bernitsas, M.M., Ray, D., Kinley, P. (1981), "K_T, K_Q and
  Efficiency Curves for the Wageningen B-Series Propellers",
  Dept. of Naval Architecture and Marine Engineering, University of
  Michigan, **Report No. 237, May 1981** (the report number is read
  from the title page; 282/283 are the related 1975/76 B'-screw
  reports and are miscitations).  TABLE 1 (report p.4): the general
  polynomial K_T, K_Q = sum C*(J^s)(P/D)^t((A_E/A_O)^u)(Z^v),
  39 K_T + 47 K_Q terms, valid as printed at Rn = 2e6, reproduced
  therein from Oosterveld & van Oossanen (1974); TABLE 2 (report
  p.5): Rn corrections, 9 dK_T + 13 dK_Q terms with
  L = log10(Rn) - 0.301 (base stated in our transcription as an
  assumption); validity (report p.6): 2 <= Z <= 7,
  0.30 <= A_E/A_O <= 1.05, 0.5 <= P/D <= 1.40, "not fully reliable"
  at the extremes.  Transcription: every coefficient read twice from
  rendered pages of the report scan (page references carried in the
  data module); acceptance = pixel-calibrated overlay of the
  transcription onto the report's own Figure 41 (B4-70), plus two
  independent referees: the textbook's table 8-12 optimum-line
  readings (B5-50 vs the AU5-50 chart, eta_o within 1 %) and the
  NMRI MP687 measured open-water table (eta_o mean |delta| 2.8 %,
  declared cross-family check).
- Ship Theory vol. 2, section 8-2 (B-δ chart design method and its
  application) — the design PROCEDURE: the optimum-line construction
  (steps 1-5, metric chart definitions BP = N·PD^0.5/VA^2.5,
  δ = ND/VA; AU charts seawater-converted, chart optimum diameter =
  behind-hull optimum diameter) is realised numerically in
  `solve_optimal_propeller` (diameter sweep + torque-demand
  inversion + eta_o maximisation), and the terminal design of
  tables 8-11/8-12 and figure 8-9 (attainable speed where thrust
  power P_TE = P_D·eta_o·eta_H crosses the effective-power curve) is
  realised in `terminal_design`.
- Ship Theory vol. 2, section 8-2, table 8-12 and figure 8-9 —
  worked example, 25,000 t bulk carrier (Lpp 172 m, B 27.2 m,
  draft 9.8 m; w 0.34, t 0.26, ηR 0.982, ηS 0.98; PS 12,000 hp,
  N 118.5 rpm; table 8-11 effective-power curve): AU5-50 terminal
  design Vmax 16.11 kn, D 5.897 m, P/D 0.731, ηo 0.569 — end-to-end
  acceptance anchor for the design procedure; series-family
  tolerance declared when run with the B-series (see VALIDATION).
- Ship Theory vol. 2, section 6-5: Eqs.(6-14)/(6-15)/(6-16) —
  Burrill limit-line check, σ0.7R = (p0 − pv)/(½ρV²0.7R),
  τc = T/(AP·½ρV²0.7R), AP ≈ AE*(1.067 − 0.229·P/D) (multiplication
  verified against the table 6-2 arithmetic); the commercial-ship
  limit line is carried at the book's own four chart-read anchors
  (table 6-2: σ 0.481 → τc 0.175; table 8-29: σ 0.389/0.407/0.416 →
  τc 0.162/0.164/0.169) and the module refuses σ outside that
  verified band; extending the line awaits a verified full-curve
  source (data backlog).
- AU-series chart route (figure 8-1, AU5-50 open-water
  characteristic curves, P/D 0.4-1.2): the only open-water chart
  printed in the book; its digitisation was attempted and is parked
  as a backlog item (curve-identity ambiguities in the print, see
  internal notes) — NOT implemented.  The section 8-2 figure 8-1
  reading anchors and the section 6-5/8-5 worked examples remain the
  book-side anchors above.
- Owner approval: task 3.3 implementation plan (2026-09-22) approved
  the AU5-50 route; the owner then delegated the final source choice
  to a documented experiment of both routes (same date), which
  selected the B-series regression.  This entry records that
  decision; the AU route may be revisited as a library extension.

**Seakeeping (first-level estimate: wave relations, natural periods,
resonance check)**
- Ship Theory vol. 2 (Sheng Zhenbang & Liu Yingzhong), Part 4
  (seakeeping).  Page refs are printed pages of the text-layer PDF;
  PDF page = printed page + 5.  Every equation below was re-verified
  against a rendered page image at whitelisting time (2026-09-23).
  - Eq.(2-7) (p.344): deep-water regular-wave relations
    T = 2*pi*sqrt(lambda/g) ≈ 0.8*sqrt(lambda), lambda ≈ 1.56*T^2,
    c ≈ 1.25*sqrt(lambda), omega^2 = g*k.  Anchor: book table 3-1
    (p.383) lambda/T pairs reproduce lambda = 1.56*T^2 in 9 of 10
    rows (lambda = 40 m row prints 5.2 s vs 5.06 computed — book
    rounding, declared).
  - Eqs.(2-98)/(2-99) (p.367): encounter period
    Te = lambda/(c − V*cos(beta)), encounter frequency
    omega_e = omega − (omega^2/g)*V*cos(beta); beta = encounter
    angle (0 deg following, 180 deg head); head seas shorten Te /
    raise omega_e.
  - Eq.(3-3) (p.377): effective wave-slope coefficient
    K = 0.13 + 0.60*(zg/d) with the regulation clamp
    zg/d ∈ [0.917, 1.45].  Eq.(3-5) KB = 1 − sqrt(Cw)*(B/lambda)^2
    (the sqrt(Cw) factor is present in print and was lost in the
    OCR extraction) is noted but NOT implemented: it needs the
    finite-draft factor KT from chart figure 3-3 (digitisation
    backlog), so this layer uses Eq.(3-3) only.
  - Roll natural period: Eq.(3-27) T_phi = 2*pi*sqrt(Ixx'/(D*GM))
    (applicable only for GM > 0.15 m, stated p.391); Eq.(3-39)
    Duell inertia Ixx' = D/(12*g)*(B^2 + 4*zg^2); Eq.(3-49)
    T_phi = 0.58*sqrt((B^2 + 4*zg^2)/GM) — the printed 0.58 absorbs
    g (= 2*pi/sqrt(12*g) = 0.57927, i.e. the book's rounding;
    the 3-39 → 3-27 chain reproduces 3-49 to 0.13 %, so the
    radical contains NO g); Eq.(3-48) scheme-stage form
    T_phi ≈ 0.8*B/sqrt(GM).  Sanity ranges (p.391): cargo ships
    (10,000-t class) 8–13 s, passenger ships (1,000–10,000 t)
    9–15 s.  Regulation usage: GM taken WITHOUT free-surface
    correction (p.391).
  - Damping and resonance (pp.383, 427): nondimensional decay
    coefficients mu — roll 0.05–0.07 (ch.3 general statement
    "usually < 0.1"), pitch mu_theta 0.3–0.5, heave mu_z 0.3–0.4;
    resonance amplification Eq.(3-29) phi_A/alpha_m0 = 1/(2*mu);
    resonance band 0.7 < Lambda < 1.3 with
    Lambda = omega_wave/omega_ship = T_ship/T_wave; Eq.(3-46)
    damping lengthens the period negligibly (mu = 0.1 → 1.005).
  - Pitch/heave natural periods (pp.427–428): Eq.(4-55)/(4-60)
    T_theta ≈ T_z = 2.8*sqrt(Cvp*d) (g absorbed in the coefficient;
    derivation chain 4-53 → 4-55 and 4-59 → 4-60 verified);
    Eq.(4-57) Tamiya T_theta = 2.01*sqrt((0.77*Cb + 0.26)
    *(0.92*d + 0.44*B)) implemented as cross-check; Eq.(4-62) is
    printed as T_z = sqrt((d + 0.24*B)/Cw), which is dimensionally
    incomplete as printed — restored (declared derivation, not a
    book-printed form) to T_z = 2*pi*sqrt((d + 0.24*B)/(g*Cw)),
    factor 2*pi/sqrt(g) ≈ 2.006, consistent with the 4-59/4-60
    chain; Eq.(4-56) prints T_theta = 2.4*sqrt(d), internally
    inconsistent with Eq.(4-55) at Cvp = 0.9 (which gives
    2.66*sqrt(d)) — book slip noted, NOT implemented.  Inertia-radius
    data (p.428): KYY = 0.25*L as comparison default (loaded
    0.22–0.27 L, ballast 0.27–0.28 L).
  - Design guidance (ch.5 p.441; ch.3 pp.383–384; ch.4 p.434):
    lambda/L > 1.3 → pitch/heave moderate regardless of resonance;
    lambda/L ≤ 3/4 → pitch moderate even at resonance; resonance
    avoidance examples — East China Sea commonly lambda 50–60 m
    (T ≈ 6 s) so T_phi > 1.3×6 s preferred; ocean swell lambda ≈
    100 m (T = 8 s) so T_phi > 10.4 s preferred.
  - Scope boundary: the whitelisted source defines wave-speed-loss
    indicators (Eqs.(5-1)–(5-3)) conceptually only and prints NO
    speed-loss estimation formula; wave speed loss is therefore out
    of scope for this layer.
  - Owner approval: task 3.8 stage-1 plan ("textbook formulas first",
    2026-09-23); whitelist amended before implementation.

  - Damping QUANTIFICATION chain (pp.392-394, printed = PDF - 5),
    re-verified against rendered pages 2026-09-23: Eq.(3-51)
    extinction/damping relation (a = N*T_phi/(2*Ixx'),
    B = (4/3)*W/Ixx'); table 3-6 amplitude dependence with the
    printed closure B = B20*(20/phi_A_deg)^0.32 (reproduces all four
    table rows 1.25/1.1/1.0/0.88); table 3-7 class values — LARGE
    CARGO SHIPS print B15 = 0.0190 (=> B20 ~ 0.0173 via the 0.32
    law), and the book states B20 = 0.0200 for preliminary
    estimates of general ships (p.393); Eq.(3-53) linear decay
    e^(-mu*pi); Eqs.(3-57)-(3-59) energy-equivalent linearisation of
    the quadratic damping: at resonance 2*mu = (2/pi)*phi_A*B with
    phi_A in RADIANS and B in 1/rad (the printed extinction values
    are per degree; the radian conversion is part of the declared
    implementation), i.e. the resonant roll amplitude follows from
    phi_A = pi*mu/B(phi_A) by one-line iteration; mu ranges (p.394):
    no bilge keel 0.035-0.05, with bilge keel 0.055-0.07.
    Eq.(3-26) (p.381) — the general magnification
    1/sqrt((1-Lambda^2)^2 + 4*mu^2*Lambda^2) and phase — completes
    the linear roll RAO curve.
  - Owner approval: backlog batch ("挂账批准", 2026-09-23) covers
    the damping quantification above.  Speed loss remains NOT
    implemented: the in-house design textbooks (Xie 4.3.3, Lin Yan)
    discuss speed loss qualitatively only, and no page-verifiable
    Aertssen source is on hand — the whitelist rule forbids
    implementing from memory.  Wigley public-RAO referee data and
    the ShipD licence decision likewise await a verifiable source.

  - Speed loss, Kwon's method (backlog resolved 2026-09-23, owner
    instruction "find usable sources online"): transcription source
    Cheng, C.-W. et al., J. Marine Science and Engineering 2025,
    13(1), 42 (MDPI, open access, CC-BY) section 2.2, archived PDF
    (23 pp., mdpi-res.com direct link) page-verified 2026-09-23;
    primary literature archived: Kwon, Y.J. (1981), "On Ship Speed
    Performance", PhD thesis, Newcastle University (349 pp.); the
    2008 closed-form tables (Kwon, The Naval Architect, RINA) are
    known through the open transcription only — declared.  Equations
    (paper Eq.(1)/(2)) and tables 2-4 transcribed verbatim in the
    owner's private archive note:
    dV/V1 [%] = C_mu*dR*C_F; V1 = Fr*sqrt(Lpp*g); table 2 prints the
    DOUBLED direction coefficient (appendix example fixes head sea
    C_mu = 1.0); table 3 dR quadratic per Cb/loading; table 4
    C_F = (0.5 or 0.7)BN + BN^6.5/(2.7 or 22.0)nabla^(2/3) by
    loading/ship type; applicability Cb 0.55-0.85, Fr 0.05-0.30.
    Acceptance: the paper's own appendix worked example (nabla
    52,030 m3, Fr 0.26, BN 6, head, Cb 0.65 normal, container) is
    reproduced: dR 0.854, C_F 5.06, dV/V 4.32 %, V2 15.50 kn.
    Declared: a non-positive dR (possible at low Fr x high Cb) is
    REFUSED, not faked to zero.
  - Owner approval: backlog batch ("缺东西可以自己先去网上找",
    2026-09-23).

**Seakeeping stage 2: BEM RAOs via capytaine (external solver, optional)**
- Owner decisions recorded (2026-09-23): the owner approved pushing
  task 3.8 stage 2 AND stage 4.1 together ("可以两个都往下推");
  the stage-2 dependency is packaged as an OPTIONAL extra
  (`pip install openhull[seakeeping]`, pyproject
  `[project.optional-dependencies]`) with lazy import and a clean
  refusal when absent — packaging detail delegated to the
  implementer under the standing goal delegation.  Clarification of
  the section 7 red line: "no CFD" concerns viscous-resistance
  simulation; linear potential-flow seakeeping (task 3.8 stage 2,
  planned in the roadmap) is in scope.
- capytaine (Apache-2.0, https://github.com/capytaine/capytaine),
  pinned `>=3.0` — supplies HYDRODYNAMICS ONLY (added mass,
  radiation damping, wave excitation) on a panel mesh lofted from
  the same task 2.6 offsets table; the RAO equation-of-motion
  matrices come from the whitelisted chain: mass = task 1.4
  displacement, roll inertia = the Eq.(3-39) Duell radius,
  pitch inertia = KYY = 0.25*L (p.428), heave stiffness
  rho*g*Aw, roll stiffness rho*grad*GM_T, pitch stiffness
  rho*grad*BML.  Declared approximations (module docstring,
  seakeeping_bem.py): zero forward speed; surge/sway/yaw
  suppressed; deck closed wall-sided at 1.15*T above the design
  draft (the task 3.4 approximation) with Airy-decayed pressure on
  the dry strip; diagonal stiffness (no roll/pitch coupling);
  beta = 0 head in the Nemoh convention.
- NOT a formula source: capytaine replaces no whitelisted formula;
  it numerically solves the potential-flow problem for the same
  geometry the table layer integrates.  Validation = cross-checks
  against the table layer (VALIDATION.md item 19).

**External anchor data: Wigley parabolic hulls, zero-speed RAOs
(Journee 1992, Delft report 0909)**
- Source and archiving (backlog web-search delegation, 2026-09-28):
  J.M.J. Journee (1992), "Experiments and Calculations on 4 Wigley
  Hull Forms in Head Waves", Report 0909, Ship Hydromechanics
  Laboratory, TU Delft, May 1992 — the author's electronic reprint
  (reprint note dated 2003-11-26, p.1) retrieved from the Internet
  Archive's 2013-03-19 snapshot of shipmotions.nl (the origin site
  lapsed in 2026); the author reprint is archived in the owner's
  private library (SHA256 pinned alongside the file), key pages
  page-verified as rendered PNGs (particulars p.2, hull definition
  p.3, Table 1-III p.31, Tables 10-III/IV p.57-58, 400 dpi
  digit-by-digit).
- Hull form (p.3, verified): eta = (1-zeta^2)(1-xi^2)(1+a2 xi^2 +
  a4 xi^4) + alpha*zeta^2*(1-zeta^8)*(1-xi^2)^4 with a2 = 0.2, a4 = 0
  for all four models and alpha = 0 for models III/IV (Cm = 0.667,
  the ones anchored here).  Scaling xi, eta, zeta x L/2, B/2, d;
  zeta = (d-z)/d measured downward from the still-water plane.
  **Declared print defect**: p.3 prints the domains as xi, eta in
  [-0.5, +0.5], but the report's own Table 1-III offsets (ordinates
  15/19 read 0.1181/0.0331) and the tabulated grad = 0.0780 m^3
  (Cb = 0.4622, equal to the analytic 0.078000 of the form) are
  consistent ONLY with xi, eta in [-1, +1] — the data governs, same
  disposition class as the Ayre tables' print defects (section 5
  preamble).
- Particulars (p.2, verified): L = 3.0000 m, d = 0.1875 m,
  B = 0.3000 m (III) / 0.6000 m (IV), grad = 0.0780 / 0.1560 m^3,
  KG = 0.1700 / 0.1875 m, kyy = 0.7500 m (= 0.25*L, the whitelisted
  p.428 default), KR = 0.1875 m (waterline).  Fresh water
  rho = 1.000 t/m^3 declared (the report tabulates volume; rho
  cancels to first order in the RAO).
- Anchored quantities (Tables 10-III/IV, p.57-58; zero forward
  speed; regular head waves; the model was free in heave and pitch
  only — roll restrained by the rig, surge restrained):
  z_a" = z_a/zeta_a; theta_a" = theta_a*L/(2*pi*zeta_a); phases
  epsilon in degrees on z, theta = a*cos(omega*t + epsilon) relative
  to the wave elevation amidships; zeta_a = 2-2.5 cm and the
  lambda/L = 1.25 triple (2.34/4.86/6.50 cm) documents linearity.
  Unwrapped phases (383, 411 degrees) reduce mod 360; only the
  convention-independent heave-pitch phase difference is gated.
- Anchor disposition (roadmap 3.8 acceptance line "Wigley or
  Series 60 public RAO comparison"): tests/test_wigley_anchor.py
  gates heave/pitch amplitudes at lambda/L >= 1.0 (where the
  source's own SEAWAY and 3-D panel curves track the data tightly,
  Fig. 16-III) within ±15 % / ±25 %, the heave-pitch phase
  difference within ±45 deg (the observed 44 deg maximum sits at
  lambda/L = 1.0 just above the heave-resonance band where the
  measured phase turns over rapidly; at lambda/L >= 1.25 the
  agreement is <= 22 deg), the lambda/L = 0.75 heave minimum
  qualitatively, and records the short-wave amplitude comparison as
  printed diagnostics — the measured short-wave points (0.04-0.27)
  scatter about the theory band exactly as in the source's own
  validation figures.  NOT a formula source for design output;
  R_sw (p.2) and the speed-dependent Tables 8-x are recorded as
  anchor material for future resistance / added-resistance work
  (owner-gated as before).

**Lines-plan surface skin via geomdl (external geometry engine,
core dependency — plan task "lines-plan quick win", owner-approved
2026-10-05, route A)**
- Route decision recorded: the fitting/evaluation engine is geomdl
  (MIT, https://github.com/orbingol/NURBS-Python), pinned `>=5` —
  the capytaine/ezdxf dependency precedent.  The alternative
  hand-transcribed layer from Piegl & Tiller, "The NURBS Book"
  (2nd ed.) is DEFERRED until the book is legally obtained (the
  owner buys it; no self-sourced electronic copy) — same entry to
  be amended then.
- geomdl supplies GEOMETRY ONLY: a bicubic (degree 3x3)
  interpolating B-spline surface through the tabulated offsets grid
  (stations x waterlines, half-breadths), its evaluation at dense
  parameters, and knot vectors.  It replaces no whitelisted naval
  formula; every hydrostatic quantity stays in the table layer
  (Simpson chain, task 1.4).
- Formula content implemented here (classical, declared): the
  plane-curve curvature of a sampled waterline y(x),
  kappa = |y''| / (1 + y'^2)^(3/2), by central differences on the
  dense grid — a smoothness VERDICT for the fairness report, not a
  design output.  The existing difference-based fairness checks
  (task 2.6) are unchanged and stay the acceptance gate.
- Anchors (VALIDATION.md): (a) knot reproduction — the surface
  must return every tabulated offset exactly (gate 1e-6 x B/2);
  (b) hydrostatics round-trip — the dense re-cut must not change
  the ship: displacement volume / Cb / LCB / KM at the design
  draft within the existing anchor tolerances of the tabulated
  grid; (c) monotone physical-coordinate re-sampling (bisection on
  the surface's own x(u), z(v) coordinates).
- Declared approximations: the skin interpolates BELOW the top
  tabulated waterline only (no extrapolation above deck or beyond
  AP/FP — refuse, per section 6); curvature verdicts are sampled
  diagnostics, acceptance stays with the table layer.

**Plane–surface intersection curves (lines-plan curves, approved 2026-11-27)**
- Scope discipline: the engine operates on the ALREADY-WHITELISTED
  geomdl skin (entry 2026-10-05 above) and produces CURVE DATA only
  (station/waterline/buttock/diagonal polylines + layered DXF); it
  replaces no naval formula and feeds no hydrostatic chain.
- Edge interpolation on a sign change: for the two endpoints of one
  mesh edge with signed plane distances f0, f1 of opposite sign, the
  crossing is p = p0 + t·(p1 − p0), t = f0/(f0 − f1) — ELEMENTARY
  linear interpolation (definitional, no coefficients). Cited for
  lineage: the marching-cubes/triangles edge rule, Lorensen W.E. & Cline
  H.E. (1987), "Marching Cubes: A High Resolution 3D Surface
  Construction Algorithm", SIGGRAPH '87.
- Projection of an interpolated crossing back onto the cutting plane
  (2–3 Newton/secant steps to |f| ≤ 1e-9 m): elementary root finding,
  in-package precedent `_invert_monotone` (surface.py bisection).
- Segment stitching by shared mesh edge: exact keying on the mesh
  EDGE (elementary graph traversal) — no distance-proximity tolerance
  needed; edge identity makes topological stitching exact.
- Diagonal plane CONVENTION (a standard naval-architecture lines-plan
  geometric drafting definition, not an empirical coefficient): plane
  normal n = (0, cos a, sin a) with angle a measured from the
  centreline plane (y = 0), clamped 1–179 deg, default 45 deg; the
  user-facing "distance" is the height of the plane's centreline
  crossing (z where y = 0), so b = cos a, c = sin a, d = −c·distance.
  Textbook gap declared: the lines-plan diagonal plane convention is
  not explicitly formulated in the repository's current textbook shelf
  (checked 2026-11-27) — it enters as a standard drafting geometry
  definition and stays flagged until a textbook section citation is
  secured.

**Trimmed waterplanes and displacement at an attitude (approved 2026-11-27)**
- Scope: reuses the whitelisted geomdl skin (2026-10-05) and the
  intersection engine (entry above); yields waterplane particulars and
  displacement/centre data for a TRIMMED waterplane. Initial increment
  accepts heel = 0 only (heeling belongs to gz_curve until unified
  arbitrary-attitude equilibrium lands); feeds no default chain and
  touches no existing module until validated.
- Planar polygon area/centroid/inertia (shoelace / discrete
  Green's-theorem formulas): ELEMENTARY discrete geometry, no
  coefficients — the polygonal form of the ALREADY-WHITELISTED
  integration convention (Ship Theory vol. 1, ch. 2: integrands y,
  y*x, y^3/3): the polygon formulas evaluate those same integrals
  exactly on a piecewise-linear boundary.
- Submerged-polyhedron volume/centre by SIGNED TETRAHEDRA (divergence
  theorem): ELEMENTARY vector calculus, no coefficients — boundary
  faces oriented outward, signed tetrahedra to a common reference sum
  exactly (V = Σ p·(q × r)/6). Classical lineage cited: Mirtich B.
  (1996), "Fast and Accurate Computation of Polyhedral Mass
  Properties", Journal of Graphics Tools 1(2) (only the classical
  signed-tetrahedron accumulation over clipped faces is implemented).
- Sectional path (per-station clipped section + Simpson along x) uses
  the ALREADY-WHITELISTED Simpson's first rule and the ch. 2/ch. 3
  volumetric conventions — no new source.
- Trim band |trim| ≤ 3 deg: covered by the already-whitelisted
  small-inclination conventions (ch. 3/ch. 4); subsequent equilibrium
  floating-attitude iteration reuses the whitelisted Eqs.(3-25)/(3-26)/(3-27).
- SIGN CONVENTION: trim_deg > 0 = trim BY THE BOW (fore draft deeper) —
  consistent with stability.py `floating_position` (task 1.5,
  trim_m = fore − aft, positive by the bow). The trimmed waterplane is
  z = T_mid + (x − x_mid)·tan(theta), plane coefficients
  a = −tan(theta), b = −tan(phi), c = 1, d = x_mid·tan(theta) − T_mid.


**Multi-ship-type principal-dimension statistics (Stage 2.4, approved 2026-11-29)**
- Source: 林焰 主编《船舶设计原理》(第 4 版), 大连理工大学出版社, §4.3
  (船舶主要要素的拟定). Page-verified 2026-11-29 against the archived
  scan (OCR vs original pages read side by side); the same-day
  cross-agent review round caught ONE transcription slip (the draft
  exponent below, corrected) and re-verified the disputed rows at
  350 DPI. Registered tables:
  - Table 4-6 (book pp. 109–110) — general L/B and B/d ranges for 24
    ship types (double-hull bulk carrier 5.6–6.87 / 2.4–3.2; ore
    carrier 5.93–6.96 / 2.43–3.13; Aframax tanker 5.52–5.63 / 2.72–3.50;
    VLCC 5.27–5.55 / 2.64–3.21; 2 000–4 000 TEU containership
    6.60–8.17 / 2.56–2.99; general cargo 4.5–6.98 / 1.74–3.65;
    ro-ro 5.95–7.15 / 2.47–4.42; 20 more in the registry) — the
    DIMENSION-RATIO BANDS (B/d is the textbook's notation for B/T).
  - Table 4-5 (book p. 109) — block-coefficient statistical formula
    Cb = A − B·(v/√L) with per-family coefficients: 上海船研所
    0.943/0.208 (large tankers & bulk carriers); 诺吉德 1.002/0.432
    (v/√L ≤ 0.874); Nawaoki 1.21/0.73; Alexander (F ≤ 3.0, as
    printed): 1.08/0.50 general, 1.04–1.06/0.5 fast cargo &
    containerships, 1.01–1.12/0.50 large tankers & bulk carriers;
    蒋乾伟 1.35/0.80 (v/√L ≥ 0.70 cargo), 1.00/0.30 and 0.995/0.30
    (v/√L < 0.70 cargo / oiler); 大连理工 0.912/0.145, 0.907/0.165,
    0.915/0.215 (upper/mid/lower, 0.50 ≤ v/√L ≤ 0.70 oilers);
    Taylor 1.08/0.50 (tugs) — the CB–SPEED FORMULAS. Unit note (the
    book's own): L in FEET for v/√L (v in knots); the implementation
    converts metres → ft internally and declares it.
  - Table 4-3 (book p. 103) — deadweight ratio η_DW ranges for 22 ship
    types (extends the already-registered double-hull bulk-carrier
    band): the DEADWEIGHT-RATIO BANDS. Two of the 24 ratio-table types
    (twin-hull passenger, sub-1 000 TEU feeder) have no η_DW row —
    declared as absent, not zero.
  - Table 4-1 (book p. 99) — Cb/Cp vs Fn pairing for Fn ≥ 0.3 (Cb
    0.55–0.57 at Fn 0.30 … 0.50 at Fn ≥ 0.44): the CB–FROUDE PAIRING
    (the 350-DPI page re-read of the 2026-11-29 review round verified
    the table clean; an earlier "print defect" note was the initial
    OCR pass misreading the Fn = 0.38 row, retracted).
  - Book pp. 107–108 — direct per-type dimension regressions (verified
    on p. 108; complete sets only): bulk carriers 1–10 万t
    (Lpp = 8.545·DW^0.2918, B = 0.0734·L^1.1371, d = 0.0441·L^1.051,
    DW in t), multipurpose 0.5–2.5 万t (Lpp = 29.4·(DW/100)^(1/3) − 17,
    B = 4.1·(DW/100)^(1/3), d = 1.9·(DW/100)^(1/3) − 1,
    D = 2.9·(DW/100)^(1/3) − 3.1), harbour tug (Lpp = 22.8 +
    5.57e-3·BHP, B = 0.225·Lpp + 2.04·BHP[print: coefficient unit
    ambiguity as printed], d = 0.1·Lpp ± 0.1) — SUGGESTION formulas
    (initial values, §4.3.3 route (3)).
- Applicability: STATISTICAL BANDS are design-stage GUIDANCE (the
  textbook's own framing: 同类船统计资料反映一般规律与趋势) — the
  checker REPORTS in-band/out-of-band per ratio (declared advisory),
  it does not refuse an atypical ship; refusals are reserved for
  unknown type ids, formulas applied outside their own v/√L band, and
  malformed requests (§6).
- Consumers: `openhull.ship_types` registry; `build_template(...,
  ship_type=...)` advisory fit report. The bulk-carrier sizing chain
  keeps its own pinned anchors untouched (no numeric drift by
  construction).

**Longitudinal strength: still-water and wave bending (Stage 3.6, approved 2026-12-01)**
- Sources (both in the owner's private knowledge base, page-verified
  2026-12-01 — see the evidence-level note below):
  - 王庆丰/张婧/丁仕风《船舶结构设计方法》2019 上海交大社 §2.3.2–2.3.3
    (book pp. 013–016) — the MODERN RULE ROUTE (CCS/IACS).
  - 张健/张婧《船体结构强度》2024 国防工业出版社 §3.1–3.3, §4.4.3
    (book pp. 016–033, 071–072) — the CLASSICAL STATIC-WAVE route and
    the textbook allowable-stress basis.
- TWO INDEPENDENT WAVE-LOAD ROUTES, declared non-interchangeable.
  MEASURED 2026-12-01 on the same ship (L = 148 m, B = 25 m,
  Cb = 0.6297): IACS rule formula gives Mw(+) 581 569 / Mw(−) 710 957
  kN·m, while the book's trochoidal static-wave worked example gives
  Mw,max 358 367 kN·m — a factor 1.6 apart. The rule route is a
  class-society statistical design envelope (dynamic amplification,
  Cb ≥ 0.60 floor, piecewise M/F distribution); the static-wave route
  is the teaching-grade hydrostatic equivalent (λ = Lpp, h = 6 m,
  linear correction). NEITHER validates the other; each is anchored
  inside its own route and every report must declare which route it
  used.
- ROUTE 1 — IACS/CCS rule wave bending (the 3.6 verification path):
  - Vertical wave bending moment at a section (book p. 013, Eqs.
    2.6/2.7):  Mw(−) = −K1·M·C·L²·B·(Cb + 0.7)·1e−3 kN·m (sagging),
    Mw(+) = +K2·M·C·L²·B·Cb·1e−3 kN·m (hogging), K1 = 110, K2 = 190,
    Cb taken not less than 0.60.
  - Wave coefficient C (book p. 013, Table 2.4), four segments:
    L < 90 → 0.0412L + 4;  90 ≤ L ≤ 300 → 10.75 − ((300 − L)/100)^1.5;
    300 < L < 350 → 10.75;  350 ≤ L ≤ 500 → 10.75 − ((L − 350)/150)^1.5.
    (The L < 90 segment is the textbook's CCS extension; IACS UR S11
    proper is L ≥ 90.)
  - Wave bending-moment distribution factor M (book p. 013, Fig. 2.1),
    abscissa f = x/L from AP 0.0 to FP 1.0: piecewise linear through
    (0.0, 0) → (0.4, 1.0) → (0.65, 1.0) → (1.0, 0).
  - Vertical wave shear (book p. 013, Eqs. 2.8/2.9): Fw(+) =
    +30·F1·C·L·B·(Cb+0.7)·1e−2 kN, Fw(−) =
    −30·F2·C·L·B·(Cb+0.7)·1e−2 kN.
  - Shear distribution factors F1/F2 (book p. 014, Fig. 2.2a/b):
    F1 through (0,0), (0.2,Y1), (0.3,Y1), (0.4,0.7), (0.6,0.7),
    (0.7,1.0), (0.85,1.0), (1.0,0) with Y1 = 0.92·190·Cb/(110·(Cb+0.7));
    F2 through (0,0), (0.2,0.92), (0.3,0.92), (0.4,0.7), (0.6,0.7),
    (0.7,Y2), (0.85,Y2), (1.0,0) with Y2 = 190·Cb/(110·(Cb+0.7)).
  - Material conversion factor K (book pp. 011–012, Table 2.3):
    235 → 1.0; 315 → 0.78; 355 → 0.72; 390 → 0.68; 460 → 0.62
    (the 460 row applies only to containership upper deck / hatch
    coaming / top plating, t 50–100 mm).
  - Minimum midship section modulus and inertia (book p. 015, Eqs.
    2.10/2.11):  W0 = C·L²·B·(Cb + 0.7)·K cm³;  I = 3·W0·L/K cm⁴.
  - Allowable hull-girder bending stress (book p. 015–016, Eqs.
    2.12–2.18): [σ] = 175/K N/mm² in midship 0.4L, 125/K N/mm² in the
    end 0.1L, LINEAR interpolation elsewhere; reduction factors
    Fd ≥ σd/[σ], Fb ≥ σb/[σ] (≥ 0.7 plating, ≥ 0.8 stiffeners), and
    Fd = Fb = 1 for L < 65 m. DECLARED for v1: Fd = Fb = 1.0 (a
    preliminary-design check makes no local-scantling reduction), and
    the allowable combined moment Mbar = min(Fd·Wd·[σ], Fb·Wb·[σ]).
- ROUTE 2 — classical trochoidal static-wave method (the verification
  anchor, not the design path):
  - Load / shear / moment chain (book pp. 016–018, Eqs. 3-6–3-16):
    q(x) = w(x) − b(x); N(x) = ∫q dx; M(x) = ∫N dx (pure integration,
    the same trapezoid/Simpson machinery already whitelisted).
  - Trochoidal wave (book pp. 028–030, Eqs. 3-35/3-36): R = λ/(2π),
    r = h/2; x = R·θ + r·sinθ, y = −r·cosθ. Wave increment
    (book p. 030, Eqs. 3-37/3-38): Nw(x) = −∫Δb dx,
    Mw(x) = ∫Nw dx, Δb(x) = ρg·ΔF(x) = ρg·(Fw(x) − Fs(x)).
  - Equilibrium of the floating ship on the wave (book p. 039, Eq.
    3-47, the Muckle two-parameter solution): the wave-axis shift ξ0
    and the trim b come from the two-equation area/moment closure.
  - Non-closure correction (book p. 026, Eqs. 3-32–3-34): the
    residual |N(L)/Nmax| ≤ 0.05 and |M(L)/Mmax| ≤ 0.05 are removed by
    linear (per-station) correction.
  - VERIFICATION ANCHOR (the declared test case, book §3.5): the
    own-book containership L = 148 m, B = 25 m, W = 121 006.4 kN,
    xb = 0.15, xg = −4.464, ballast-arrival, wave crest amidships.
    INDEPENDENTLY RECOMPUTED 2026-12-01 from the printed tables:
    moment column ρg(ΔL/2)²·col → printed values differ by 0.0 on
    every checked station (stations 5/10/15), shear column
    ρg(ΔL/2)·col → 0.0; the final corrected Mw,max = 358 366.8 kN·m
    follows from the printed Mw row minus the printed correction row.
    DECLARED PRINT SLIPS in that example (do NOT treat as exact
    equalities): the printed wave-axis solution ξ0 = −0.857 / b =
    −0.847 vs the exact −0.8587 / −0.8475 (a ~2 mm rounding); the
    printed right-hand constant 15 294.0 vs 15 296.90 computed. The
    anchor therefore runs at mm-level tolerance, not machine-exact.
- Lightweight (hull-structure) weight longitudinal distribution
  (book pp. 018–022, §3.2.1), the S2 input for the still-water chain:
  - Trapezoid method (book p. 020, Eqs. 3-21–3-23): three equal thirds
    of L (parallel midbody uniform, two trapezoidal ends). Shape
    constraint between the end parameters a, c and the midbody b:
    4b + a + c = 6 and a − c = (108/7)·(xg/L), xg measured from
    midship, positive aft. With the textbook's statistical midbody
    values: thin-form b = 1.195 → a = 0.61 + (54/7)(xg/L),
    c = 0.61 − (54/7)(xg/L); full-form b = 1.174 → a = 0.652 +
    (54/7)(xg/L), c = 0.652 − (54/7)(xg/L).
  - DECLARED PRINT DEFECT (book p. 020, verified by algebraic
    conservation): the printed text gives "b = 1.95" and "b = 1.74",
    and prints the SECOND line of Eqs. 3-22/3-23 with a leading "b"
    instead of "c". Substituting the printed values gives
    4b+a+c = 9.02 / 8.26, and the end densities go NEGATIVE — not
    physical. The conserved (and implemented) values are b = 1.195 /
    1.174 and c = 0.61 ∓ (54/7)(xg/L) / 0.652 ∓ (54/7)(xg/L):
    4·1.195 + 0.61 + 0.61 = 6.000, 4·1.174 + 0.652 + 0.652 = 6.000.
    This is a BOOK PRINTING DEFECT, declared here per §5's precedent;
    the code uses the algebraically conserved values and echoes this
    note.
  - Girth method (book p. 021, Eq. 3-24): w(x) = Wh·l(x)/A, where Wh
    is the main hull-structure weight (kN), l(x) the girth including
    deck at station x (m), A = the whole main-hull surface area (m²).
- Applicability: the rule route is for L ≥ 65 m (CCS framing;
  L < 65 m still computes but Fd = Fb = 1 and the verdict is
  advisory). The static-wave route is a teaching-grade equivalent —
  use it as the verification anchor and for trend studies, never as
  the design envelope. The trapezoid/girth distributions are
  PRELIMINARY (declared idealisations, the textbook's own framing).
- Evidence-level note for the owner: the formulas, table values and
  curve breakpoints above follow the archived MinerU OCR of BOTH
  books (cross-read 2026-12-01). The p.22 trapezoid defect is
  established ALGEBRAICALLY (4b+a+c = 6 admits only 1.195/1.174).
  The graphic curve breakpoints (Figs. 2.1/2.2) and the remaining
  scanned-page typography were NOT re-verified pixel-by-pixel on the
  scans this round (no local OCR engine; the two image-reading
  sub-agents stalled). If a future page-render check disputes any
  breakpoint, this section is amended first, the code second.

**Manoeuvrability — the Nomoto first-order response and its K/T indices**
- Source: Sheng Zhenbang & Liu Yingzhong, *Ship Theory* vol. 2 (2nd
  ed.), Part 4 chapter 2 ("船舶操纵"), book pp. 287–293 — PAGE-VERIFIED
  2026-12-03 against the typeset PDF (not the OCR): the equations below
  were read directly from rendered page images.
- Eq.(2-4)/(2-11): the linear hydrodynamic model,
  m(u̇ − vr) = X, m(v̇ + ur) = Y, Izz·ṙ = N, linearised to first order
  in the perturbation velocities with the hydrodynamic derivatives
  Yv̇, Yv, Yr, Yṙ, Nv̇, Nv, Nr, Nṙ, Yδ, Nδ.
- Eq.(2-13): the second-order KT equation
  T1·T2·r̈ + (T1+T2)·ṙ + r = K·T3·δ̇ + K·δ.
- Eq.(2-14): `T1T2`, `T1+T2`, `T3` and `K` expressed through the
  hydrodynamic derivatives — the explicit link between the derivative
  model and the response model:
    T1T2   = [(m−Yv̇)(Izz−Nṙ) − Yṙ·Nv̇] / [Yv·Nr + Nv(mu1−Yr)]
    T1+T2  = [−Nr(m−Yv̇) − (Izz−Nṙ)Yv − YṙNv̇ + (mu1−Yr)Nv̇]
             / [Yv·Nr + Nv(mu1−Yr)]
    T3     = [Yδ·Nv̇ + Nδ(m−Yv̇)] / [Yδ·Nv̇ − Nδ·Yv̇]
    K      = [Yδ·Nv̇ − Nδ·Yv̇] / [Yv·Nr + Nv(mu1−Yr)]
- Eq.(2-15): the Nomoto first-order model `T·ṙ + r = K·δ`, with
  `T = T1 + T2 − T3`.
- Eq.(2-16)/(2-17): the physical reading `I·ṙ + N·r = M·δ`, hence
  **T = I/N** (inertia over damping) and **K = M/N** (rudder yaw
  moment over damping).
- Eq.(2-33): the step-response solution `r = K·δ·(1 − e^(−t/T))`.
- Eq.(2-34): the steady turning rate `rc = K·δ`.
- Eq.(2-35): the steady turning diameter `D = 2·Vc/rc = 2·Vc/(K·δ)`.
- Eq.(2-36): the non-dimensional indices **K′ = K·L/V0** and
  **T′ = T·V0/L**.
- Eq.(2-38): the heading angle after a step `ψ = Kδt + KδT·e^(−t/T) − KδT`.
- Eq.(2-40): after the transient `ψ = Kδ(t − T)`.
- Eq.(2-41): the unit-rudder heading response
  `ψ/δ = K(t + T·e^(−t/T) − T)`.
- Table 2-2 (book p.293), the typical K′/T′ bands used as the
  plausibility referee: full-load cargo ship L 100–160 m, K′ 1.2–2.0,
  T′ 1.5–2.5; full-load tanker L 150–250 m, K′ 1.7–3.0, T′ 3–6;
  whale catcher L 57 m, K′ 1.30, T′ 0.80 (15°/15° zig-zag); patrol
  boat L 51.5 m, K′ 1.70, T′ 1.6.
- Ellipsoid reference values for the acceleration derivatives
  (book p.292): for a body idealised as a triaxial ellipsoid
  L×B×2d, `Ẏv ≈ −(0.9 … 1.0)·m` and `Ṅr ≈ −(0.7 … 1.0)·Izz` as L/B
  goes 5 → ∞.  Declared as an ORDER-OF-MAGNITUDE aid, not a design
  value: the source itself presents it as a theoretical limiting case.
- **DECLARED SCOPE BOUNDARY — and it is the whole point of this
  entry.** The book states (p.293) that the response-model parameters
  "一般通过实船或自航模试验来确定，而不必通过水动力导数来计算"
  — i.e. K and T are normally MEASURED. It prints NO empirical
  regression for them on the hull's principal dimensions. This module
  therefore does NOT pretend to predict K/T for a hull it has not
  been given derivatives for. What it implements is:
    (a) the forward chain — given the ten hydrodynamic derivatives,
        compute K, T, T1, T2, T3 by Eq.(2-14) and the response curves
        by Eqs.(2-33)/(2-35)/(2-38)/(2-41);
    (b) the inverse chain — given measured K and T (from a trial),
        produce the response curves, the turning diameter and the
        non-dimensional K′/T′ with a Table 2-2 plausibility verdict;
    (c) an explicit refusal when asked to invent K/T from L, B, T
        alone, naming the missing derivatives.
  A Kijima / Clarke empirical regression is NOT implemented and NOT
  whitelisted here: no page-verified source for it is on hand. Adding
  one requires its own source entry first.
- Owner approval: "接着开吧" (2026-12-03) — Stage 3 last item, the
  manoeuvrability half; whitelist amended before implementation.

**Energy efficiency (EEDI / EEXI / CII, 2026-12-05; whitelist amended
before implementation; the seven resolution PDFs were downloaded from
the official IMO CDN on 2026-12-05 and read in full)**
- IMO Resolution MEPC.364(79), *2022 Guidelines on the method of
  calculation of the attained EEDI for new ships* — attained EEDI
  formula in §2.1 (Annex 9 p.4; the formula region was transcribed
  from a 320 dpi render because the PDF text layer splits
  sub/superscripts): numerator = (∏f_j)·(Σ P_ME(i)·C_FME(i)·
  SFC_ME(i)) + (P_AE·C_FAE·SFC_AE) + [(∏f_j)·ΣP_PTI − Σf_eff·
  P_AEeff]·C_FAE·SFC_AE − (Σf_eff·P_eff·C_FME·SFC_ME); denominator =
  f_i·f_c·f_l·Capacity·f_w·V_ref·f_m.  The C_F table (p.5) is
  transcribed verbatim in the knowledge-base NOTES.md.
- IMO Resolution MEPC.350(78), *2022 Guidelines on the method of
  calculation of the attained EEXI* — attained EEXI formula in §2.1
  (Annex 12 p.4), structurally identical to the EEDI formula above
  (same denominator f_i·f_c·f_l·Capacity·f_w·V_ref·f_m).  Parameter
  rules §2.2: P_ME = min(83 %·MCR_lim, 75 %·MCR) with an overridable
  power limitation; P_AE,app = 0.1193·GT + 1814.4 kW (cruise
  passenger) / 0.866·GT^0.732 kW (ro-ro passenger); V_ref =
  V_s,EEDI·(P_ME/P_S,EEDI)^(1/3) from a sea trial.
- IMO Resolution MEPC.328(76), *2021 Revised MARPOL Annex VI* —
  Reg 24 required EEDI = (1 − X/100)·a·b^(−c) with Table 1 reduction
  factors and Table 2 a/b/c parameters (transcribed in NOTES.md);
  Reg 25 required EEXI = (1 − Y/100)·reference line with Table 3
  Y factors; Reg 28 required annual CII = (1 − Z/100)·CII_R.
- IMO Resolution MEPC.352(78) (CII Guidelines G1) §4 — attained
  CII = M/W, M = ΣFC_j·C_Fj, W = Capacity·D_t; Capacity = DWT for
  bulk/tanker/container/gas/LNG/general-cargo/reefer/combination,
  GT for cruise/ro-ro cargo/ro-ro passenger.
- IMO Resolution MEPC.353(78) (CII reference lines G2) — CII_ref =
  a·Capacity^(−c); Table 1 a/c values transcribed verbatim.
- IMO Resolution MEPC.354(78) (CII rating G4) — dd vectors and the
  four boundaries superior/lower/upper/inferior = exp(d1..d4)·
  required CII; Table 1 exp(d1..d4) values transcribed verbatim.
- IMO Resolution MEPC.338(76) (CII reduction factors G3) Table 1 —
  Z = 5 % (2023), 7 % (2024), 9 % (2025), 11 % (2026); 2027-2030 not
  yet set by the Organization.
- Verification: all seven PDFs fetched from the official IMO CDN
  (HTTP 200, page counts checked); formulas read off 320 dpi page
  renders, parameter tables transcribed from 160-170 dpi renders and
  cross-read against the text layer.  Page anchors are quoted inline
  above; the coefficient tables are transcribed verbatim in
  `energy_efficiency.py`.
- DECLARED SCOPE BOUNDARIES: conventional single-/dual-fuel
  mechanical propulsion only — the guidelines themselves declare the
  formula may not apply to diesel-electric, turbine or hybrid
  propulsion (except cruise passenger and LNG carriers), and this
  module refuses those rather than guessing; the P_AE approximation
  is implemented only for the two ship types the guidelines name;
  CII required values for 2027-2030 are refused (Z not yet set);
  probabilistic damage stability (SOLAS 2009) remains out of scope.
- Owner approval: "继续做功能" → chose EEDI/EEXI/CII (2026-12-05).

**Adding a formula:** propose the source, owner approves, this section is
amended first, implementation second. A formula without a whitelisted
source must not be merged.

## 6. Applicability guards

- Every empirical formula declares its applicability range (Froude number,
  form-coefficient ranges, size range) as data next to the implementation.
- Out-of-range input **raises an error** with the violated bounds — the
  module refuses, it does not extrapolate silently.

## 7. Scope boundaries, product architecture & red lines

OpenHull is an **AI-first, open, transparent naval-architecture
engineering platform** with a dual mission: **enable complete beginners,
students, and shipyard apprentices to learn how to design and build a
ship from zero, while serving practicing naval architects in real
production workflows** — delivering full commercial-grade engineering
capability plus AI-native and educational capabilities commercial tools
lack, without ever relaxing the scientific guarantees of §1–§6:

- **No in-core viscous CFD (external CFD bridge IS in scope)**:
  Resistance and propulsion rely on §5-whitelisted empirical/statistical
  methods, and linear seakeeping relies on strip theory or optional
  `capytaine` BEM (`openhull[seakeeping]`). Heavy RANS/VOF solvers
  (e.g. OpenFOAM, STAR-CCM+) remain external coupling targets, never
  in-package hard dependencies; exporting watertight STL/IGES parametric
  hull batches for external CFD pre-processing IS in scope.
- **Universal 3D hull modeling (beyond `y(x,z)` & Lackenby-only)**:
  Multi-patch 3D parametric NURBS surfaces $P(u,v) = (x,y,z)$, explicit
  feature/crease curves (keel, stem, stern, chine/knuckle, sheer),
  symmetric, asymmetric, and multihull vessels, parent-hull transforms
  (Lackenby), external offsets/chine/multi-patch IGES import,
  least-squares B-spline approximation fitting, 3D B-spline FFD lattice
  deformation, multi-ship-type parametric hull templates with modular
  bow/stern assembly, and developable-surface / 2D plate unfolding are
  all in scope, **provided** geometry invariants and surface/hydrostatic
  consistency anchors pass in tests and any approximation or sampling
  tolerance is explicitly reported.
- **Full naval-architecture engineering breadth**:
  Multi-ship-type sizing and weight balance (beyond bulk carriers),
  arbitrary trim/heel hydrostatics and floating equilibrium, free-trim
  large-angle intact stability (`GZ`/`KN`) and IMO criteria, 3D
  compartments/tanks, sounding tables and loading conditions,
  deterministic damage stability, longitudinal hull-girder strength
  (weight/buoyancy distribution, still-water shear/bending, rule wave
  bending, section modulus), multi-ship resistance/propulsion
  (displacement, planing, multihull, cavitation checks), and basic
  maneuvering indices are all in scope once authoritative sources enter
  §5 and pass independent anchor tests. Heavy shipyard production
  outfitting/piping shop drawings and formal classification-society
  plan-approval workflows remain out of scope.
- **AI-first tri-surface product form & dual modes**:
  One deterministic Python/NumPy core powers **three first-class
  surfaces** sharing a **Local Workspace** (lightweight object handles
  such as `hull_id` and live state sync):
  1. **MCP Server + Skills (`openhull[mcp]`)**: primary interface for
     external frontier AI agent harnesses. OpenHull does **not** build a
     brittle custom multi-turn agent-orchestration harness; external
     agent harnesses drive OpenHull via deterministic MCP tools.
  2. **CLI + YAML taskbooks**: stable scripting, batch, and CI contract.
  3. **Offline-capable Local Web GUI (`openhull gui`)**: lightweight
     local HTTP/WebSocket + Three.js 3D / 2D Canvas/SVG workbench
     (optionally wrapped in a thin desktop shell) — works 100% offline
     in air-gapped shipyards and university labs, stays live-synced
     when external MCP/CLI tools modify workspace state, supports
     single-file HTML 3D snapshot export, and may include an optional
     read-only Q&A / glossary explainer sidebar (zero tool-calling
     harness). The GUI is a thin view layer and must never alter core
     numerics or bypass §5/§6 guards.
  All three surfaces support two official operating modes over the same
  verified core:
  - **Teaching & Apprentice Mode (`teaching`)**: zero-to-shipbuilder
    interactive progression, live 3D ↔ 2D drawing highlighting,
    plain-language + textbook formula walkthroughs, interactive
    trim/stability experimentation, and textbook-traceable calculation
    books (`calcbook`).
  - **Engineering & Production Mode (`engineering`)**: compact
    high-throughput batch payloads, real-ship/IGES ingestion,
    multi-condition compliance matrices, multi-view CAD lines-plan
    layouts, layered DXF / multi-patch IGES / STEP / STL deliverables,
    and engineering audit reports.
- **Provenance, honesty & cleanroom IP red lines (non-negotiable)**:
  - No estimated number may be presented as published data; provenance
    tags, declared approximations, and §6 applicability refusals are
    mandatory across MCP, CLI, GUI, calculation books, examples, and
    reports.
  - **Cleanroom MIT discipline**: zero reverse-engineered proprietary
    code, binary offsets/addresses, proprietary magic constants, or
    copyleft (GPL/AGPL) source code may enter the public repository.
    Commercial naval-architecture software may be used **only** as an
    external black-box numerical oracle to benchmark output accuracy on
    shared test hulls.

## 8. Code standards

- Python ≥ 3.11, managed with uv, src layout (`src/openhull/`).
- **Lean, explicit dependencies**: core runtime packages are `numpy`,
  `matplotlib`, `ezdxf`, `pyyaml`, and `geomdl`. Optional extras
  (`capytaine` as `openhull[seakeeping]`, `mcp` as `openhull[mcp]`, and
  lightweight local web GUI server/wrapper packages as `openhull[gui]`)
  must be imported lazily and must never become hard dependencies of
  core calculations — no heavy desktop CAD/Qt/Electron monoliths in
  core. Dev/test tools are `pytest` and `ruff`. Core numerics
  (integration, geometry transforms, hydrostatic/stability/strength
  solvers, empirical models) remain implemented in-package so every
  step stays auditable.
- Type annotations on every public function; dataclasses validated at
  construction (e.g. `Cb = 1.5` must raise, with an explanation of why
  the value is invalid — constraint plus physical/mathematical reason).
- **Selectable algorithms**: every computational module exposes its
  methods as named algorithms behind a registry (strategy pattern).
  Each algorithm carries a stable id, its whitelist citation, and its
  applicability range as data, so task books, AI agents, and the GUI
  can select algorithms per design step and flag out-of-range choices.
  The default algorithm per step is pinned in the task book or the
  module default.
- **Agent Experience (AX), workspace handles & explainability contract**:
  every computation is a pure deterministic function over validated
  dataclasses, and every result is JSON-serializable with traceable
  `AuditTrace` metadata (formula IDs, §5 citations, units, assumptions,
  intermediate quantities, and §6 guard verdicts) supporting both
  `teaching` and `engineering` response profiles — no black-box
  outputs. Validation and refusal errors must always state machine- and
  human-readable constraints plus physical/mathematical reasons so
  beginners learn *why* and external AI agents self-correct reliably.
  MCP/CLI/GUI exchange lightweight workspace handles (`hull_id`) rather
  than flooding LLM context windows with raw 3D vertex arrays, and
  workspace mutations emit live refresh events to the local GUI.
- NumPy arrays for offsets, control nets, meshes, Bonjean tables, and
  hydrostatic series.
- Every public function docstring states: purpose, inputs, outputs, and
  the unit of every quantity.
- **Three-tier verification ladder**: every computational or geometry
  module ships pytest coverage across (1) analytical closed-form shapes
  and boundary/refusal values, (2) internal self-consistency / dual-path
  cross-checks, and (3) published or real-ship benchmark anchors with
  explicit asserted numbers.
- Programs are deterministic: no hidden globals, no time- or
  machine-dependent results.

## 9. Repository discipline

- Git operations happen in this repository root only.
- Internal notes, work logs, and plans live outside the repository and are
  never committed or pushed.
- Anything pushed must meet the release checklist: professional naming,
  community-facing tone, cleanroom MIT compliance (no proprietary binary
  references or non-permissive third-party code), and no personal notes,
  private paths, account names, or credentials.
- Commit messages follow Conventional Commits
  (`feat:`, `docs:`, `test:`, `chore:` …).
- A task is closed only when its acceptance numbers pass, tests are green,
  and the internal log/status files are updated.

## 10. Communicating with the owner (plain naval-engineering language)

The project owner is a **naval architect**, not a computer-science or
software-engineering specialist. Unexplained programming jargon obscures
engineering progress and slows decisions. Every human collaborator and AI
agent reporting to the owner **must** obey these rules:

- **Ship-engineering impact first, plain language always**: explain what
  changed in terms of ship geometry, hydrostatics, stability, speed,
  strength, drawings, or user workflow — never bury the conclusion inside
  implementation mechanics.
- **No naked programmer jargon**: never drop unexplained CS/tooling terms
  (e.g. `dataclass`, `registry`, `bisection`, `JSON payload`, `handle`,
  `WebSocket/SSE`, `diff`, `CI`, `lint`, `regression`, `tetrahedra`,
  `Newell normal`, `cleanroom`, `AST`) without immediately translating what
  they mean in everyday or naval-architecture terms. If a file path or
  code symbol must be named for precision, pair it immediately with one
  plain phrase explaining what part of the ship tool it is.
- **Default 4-part owner report structure**:
  1. **What problem was solved / what capability changed** (in plain
     naval-engineering terms);
  2. **Which files/modules were touched and what each does** (plain phrase
     next to every path);
  3. **What numbers were checked and what gaps remain** (which benchmark
     hull or analytical shape, errors in `mm`/`m³`/`%`, and any remaining
     risks or limitations);
  4. **What needs the owner's decision** (clear numbered choices with
     practical pros and cons, never shifting software jargon onto the
     owner to decode).
