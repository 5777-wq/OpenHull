# Validation

> OpenHull treats validation as the spine of the project: every computed
> quantity is asserted against a published benchmark or an owner-ratified
> anchor, and every approximation is declared next to its number.
> Benchmarks and data sources: [`examples/data/DATA_SOURCES.md`](examples/data/DATA_SOURCES.md).
> Binding conventions: [`AGENTS.md`](AGENTS.md) (tolerances in section 4).

Status: **stages 1–2 complete** (dimensions + hydrostatics core +
parametric hull generation on real offsets); stage 3 in progress —
stability pillar complete (3.4/3.5/3.5b), resistance estimation
(3.1, Ayre), propulsion factors with the service-speed solver (3.2),
and the propeller module (3.3): Burrill cavitation check, the
Wageningen B-series open-water regression and the optimum-propeller /
terminal-design engine.  279 tests green.
`openhull run` reproduces the chain end to end — dimensions,
hydrostatics, the large-angle GZ curve, the general criteria verdict
and the weather criterion (with `requirements.kg_m` and the
`constraints.stability.weather_criterion` windage block in the task
book).

## Stage-1 acceptance summary (TB-001 / JBC-anchored)

Each quantity is reported separately, per AGENTS.md section 4.

### Main dimensions (task 1.2, chain estimation)

Back-inference from the task-book deadweight (owner-ratified 149,920 t)
against the JBC dimensions:

| Quantity | JBC | Computed | Error | Tolerance |
|---|---|---|---|---|
| Lpp | 280.0 m | 272.4 m | −2.7 % | ±5 % |
| B | 45.0 m | 45.40 m | +0.9 % | ±5 % |
| T | 16.5 m | 16.81 m | +1.9 % | ±5 % |
| D | 25.0 m | 24.32 m | −2.7 % | ±5 % |
| Cb | 0.8580 | pinned by task book | — | ±0.02 |

### Weight–buoyancy balance (task 1.3)

| Check | Result | Criterion |
|---|---|---|
| Balance convergence | 3 passes, final imbalance 0.018 % | \|W−B\|/W ≤ 0.1 % (Eq. 3-27) |
| Displacement reproduction | 181,306 t vs anchor 182,829.1 t → **−0.83 %** | < 1 % |
| Norman coefficient | 1.16 (> 1, physically required) | sanity |
| Method anchor (zero circularity) | Xie Yunping worked example: steel 7,384 t cubic / 7,378 t exponent, reproduced exactly | published numbers |

### Hydrostatics (task 1.4, fitted stage-1 parent hull)

| Quantity | Benchmark | Computed | Error | Tolerance |
|---|---|---|---|---|
| Displacement volume, design draft | 178,369.9 m³ [NMRI] | 178,741.5 m³ | **+0.21 %** | ±1 % |
| KM = KB + BMT | 18.59 m [NMRI GM 5.30 + KG 13.29] | 18.590 m | **+0.000 %** | ±2 % |
| Cb | 0.8580 [NMRI] | 0.85975 | +0.0018 | ±0.005 |
| LCB | +2.5475 %Lpp [NMRI] | +2.5397 %Lpp | −0.008 %Lpp | declared |
| Integrator self-proof | box hull + parabolic hull, closed forms | exact | < 1e-9 | — |
| Cross-flux (Bonjean vs waterline path) | — | −0.001 % | declared | — |

TPC / Aw / KB / LCF have **no published JBC values** (NMRI publishes
none), so per AGENTS.md section 3 they carry definition-identity tests
and closed-form self-proof instead of benchmark assertions; their
benchmark check is scheduled with the real offset tables (stage 2.6).

### Initial stability and floating attitude (task 1.5)

| Check | Result | Criterion |
|---|---|---|
| GM at full load (KG 13.29 m) | 5.300 m vs 5.30 m [NMRI] | ±5 % / 0.05 m |
| JBC ballast condition [NMRI] (never used in any fit) | 89,185.9 m³ at drafts 10.015/7.215 m recovered as 9.942/7.145 m | −0.7 % / −1.0 % |
| Box-hull trim vs closed form | exact to 1e-3 | self-proof |

The GM number is arithmetic on the KM anchor (KM was fitted to
GM + KG in task 1.4, declared circularity). The **ballast condition is
the non-circular check**: those drafts never entered any fit.

### Freeboard (task 1.6)

> Wired into `run` on 2026-09-30 (round-9b): the summary JSON
> (`freeboard`), the console and report §1 now carry this check on the
> balance dimensions; see item 34 for the wiring checks.

| Check | Result |
|---|---|
| Rule minimum (plain type B, ICLL 1966 as transcribed in Lin Yan Table 3-9) | 6,555.8 mm (F0 4,397 + f2 575.5 + f3 1,583.3) |
| Actual freeboard (TB-001: D − T) | 8,500 mm |
| Verdict | **PASS**, margin 1,944 mm |

Table 3-9 was visually verified against the scanned original (rendered
PDF page) before implementation: all 36 rows × 2 columns match, zero
OCR errors.

### Parent-hull transform (task 2.3, Lackenby method)

| Check | Result | Criterion |
|---|---|---|
| Loader: Series 60 parent Cp total / fore / aft (DTMB 1712 printed values 0.805 / 0.861 / 0.750) | 0.8033 / 0.8564 / 0.7501 | ±0.005 each |
| Identity: zero request returns the parent bit-for-bit | exact (array equality) | diff = 0 |
| Transform function closure (parabolic curve y = 1−u²) | Cp 2/3, x_bf 3/8, K² 1/5, B_f 3/5 — printed B_f formula (5-41) equals the moment integral of the shift field | analytic |
| Parallel body fixed at dl = 0 | shift field ≡ 0 on the detected parallel body | by construction (tested) |
| ΔCb = +0.02 on the carried table (acceptance case) | +0.0200 achieved, LCB drift 0.0017 %L | ±0.005 / ±0.02 %L |
| Pure LCB shift +0.5 %L | volume drift −0.00005 Cb | ±0.001 |
| Hydrostatics module re-check on the transformed table | agrees with the table-layer Cb | ±5e-4 |
| Series 60 → JBC demonstration (Cb 0.8580, LCB +2.5475 %L) | lands at 0.8579 / +2.5429 %L in two serial sub-transforms (14 iterations) | demonstration, loose band |
| Cm held through every transform | 0.990582 unchanged | exact |

**How to read the anchors**: the DTMB 1712 prismatic coefficients are a
genuine non-circular anchor (printed in 1963, never entered the code);
the parabolic closure pins the textbook formulas against transcription
errors; the identity check is the natural regression test of a shift
method. The Series 60 → JBC run demonstrates the pipeline reaches an
independent modern benchmark from a 1963 parent without refitting
anything.

### Numerical fairness checks (task 2.5)

| Check | Result | Criterion |
|---|---|---|
| Digitised Series 60 parent (known fair, DTMB 1712 Table 7) | **zero issues** over 27 waterlines × 21 stations | plan acceptance: no false alarms |
| Calibration basis | parent's max measured curvature contrast 12.2 (dimensionless, Lpp²/B scale); absolute alarm floor set to 25 (~2×) | margin test: max contrast < 0.7 × floor |
| Planted single-point spike (+0.06 B at one bow station) | flagged as curvature jump at the right waterline and station | must catch the guilty |
| Planted slope kink (+0.15 m per station ramp) | flagged as curvature jump | must catch the guilty |
| Planted lobe break (plateau dent −0.05 B) | flagged as non-monotonic | must catch the guilty |
| Planted parallel-body wobble (−0.06 m inside the run) | flagged as parallel wobble | must catch the guilty |
| Smooth bulb bump on a low waterline (fair feature) | no alarm (contrast below floor; monotonicity scoped out below 0.5 draft) | no false alarms |
| Real-ship demo (94 m coastal ship, owner's DXF rebuild) | rebuild verified cell-by-cell against the authoritative printed table (273/273 match after 4 printed-sheet corrections); checker reports no mid-body defects (an earlier "3 stern-bottom flags" report was an artefact of the demo grid's z=0 left-fill, retracted) | verification |

### Mother-ship chain on real offsets (task 2.6)

The `openhull run` hull is now built from REAL tabulated offsets: the
packaged digitised Series 60 parent (byte-identical to the examples
CSV, pinned by test; ships inside the built wheel), affine-scaled onto
the balanced task-book dimensions, then Lackenby-transformed onto the
task-book block coefficient.

| Check | Result | Criterion |
|---|---|---|
| Chain at JBC dimensions/targets: displacement volume | within ±1 % of 178,369.9 m³ [NMRI] | ±1 % |
| Chain Cb | 0.8578 vs 0.8580 [NMRI] | ±0.005 |
| Chain KM (CLI end-to-end) | 18.698 m vs 18.59 m [NMRI] → **+0.58 %** | ±2 % |
| Chain LCB | +2.5411 %L vs +2.5475 [NMRI] | ±0.02 %L |
| Affine scaling invariants | coefficients unchanged; half-scale ship displaces exactly 1/8 | exact |
| Bonjean ×-integration vs hydrostatics volume on the chain table | agrees | rel 1e-4 |
| CLI determinism (same task book, two runs) | identical output | equality |
| Packaged data file ships in the built wheel | verified by wheel inspection | — |

TPC / Aw / KB / LCF still have **no published JBC values**; they are
now computed on the real-offsets chain and carry definition-identity
tests plus the cross-flux check.

### Static stability curve (task 3.4)

`gz_curve` computes l(φ) by the equal-displacement method (Ship Theory
vol. 1, sec. 5-2): per heel angle the equal-volume heeled waterline is
found by iterating its centreline crossing (the book's update
z_i += dΔ/(w·A_Wφ), bracketed bisection as fallback), with per-station
immersed areas and moments from exact polygon clipping of the tabulated
sections (the Vlasov integrals of Eq. 3-41, realized without
draft-direction quadrature).  Formula pages 45/88–91/102–103 were
visually verified against the scanned original before implementation.

| Check | Result | Criterion |
|---|---|---|
| Wall-sided box hull vs closed-form GZ(φ) | exact to 1e-8 at 10/20/30/40° | analytic (derived from Eq. 5-1 with z_i = T) |
| Box equal-volume crossing | z_i = T recovered to 1e-6 | analytic |
| Origin slope of the JBC curve | GZ(5°)/sin 5° = GM within **0.04 %** | sec. 5-5 identity (Eqs. 5-15/5-16) |
| Volume conservation at every angle | worst residual ≤ 0.05 % | sec. 5-2: ε ≤ 0.1 % of Δ |
| KM consistency of the chain used | 18.592 m vs 18.59 m [NMRI] | ±2 % (task 2.6 band) |
| Curve characteristics (chain, KG 13.29 m, Δ 182,829.1 t) | max 2.56 m at 31.0°, vanishing 69.4° | qualitative (single hump, closes in range) |
| Published JBC comparison — Hussain & Amin (2021), JMSA 20(3), Table 7 (MAXSURF, plain hull, full load): max 3.309 m at 40.9° | ours 2.56 m at 31.0° | **demonstration band only** (pinned 25–45° / 2.2–3.4 m) |

**Why the published GZ is a demonstration band, not a ±5° anchor.**
The paper analyses the real JBC lines; the OpenHull hull is the declared
Series 60 + Lackenby approximation, with the topside above the design
draft closed wall-sided up to the deck — and the 30–50° range of the
GZ curve is dominated by exactly that geometry.  The paper's KG is
unpublished (its GM 5.702 m implies ≈ 13.0 m against our KM; we use the
NMRI 13.29 m); re-running our geometry at their implied KG still puts
the maximum near 31°, so the angle difference is hull-model, not
loading.  The comparison is retained as a wide regression band and the
zero-circularity acceptance rests on the box closed form and the
sec. 5-5 slope identity.  Candidates to tighten it later: an
authoritative JBC stability source, or real topside geometry from the
JBC IGES.

### Intact stability criteria (task 3.5)

`intact_stability_criteria` evaluates IMO 2008 IS Code Part A 2.2
(general criteria; text verified verbatim against a public reproduction
of the code, imorules.com, 2026-09-21 — cross-checked with Xie
Yunping's domestic GM ≥ 0.15 m and the Ship Theory vol. 1 table 4-5
requirements column).  Areas integrate the free-surface-corrected arm
curve on a 2.5° grid (Simpson; trapezoid on a terminal partial panel);
free-surface arms follow Ship Theory vol. 1 sec. 5-4 with the 50 %-fill
rule.

| Criterion | Required | TB-001 chain (Δ 182,829.1 t, KG 13.29 m) | Verdict |
|---|---|---|---|
| 2.2.1(a) area 0–30° | ≥ 0.055 m·rad | **0.748 m·rad** | PASS |
| 2.2.1(b) area 0–40° | ≥ 0.09 m·rad | **1.181 m·rad** | PASS |
| 2.2.1(c) area 30–40° | ≥ 0.03 m·rad | **0.433 m·rad** | PASS |
| 2.2.2 static lever at ≥ 30° | ≥ 0.2 m | **2.554 m** | PASS |
| 2.2.3 angle of maximum lever | ≥ 25° | **31.0°** | PASS |
| 2.2.4 initial GM0 | ≥ 0.15 m | **5.306 m** | PASS |

| Check | Result | Criterion |
|---|---|---|
| Verdict agreement with the published JBC analysis (Hussain & Amin 2021, Table 7) | identical: all PASS there and here; their areas 0.781/1.319/0.555 m·rad vs ours 0.748/1.181/0.433 (ratios 0.96/0.90/0.78 — the task 3.4 geometry-model attribution applies) | demonstration |
| Rectangular-tank free-surface arm vs closed form δl = w1·V·tanφ·b²/(12·h)/Δ | exact to 1e-12 at 5/10/20/30° | analytic (sec. 5-4, wall-sided prism at 50 % fill) |
| Flooded tank reduces GM0 by Eq. (4-38) and every area | verified | consistency |
| Down-flooding at φf < 30° drops criterion (c) and re-targets (b) and 2.2.2 | verified | 2.2.1 literal text |
| CLI end-to-end (balanced hull) | all six PASS; areas 0.718/1.074/0.356 m·rad; GM0 5.400 m | determinism |

The severe wind and rolling criterion (IS Code 2.3) is implemented in
task 3.5b — see its section below.

### Severe wind and rolling criterion (task 3.5b)

`weather_criterion` evaluates IS Code part A 2.3. Sources: the
criterion text, formula images and the X1/X2/k/s tables were verified
verbatim against a public reproduction of the code (imorules.com,
2026-09-21) and cross-checked table-by-table against IMO Resolution
A.562(14) (official IMO CDN copy) — which also restores the B/d = 3.3
→ 0.84 X1 row the reproduction omits and pins the normative area
definitions of figure 2.3.1. TB-001 windage inputs are task-book
declared ([ASSUMED] hull-side area 2,380 m², deckhouse neglected —
unconservative direction; [DERIV] Z = 12.5 m; [NMRI] Lwl = 285 m).

| Check | Result | Criterion |
|---|---|---|
| 2.3.4 chain vs independent hand evaluation (X1, X2, k, r, s, C, T, φ₁) | X1 0.9445, X2 1.000, k 1.0, r 0.6133, s 0.0636, C 0.3132, T 12.24 s, **φ₁ 20.33°** — all match the hand calculation | analytic |
| 2.3.2 wind levers | lw1 = 8.36 mm (hand value exact), lw2 = 1.5·lw1 | 2.3.2 formula |
| TB-001 chain (Δ 182,829.1 t, KG 13.29 m) | φ₀ 0.090°, deck edge 20.8°, roll-back −20.2°, θ₂ 50°, **area a 0.345 vs b 1.527 m·rad** | all three verdicts PASS |
| Area integrals under grid refinement (2.5° → 1.25°) | change < 2 % (a) / < 1 % (b) | convergence |
| Bilge keels (Ak 200 m² → k < 1) reduce φ₁ | verified | table behaviour |
| 2.3.5 guards (B/d ≥ 3.5, KG/d−1 ∉ −0.3…0.5, T ≥ 20 s, P > 504 Pa) | refuse with citation | constitution §6 |

**Anchor honesty**: no published JBC weather-criterion evaluation
exists to our knowledge, so — like TPC/KB/LCF in task 1.4 — the
binding acceptance is the independent hand evaluation of the whole
2.3.4/2.3.2 chain plus the exact identities (lw2 = 1.5·lw1, the φ₀
intercept, the θ₂ 50° cap), not an external number. The windage area
is the dominant declared assumption; the verdict margins are wide
(b ≈ 4.4 × a), but a deckhouse estimate would scale lw1 and must be
re-run when the general layout defines it.

### Resistance estimation — Ayre method (task 3.1 v1)

`ayre_effective_power` implements the Ayre method as transcribed in
Ship Theory vol. 1 section 7-1 (Eqs. 7-21..7-27, tables 7-5/7-6/7-7a/b,
figure 7-3).  The C₀ chart is digitised (mid-family curves
L/Δ^(1/3) = 4.88..6.41, V/√L stations 0.50..1.30, reading tolerance
±4 units) and the speed-length ratio uses knots/√ft — the worked
example pins both (14 kn on 122 m → 0.70, not 1.27).

| Check | Result | Criterion |
|---|---|---|
| Table 7-8 worked example (Lbp 122 m, Δ 11,970 t, Cb 0.721): C₄ | **441.3 / 400.7** vs published 441 / 401 | reproduction |
| Table 7-8 effective power | **1862 / 2522 kW** vs published 1860 / 2521 (errors +0.1 % / +0.0 %) | §4 allows +10…15 % |
| Fuller-ship sign flip at 15 kn (Cb 0.721 > Cbc 0.705 → Eq. 7-22 negative, LCB penalty suppressed) | verified | correction rules |
| Guard: JBC service speed 14.5 kn → V/√L = 0.478 < 0.50 | refused with the value | §4 band + §6 |
| Guard: L/Δ^(1/3) outside 4.88..6.41, LCB offset > 2 %L | refused | §6 |

Holtrop & Mennen (the whitelisted method for the JBC band) stays a
registered placeholder until its source paper arrives; JBC-band
resistance validation is therefore scheduled with it.  The digitised
C₀ band (L/Δ^(1/3) 4.88..6.41) covers the table 7-8 example and
typical merchant ships; the remaining chart curves are declared
future data-entry work, and the module refuses outside the band.

### Propulsion factors and service speed (task 3.2)

`propulsion_factors` implements the Holtrop wake/thrust-deduction
correlation as transcribed in Ship Theory vol. 2 sections 5-2/5-3
(Eqs. 5-38..5-52, visually verified against the scanned original
pages, 2026-09-21); `solve_service_speed` inverts it against the
task 3.1 effective-power curve.  Published anchor: DTMB Report 1712
(public domain) — Table 39 supplies the 600-ft-LBP ship of the
Series 60 Cb 0.80 parent (B 92.31 ft, T 36.93 ft, Δ 46,717 long tons,
propeller D 26.03 ft, LCB 2.5 %L forward) and Table 31 its measured
self-propulsion results (model 4214W, the hull OpenHull digitised in
task 2.1).

| Check | Result | Criterion |
|---|---|---|
| Factors (600-ft ship) | w 0.315, t 0.196, ηh 1.175 | physical bands |
| Implied open-water efficiency ηD_pub/(ηR·ηh), 14→17 kn | 0.666 / 0.661 / 0.650 / 0.632 — inside the open-water band, drift < 6 % | consistency vs measured propulsion |
| Speed reproduction from published SHP (ηo calibrated once at 14 kn) | 15 kn −0.03, 16 kn +0.08, 17 kn +0.32 | ±0.5 kn (§4) ✓ |
| Speed reproduction at 14 kn | −0.71 kn | asserted ≤0.75 with declaration: the digitised figure 7-3 knee region (V/√L 0.55-0.60) is the chart-reading tolerance peak |
| Power unreachable inside the Ayre band / bad ηo / bad screw | refused | §6 |

## Declared circularities and approximations

These are features of the current stage, not hidden weaknesses:

1. **Deadweight 149,920 t and η_dw = 0.82** are owner-ratified task-book
   assumptions (JBC is a virtual benchmark; NMRI publishes no deadweight).
2. **Weight coefficients** (steel/outfit cubic coefficients, machinery
   share) are calibrated to the JBC neighbourhood — the standard
   parent-ship practice, declared in the module.
3. **KM anchor**: the fitted parent hull is fitted to GM + KG, so the GM
   check is a consistency check; the non-circular geometry checks are
   the ballast condition (above) and the textbook steel-weight example.
4. **Statistical ratios** L/B = 6.0, B/T = 2.7, L/D = 11.2 are provisional
   (inside the Lin Yan Table 4-3 band for double-hull bulk carriers);
   they are replaced when the owner's design-practice literature provides
   regression values (Watson 1977 is registered, awaiting the source).
5. **Stage-1 parent hull** is an analytic fit (Cb, Cm, LCB, KM anchors);
   waterlines are geometrically similar families, the bulb overhang
   (L_WL = 285 m > L_pp) is not modelled, Cw = 0.916 is a fit product.
   Real offsets replace it in stage 2.6 without touching this code.
6. **Freeboard v0.1** assumes flush deck, standard sheer, no
   Regulation-27 reductions (the conservative side); the Cb at 0.85 Ds
   uses the design Cb (the waterline table stops at the design draft).
7. **First-order algebra, table-layer convergence.** The Lackenby
   transform neglects second-order terms (as the textbook does); the
   achieved Cb/LCB are therefore measured on the carried offsets table
   after each pass and the requested increments are corrected
   iteratively (≤ 8 passes per sub-transform, 0.8 damped). Large
   changes (|dCp| > 0.035) are split automatically into serial
   sub-transforms. Residual vs goal at convergence: ≤ 1e-4.
8. **Linear interpolation when carrying sections.** Sections are moved
   by interpolating the parent offsets at the shifted station (the
   textbook's higher-precision method); the digitised grid is 21
   equal stations over a table published at 20 + half-stations, and
   the transom-stern AP section (non-linear between waterlines) is
   under-integrated by linear interpolation — visible in the loader
   anchor margin (−0.0017 Cp) and accepted at ±0.005.
9. **Parallel-body detection** uses a 0.05 % band on the area curve
   peak (Series 60: l_pf 0.42, l_pa 0.20 of the half length); it can
   be overridden by explicit dl targets only.
10. **GZ curve approximations (task 3.4).** Sections run wall-sided
    from the top tabulated waterline to the deck (the offsets grid
    ends at the design draft; consistent with the flush-deck freeboard
    assumption of task 1.6); trim coupling is neglected (the textbook's
    own sec. 5-1 assumption); the dynamic arm is accumulated
    trapezoidally over the 10° grid.
11. **Criteria approximations (task 3.5).** TB-001 declares no earlier
    non-weathertight opening, so the 2.2.1 areas run to 30°/40°
    (flooding_angle_deg is a task-book input); free-surface arms are
    exact only for prismatic rectangular tanks (the sec. 5-4 50 %-fill
    rule); criterion areas integrate the 2.5° corrected-arm grid
    (trapezoid on any terminal partial panel).
12. **Weather criterion approximations (task 3.5b).** The TB-001
    windage area is the hull side only (Lpp × freeboard; the aft
    deckhouse is neglected — unconservative direction, task-book
    declared); the negative-heel branch of the arm curve uses the odd
    symmetry of the static stability curve; the area integrals run on
    a 1.25° trapezoidal grid (convergence-tested); Lwl falls back to
    Lpp when the task book omits it (TB-001 carries the NMRI 285 m).
13. **Ayre method approximations (task 3.1 v1).** The C₀ chart is
    hand-digitised (±4 units, anchor-checked against the table 7-8
    example) for the L/Δ^(1/3) = 4.88..6.41 curves only, and the
    V/√L band is 0.50..1.20; the standard-LCB table turns aft above
    V/√L ≈ 0.82 (stored signed); the result includes the method's
    inherent ~8 % appendage/air allowance (Eq. 7-27 divides it out
    for the bare hull); twin-screw LCB sign handling beyond the
    table-7-5 single-screw column is unvalidated (tests use single).
14. **Propulsion approximations (task 3.2).** The textbook
    transcription of the Holtrop correlation is implemented as
    printed (three declared divergences from other published
    renderings — see AGENTS.md section 5); the form factor (1+k),
    Cstern and the open-water efficiency ηo are declared inputs
    (ηo passes to task 3.3); ηR defaults to the book's no-data
    value 1.0 (Eq. 5-50); the wake/thrust factors of this
    correlation do not depend on speed, so ηD is constant along the
    speed solution; the seawater kinematic viscosity is fixed at
    1.18831e-6 m²/s (15 °C).
    **Correction (2026-09-30 read-through, round 9).** The wetted
    surface of the 5-38 auxiliary chain had been transcribed with a
    LINEAR Cm; the book prints sqrt(Cm) (vol. 2, p.59, rendered-scan
    re-check — the 2026-09-21 page pass missed the radical), agreeing
    with the 1982 paper and the independent holtrop module.  The code
    now follows the printed form; a cross-module identity test pins
    S(propulsion) = S(holtrop) for the same hull.  The DTMB 1712
    anchors barely move (this ship's Cm 0.994 → S +0.3 %): w 0.3153,
    t 0.1956, ηh 1.1749; implied ηo 14→17 kn = 0.6664/0.6614/0.6494/
    0.6324; speed reproduction from the published SHP at the 14 kn
    ηo calibration: 15 kn −0.06, 16 kn −0.01, 17 kn +0.15 (was
    −0.03/+0.08/+0.32), 14 kn −0.71 (unchanged, chart-knee
    declaration stands).  All inside the declared bands.
15. **Burrill cavitation check (task 3.3, stage 1).** The limit
    line τc(σ) is carried at the book's own four chart-read anchor
    points (tables 6-2 and 8-29; the module refuses σ outside
    0.387..0.483, i.e. the anchors ± 0.002 print precision, with
    linear extension across that band only).  The two book figures
    (6-20 / 6-22) are re-printings of the same commercial line and
    the four points blend them; the printed Eq. 6-16 relation is
    A_P = A_E*(1.067 − 0.229 P/D) — the division rendering seen in
    some transcriptions contradicts the table 6-2 arithmetic and is
    not used.  Sigma may follow either book convention (with or
    without the vapour pressure subtracted); both book examples are
    reproducible.  Extending the line to the full σ range needs a
    verified full-curve source (data-acquisition backlog).
16. **B-series open-water regression and design engine (task 3.3).**
    The open-water model is the Wageningen B-series regression of
    Bernitsas/Ray/Kinley, U-M Report No. 237 (May 1981), page-
    referenced coefficients; acceptance = the report's own figure 41
    overlay plus two independent referees (table 8-12 optimum-line
    ηo within 1.5 %; NMRI MP687 measured table, mean |dηo| < 4 %,
    declared B-vs-AU cross-family and model-scale-Rn caveats).
    Family difference is physical: at equal (J, P/D) the B series
    carries ~13 % less thrust than the AU chart readings while ηo
    agrees — the design engine balances thrust anyway.  The
    table 8-12 terminal design run with B5-50 reproduces the book
    (AU5-50) attainable speed to 0.07 kn (16.04 vs 16.11 kn,
    tolerance ±0.15); the fixed 0.50 area honestly reports a
    cavitation shortfall at this design point (required ≈ 0.62,
    consistent with the book's AU5-65 needing 0.642).  The Rn
    correction's logarithm base is stated as an assumption
    (log10); the report's own "not fully reliable at the extremes"
    caveat is inherited at the domain corners.  TB-001 itself sits
    BELOW the Ayre speed-length band at 14.5 kn (V/√L = 0.486), so
    its CLI propeller design block skips with a declared reason
    until a whitelisted effective-power source covers that band.
17. **Design-space scan (task 3.6).** The scan orchestrates only
    whitelisted methods; a candidate refused by any method is
    recorded at its refusing stage (nothing extrapolated).  The
    task 3.2 solver's eta_o sanity band (0.40-0.85) and the
    tip-clearance gate (D <= 0.75 T, declared) apply per candidate;
    the B-series search itself caps eta_o at 0.75 (the plotted
    series maximum) because the polynomial eta_o inflates towards
    the K_Q zero crossing.  The windage input of the weather
    criterion is taken from the task book unchanged across
    candidates (not rescaled with ship size).  The attainable-speed
    axis is the speed reached at a fixed reference delivered power
    (median shaft power of the feasible set) - an orchestration
    definition, stated wherever a speed is reported.  Acceptance
    run (TB-001S scenario, 16.0 kn - the 14.5 kn [NMRI] value lies
    below the Ayre speed-length band for this ship): 192 candidates
    -> 61 feasible, all passing the IS Code 2.2 criteria and the
    weather criterion; refusals: Ayre C_0 band 69, Ayre speed band
    35, propeller wake-fraction band 18, weather 9; Pareto front 8
    designs at the median reference power 41,336.0 kW.
    **Correction (2026-09-24, v1.0.4).** The numbers recorded here
    before v1.0.4 were 64 feasible / 14-design front at
    24,730.8 kW, and they were wrong: `optimize.py` converted the
    service speed as `service_kn / 0.514444`, dividing where the
    conversion multiplies, so the propulsion stage of every scan
    since task 3.6 ran at 3.78x the ship speed (V_A 25.7 m/s for a
    20 kn ship).  Every gate downstream judged that phantom vessel:
    whole bands were refused on `d_bounds_m` / `thrust_n` (the
    reviewer's 100,000 t / 20 kn grid returned 0 feasible), and
    where the search still bracketed, it designed propellers for the
    phantom speed - D 10.09-11.25 m, eta_o 0.737-0.750, shaft power
    22.5-27.3 MW on the TB-001S grid.  With `knots_to_ms` in place
    the same 192-point grid gives 61 feasible, an 8-design front at
    41,336.0 kW, D 7.74-8.42 m and eta_o 0.406-0.467, and the
    reviewer's 100,000 t / 20 kn grid goes from 0 to 100 feasible
    designs (median 59,946.3 kW).  Pinned by an independent check on
    every recorded design: the implied advance speed J*n*D must sit
    inside [0.55, 1.0] x V (`test_propeller_advance_speed_is_the_
    ship_speed`).  A window that only partly overlaps the series J
    domain is intersected and searched, never extrapolated; an empty
    intersection is refused with both bands printed.
    The attainable-speed axis is populated where the band allows
    (44 of 61 in the acceptance run after v1.0.5, Pareto front 26).
    Every design left off it carries a per-candidate note and a
    counted cause (`off_reference_axis` + `off_reference_causes` in
    the scan summary): **balance below band** (the hull already
    absorbs more than the reference power at the Ayre floor),
    **balance above band** (less even at the top), or **validity gap**
    (the crossing exists inside the band but the Ayre coverage bars
    it there).  v1.0.5: all 17 off-axis designs in the acceptance run
    are `below band`.
    **Correction (v1.0.5).**  v1.0.4 disclosed the off-axis designs
    with one sentence - "absorbs more than the reference power at the
    Ayre band floor" - which was wrong for part of the population
    and, more importantly, hid a real defect: the speed solve took
    the task book's ABSOLUTE `length_waterline_m` (285 m, the JBC's)
    while the design point's effective-power call took Ayre's own
    default (1.025*Lpp).  Candidates span Lpp 231-301 m, so the two
    calls evaluated different ships: on a 301 m candidate the PE and
    the shaft power disagreed by 8.4 %, and a hull could appear to
    absorb more than the reference at the band floor yet less at its
    own design speed - impossible for one hull - and was refused as
    unbalanceable.  One waterline rule now applies to the whole scan
    (`_candidate_lwl`: Ayre's standard, 1.025*Lpp; the task book's LWL
    keeps its declared role in the weather criterion and in the CLI
    run, where it is the ship's own value), and the identity "PE at
    the design speed / eta_D = the recorded shaft power" holds to
    1.1 % over every candidate (pinned test; it was 8.4 %).  The CLI
    run had the same class of split (PE with the standard, propeller
    factors with Lpp) and now uses one value for both: the declared
    LWL when the task book carries one, else 1.025*Lpp.
    TB-001 at its [NMRI] 14.5 kn correctly returns an empty
    feasible set with every refusal declared - no design of this
    deadweight satisfies the whitelisted method domains at that
    speed (the C_0 digitised band L/Delta^(1/3) >= 4.88 and the
    Ayre band V/sqrt(L) >= 0.50 cannot both hold).

18. **First-level seakeeping estimate (task 3.8, stage 1).** All
    formulas from Ship Theory vol. 2, Part 4, re-verified against
    rendered pages of the text-layer PDF at whitelisting time
    (2026-09-23, AGENTS.md section 5); the whitelist records the two
    declared print defects kept out of the implementation (Eq. 4-56
    coefficient slip; Eq. 4-62 missing 2*pi/sqrt(g), restored via its
    own derivation chain) and the scope boundary (the source prints
    no wave-speed-loss formula, so speed loss is out of scope).
    Seakeeping columns are reported per feasible scan candidate but
    are NOT feasibility gates; resonance avoidance stays with the
    owner.  Checks and results:

| Check | Result | Criterion |
|---|---|---|
| Book table 3-1 wave pairs, 9 rows (p.383) | lambda = 1.56 T^2 reproduces each row within 0.08 s (print coarseness; the lambda = 40 m row's 5.2 s declared as the book's own rounding) | table reproduction |
| Book resonance example (pp.383-384) | T = 10 s -> 156.0 m; T = 12.5 s -> 243.75 m (book: 156 / 244) | worked example |
| Eq.(3-49) vs Eq.(3-39)->(3-27) chain | agree to 0.13 % (0.58 = book's rounding of 2*pi/sqrt(12*g) = 0.57927) | identity |
| Roll period, 25,000-t-class hull (B 23, KG 9, GM 1.8) | 12.63 s — inside the book's cargo-ship (10,000-t class) band 8-13 s (p.391) | sanity band |
| Pitch: Eq.(4-55) vs Tamiya Eq.(4-57), restored Eq.(4-62) | 8.33 s vs 8.24 s (1.1 %) vs 8.29 s (0.5 %) | cross-formula <= 2 % |
| Effective wave slope Eq.(3-3) clamps | zg/d 0.917/1.45 enforced; K in [0.680, 1.0] | clamp |
| GM guard | GM <= 0.15 m refused (p.391 applicability) | guard |
| Encounter Eqs.(2-98)/(2-99) | head sea T_e 5.13 s < T_w 8 s < following T_e 18.2 s (V 7 m/s); V -> celerity refused | physics |
| Scan integration (TB-001S CI grid) | every feasible candidate carries roll/pitch/heave periods + two roll-resonance flags; flags are bool, never gates | wiring |
| CLI `run` | seakeeping block printed; JSON `seakeeping` section; 25,000-t example: roll 13.10 s, pitch/heave 11.1/11.0 s, all Lambda outside both bands | end-to-end |

19. **Hydrostatic curves chart (task 4.1) and BEM RAOs (task 3.8
    stage 2).** The task 4.1 chart is a pure visualization of the
    task 1.4 table (no new formulas; wiring tests assert PNG
    output); the rendered example passed an independent visual
    acceptance review after the draft-axis orientation was corrected
    to the textbook convention (draft increasing downward) — first
    render failed review on exactly that point.  The stage-2 BEM
    layer (capytaine, optional extra `openhull[seakeeping]`) is
    validated by independent-path cross-checks on a 100 m x 20 m x
    6 m Series 60 hull (KG 3 m); capytaine supplies hydrodynamics
    only, all RAO mass/stiffness matrices come from the whitelisted
    chain.  Declared: radiation-only damping (resonance AMPLITUDES
    are qualitative — no whitelisted viscous-damping source), zero
    speed, suppressed surge/sway/yaw, wall-sided deck strip at
    1.15 T, diagonal stiffness.  Checks:

| Check | Result | Criterion |
|---|---|---|
| Mesh volume vs table displacement volume (deck at waterline) | 9608.6 vs 9599.3 m3 — ratio 1.001 | panel vs Simpson integrators, <= 1.5 % |
| Long-wave heave RAO (T = 20 s, lambda/L = 6.25) | head 0.967, beam 0.999 | -> 1 at lambda >> L |
| Short-wave heave RAO (T = 4 s, lambda = 25 m) | 0.065 (head) | -> 0 at lambda << L |
| Head-sea roll excitation | max head 0.000 vs beam peak | hull symmetry |
| Roll RAO peak position | at the stage-1 period x sqrt(1.25) (Duell Jxx = 0.25 Ixx) within one period-grid step | cross-layer consistency |
| Long-wave pitch RAO | 0.010 rad/m at T = 20 s vs wave slope k = 2*pi/625 = 0.010 | ship follows wave slope |
| Print defects found and excluded (lid at waterline kills the FK integral; unit mismatch rho = 1000 default vs 1.025 chain; omega-sorted dataset vs submission order) | all fixed and pinned by tests | engineering log |
| CLI `rao` subcommand | TB-001: 1134 panels, head/beam table printed, JSON schema | end-to-end |

20. **Arrangement schematic (task 4.2) and design report (task
    4.3).** Both are DECLARATIVE deliverables: no empirical formula,
    no feedback into any calculation.  The arrangement layout comes
    from the task book's optional ``arrangement`` block or from the
    declared default bulk-carrier scheme (module docstring:
    aft peak 0-0.03 Lpp, engine room 0.03-0.095, holds 0.095-0.940
    evenly divided, fore peak 0.94-1.0, double bottom max(B/20,
    1.0 m)); the report restates the run summary verbatim.
    Checks:

| Check | Result | Criterion |
|---|---|---|
| Default scheme rules (ordering, containment, hold tiling) | peaks at the ends, holds tile 0.095-0.940 Lpp without gaps, ER above the double bottom | pinned by tests |
| Double-bottom height | max(B/20, 1.0 m) convention (2.25 m at B = 45) | declared |
| Task-book overrides | n_holds, double_bottom_top_m, full compartment table | parsing tests |
| GA chart visual review | independent review FAILED once (unlabelled narrow aft peak) -> fixed (rotated label, threshold 0.02 Lpp) -> PASS | visual gate |
| DXF export | layers GA-SIDE / GA-PLAN / GA-DB / GA-LABELS, reopens in ezdxf | task 2.4 convention |
| Report faithfulness | Lpp/Cb/DW/Delta/GM/roll periods of the summary appear verbatim; skipped blocks declared (e.g. the TB-001 propeller Ayre-band skip) | content tests |
| End-to-end | TB-001 with --report --arrangement-dxf --arrangement-chart --hydro-curve-chart writes all four artefacts and echoes the paths | wiring test |

21. **Roll damping quantification (backlog item resolved from the
    book, 2026-09-23).** The whitelisted source itself carries the
    damping chain (pp.392-394, page-verified): the table 3-6
    closure B = B20*(20/phi_A_deg)^0.32 reproduces all four printed
    rows; the large-cargo-ship table entry prints B15 = 0.0190
    (folds to B20 ~ 0.0173); preliminary estimates use
    B20 = 0.0200; the mu ranges are no-bilge-keel 0.035-0.05,
    with-bilge-keel 0.055-0.07; Eq.(3-26) completes the linear RAO
    curve.  Implementations: `extinction_coefficient`,
    `equivalent_linear_mu` (Eq. 3-59, radians declared),
    `resonant_roll_amplitude` (energy balance
    A = alpha_m0/(2 mu(A)) — REQUIRES the caller's effective wave
    slope; the amplitude is undetermined without a sea state), and
    a book-mu-calibrated equivalent viscous dissipation injected on
    the roll DOF of the BEM RAO (capytaine radiation adds on top —
    conservative).  Checks:

| Check | Result | Criterion |
|---|---|---|
| Table 3-6 closure vs printed rows | 1.248/1.096/1.000/0.878 vs 1.25/1.1/1.0/0.88 | all four rows |
| B20 fold of the large-cargo B15 = 0.0190 | 0.0173 | 0.32 power law |
| Fixed point of the energy balance | A = alpha_m0/(2 mu(A)) holds to 1e-4 relative at three sea severities | self-consistency |
| Physics of the balance | amplitude monotone in sea severity, capped (< 45 deg) by the quadratic damping | sanity |
| Eq.(3-26) at Lambda = 1 | equals Eq.(3-29) 1/(2 mu) | identity |

    Backlog dispositions recorded the same day: speed loss stays
    UNIMPLEMENTED (the in-house design textbooks discuss it
    qualitatively only — Xie 4.3.3, Lin Yan — and no page-verifiable
    Aertssen source is on hand); the Wigley public-RAO referee and
    the ShipD licence decision likewise await a verifiable source;
    the GZ paper anchor is accepted as documented (owner option 1).

22. **Kwon speed-loss estimation (backlog resolved by approved
    open-source retrieval, 2026-09-23).** Owner instruction: find
    usable sources online.  Archived and page-verified: the
    open-access transcription Cheng, C.-W. et al., J. Marine
    Science and Engineering 2025, 13(1), 42 (MDPI, CC-BY),
    section 2.2 (real 23-page PDF from mdpi-res.com after the
    main /pdf endpoint returned a bot page), and the primary
    literature Kwon, Y.J. (1981), Newcastle PhD thesis (349 pp.).
    Equations (1)/(2) and tables 2-4 transcribed verbatim (owner's
    private archive note); the 2008 RINA original
    is not freely available — declared.  Checks:

| Check | Result | Criterion |
|---|---|---|
| Table 3 dR rows | printed quadratics reproduced (0.65 normal at Fr 0.26 = 0.854) | verbatim transcription |
| Table 2 doubling convention | head sea C_mu = 1.0 (printed 2*C_mu = 2) | paper usage |
| Table 4 C_F forms | 0.5/0.7 linear + BN^6.5/(2.7 or 22.0)nabla^(2/3) | verbatim transcription |
| KCS cross-check (paper table 15: Kwon f_w = 0.932 at SS5) | computed f_w 0.929 | within 0.01, input ambiguity declared |
| Non-positive dR (Cb 0.85 loaded, Fr 0.14) | refused with declared message, not faked | honest-domain guard |
| dV/V1 > 100 % (BN 8 x small nabla) | refused: beyond the method's physical range | guard |
| Domain guards | Cb 0.55-0.85, Fr 0.05-0.30, BN 0-12, printed row set | guards |

    Other backlog dispositions the same day: ShipD confirmed
    MIT-licensed (github.com/noahbagz/ShipD, arXiv:2305.08279) —
    compatible with this MIT project, available for future use;
    Wigley exact-table referee remains open (capytaine wheels ship
    no test data; published Wigley RAOs are figures only — needs a
    page-verifiable table source).

23. **Draft-declaration back-solve hint (owner-approved Plan 0 of the
    R2 decision, 2026-09-24).** When a task book declares a design
    draft the weight balance cannot honour (beyond 5 cm), the run
    reports the B/T a re-solve at that draft would need, under one
    explicitly stated rule: hold the displacement volume, Cb and L/B,
    i.e. L and B both scale and B/T ∝ T^-1.5.  No statistic, guard
    threshold or balance value was touched — the R2 question (design
    draft as a hard constraint) remains open pending a reverse-anchor
    decision.

| Check | Result | Criterion |
|---|---|---|
| Identity at the current draft | required B/T = current B/T (exact) | derived: (B/T)₀·(T₀/T)^1.5 |
| T^-1.5 law vs an independent volume solve | agrees at ∇ = (L/B)·B²·T·Cb = 118,787 m³, L/B 6.0, Cb 0.86, 14.672 → 16.5 m = 2.264 | independent path |
| Verdict band = the chain's own guard band | 2.00 and 3.50 solve, 3.60 is refused by the B/T guard | endpoints inclusive, one constant source (`*_BAND`) |
| Rounding semantics (N2/N3 lesson) | raw 3.5002 → shown 3.500 → counts IN band; raw 3.5008 → 3.501 → out | verdict on the value a reader would type |
| One-shot residual (declared approximation) | re-solving with the hint ratio lands 0.3–1.3 % short of the declared draft, toward the balance draft (45,000 t probe: declared 12.5 m → 12.409 m) | measured at 10.5/11.0/12.0/12.5 m, pinned by test |
| Advised API path works | `solve_weight_balance(spec, ratios=RatioParameters(b_over_t=hint))` reproduces the ratio | the advice must not rot |
| 45,000 t / 16 kn in-band case | declared 11.6 m → no hint (0.041 m ≤ 5 cm); 12.5 m → hint 2.426 vs current 2.700, in band; 9.0 m → 3.972, above the band, declared un-extrapolable | behaviour, three states |
| Honesty of the number | report and JSON carry the rule, the one-shot limit and the "B/T is not a task-book field" action note | declared approximations |

24. **Hard design draft (`draft_is_hard`, R2-A, owner-approved
    2026-09-25).**  With the flag on, the declared draft is the
    CONSTRAINT and B/T the solved variable: bisection over the guard
    band [2.00, 3.50], one full Norman balance per trial, converged
    when the balance draft meets the declaration within 1 cm.  Rule:
    L/B and Cb held — the same rule the v1.0.3 hint declares.  The §5
    whitelist entry was amended BEFORE coding (converged variant, no
    new source); the external review's precondition (a reverse-anchor
    test) gates the merge.

| Check | Result | Criterion |
|---|---|---|
| JBC reverse anchor | DW 149,920 t / Cb 0.858 / hard 16.5 m → L 274.57 m (−1.94 %), B 45.76 m (+1.69 %), D 24.52 m (−1.9 %), T 16.5002 m, B/T 2.7759, 8 probes | anchors amended 2026-09-28 (round-7 OH-09): the solved quantities — B/T vs JBC actual 45/16.5 = 2.727 (+1.7 %, ±5 %), draft residual ±1 cm; the L deviation is dominated by the HELD L/B 6.0 vs JBC 6.222 (−3.57 % by the declared rule, not by the solver) and is reported as calibre, not error |
| Hint ↔ hard consistency | hint B/T 2.7659 vs solved 2.7759 → 0.27 % | within the declared one-shot residual |
| Convergence from both sides | 45,000 t case: declared 12.5 m → B/T 2.3984 (slimmer), declared 11.0 m → wider than 2.7; both to ±1 cm | bisection on a monotone draft(B/T) |
| Refusal, too deep | declared 20.0 m → exit 2: "even at the band floor B/T 2.00 the balance draft is 13.955 m, shallower than the declared 20.000 m" | endpoint numbers in the message |
| Refusal, too shallow | declared 7.0 m → mirrored band-top message | same |
| Default path untouched | flag absent → `draft_is_hard: false`, the new fields stay None | the 384 prior tests unchanged |
| Staged interplay | hard 12.5 m on the 45,000 t case: the chain completes, the propeller stage refuses at L/Δ^(1/3) 4.72 < 4.88 (declared C0 gap) | structured refusal, not a crash |
| Full-chain real-machine run | JBC taskbook with the flag: hard-draft line in §1 and the console, hydrostatics at 16.50 m, no mismatch warning | behaviour |

25. **C0-peak sensitivity diagnostics + honest cavitation/stdout
    contracts (product review round 6, owner-directed 2026-09-25).**
    A product review walked the full chain as a real user (100,000 t /
    20 kn / Cb 0.76) and found three P0s; all three are addressed with
    display-only diagnostics and contract fixes — no numeric result
    changed (the whitelisted formulas, guards and acceptance numbers
    are untouched; the diagnostics derive from the digitised C0 family
    itself, §5 amended before coding, commit 6a78084).

| Check | Result | Criterion |
|---|---|---|
| P0-1 phenomenon reproduced | the reviewer's ship at 15→17 kn: PE grows +9.9 %/kn vs +21 % for pure V³ (C0 rising +28 %/0.05 below the family peak); the digitised family peaks at V/√L = 0.70 on ALL six curves | reproduced from the whitelisted table |
| Peak-zone flag | the reviewer's 20 kn point (V/√L 0.699) flags in_peak_zone=True, family peak 0.70, local slope −4.8 %/0.05; a 16 kn 45,000 t run stays unflagged | data-derived zone, not hand-picked |
| Ac corridor (display only) | at 20 kn: 19 kn 799.3 / 20 kn 754.0 / 21 kn 681.9 — displayed as evidence, never used in any numeric chain | §5 declaration |
| P0-2 cavitation wording | out-of-band sigma renders as ⚠ **未校核（非通过）** with the side (low = higher risk), direction hints (lower rpm / larger AE/A0 / deeper shaft), and the full provenance note untruncated (P2-5) | no "declaratively skipped" wording left |
| P0-3 stdout contract | the quickness section appears in ALL three states: result (D/P/D/ηo/power/cavitation/sensitivity), refused (stage + one line + see --report), not requested; `--json` purity regression untouched | agent contract |
| P1-1a Kwon wording | the report no longer claims "no speed-loss formula exists"; it states Kwon is implemented/tested in the library, not yet wired into `run` (needs sea-state inputs), and all powers are calm-water | library facts |
| P1-2 refusal guidance | the refusal block points to `openhull optimize --grid-cb …` for the feasibility sweep | no more blind retries |
| Self-caught regression at the process boundary | the first v1.2.0 build printed a stray module-level line into `--json` (an edit dedent moved the trailing hint out of `_print_summary`); in-process tests stayed green because capsys starts after import — caught by the cold-install check, fixed, and pinned by a SUBPROCESS-level purity test (in-process capsys cannot see import-time prints) | the contract needs a process-boundary test |
| Regression | 405 tests green (12 new); the 393 prior numbers unchanged | no numeric drift |

26. **Backlog batch v1.3.0 — the review's P1 list cleared
    (owner-directed 2026-09-26).**  "Do what can be done now": the
    five P1 items that had no external blocker, plus the cheap P2s.
    No whitelisted formula changed (the check subcommand only
    orchestrates existing guards; the feasibility hint is the same
    declared-rule algebra class as the draft hint; the weather default
    is the JBC task book's own [ASSUMED] derivation, productised).

| Item | Check | Result | Criterion |
|---|---|---|---|
| P1-3 | `openhull check` | 8 gates in ~1 s; the reviewer's Cb 0.84 case predicts the C0 refusal at 4.8324 (their sweep measured 4.832), exit 0/1; soft-draft mismatch WARNs (reported, not fatal); --json machine-readable | predict, not guess |
| P1-5 | `weather_criterion: default` | run and optimize both resolve it: area = Lpp x freeboard, lever = D/2, bilge keels 0, LWL 1.025 x Lpp — all [ASSUMED], the non-conservative direction declared in report section 4 | JBC task book's own derivation, productised |
| P1-1b | Kwon wired into `run` | `seakeeping.speed_loss: {beaufort 6, head}` on Cb 0.76 @ 18 kn: dV/V1 1.71 %, V2/V1 0.9829, 0.31 kn — matches the library values; the domain is honest (Cb 0.80 @ Fr 0.19 refuses: page-verified applicability, not a defect); absent block declares calm-water powers | library cross-check |
| P1-2 | feasibility hint | the ayre refusal carries the nearest feasible Cb under the declared held-(Delta, ratios) rule (0.78 < bound <= 0.82, the reviewer measured the boundary between 0.80 and 0.82) + the optimize pointer | declared-rule hint, like the draft hint |
| P2-1 | `--json PATH` / `--csv PATH` | files written, combinable; bare flags keep stdout; two bare flags refuse with guidance; --json purity re-pinned at the process boundary | agent contract |
| P2-2 | `--csv-step` | default 0.1 T = 10 rows aligned with the curves chart; 0.25 restores the historical 4 | export granularity |
| P2-3 | roll-period calibre footnote | report section 6 states both periods' formulas (IS Code 2.3 simple form vs the book's Eqs 3-27/3-49) | the two numbers are a calibre difference, not a bug |
| P2-4 | `seakeeping.wave_periods` | custom seas replace the reference seas, labels say "task-book sea" | configurability |
| Regression | 419 tests green (14 new); prior acceptance numbers unchanged | no numeric drift |

27. **Review round 5 (external verifier, 2026-09-26): v1.1.0-v1.3.0
    audit cleared, two code-level findings fixed (v1.3.1).**  The
    round-5 report reproduced every quantitative claim across three
    releases (hard-draft anchors bit-for-bit, check preflight, the
    feasibility-hint bound 0.816 vs an independently measured
    boundary at about 0.815, Kwon 1.71 %, weather default
    A = 980 m2, baseline zero-drift, 419 tests) and found one stale
    agent-facing paragraph plus minor items; all dispositioned here.

| Item | Fix | Check |
|---|---|---|
| 6.1 stale SKILL paragraph | the FAQ Kwon entry still said "not yet wired into run" (v1.2.0-era residue contradicting the same file's v1.3.0 section) - rewritten to the wired contract | agents copy SKILL verbatim; the contradiction is gone |
| 6.2 chart degrade | a broken plotting stack surfaced as a bare third-party traceback from `optimize`; the chart call now degrades to a declared note (console line + `outputs.chart_note`), CSV/JSON products complete | 3 new tests incl. an end-to-end optimize with a monkeypatched-broken chart |
| 6.2 install recovery | the SKILL install section documents the uv `os error 5` malformed-tool recovery (uninstall + purge %APPDATA%\uv\tools\openhull) and the slow-network tarball fallback | agent-facing docs |
| 6.3 JSON paths | SKILL gains a machine-readable-field path quickref (`propeller_design.resistance_sensitivity`, `cavitation_unchecked`, `feasibility_hint`, `seakeeping.speed_loss`) | docs |
| 6.4 console sign | the Kwon line printed "-1.7%" (reads like a gain at a glance); now "1.7% slower" | no bare negative sign remains |
| 6.5 changelog 4.8324 | recorded: the verifier measured 4.8322 on the 45,000 t book (the changelog quoted the 100,000 t book); a noted difference, no change | provenance note |
| README rework | README.md becomes the Chinese full version (the repo default view), English moves to README.en.md, README_zh.md is a redirect stub, the eight minor-language stubs are retired (stale translations are worse than none) | repo facade |
| Regression | 423 tests green (4 new); prior acceptance numbers unchanged | no numeric drift |

28. **Round-6 (the v1.3.1 verifier, 2026-09-27): the same defect class
    on `run`'s chart options, guarded everywhere (v1.3.2).**  The
    controlled cycler-hiding experiment confirmed the round-5
    optimize guard; the same probe then showed `run`'s
    `--hydro-curve-chart` / `--arrangement-chart` unguarded (exit 1,
    a bare 17-line traceback, and with `--report` the PRIMARY
    deliverable lost to an optional chart), plus a residual phantom
    path in the degraded scan's outputs.

| Item | Fix | Check |
|---|---|---|
| run chart guards | the round-5 guard generalised to `_write_optional_chart`, shared by all three chart call sites (hydro curves, arrangement, scan); degrade = declared note on stderr with the remedy + `chart_notes` in the JSON; the report and data products complete | 5 new tests: both run paths degrade with the report surviving; JSON carries notes, not phantom paths |
| outputs invariant restored | a degraded scan lists NO phantom chart path: `outputs.chart` present only when written - the v1.0.1 "every listed file is really on disk" invariant now holds on BOTH the healthy and the degraded path | degraded optimize: no `chart` key, PNG absent, `chart_note` present |
| remedy in the note | the degrade message carries the reinstall remedy (uninstall, purge %APPDATA%\uv\tools\openhull, reinstall), pointing at the SKILL install notes | self-service without reading docs |
| check dep hint | missing matplotlib/cycler surfaces as ONE console line via `importlib.util.find_spec` existence probes (milliseconds, not an import); the exit-code contract stays about the design; the hint never enters `--json` | console hint with exit 0; `--json` payload clean |
| Regression | 428 tests green (5 new); the 45,000 t default path and the TB-001S scan unchanged (verifier re-measured both bit-for-bit) | no numeric drift |

29. **Round-7 (independent end-to-end QA on v1.3.2, owner-commissioned
    2026-09-28): the task-book input contract (v1.4.0).**  The QA run
    (45 probe batteries, source read-through, per-issue repro) found
    the numeric chain healthy and reproducible, with the entire gap
    on the input layer: 16 issues (2 P0 crash, 6 P1 silent wrong
    conclusions, 8 P2).  All 16 dispositioned; 11 of 16 shared one
    root cause - the missing input contract - now implemented.

| ID | Disposition | Check |
|---|---|---|
| OH-01 P0 | `weather_summary`/`weather_assumed` were initialised INSIDE the `if kg_m` block while the summary referenced them unconditionally: `run` without kg_m crashed (UnboundLocalError) although SKILL documents kg_m as optional. Initialisations moved out; the documented optional behaviour restored | contract test: run without kg_m -> rc 0, gz/weather/seakeeping None |
| OH-02 P0 | 8 uncaught-input paths (bare traceback + exit 1, colliding with check's refusal=1). Fixed at three layers: `_load_taskbook` wraps decode/parse (UTF-8 hint incl. GBK guidance, YAML line numbers, directory-path check); a `_number` helper converts every task-book number into a field-named refusal; `main()` gains a catch-all -> exit 2 (OPENHULL_DEBUG re-raises), exit 1 stays check-exclusive; `_parse_axis` validates lo:hi:steps | contract tests: type error / GBK / grid axis each refuse readably, no Traceback |
| OH-03 P1 | unknown/misspelled keys were silently ignored (a typo'd `defualt` removed the whole weather section while the report claimed "not declared"). Key whitelist over the union of consumed keys (TB-001 full form), refusal + case-folded did-you-mean | contract test: `KG_m` refused suggesting `kg_m`. The whitelist flagged a stray key our OWN v1.3.0 weather test had been carrying: vindication on our suite |
| OH-04 P1 | `block.get(key) or 1.0` replaced a declared 0 efficiency with 1.0 (most optimistic), under-reporting shaft power ~2 %. `_efficiency` helper: explicit None + range (0, 1.2] | contract test: shaft_efficiency 0 refused, not silently 1.0 |
| OH-05 P1 | missing shaft_immersion_m silenced the whole cavitation section (null with no note) - bypassing the project's own unchecked-is-not-passed contract. Now `cavitation_skipped.reason` in JSON + a report line (console already declared it) | contract test: skipped declaration present |
| OH-06 P1 | every chart-write failure was diagnosed as "reinstall the tool" (a bad output dir said the same as a broken matplotlib). Typed notes: dependency gap / OSError with the OS text / unexpected + issue hint; parent dirs auto-created upstream | chart-guard tests updated |
| OH-07 P1 | optimize/rao ignored draft_is_hard (the scan evaluated a DIFFERENT ship than run/check on the same book). One resolver (`_resolve_balance`) for run/check/rao; optimize REFUSES hard mode with guidance (B/T is the scan axis; hard-draft scan mode = backlog) | contract test: optimize + draft_is_hard -> rc 2 naming the field |
| OH-08 P1 | the flagship example is a REAL-domain refusal at 14.5 kn, presented as a success demo. README (zh+en) and demo README now state the refusal up front and point at the minimal taskbook for the full chain; JBC-band resistance validation stays scheduled with Holtrop (registered backlog, VALIDATION §3.1) | docs |
| OH-09 P2 | check's L/B and L/D gates are constants of the statistical algebra (B/T too in soft mode); the draft_is_hard anchor's ±5 % L criterion passed by construction (held L/B 6.0 vs JBC 6.222). Gates now labelled `PASS (statistical constant)` (JSON `by_construction`); AGENTS.md + VALIDATION 24 anchor the SOLVED quantities (B/T vs JBC 45/16.5 = 2.727, +1.7 %; draft ±1 cm) and declare the L calibre | check output shows the label; charter amended |
| OH-10 P2 | demo_outputs were 15 versions stale and the committed CSV carried 4 stray stderr lines. All artifacts regenerated from the current chain; demo README corrected (0.1 T / 10 rows, refusal framing); demo CSV pinned by a drift test | regenerated files in repo |
| OH-11 P2 | the scan histogram named one stage twice (`ayre` vs `ayre_band`). Unified to `ayre`; the distinction lives in the reason/field breakdown | test_optimize updated |
| OH-12 P2 | README said 423 tests / pinned @v1.3.1 / CITATION 1.3.1 / "25万吨" - the v1.3.2 release missed the README+CITATION sync, and the example is a 149,920 t (approx 150k deadweight) Capesize, not 250k. Fixed; demo CSV drift test guards future README-number drift at the artifact layer | this release |
| OH-13 P2 | report section 5 now carries the shaft power PS line (the main-engine selection input) next to the delivered power; `--json PATH` stdout silence is kept (contract) - stderr confirmations were already emitted | report line |
| OH-14 P2 | ship_type took no part in any computation (a tanker task book produced a bulk design under a wrong label). Refused until per-type statistics are calibrated; SKILL template and FAQ updated | contract test |
| OH-15 P2 | duplicate YAML keys silently took the last value (a stale line once worth +18.8 % shaft power). Strict loader refuses duplicates with the line number | contract test |
| OH-16 P2 | 11 contract tests in `tests/test_taskbook_contract.py`, one per refusal above, asserting rc + field name + no traceback | this file is the check |
| Regression | 440 tests green (12 new); the numeric chain untouched - every prior acceptance number stands (the QA run re-verified byte-identical reproducibility) | no numeric drift |

30. **Holtrop–Mennen (1982) effective-power method — second
    resistance method, library-validated (round-8 backlog, 2026-09-28).**
    The registered placeholder from §3.1 is discharged: the source
    paper was located, archived and PAGE-VERIFIED (rendered images,
    pp. 166–170; the 1984 re-analysis is archived with it and
    registered, not implemented), the §5 whitelist was amended BEFORE
    coding (f61578d), and the method is implemented as a library
    module (`openhull.holtrop`) for validation and cross-check —
    deliberately NOT wired into the default chain yet (chain wiring +
    guard rework is the follow-up proposal, the Kwon
    library-first pattern).

| Check | Result | Criterion |
|---|---|---|
| Source | Holtrop & Mennen (1982), ISP vol. 29, pp. 166–170 — full scan archived (University of Trieste public course mirror; publisher metadata IOS Press cross-checked) | §5 page-verification rule |
| Worked-example anchor (the paper's own §5 numerical example) | S 7381.45 m², 1+k₁ 1.156, L_R 81.385 m, c₁₂ 0.5102, C_F 0.001390, i_E 12.08°, c₁ 1.398, c₂ 0.7595, c₃ 0.02119, c₅ 0.9592, m₁ −2.1274, m₂ −0.17087, λ 0.6513, C_A 0.000352, R_F 869.63 kN, R_APP 8.83 kN, R_W 557.11 kN, R_B 0.049 kN, R_A 221.98 kN, R_total 1793.26 kN, P_E 23063 kW — every printed quantity reproduced, ZERO declared defects | published worked example (the charter's anchor class) |
| Transcription-fidelity pins | form factor takes (1−Cp+0.0225·lcb) while i_E takes (1−Cp−0.0225·lcb) — the sign genuinely differs between the two printed formulae; pinned by tests | both verified against the example |
| Cp calibre | the paper's Cp 0.5833 sits between ∇/(Lpp·B·T) 0.5859 and ∇/(L·B·T) 0.5716 — the module accepts DECLARED Cp/C_B (the anchor feeds the printed values) or derives on LWL with the calibre stated | declared, not hidden |
| lcb datum | Holtrop lcb is % of LWL, datum ½L — conversion from %-Lpp validated by the example (−2.02 %Lpp → −0.75 %L) | example table |
| JBC-band external anchor | OPEN, declared: the Tokyo 2015 EFD tables live in workshop proceedings not secured at implementation time; the ±10–15 % planned-acceptance row (AGENTS planned table) lands when they are | honest deferral, not a silent drop |
| Regression | 446 tests green (6 new); the default chain untouched — every prior number stands | no numeric drift |

31. **Hard-draft scan mode (round-8 backlog, 2026-09-28).**  The R2-A
    decision extended to `optimize`: with `draft_is_hard: true` the
    scan sweeps L/B x Cb and SOLVES B/T per candidate (the v1.1.0
    bisection, +-1 cm), so the scan's feasibility map and the
    single-point `run` live in the same design space.  The B/T grid
    axis must be pinned to one value (it is not scanned - explicit
    refusal otherwise); the solved B/T lands in every row and the
    scan summary declares the mode.

| Check | Result | Criterion |
|---|---|---|
| Solved draft | 45,000 t / Cb 0.80 / declared 11.6 m, 1x1x1 grid: the feasible row's draft 11.603 m (bisection tolerance) and its B/T matches the single-design hard solve exactly | the scan's ship floats at the DECLARED draft |
| Unreachable candidates | declared 15.5 m at Cb 0.72: the candidate is recorded with stage `hard_draft` and the endpoint reason (zero-extrapolation promise extends to the scan) | declared refusal, not a crash |
| Axis contract | a multi-valued B/T axis with draft_is_hard refuses with guidance (B/T is solved, not scanned) | declared contract |
| Regression | 448 tests green (2 new); the soft scan path untouched - the TB-001S and 100k scan numbers stand | no numeric drift |

32. **Wigley zero-speed RAO external anchor (backlog web-search
    clearance, 2026-09-28).**  The roadmap 3.8 acceptance line
    "Wigley or Series 60 public RAO comparison" closes with
    Journee (1992), TU Delft report 0909 (archived via the Internet
    Archive; constitution section 5 amendment "External anchor
    data: Wigley parabolic hulls").  Geometry = the report's own
    analytic form (data-verified domain xi in [-1, 1]; the printed
    [-0.5, 0.5] is a declared print defect), spot-checked
    digit-by-digit against the report's Table 1-III offsets; the
    form's analytic grad = 0.078000 m3 equals the report's
    tabulated 0.0780 exactly.  The BEM comparison reproduces the
    rig's degrees of freedom (heave + pitch free, roll restrained,
    surge restrained).  Gates sit at lambda/L >= 1.0, the region
    where the source's own SEAWAY / 3-D-panel curves track the
    data (Fig. 16-III); the measured short-wave points scatter
    about the theory band in the source's own figures too.

| Check | Result | Criterion |
|---|---|---|
| Geometry grad (table Simpson) vs report | 0.07786 vs 0.0780 m3 (III), 0.15573 vs 0.1560 (IV) — ratio -0.18 % | keel-sliver + interpolation, <= 0.5 % |
| Cm from table | 0.6655 vs 0.6667 | section integration, <= 0.5 % |
| Heave amplitudes, lambda/L 1.0-2.0 (III + IV) | III: -3 % .. +8 %; IV: -6 % .. +10 % | <= 15 % vs Tables 10-III/IV |
| Pitch theta" amplitudes, lambda/L 1.0-2.0 | III: -14 % .. -9 %; IV: -22 % .. -2 % | <= 25 % |
| Heave-pitch phase difference | III 13-31 deg, IV 9-44 deg — the 44 deg max sits at lambda/L = 1.0 just above the heave-resonance band where the measured phase turns over rapidly (<= 22 deg at lambda/L >= 1.25) | <= 45 deg, convention-independent |
| Heave minimum near lambda/L = 0.75 | BEM reproduces the dip (III 0.093, IV 0.152) below 0.6 x the lambda/L = 1.0 value | qualitative dip gate |
| Short-wave amplitudes (lambda/L < 1.0) | recorded as printed diagnostics, NOT gated: measured points 0.04-0.27 scatter around the theory band exactly as in the source's own validation figures (Fig. 16-III) | honest scope declaration |
| Regression | 448 + 3 tests green; shipped chain and CLI untouched | no numeric drift |

33. **Read-through round 9 (2026-09-30, full-source review): two
    transcription-fidelity dispositions and four robustness fixes.**
    An independent full read-through of all 23 modules re-verified
    the guard/whitelist discipline and found six issues, all
    dispositioned here.  No acceptance anchor moved outside its
    declared band.

| ID | Disposition | Check |
|---|---|---|
| R9-1 (A) | wetted-surface S of the 5-38 auxiliary chain carried a linear Cm; the book prints sqrt(Cm) (vol. 2, p.59, rendered-scan re-check) — a transcription slip, code corrected to the printed form; AGENTS §5 correction note; cross-module identity test S(propulsion) = S(holtrop) (the holtrop side is anchored to the 1982 paper's own worked example) | test_wetted_surface_matches_holtrop_module; DTMB anchors re-measured inside their bands (item 14 correction note); the TB-001S 192-point acceptance scan re-run: 61 feasible / Pareto 26 / refusal histogram 69-35-18-9 / off-axis 17 ALL unchanged, median reference power 41,336.0 → 41,334.1 kW (−0.005 %) |
| R9-2 (A) | Ayre table 7-7(a) row 0.60, column 1.2 = 1.0: the BOOK prints 1.0 (vol. 1, p.305, rendered-scan re-check) where the 0.50–0.58 plateau rows print 1.6 — a suspected misprint in the source, kept as printed per the charter; declaration added at the table and in AGENTS §5 | transcription-fidelity pin freezes the printed cell (test_table_7_7a_printed_cell_is_frozen) |
| R9-3 (B) | the optimum-propeller engines' fallback unpacked a bare eta_o float when the converged midpoint is infeasible (a low-probability TypeError crash); now falls back to the best feasible candidate tuple (scan + golden probes); the dead retry line removed | single-point-series stubs force the fallback in BOTH engines (2 tests) |
| R9-4 (B) | the optimize task-book parsing bypassed the input contract (raw int()/float(), `rpm or 127.0` — the OH-04 falsy-0 pattern on the scan path); now _number everywhere, integral blades, rpm ≤ 0 refused | 2 contract tests: bad blades readably refused, zero rpm refused not defaulted |
| R9-5 (B) | the propeller diameter-retry loop existed twice (CLI run / scan) — the two-calibres class that produced the v1.0.4/1.0.5 scan defects; extracted to `propeller.design_propeller_with_diameter_retry`, both call sites rewired (the waterline calibres stay at the callers: run's declared-LWL rule, scan's 1.025·Lpp per candidate) | scan acceptance suites re-run green (test_optimize / test_hard_scan / test_product_review_round6) |
| R9-6 (B) | documentation drift: the cli.py docstring claimed "no file writes" while --report/--json/--csv write files; README (zh+en) install tag pinned @v1.4.0 with 440 tests and a 1.4.0 citation — synced to v1.6.0 / 451 | grep clean; no numeric change |
| Regression | full suite green; the committed demo CSV (hydrostatics table) is untouched by R9-1 — the byte-for-byte drift pin passes unchanged | pytest |

34. **Round-9b (2026-09-30, same day): the C-level batch — static gate,
    dedup, and the task-1.6 freeboard wiring.**  All behaviour-
    preserving except where stated; full suite green and the committed
    demo CSV byte-pin untouched.

| Item | Disposition | Check |
|---|---|---|
| Static-check gate | `[tool.ruff]` (E/F/W/B; E501 long-table lines and B905 zip-strict recorded as policy) + pytest marker registration; the first pass surfaced 89 findings, ALL dispositioned — including one F821 forward-reference in the new shared propeller helper (real slip, caught by the gate on its first run), BEM-layer dead DOF-`order` list replaced by an explicit Heave/Roll/Pitch guard, blind `pytest.raises(Exception)` tightened | `uvx ruff check src tests` clean; suite green after fixes |
| propeller engine dedup | the scan+golden-section skeleton (with the round-9 candidate-tuple fallback) extracted to `_max_eta_over_j`; both optimum engines are now thin adapters | propeller suites green incl. the two single-point fallback stubs |
| stability dedup | the three even-keel draft bisections (GZ curve / intact criteria / weather criterion) extracted to `_even_keel_draft_of`, step-identical | gz/criteria/weather suites green (59) |
| geometry dedup | the three DTMB Table-7 CSV loaders share `_read_dtmb_table` + `_station_xi`; the row-raggedness refusal text preserved | loader/drawing/DXF/linesplan suites green (77) |
| B007 lesson | renaming a loop variable that is consumed AFTER the loop (`passes_total += passes`) broke 4 chain tests — the noqa now carries the justification comment; recorded so the next lint batch checks post-loop use | the 4 tests re-run green; suite green |
| freeboard wiring (task 1.6) | `run` computes the type-B summer minimum on the BALANCE dims (one-design-draft rule) → summary JSON `freeboard` (declared `skipped` outside 24–365 m), console block, report §1 entry with the calibre note; scan untouched (declarative check, not a gate) | TB-001 run: F0 4,295.75 (Table 3-9 at the balance 271.63 m), minimum 6,393.5 mm, actual 7,485.5 mm, PASS margin 1,092.0 mm — identities pinned; the module anchor row (280/25/16.5 → 6,555.8 mm, margin 1,944.2 mm) re-pinned; 2 new tests |

## v1.7.0 — MCP server surface

| Item | Disposition | Check |
|---|---|---|
| MCP server (`openhull[mcp]`, optional extra) | stdio server in `src/openhull/mcp_server.py`; every tool shells out to `python -m openhull.cli` in a child process and returns the CLI's JSON stdout contract verbatim — no numerics touched, SDK imported lazily (module import pulls nothing MCP) | subprocess test asserts the SDK is absent from `sys.modules` after import; the exact spawn command pinned cross-process |
| Tools | `openhull_version` / `openhull_check` / `openhull_run` / `openhull_optimize` / `openhull_rao` (explicit wire names, `openhull_` prefix) + resource `openhull://taskbook-template` (byte-identical to the JBC example — anti-drift pin) | FastMCP wiring tests (list_tools / list_resources / call_tool roundtrip), skip cleanly without the extra |
| Refusal discipline carried over | predicted-refusal preflights keep `ok=true` with `refusal_predicted`; validation-level refusals (e.g. 40 kn on a full-form hull → "refusing instead of extrapolating", exit 2) surface as `ok=false` with the reason in `stderr_tail`, never a bare traceback | dedicated tests on both paths |
| Windows stdio deadlock found & fixed | inside an MCP stdio server, a child process inheriting the transport's stdin pipe deadlocks on Windows (minimal-repro variant matrix: baseline / close_fds / no_window all TIMEOUT; `stdin=DEVNULL` is the single unlocking variable). Every `_run_cli`/`_cli_version` spawn now passes `stdin=subprocess.DEVNULL` — the CLI never reads stdin, so detaching costs nothing | end-to-end test: a real MCP stdio client drives the real server process and the tool's CLI probe must answer (before the fix the probe hit its 30 s timeout) |
| Regression | full suite 473 passed (459 + 14 new), ruff clean | `pytest` 7m22s; `uvx ruff check src tests` |

## v1.8.0 — selectable parent hulls

| Item | Disposition | Check |
|---|---|---|
| Registry (`hull_form.parent`) | `PARENT_HULL_ALGORITHMS` in geometry.py: `series60_digitised` (default, byte-identical chain) + `jbc_analytic` (§5-declared construction). Unknown ids refuse naming the registry; the analytic parent refuses without a pinned Cb | registry/refusal unit tests |
| Analytic-parent anchors | Cb 0.8579–0.8581 vs 0.8580; LCB 2.5462 vs +2.5475 %Lpp; KM 18.574 m vs 18.59 m (k-fit path) — all inside the §4 gates | unit + chain tests |
| Chain on TB-001J (`examples/taskbook_bulk_carrier_jbcparent.yaml`) | design-draft volume 176,933.9 m³ vs the NMRI 178,369.9 (−0.80 %, ±1 % gate); Cb +0.0001; `parent_hull.defaults_applied` empty (task book pins Cm/LCB and carries KG+GM) | `tests/test_parent_hull.py` chain fixture |
| Default-path identity | TB-001 unchanged: `parent_hull.algorithm == series60_digitised`, no defaults; the rest of the suite (473 tests) green on the same commit | full suite |
| Scan path | `design_space_scan(..., parent_hull=..., parent_form=...)` threaded through `_evaluate_point`; small-grid jbc scan feasible | scan integration test |
| Regression | full suite 485 passed (473 + 12 new), ruff clean | `pytest`; `uvx ruff check src tests` |

## v1.10.0 — lines-plan surface skin

| Item | Disposition | Check |
|---|---|---|
| §5 entry (2026-10-05) | geomdl (MIT, >=5) as a CORE dependency under the capytaine/ezdxf precedent — geometry only, replaces no whitelisted formula; the classical plane-curve curvature κ = \|y''\|/(1+y'²)^{3/2} declared in the same entry as a diagnostic; the NURBS-Book hand-transcription route deferred until the book is legally obtained | AGENTS.md §5 |
| Anchor (a) knot reproduction | the bicubic interpolating skin returns every tabulated offset: max error 5.0e-14 m on the packaged Series 60 parent (gate 1e-6·B/2); a fit that moves the table is refused | test_surface.py exact-equality test |
| Anchor (b) hydrostatics round-trip | dense re-cut does not change the ship: x2 grid 41x53 — ∇ +0.0024 %, Cb +0.0024 %, LCB +0.0038 %Lpp, KM +0.017 %; x4 grid 81x105 — ∇ +0.015 % (gates: ∇ 0.5 %, Cb 0.005, LCB 0.05 %Lpp, KM 1 %) | test_surface.py round-trip test (x2 and x4) |
| Anchor (c) physical re-sampling | geomdl parameterises non-uniformly (grid knots NOT at uniform parameters, probe 2026-10-05) but x depends only on u and z only on v (3.6e-15 spread) — bisection on the surface's own coordinates, non-monotone spans refused | probe + parameterisation guard tests |
| Simpson parity & bounds | odd grid counts in, odd out (intervals doubled/quadrupled); negative cubic undershoots at zero rows clipped to [0, B/2] (declared; measured min 0.0 on the parent) | grid shape/parity test |
| Curvature diagnostics | per-waterline κ and inflection counts; dead keel rows skipped; an injected ±0.45 m zig-zag on the DWL row raises κ >2x and inflections +5 over clean | curvature tests |
| Drawing integration | dense tables feed `draw_lines_plan`/`save_lines_plan_dxf` unchanged via `raw_offsets_for_drawing` (fractions key); waterline labels thinned to <=9 and fanned at the bow ends — visual-judge verified (labels separated, no stacking) | drawing-chain test + visual check of examples/lines_plan_series60_dense.png |
| Regression | full suite 505 passed (496 + 9 new), ruff clean | `pytest`; `uvx ruff check src tests` |

## v1.11.0 — IGES export (lines-plan increment 2)

| Item | Disposition | Check |
|---|---|---|
| Header layout pin | entity 128 layout verified against the OFFICIAL NMRI JBC IGES file (Rhino 2014 export) + the IGES defining relations N=K-M+1, A=N+2M (both hold on the JBC knot/control counts); reader accepts Rhino's short header (last flag omitted, N1/N2=0 derived) | hand-decode + tests |
| Round-trip | write→read→rebuild reproduces the offsets table through the SAME skin: max deviation 1.7e-13 m over all knot points (metre-scale geometry; float-text floor) | `tests/test_iges.py` round-trip |
| Structure | every line exactly 80 columns; sections S/G/D/P/T in order; terminate counts match | structure test |
| Official JBC anchor | all 45 entity-128 surfaces of jbc.igs rebuild through geomdl NURBS (the first surface's degrees/ctrl shape/knot lengths hand-pinned exactly); declared limitation: that export's control-net bounding box does not match the full-scale ship — scale/axis semantics NOT anchored, owner CAD check deferred to the 93 m sea trial | JBC tests (skip when archive absent) |
| Regression | full suite 511 passed (505 + 6 new), ruff clean | `pytest`; `uvx ruff check src tests` |

## Lines-plan curves — plane-surface intersection engine (approved 2026-11-27)

Anchor thresholds below are the approved plan's SUGGESTED values, calibrated
against the measured numbers of this build per R3 (owner-ordered work
start; sources in AGENTS.md section 5, entry 2026-11-27).  Fixture: the
packaged Series 60 parent (Lpp 280 m, B 45 m), default mesh 400x160.

| Item | Disposition | Check |
|---|---|---|
| a3 fast-path node fidelity | station/waterline curves seeded with the skin's own node parameters reproduce every tabulated offset: error 0 at the knots (the surface knot-reproduction anchor passes through) | `test_a3_fast_path_reproduces_table_nodes` (gate 1e-6·B/2) |
| a1 two-path agreement | general path (x = const plane routed through the marching engine) vs fast path: max point-to-polyline distance **2.1 mm / 2.2 mm** — PROPOSED threshold 1e-4 m recalibrated to 3 mm per R3.  The measured floor is the polyline CHORD ERROR at the keel-tangent knuckle (highest section curvature) at the declared sampling densities (station curve 401+27 samples; mesh 400x160); every SAMPLE point sits on surface and plane to 1e-9, so wrong-curve divergence (metres) still trips the anchor.  Halving the mesh spacing shrinks the deviation >3x (convergence test) | `test_a1_general_path_matches_fast_path`, `test_a1_mesh_refinement_converges` |
| a1 convergence | mesh 800x320 vs 400x160: fast-vs-general deviation shrinks >3x (quadratic chord-error regime confirmed) | `test_a1_mesh_refinement_converges` |
| a2 plane residual | all output points of 2 buttock + 3 diagonal planes: max residual **8.9e-16 m** (gate 1e-9 m); bottom-run points exact by construction (y = −d/b, z = 0) | `test_a2_plane_residual_within_1e9` |
| a4 topology | waterlines below the DWL: exactly ONE open curve each, endpoints on the AP/FP boundaries (<1e-6 m off); the 25 % B/2 buttock: ONE open, stern→bow monotone curve carrying an on-bottom run at z = 0 (Series 60 baseline-tangent row); 6 of the 72 batch curves carry bottom runs (3 buttocks + 3 diagonals) | `test_a4_*` |
| a5 legacy heights | 25/50/75 % B/2 buttock heights vs the table `_buttock_height` at the 21 tabulated stations: worst **0.1859 m** at the 75 % line, x = 84 m (table 0.169 m, surface 0.355 m) — the declared difference source is the table's vertical interpolation across the tangent-to-first-waterline jump vs the smooth surface.  PROPOSED 0.15 m recalibrated to 0.25 m per R3.  Re-measured 2026-12-07 with the fair-section buttock reader (was 0.1835 m; same station, table value moved 0.171→0.169 m) | `test_a5_buttock_heights_vs_legacy` |
| a6 determinism | same diagonal cut twice: bit-identical points/length/flags | `test_a6_deterministic` |
| a7 DXF integration | curves-bearing export: audit clean; DIAGONALS/BUTTOCKS/WATERLINES/SECTIONS entity counts equal the curve counts; TEXT pure ASCII; legacy export (curves=None) creates NO DIAGONALS layer | `test_a7_*` |
| a8 batch timing | full lines-plan batch (49 stations + 17 waterlines + 3 buttocks + 3 diagonals): mesh build 1.13 s + cuts **1.00 s** (budget 5 s; dev machine; mesh reusable across cuts) | `test_a8_full_lines_plan_batch_within_budget` |
| a9 legacy DXF snapshot | deterministic over the ENTITIES section (327,624 bytes) against the recorded golden, normalised only for ezdxf's per-document random FINGERPRINTGUID/VERSIONGUID and creation timestamp. **Regenerated 2026-12-07** for the fairing change: the retired golden pinned sections truncated at the first plateau of the half-breadth column (midbody stopped at z = 4.13 m instead of the top level), buttocks collapsed by a single NaN gap, and hairline-everything line weights. Current export: parametric section curves, buttock runs split at gaps, ≤0.5 m chord sampling, ISO layer weights 0.50/0.25/0.18/0.09 mm | `test_a9_legacy_dxf_bytes_unchanged` (golden: tests/data/legacy_lines_plan_a9_golden.dxf) |
| Diagonal convention | plane (0, cos a, sin a), value = centreline-crossing height: the cut's centreline-nearest point lands at z ≈ value (0.2 m gate) with |y| < 1 m at 45 deg | `test_diagonal_convention` |
| Mirror pass | buttock plane with mirror=True returns the starboard AND port curves (port = y-negated model, anti-plane carries b negated — d untouched, so waterline-like z offsets do not move); a waterline's two halves meet at the stem/stern profiles and merge into ONE closed loop carrying both sides | `test_mirror_pass_returns_both_sides` |
| Guards | out-of-span plane values refuse (§6, four-element message); unreachable planes refuse with the reachable band; unknown algorithm/kind refuse | guard tests |
| Declared deviations found while building | (i) the geomdl skin's coordinate EMBEDDING is (x, height, half-breadth) — surface.py reads slot 2; the engine reorders to ship (x, y, z) at every evaluation site; (ii) curves are NOT clipped to [0, B/2]: the interpolant's overshoot beyond the extreme half-breadths (max 5.0 mm above B/2 at the beam-max bulge, measured at x = 137) is kept on the curve — clipping would falsify geometry more than the mesh chord error; (iii) inverted node parameters carry ~1e-12 noise — near-duplicate samples dropped (1e-9) so the polyline cannot fold back | code comments + this record |
| Regression | full suite green (511 + 18 new); ruff clean | `pytest`; `uvx ruff check src tests` |

## Stage 0 — debt clearance: mirror-loop fix, trimmed-waterplane module, cleanroom lock (2026-11-28)

Stage 0 of the OpenHull 2.0 blueprint (owner-approved 2026-11-27; §5
entries of the same date). Fixture hulls: three analytic PLANAR-FACED
parents (box L100×B20×D20 m, longitudinal V-prism, linearly tapered
box) on which the interpolating skin, the faceted mesh and BOTH
buoyancy paths are exact — analytic assertions are pinned to float
noise, not sampling tolerances — plus the packaged Series 60 parent
(Lpp 280 m, B 45 m, mesh 200×80).

| Item | Disposition | Check |
|---|---|---|
| Mirror-loop merge fix | `_merge_mirror_loops` rewritten as nearest-endpoint pairing (the old first-touch pairing could join the wrong ends); the anti-plane now carries **b negated** instead of d (d untouched keeps waterline-like z offsets in place); a y-symmetric plane's two halves meet at the stem/stern profiles and merge into ONE closed loop | `test_mirror_pass_returns_both_sides` |
| Kernel defect 1: closure-ring dedupe | the hull-polyhedron closure rings dropped points that differ only in z — the stem/transom fan triangles collapsed and the stem face silently contributed ZERO signed volume (measured on the box: full-hull sum 26 666.67 m³ instead of L·B·D = 40 000.00 m³). Fix: 3D dedupe. After: 40 000.000000 m³ | `_hull_registry.add_loop` + `test_b3_*` (v0 guard now meaningful) |
| Kernel defect 2: cap-chain keys | adjacent triangles traverse a shared crossing edge in OPPOSITE directions and the two float computations are not bit-identical — exact byte keys fragmented the waterplane cap chain (box: 26 fragments, cap volume ≈ 0, submerged 15 797.62 m³). Fix: endpoint keys quantised to a 1e-9 m grid, cap points recovered from the first-seen crossing. After: one closed cap loop, 20 000.000000 m³ | `buoyancy_mesh_clip` + `test_b3_box_displacement_exact` |
| Kernel defect 3: inverter boundary drift | `_ParamInverter.invert` walked the bisection away from a bracket end whose coordinate EXACTLY equalled the target (the AP station x=0 landed at x=0.05 m: station area −3.7e-2 m², tapered-box sectional volume −6.1e-2 m³). Fix: equality short-circuit on the bracket ends. After: sectional path exact to machine zero | `_ParamInverter.invert` + `test_b3_tapered_box_displacement_exact` |
| waterplane_properties frame fix | e1 = x̂ − n_x·x̂ was algebraically wrong (normalised back to the HORIZONTAL x axis, out of the tilted plane — the waterplane area degenerated to its horizontal projection ×cos trim). Fix: e1 = x̂ − (x̂·n)n with the normal oriented up; the 3D centroid reconstructs from in-plane coordinates plus the constant plane offset, never from pts[0] | analytic waterplane rows below (area/lcf/ix/iy exact to 1e-15) |
| b3 analytic box, trim 2° | both paths exact: ∇ = L·B·T = 20 000 m³ (worst rel err 4.5e-15); the trimmed box does NOT keep symmetric centres — LCB = xm + t·L²/(12T) = 52.9089 m, VCB = (T² + t²L²/12)/(2T) = 5.0508 m, both to 1e-14; waterplane: area = L·B/cos = 2 001.22 m², lcf 50.000000 m, Ix = ℓ·B³/12, Iy = ℓ³·B/12 — worst rel err 1e-16 | `test_b3_box_*` |
| b3 analytic V-wedge, trim 1.5° | ∇/LCB/VCB closed-form (the V-section centroid is NOT z_w/2): worst rel err 5.5e-15; waterplane area/lcf/Ix ≤ 1.6e-15 | `test_b3_wedge_*` |
| b3 tapered box, trim 1° | mesh-clip exact to 3.2e-10 rel; sectional exact after defect-3 fix | `test_b3_tapered_*` |
| b1 upright degeneration (S60, T = 8 m) | vs the table-level chain: Aw 2.55e-4 rel, Ix 8.94e-4, Iy 4.16e-4 (gate ≤ 0.5%); ∇ 6.16e-5 (gate ≤ 0.2%); LCB 0.0050 m = 0.0018% Lpp (gate ≤ 0.05%) — the declared difference source is table-level linear interpolation vs the smooth surface | `test_b1_upright_degenerates_to_even_keel` |
| b2 dual-path across the trim grid −3…+3° | ∇ rel diff worst 1.24e-4 at +3° (gate 1e-3); LCB path difference worst 0.0153 m (gate 0.05% Lpp = 0.14 m) | `test_b2_dual_path_agrees_across_trim_grid` |
| b4 trim about the LCF (δ = 0.25°/0.5°) | the residual is pure second order: doubling δ scales the shift 3.916× (θ² law = 4, gate 3.5–4.5); |δV|/V = 4.54e-4 at 0.5° — the plan's 1e-6 is the δ→0 limit, recalibrated per R3 | `test_b4_trim_about_lcf_preserves_displacement` |
| b5 floating_position cross-check (trim 1°, both ships) | plane vs equilibrium-solve drafts: fore +0.0053 / aft −0.0040 m (Series 60), +0.0031 / −0.0003 m (JBC analytic) — gate 0.05 m; the declared difference source is floating_position's per-station local-draft approximation (B2 will replace the comparison, not the approximation) | `test_b5_matches_floating_position_*` |
| b6 guards | trim 3.5° (band ±3°), heel ≠ 0, draft above the tabulated span, waterline leaving over the deck edge (T=12, trim 3° → bow waterline z = 19.33 > 16.5): all refuse with field / value / allowed band / physical-reason messages | `test_b6_*` |
| b7 determinism + JSON | repeated runs byte-identical `to_dict()`; `json.dumps` round-trip | `test_b7_deterministic_and_json_serializable` |
| Cleanroom lock | no proprietary product names, binary addresses or decompiled evidence anywhere in `src/`, `tests/`, docs: the diagonal-plane convention now stands on the standard lines-plan drafting definition with the declared textbook gap (§5), and the GPL/behavioural evidence lines were removed from AGENTS.md / AGENTS_zh.md / intersections.py / attitude.py / VALIDATION.md | repo-wide grep (zero hits) |
| Private-path hygiene (owner-approved follow-up, 2026-11-28) | the archived JBC IGES anchor tests now read the archive location from the `OPENHULL_JBC_IGES_ARCHIVE` environment variable (unset → skip with instructions) instead of a hardcoded owner path committed since v1.11.0; the owner's private library paths (知识库/…) were removed from the constitution's Kwon and Wigley whitelist entries (both languages), and every internal plan/codename reference in public files was neutralised | `grep -rn "D:/\|知识库\|施工计划\|proposal" src tests *.md` (zero private/codename hits) |
| Edge-case polish (owner-approved follow-up, 2026-11-28) | (i) mirror-merged loops no longer repeat the junction point (a ridge-plane merge produced 801 points incl. 1 zero-length segment — now exact); (ii) a mesh vertex lying exactly ON the waterplane no longer breeds a zero-length phantom cap loop (box cap loop count 2 → exactly 1; volume was exact before and after) | `test_mirror_merge_has_no_duplicate_junction`; `test_b3_box_displacement_exact` (n_cap_loops == 1) |
| Regression | full suite green (529 + 23 new), ruff clean | `pytest`; `uvx ruff check src tests` |

## Stage 1 increment 1.1 — shared workspace state layer (2026-11-28)

The blueprint's Stage 1 first checklist item (owner-approved 2026-11-27;
contracts in ARCHITECTURE.md §3.2): `hull_id` handles, immutable
snapshots and a replayable event log shared by MCP / CLI / GUI.
Infrastructure only — the snapshot's displacement figures reuse the
whitelisted even-keel hydrostatics chain, so no §5 entry.  The
workspace is an explicit object (no module singleton, no wall clock —
deterministic step ordinals per §8).

| Item | Disposition | Check |
|---|---|---|
| w1 snapshot = whitelisted chain, exactly | box parent (L100×B20×D20): Cb 1.0 and ∇ = 40 000 m³ to 1e-12 rel; snapshot volume/cb are the hydrostatics chain's own floats (identity, not a recompute) | `test_w1_box_snapshot_exact_and_identity_with_chain` |
| w2 tier-3 anchor: JBC analytic parent | Cb 0.859748 vs the fitted target 0.8580 — 2.0e-3 rel (gate 5e-3); ∇ 178 741.55 m³ at the 16.5 m design draft; Series 60 registers with chain identity (∇ 166 002.03 m³, Cb 0.798471) | `test_w2_*` |
| w3 determinism + replay | two fresh workspaces, same ops → byte-identical JSON; subscriber sees exactly the replayed log (same order, same ordinals); subscription order deterministic | `test_w3_*` |
| w4 refusals, four elements | duplicate handle (names the `_rev2` alternative, history untouched), unknown handle (lists the known ones), blank handle, non-table source, non-callable subscriber — all refuse with field/value/allowed/reason | `test_w4_*` |
| Regression | full suite green (529 + 34 new), ruff clean | `pytest`; `uvx ruff check src tests` |

## Stage 1 increment 1.2 — dual-mode CLI/MCP hull tools over the ledger (2026-11-28)

The blueprint's Stage 1 second checklist item (owner-approved
2026-11-27): the Stage 0 geometry/attitude/IGES modules become callable
through the CLI and the MCP surface, both over the shared workspace
ledger, with the `teaching`/`engineering` dual-mode payload contract.
Subprocess-wrapper discipline unchanged; ARCHITECTURE.md §3.2 (handles,
compact payloads — point arrays only in artifact files).  No §5 entry:
every computation reuses whitelisted modules.

| Item | Disposition | Check |
|---|---|---|
| Ledger persistence | `Workspace.save/load` with a schema tag (`openhull-workspace-v1`); the offsets grid travels INSIDE the file (summaries stay the payload), round-trip restores stations/waterlines/half-breadths exactly; missing/corrupt/foreign-schema files refuse with four elements (never silently start a fresh ledger) | `test_workspace_save_load_round_trip_carries_tables`, `test_workspace_load_refuses_garbage` |
| CLI `hull-register` | CSV (+ moulded scales) or packaged parent at its declared anchors: Series 60 snapshot Cb 0.798471 / ∇ 166 002.03 m³ (chain identity); JBC parent Cb 0.859748 vs fitted 0.8580 (2.0e-3, gate 5e-3); duplicate handles refuse naming the `_rev2` path, history untouched | `test_register_*` |
| CLI `hull-attitude` | trim=0 reproduces the even-keel chain (b1-calibrated gate 2e-3); two-path gate ≤ 1e-3 enforced; mesh calibre (200×80) declared inside the JSON; |trim| ≤ 3° and unknown-handle refusals four-element | `test_attitude_*` |
| CLI `hull-lines` | true curves via the whitelisted intersection engine; mirror waterline = ONE closed loop (the Stage 0 fix, now user-facing); full points land in a `openhull-curves-v1` artifact file — the stdout JSON stays compact; bad plane tokens refuse naming the kinds | `test_lines_*` |
| CLI `hull-iges` | registered skin → IGES entity 128, read back and rebuilt (1 entity) | `test_iges_round_trip` |
| Dual-mode payload | `mode="teaching"` attaches plain-language notes + governing sources; engineering (default) carries NO teaching block — the compact contract is stable | `test_attitude_teaching_mode_carries_notes`, `test_lines_teaching_mode` |
| MCP surface | 4 new tools (`openhull_hull_register/lines/attitude/iges`) subprocess-wrap the CLI; the tool listing test pins all 9; a REAL two-call flow (register → attitude → lines) shares one ledger path; without a ledger path the ephemeral per-call behaviour is DECLARED in the payload | `test_mcp_handle_flow_two_calls_share_the_ledger`, `test_mcp_ephemeral_ledger_is_declared`, `test_build_server_lists_openhull_prefixed_tools` |
| Old-tools byte-regression | the five task-book tools' code paths untouched; their contract tests pass verbatim | `test_mcp_server.py` (unchanged tests) |
| Regression | full suite green (529 + 50 new), ruff clean | `pytest`; `uvx ruff check src tests` |
| Deferred to release | `skills/openhull/SKILL.md` + live-skill sync advertise the handle tools only from the next release tag (they do not exist in v1.11.0 installs) | release checklist |

## Stage 1 increment 1.3 — local Web GUI v0.1 `openhull gui` (2026-11-28)

The blueprint's Stage 1 third checklist item (owner-approved
2026-11-27; plan anchors g1–g4): the offline local workbench.  Loopback
HTTP + SSE ledger watching; Three.js r128 (MIT) VENDORED in the package
(wheel contents verified: gui_static ships all four assets); the GUI is
a thin view layer — every number comes from the whitelisted modules
over the API, refusals surface §6 verbatim (g4).  No §5 entry.

| Item | Disposition | Check |
|---|---|---|
| g1 offline assets | index/app/style served locally; the page carries ZERO external URLs; unknown asset names refuse (no arbitrary file reads); Three.js vendored, wheel-verified | `test_g1_*` |
| g2 live sync | the server watches the ledger file (mtime+size fingerprint, 0.25 s poll) and pushes SSE `ledger_changed`; the test drives a REAL external mutation (another Workspace instance saves the file) and reads the event off the stream | `test_g2_sse_pushes_when_external_process_touches_the_ledger` |
| g3 snapshot export | the workbench builds a single-file HTML (mesh + vendored renderer inline) via a browser download — verified interactively by the owner (browser-side); the mesh payload contract is pinned server-side | `test_api_hull_serves_snapshot_and_closed_mesh` |
| g4 refusals verbatim | unknown handle/asset/bad route → the §6 four-element JSON, not a stack trace; `SpecValidationError` surfaces with field/value/why intact | `test_api_hull_unknown_handle_surfaces_section6_verbatim`, `test_g1_unknown_asset_refuses` |
| API contracts | `/api/hulls` ledger list; `/api/hull/<id>` snapshot + closed-polyhedron mesh (200×80 calibre, >32k verts / ≥64k faces); `/lines` true-cut groups; `/hydrostatics` numbers are the whitelisted chain's OWN floats (identity assertion, no GUI recompute) | `test_api_*` |
| 2D lines + panels | three-view lines canvas (body/sheer/half-breadth) drawn from true-cut curves; hydrostatics panel with a live draft slider; teaching toggle shows the shared `teaching.py` notes | server contracts above; visual check by the owner |
| Regression | full suite green, ruff clean | `pytest`; `uvx ruff check src tests` |

## Stage 1 review round — browser-perspective fixes (2026-11-28)

An independent browser-perspective review of the Stage 1 increments
found five issues; all actionable ones fixed the same day (the fifth is
a declared Stage 2 direction, matching the reviewer's own suggestion).

| Item | Disposition | Check |
|---|---|---|
| MIME types exact | style.css was served as `text/plain` (real browsers refuse it → the layout collapses); now style.css = `text/css`, app.js/three.min.js = `application/javascript`, pinned per asset | `test_g1_mime_types_are_exact` |
| 2D lines aspect ratio | the three lines views stretched metres independently (a 280 m ship drew like a square tug); both axes now share ONE metres-per-pixel scale per view, drawing centred | visual (browser); the data contract unchanged |
| Windows tab-close spam | the SSE stream caught BrokenPipe/Reset but NOT `ConnectionAbortedError` (what Windows browsers raise on tab close) → terminal spam; added | code fix (runtime behaviour) |
| Trim slider + lines teaching cards | the workbench gains the blueprint's teaching moment: a TRIM slider (±3°) driving a new `/attitude` endpoint (whitelisted two-path chain) with ∇/LCB/VCB and the 3D waterplane TILTING live; lines teaching notes now render in teaching mode | `test_api_attitude_trim_slider_endpoint` |
| Docs version note | docs/mcp.md now states the four hull_* tools are NOT in the v1.11.0 install (use @main or wait for the next tag) — installing the pinned tag and finding no tools was the trap | doc only |
| Deferred (declared) | mesh-per-request caching and the duplicate waterline guard inside hull-attitude stay for Stage 2's multi-patch kernel (single hull is fast enough); 2D→3D click-highlight stays for the deeper-interaction pass | Stage 2 direction |
| Visual pass (owner feedback: 光影/UI) — verified by SCREENSHOT loop | (i) two-tone naval paint split EXACTLY at the live waterline by a shader hook (steel grey-blue topsides / antifouling red below — the paint line follows the draft slider and the tilted waterplane); (ii) radial-gradient water plane at sane opacity (0.9 hid the whole hull at design draft → 0.42); (iii) dusk-gradient backdrop + three-point light rebalance; (iv) default view = partial-load waterline (~62 % depth) with deck capped ON and surface-lines OFF (the design-draft default sank the hull to its deck edge — everything red); (v) crease edges dimmed. Server contracts untouched; the visual loop = real browser screenshots before/after | `test_gui_server.py` 12 passed + ruff clean; screenshots in session artifacts |
| Regression | full suite green, ruff clean | `pytest`; `uvx ruff check src tests` |

## Stage 2 increment 2.1 — multi-patch hull model data kernel (2026-11-28)

The blueprint's Stage 2 first checklist item begins (owner-approved
2026-11-27; plan in the internal Stage 2 proposal): `HullModel` +
`SurfacePatch` / `FeatureCurve` / `SymmetrySpec` per ARCHITECTURE.md
§3.1.  Geometry data structures only — the wrapped skin is the
ALREADY-WHITELISTED 2026-10-05 entry, so no §5 addition.  The 2.1
promise is the BRIDGE: zero numeric drift into the proven pipeline;
true multi-patch construction (IGES importers, chine files, fitting)
lands in 2.2 on top of this model.

| Item | Disposition | Check |
|---|---|---|
| h1 bridge identity | `from_offsets_table` → `to_skin_mesh` reproduces the direct pipeline's mesh EXACTLY (vertex/param arrays `array_equal`) and a waterline cut through the model mesh equals the direct cut point-for-point — the bridge is wiring, not a recompute | `test_h1_bridge_mesh_identity` |
| h1 bridge shape | one `starboard` patch + legacy skin handle; `summary()["mesh_bridge"] == "legacy-skin"` | `test_h1_single_starboard_patch_with_legacy_skin` |
| h2 determinism + JBC | two models from the same JBC parent → byte-identical JSON summaries; the wrapped skin carries the w2 Cb anchor untouched | `test_h2_jbc_parent_bridge_summary_deterministic` |
| h3 feature curves | chine (C0) + sheer (C2) round-trip through `to_json`; unknown role / bad continuity / single-point / non-FeatureCurve each refuse four-element | `test_h3_*` |
| h4 symmetry + hygiene | three modes legal, unknown mode refuses, `set_symmetry` replaces and refuses foreign objects, blank model name refuses, non-table bridge refuses, multi-patch meshing refuses naming 2.2 (never silently mesh one patch) | `test_h4_*` |
| Regression | full suite green, ruff clean | `pytest`; `uvx ruff check src tests` |

## Stage 2 increment 2.2 — C1 importers + C2 least-squares fitting (2026-11-29)

The blueprint's Stage 2 second checklist item (owner-approved
2026-11-27): external hull data reaches the data model.  Three
in-package pieces, geometry only — no §5 entry.

| Item | Disposition | Check |
|---|---|---|
| C1 grid CSV | generic NON-uniform offsets grid CSV (station_m + wl_<height> columns, moulded half-breadths in metres) → linear resample onto Simpson-compatible uniform grids (the DTMB-loader pattern); declared Lpp/beam VALIDATED against the table extent (a mismatch is a different ship - refuse); 6 refusal kinds (header, duplicate waterline heights, missing keel row, negative half-breadths, non-numeric cells, mismatched scales) | `test_c1_*`; the non-uniform barge imports to Cb 1.0 / ∇ = 2500 m³ exact (1e-9) |
| C1 feature CSV | x/y/z polyline → FeatureCurve (C0 by default - an imported break is a break until proven smooth); header/point-count/numeric refusals | `test_c1_feature_curve_csv`, `test_c1_feature_curve_refuses_bad_files` |
| C2 in-package LSQ fitter | `fit_surface_least_squares` (Piegl & Tiller A9.7 + Eqs. 9.63-9.69, implemented in-package with A2.1/A2.2 basis): WHY in-package — geomdl 5.4's `approximate_surface` was probed and found defective, deviating 14 m on a bilinear field exactly representable in the spline space (probe kept as a permanent anchor).  The near-interpolating regime is GUARDED: fewer than 2 data points per control point measured 1064 m overshoot on the Series 60 grid (19x25 probe) → refused with the four elements | `test_f1_lsq_linear_data_is_exact` (≤1e-10, any legal control count), `test_f1_lsq_guard_refuses_near_interpolating_regime` |
| C2 declared deviation | the 10x13 probe on the Series 60 grid: knot deviation 0.3095 m DECLARED (the reduced model's own tolerance) while the dense re-cut's displacement agrees with the original chain to 0.002 % — the reduced model is the same ship within its declared tolerance; monotonicity pinned (10x13 < 9x13) | `test_f1_lsq_fit_declares_deviation`, `test_f1_lsq_more_controls_fit_better` |
| C2 pipeline plug | the LSQ skin is an `OffsetSurface`: meshing and dense re-cut work unchanged | `test_f1_lsq_*` |
| IGES multi-patch | `HullModel.from_iges`: every entity-128 surface becomes a patch; the official NMRI JBC archive loads (45 patches, symmetry = none as modelled); multi-patch meshing refuses naming 2.3; missing/broken files refuse | `test_f3_iges_multi_patch_loads_into_the_model` (env-gated, verified with the archive) |
| Regression | full suite green, ruff clean | `pytest`; `uvx ruff check src tests` |

## Stage 2 increments 2.3 + 2.5 — multi-patch meshing, FFD, plate unfolding, templates (2026-11-29)

The blueprint's Stage 2 remaining items, pushed in one pass on the
owner's order ("把 Stage 2 推完"): true multi-patch meshing/cutting,
C3 free-form deformation, the initial developable-plate unfolding,
the multihull assembly and the C6 template mechanism.  Geometry only
— no §5 entry.

| Item | Disposition | Check |
|---|---|---|
| In-package rational evaluation | geomdl 5.4.0's `NURBS.Surface` evaluation was probed and found DEFECTIVE on non-unit weights (a minimal rational Bezier returns mathematically impossible points — all three coordinate slots collapse to the same number; on official JBC patches clamped boundary rows evaluate outside their own control polygon, which no positive-weight rational surface can do).  Multi-patch meshes evaluate through the in-package homogeneous de Boor evaluator (Piegl & Tiller tensor products over the audited A2.1/A2.2 basis); unit-weight BSpline evaluation (the whole v1.x chain) agrees with geomdl to 1e-9 | `test_m1_in_package_evaluator_matches_geomdl_on_unit_weights`, `test_m2_geomdl_rational_evaluation_is_defective_probe_pinned` |
| Frame discipline | the geomdl skin's control embedding is (x, height, half-breadth) while the mesh pipeline works in ship coordinates — `patch_from_offsets_skin` pre-swaps the bridge patches (and shifts modules by `dx`); IGES patches carry their ship-frame entity values verbatim; one frame everywhere downstream | `test_m9_split_skin_waterline_crosses_the_seam` (a full-length waterline over two patches as ONE chain, x 0→280 m, \|y\| max = B/2 within the declared overshoot) |
| Model mesh assembly | `assemble_model_mesh` evaluates every patch on its own clamped parameter domain and assembles all symmetry images (port mirror exact to 1e-12; multihull = demihull + mirrored demihull at ±y_offset, offset > 0 guarded — 0 would self-collide); the plane cut chains per-triangle segments ACROSS patches by position-keyed stitching | `test_m7_port_starboard_mirror_is_exact`, `test_m8_multihull_assembles_two_demihulls_and_cuts_both`, `test_m9`/`test_m10` |
| Volume | `model_mesh_volume` (divergence theorem) is exact on a closed six-patch box (24.000000 vs L·B·H, 1e-12) and REFUSES on an open envelope (four elements) — the six-face box with one face removed measured 72 open edges and was caught | `test_m3_closed_box_volume_is_exact`, `test_m5_open_envelope_refuses_volume` |
| Official JBC IGES, measured + declared (upgrades the w2-era "scale/axis not anchored" note) | the archive's own Description PDF pins units = mm and model scale 1:40 ("JBC (Lppm = 7.000 m)"; L.W.L. 412.5 mm = 16.5 m design draft — both match the task book exactly); measured beam ±562.5 mm = 45.0 m full scale, z max 630.4 mm; the 45 patches partition the visible hull+deck area (17.46 m² model total ≈ visible area) BUT the boundaries do not stitch into a watertight envelope (exact seams exist — minimum neighbour gap 0.000000 mm on the flat-bottom halves — yet the overall boundary-neighbour median is 13.9 mm model scale = 0.55 m full scale) → enclosed volume unavailable, L.W.L. 412.5 mm waterline fragments into ≥2 chains; TRUE waterline extraction from THIS file needs seam reconstruction beyond the file's information content | `TestJbcIgesMultiPatch` (env-gated, verified with the archive) |
| Closed-loop length fix | `_finalize` counted a closed curve's length WITHOUT its closing segment (the multi-patch round exposed it): closed curves now report the full perimeter; open curves unchanged; the only prior length assertion was a two-run equality (both sides shift equally, still passes) | `test_m4_box_plane_cuts_close_exactly` (perimeter = 2(L+B) etc. to 1e-12) |
| C3 FFD lattice | trivariate clamped-uniform control box (Sederberg & Parry convention) over the audited A2.1/A2.2 basis; identity exact (0.0), affine control moves reproduce the affine map to 2e-16 with the closed-box volume scaling by \|det J\| (24 → 26.4 m³ for det 1.1), the pure shear x→x+0.3·z conserves volume to 2e-14 (the plan's volume-conservation anchor; an asymmetric bulge measurably changes it, measured −0.96 m³) | `test_f1`–`test_f4` |
| FFD model level | control-point-level transform: exact for affine moves (4e-16 vs the vertex map); the classical DECLARED approximation otherwise (non-affine bulge deviation measured at model scale, test-bounded 1e-4..0.5 m); rational (IGES) patches refuse — moving control points while keeping weights is not the rational surface's image | `test_f5_model_level_affine_is_exact_non_affine_declared`, `test_f6_rational_patch_refuses_at_model_level` |
| Plate unfolding | developability diagnostic = normal drift of adjacent quads ALONG the rulings (developable ⇒ float noise 2e-8 rad; a sphere drifts 0.035 rad/quad and is refused with the four elements); the two-circle triangle unfolding places every point from in-quad distances with min-turn / min-diagonal tie-breaks; the cylinder and the prismatic hard-chine boat's V-bottom + flared side panels unfold with area differences 1.9e-16–5.7e-16 and diagonal residuals ≤1.9e-15, every grid edge length preserved | `test_u1`–`test_u7`; the milestone chain (C1 chine CSV → C0 FeatureCurve → panels → unfold) closes in `test_u2_chine_boat_milestone_chain` |
| C6 template mechanism | parent (Series 60 / JBC, both §5-registered) → affine mother-ship scaling → Lackenby onto the requested Cb/LCB → bridge model; achieved Cb 0.75 reached within 1e-4 and measured independently on the carried table; LCB 2.0 % reached within the transform's own tolerance (achieved 2.0026, declared); builds byte-deterministic; unknown parents refuse naming the parent registry | `test_t1`–`test_t7` |
| Regression | full suite green, ruff clean | `pytest`; `uvx ruff check src tests` |

## Stage 2 increment 2.4 — multi-ship-type dimension statistics (2026-11-29)

Unblocked the same day: the owner-approved data source was already in
the local knowledge base (林焰《船舶设计原理》第4版 §4.3 — INDEX §13
had it booked).  Page-verified BEFORE coding (the §5-first rule):
OCR vs original scan pages read side by side, ZERO transcription
errors on every registered table.  §5 entry 2026-11-29 (EN+ZH) first,
implementation second — the bulk-carrier sizing chain untouched.

| Item | Disposition | Check |
|---|---|---|
| Page verification | Table 4-3 (η_DW, 22 types, 书页103/PDF p113), Table 4-5 (Cb=A−B·v/√L, 13 coefficient rows, 书页109/p119), Table 4-6 (L/B + B/d, 24 types, 书页109–110/p119–120), Table 4-1 (Cb–Fn pairing, 书页99/p109) all read against the original pages; per-type dimension regressions verified on 书页108/p118 (complete sets only).  CORRECTED in the same-day review round: the bulk-carrier draft exponent is d = 0.0441·L^1.051 (first transcribed 1.031 — a 10.4 % draft error at 100k t, caught by the cross-agent review and re-verified at 350 DPI), and the earlier "print defect" note on Table 4-1 Fn=0.38 was RETRACTED (the 350-DPI re-read shows the book prints 0.56~0.58 cleanly; that column feeds no code) | renders archived under _probe_gui/pagcore (internal) |
| §5 registration | AGENTS.md §5 + AGENTS_zh.md §5 entry 2026-11-29: the four tables + the regression sets with book page numbers and applicability notes; bands declared GUIDANCE (advisory report), not acceptance limits | the §5-first rule honoured (tables entered before any code) |
| `openhull.ship_types` registry | 24 type ids with exact (L/B, B/d) bands + 22 η_DW rows (2 declared absent: twin-hull passenger, sub-1000 TEU feeder); 13-row Cb-speed formula registry with per-family v/√L band guards (L converted m→ft per the book's note, declared); Cb-Fn pairing lookup banded Fn ≥ 0.3; per-type DW regression suggestions (3 complete sets) with deadweight-band guards | `test_y1_registry_transcribes_the_book_exactly` (equality pins on 11 ratio rows + 4 η_DW rows), `test_y3`/`test_y4`, `test_y5`, `test_y8` |
| Advisory fit report | `type_fit_report` flags in-band/out-of-band per ratio (JBC 280×45×16.5 lands inside the double-hull bulk-carrier bands; L/B 2.0 barge FLAGS out without refusing); wired into `build_template(..., ship_type=...)` (unknown ids refuse) | `test_y6_fit_report_is_advisory`, `test_y7_template_wiring_attaches_the_fit_report` |
| Bulk-carrier chain drift | NONE: spec/main_dimensions/weight_balance untouched — the multi-type capability is additive (registry + template advisory report) | full suite: every pinned anchor byte-identical |
| Regression | full suite green, ruff clean | `pytest`; `uvx ruff check src tests` |

## Stage 2 review round — cross-agent findings fixed (2026-11-29)

The owner routed the Stage 2 work through a second agent for review;
its five substantive findings were re-verified hands-on (all
confirmed, one WORSE than reported) and fixed the same session, plus
two declaration corrections on the textbook transcription.  A NEW
declared limitation surfaced during the fix verification (conforming
boundaries, below).

| Finding | Fix | Check |
|---|---|---|
| P0-1 mirrored-winding volume cancellation | `assemble_model_mesh` reverses each mirrored image's triangle winding (the y-negation alone mirrored the ORIENTATION too; port half turned inside out and the divergence sums cancelled) | `test_m12_mirror_winding_volume_is_exact`: the two-box catamaran now integrates 48.0 exact (measured 0.000000 before) |
| P0-2 non-square grid re-indexing | `ModelMesh.grid_shapes` records (rows, cols) per image at assembly; `cut_model_plane`/`image_grid` use the recorded shapes (sqrt-count guessing deleted); meshes without shapes refuse naming `to_model_mesh` | `test_m13_non_square_grid_cuts_exact`: nu=8/nv=3 waterline perimeter 12.0 exact (was silent garbage: 36.375 m + 12 phantom curves); nu=5/nv=3 station 14.0 exact (was a raw ValueError crash) |
| P0-3 draft exponent transcription | book prints d = 0.0441·L^1.051 (350-DPI re-read of the archived page); first transcription 1.031 corrected in `ship_types.py` + AGENTS.md §5 (EN+ZH) + the test anchor; a 100k t bulk carrier's suggested draft moves 12.86 → 14.36 m | `test_y8` pins the 1.051 formula equality |
| print-defect retraction | the earlier "Table 4-1 Fn=0.38 prints 0.56~0.38" note was the initial 110-DPI OCR pass misreading; the 350-DPI re-read shows the book prints 0.56~0.58 cleanly — declaration RETRACTED in §5 (EN+ZH) and the module docstring (that Cp column feeds no code, so no numeric impact) | AGENTS.md §5 correction note |
| P1-1 unfold without its gate | `unfold_panel` runs `panel_curvature` INSIDE (new `ruling` argument, refused before any placement); the 2-D shoelace now splits quads on the SAME b–d diagonal as the 3-D sum, per-triangle absolute values | `test_u3_sphere_is_refused_inside_unfold` (a sphere used to flatten with a 0.00e+00 area report); the cylinder/boat anchors keep their exact areas under the unified split |
| P1-2a resample peak loss | the returned table's beam is the SOURCE table's widest offset; when the linear resample clips the peak by > 1% (declared tolerance), the loader refuses | `test_c1_peak_station_survives_resampling` (measured: declared 20.0 m → returned 18.4 m before; now refuses, and a 31-station resample that lands on the peak keeps 20.0) |
| P1-2b FFD scalar loops | batched A2.1/A2.2 (closed-form span on the uniform clamped knots + vectorised recursion with real knot gathers) and one einsum tensor contraction | identity exact 0.0, affine 8.9e-16, shear-volume conservation and model-level agreement unchanged (test f1–f8 green); 97 686-vertex mesh (200×80) deforms in 0.040 s |
| hull_templates stale docstring | the "statistics BLOCKED" paragraph replaced by the shipped ship_type= advisory-report description | module reads consistently |
| NEW declared limitation: conforming boundaries | the divergence volume requires adjacent patches to meet at the same boundary NODE positions (matching boundary densities); a 200×80 six-face box whose neighbours sample the shared edge at different densities measured 1680 open edges and was REFUSED — honest guard, documented in `model_mesh_volume` | refusal behaviour itself is the anchor; conforming assemblies (nu=nv boxes, catamaran, split skin) integrate exactly |
| Regression | full suite green, ruff clean | `pytest`; `uvx ruff check src tests` |

## Wiring round — Stage 2 modules reach CLI/MCP + the 116.6 m ship chain (2026-11-29)

The cross-agent review's wiring finding, closed on the owner's order
("接线轮").  DESIGN DECISION: the ledger keeps taking OFFSETS-BACKED
citizens only — raw multi-patch IGES carries its own units (JBC =
mm at 1:40) and need not be watertight, so it would poison the
metre-scale snapshot semantics; the model-level surface is an
INSPECTOR (file -> stdout JSON), declared not-registered.  The GUI
needs NO change: new handles flow into the workbench through the
Stage 1 ledger + SSE by construction.

| Item | Disposition | Check |
|---|---|---|
| J1 `hull-register` grid CSV | header sniff routes the self-describing format (station_m + wl_<height>) to the C1 loader: scales DERIVED from the data, --lpp/--beam optional VALIDATED declarations; the DTMB format keeps its contract | `test_register_grid_csv_is_self_describing` (box Cb 1.0/volume exact via the CLI; wrong declared scale refuses) |
| J2 `hull-template` | build_template -> bridge table registered under a handle; stdout carries snapshot + the full declaration (parent provenance, Lackenby achieved, ship-type fit); unknown parent/type refuse through | `test_hull_template_registers_and_declares` (Cb 0.78 achieved 1e-4; fit flags L/B in-band and B/d OUT-of-band — advisory), `test_hull_template_unknown_parent_refuses` |
| J3 `hull-model` inspector | IGES -> patch count, as-modelled bounds (declared, no conversion), optional mesh JSON export; never touches the ledger | `test_hull_model_inspects_the_jbc_archive` (45 patches, half-beam 562.5 mm), `test_hull_model_missing_file_refuses` |
| J4 MCP | `openhull_hull_template` + `openhull_hull_model` (subprocess discipline); instructions + `docs/mcp.md` tool table 9 -> 11 | `test_mcp_server` tool-set pin |
| J5 116.6 m real-ship chain | `examples/real_ship_116/make_grid_csv.py` converts the R7 digitisation (Chinese row names, mm) into the grid CSV; the chain converter -> C1 loader -> ledger -> true station cut runs in tests | `tests/test_real_ship_116.py` |

### Wiring-round review corrections (same day, cross-agent re-review)

| Finding | Fix | Check |
|---|---|---|
| 船底线 misread -> phantom fin | the JSON's 船底线 row is the station's BOTTOM HEIGHT at the centreline (corroborated in-table: station 0's 1000 纵剖线 height 6.053 m precludes any hull below ~5.9 m there); the converter now zeroes every waterline below the bottom height (station 0's "missing" 1000-5000 WL rows were never missing) and declares the baseline row zero; measured: station-0 area at 7 m draft 43.66 -> 5.30 m^2 (review's real value ~4.63), volume -3.58 -> **-4.28 %**, Cb -0.026 -> -0.032, LCB -0.99 -> **-0.60 m** (improved, as the fin-dragging diagnosis predicted) | `test_hydrostatics_land_in_the_digitisation_band` (updated declared bands: volume 5 %, Cb 0.045, LCB 1.0 m) |
| zero-width baseline ZeroDivision | `waterplane` guards the degenerate aw <= 0 waterplane (keel row of a risen-bottom table): LCF is a 0/0, DECLARED 0.0; the vertical integration consumes aw/ix only, both genuinely zero | `test_risen_bottom_zero_baseline_does_not_crash` (baseline all-zero table: keel waterplane zeros, 8 m hydrostatics whole) |
| grid --draft vs deepest waterline | grids tabulating above the design draft (deck-region waterlines) register with an EXPLICIT draft: `Workspace.register_hull(draft=...)` validated 0 < draft <= top; the CLI accepts --draft inside the range (snapshot displacement evaluated there) and refuses outside | `test_register_grid_explicit_draft_within_tabulated_range` (draft 10 on a top-12.5 grid -> snapshot 10.0 exact; draft 13 refuses) |
| MCP sentinel swallow | `tool_hull_template` cb/lcb_pct -> None-sentinels (a given 0.0 IS a request: lcb_pct=0.0 now REACHES the CLI — proven by the honest Lackenby out-of-band refusal the s60 2.5->0 move earns); `tool_hull_register` scales only passed when given (grid CSV registers without scales) | `test_mcp_hull_template_lcb_zero_is_a_value` (refusal-through + in-band 1.5 achieved), `test_mcp_hull_register_grid_csv_without_scales` |
| Regression | full suite green, ruff clean | `pytest`; `uvx ruff check src tests` |


### A轮 — Stage 2 capability wiring (2026-11-29/30, Route A)

The wiring round's declared deferral ("FFD/展开 CLI 挂下轮") closed:
FFD deformation, plate unfolding and the multi-patch IGES direct view
are reachable from all three surfaces.  Still no AGENTS.md section 5
entry - pure computational geometry and infrastructure on the already
whitelisted lattice/divergence machinery.

| Item | Disposition | Check |
|---|---|---|
| A1 `hull_ffd.bulge_table` | a REAL trivariate-lattice breadth bulge on the table grid (x/z untouched -> the deformed table is a first-class ledger citizen).  Declared semantics: ABSOLUTE bump, amplitude as a share of the WIDEST half-breadth with a raised-cosine longitudinal window - an FFD lattice is an ADDITIVE displacement field, so a per-station PROPORTIONAL scaling (y -> y*(1+a*w)) is not exactly representable by any fixed control lattice; the absolute declaration keeps the implementation honest.  Moulded beam recomputed as 2*max(y) (declared before/after); requested vs REALIZED amplitude both declared | `test_a1_zero_amplitude_is_the_exact_identity` (bit-exact), `test_a2_window_centre_grows_by_the_declared_bump` (centre +a*B/2 exact, realized 0.24996 vs 0.25), `test_a3_bulge_parameters_refuse`, `test_a4_bulge_chain_through_the_ledger` (CLI x2, monotone volumes) |
| A2 plate unfolding | `table_panel_grid` cuts a starboard sub-block from the tabulated shell (snapped window DECLARED); the developability gate runs INSIDE `unfold_panel` - a doubly-curved panel refuses WITH its measured drift, which is the engineering answer; `save_plate_dxf` nests the plate 1:1 metres (outline + ruling grid + ASCII annotations) | `test_a5_panel_window_snaps_and_declares`, `test_a6_degenerate_panel_window_refuses`, `test_a7_flat_panel_unfolds_exact_and_the_dxf_carries_the_grid` (50x6 m exact, residual float noise, DXF layers pinned), `test_a8_doubly_curved_panel_refuses_with_measured_drift`, `test_a11_cli_hull_unfold_contract` (exit 2 verbatim refusal) |
| A3 model registry | `model_registry.py`: id -> file beside the ledger (schema-tagged, duplicate/missing-file refusals, missing file reads EMPTY for the GUI-starts-first case).  The workbench renders REGISTERED models only - a query-param file path would hand the loopback server's reader to any local page, so that door stays shut.  CLI `hull-model --register MODEL_ID` | `test_a9_registry_roundtrip_duplicate_and_missing_refusals`, `test_a10_cli_hull_model_register_and_duplicate_refusal` |
| A4 CLI | `hull-ffd` (--bulge X AMP LEN --as-hull-id NEW; before/after snapshots + volume delta at the same draft) and `hull-unfold` (--x LO:HI --z LO:HI [--ruling u] [--dxf]) | `test_a4`, `test_a11` |
| A5 workbench | `/api/models` (identity list), `/api/model/<id>` (assembled mesh + tri_patch + patch_spans/grid_shapes, as-modelled units DECLARED; server-side cache keyed on the file fingerprint), `/api/hull/<id>/unfold` (flat grid + numbers; refusals surface verbatim).  Page: multi-patch dropdown (per-patch hues + seam loops client-side from grid_shapes), plate-unfold card with the 2D preview | `test_a12_gui_models_list_and_mesh` (tri_patch length == triangles, unknown id 404), `test_a13_gui_unfold_endpoint_success_and_refusal` |
| A6 MCP | `openhull_hull_ffd` + `openhull_hull_unfold` (subprocess discipline); `openhull_hull_model` gains register/workspace; instructions + docs/mcp.md 11 -> 13.  BONUS FIX (found while wiring): `tool_hull_lines` / `tool_hull_iges` wrote their artifacts into the call's EPHEMERAL temp dir - deleted before `_payload` checked is_file(), so deliveries silently vanished; artifacts now land in persistent `<cwd>/openhull_out/<stage>` (the tool_run pattern) | `test_a14_mcp_ffd_and_unfold_deliver` (plate.dxf live on disk), `test_a15_mcp_lines_artifact_survives_the_call` |
| Fit-gate discovery (declared) | the knuckled BOX shell refuses the fitted-surface 4e-6 m gate - the skin chain (hull-lines/hull-iges/GUI mesh) needs a FAIR hull; the test fixtures carry Series 60 for those paths.  Also the first curved fixture was refused by the physical Cp<=1 guard and rebuilt fullest-at-midship | fixture comments in `tests/test_stage2_wiring.py`; the refusals are the guards working |
| Regression | full suite green, ruff clean | `pytest`; `uvx ruff check src tests` |


#### A轮 review corrections (same day, cross-agent re-review)

| Finding | Fix | Check |
|---|---|---|
| 🟡 FFD stretched a zero-breadth keel into a phantom flat (measured 0.43 m of invented centreline flat on the 116.6 m ship at +8 %) and any pinch refused the moment a y = 0 point went negative (-5 % on the same ship refused with y = -0.41) | `bulge_table` semantics CORRECTED to proportional growth: the lattice's v (breadth) axis is a TWO-LAYER grid with the CENTRELINE LAYER PINNED at zero and the outer layer carrying `amp * y_max * window` - the linear v-interpolation then scales every breadth by its own share (y' = y*(1+amp*window), exact partition of unity), so the keel and the stem/stern posts can never leave y = 0 and any in-band amp (> -1) keeps y' >= 0 by construction | hands-on: +8 % on ship116 keel row 0.431 -> **0.000**, -5 % pinch now succeeds (min y 0.0); `test_a2` (keel-row-pinned assert added, centre 1.25x exact), `test_a16_proportional_pinch_on_a_risen_bottom_table` (risen-bottom pinch green, window-outside stations untouched) |
| 🟡 GUI auto-ran the unfold card on every hull switch with a midship window -> the page opened straight into a "DOUBLY CURVED" red refusal nobody asked for; a refused attempt left the PREVIOUS panel's drawing, numbers and badge on screen next to the red error | the card PREFILLS from the ship's principals but no longer auto-runs; every refusal (and every hull switch) CLEARS the stale preview via `clearUnfoldCard()`; a ruling u/v selector joined the card (parity with the CLI) | hands-on browser: open page -> error box hidden + card empty; 86.4 m2 success -> refused window -> card cleared (rows 0, badge dash) WITH the error shown |
| 🟡 model registry changes did not live-sync (watcher covered only the ledger); hull-scoped panels stayed live during model view (sliders re-added a metre-scale waterplane on the mm-scale JBC; "export 3D snapshot" exported the PREVIOUS hull) | `_ledger_fingerprint` covers `<workspace>.models.json` beside the ledger -> SSE -> dropdown refresh; model view HIDES the hydrostatics/trim sections, the unfold card and the snapshot button (`setHullPanelsVisible`), with `state.modelId` guards in scheduleDraft/scheduleTrim/refreshUnfold/exportSnapshot | hands-on browser: `hull-model --register late_model` while the page was open -> the dropdown gained the entry in ~2.5 s WITHOUT reload; model view hides all four hull controls and returning to the hull restores them |
| ⚪ small closures | `mcp_server.__all__` gained the previously missing `tool_hull_template`; `tool_hull_model(register=...)` without a workspace now carries the ephemeral-ledger note (like every other handle tool); `README.en.md` count synced to the new total | `test_mcp_server` (14 passed incl. the protocol-level tool list) |
| Regression | full suite green, ruff clean | `pytest`; `uvx ruff check src tests` |

## Stage 3 increments 3.1–3.3 — arbitrary floating attitude, KN cross curves, true 3D compartments (2026-11-30/12-01)

| Item | Disposition | Check |
|---|---|---|
| 3.1 B2 arbitrary floating attitude (draft + trim + heel in balance) | `b2.b2_balance`: damped Newton on (T_mid, trim, heel), residual triple (ρV−W, x_B−LCG, y_B−TCG), seeded from the proven 2-DOF chain; path A = tabulated section rings (wall-sided to depth) clipped per station against the heeled/trimmed line + Simpson; path B = the authoritative table lofted into a closed Catmull-Rom mesh clipped by signed tetrahedra (`attitude._clip_volume` extracted, shared); `pin_trim` for prismatic hulls. AMENDED 2026-12-01: the transverse residual is Eq.(3-4) IN FULL, `y_B − TCG = (KG − z_B)·tanφ` (see the 3.1 amendment row below) | flat-barge closed form: heel 26.565° at the inverted TCG (t = 0.35 exact), V heel-independent 2400 m³, GZ at the converged attitude < 5e-3, two-path diff < 1e-3; zero-TCG reproduces `floating_position`; mirrored TCG mirrors heel AND carries the Eq.(3-4) lever; `tests/test_stage3_b2.py` b1–b7 |
| 3.1 amendment: the transverse balance was missing Eq.(3-4)'s right-hand side (2026-12-01, measured) | The first balance wrote `y_B = TCG`, dropping `(z_G − z_B)·tanφ` from Ship Theory vol. 1 Eq.(3-2)/(3-4) (book p.23-24, OCR l.1115-1132) and ch.6 (6-3, book p.133 per the OCR table of contents, OCR l.5450). MEASURED on the flat barge (TCG 0.3 m, KG 2.5 m): the old balance reported the equilibrium at **7.042° = atan(TCG/BM)**, while the same module's GZ curve crossed zero at **15.08°** — the reported attitude carried a **−0.170 m capsizing arm**, and every damage criterion measured from it was offset. The book's own weight-shift formula `tanφ = p·y/(Δ·GM)` fails identically under the old convention (it would give BM). The trim residual keeps the classical first-order `x_B = LCG` (the omitted term is O(θ) at θ ~ 1e-3 rad); the transverse term is O(1) at large heel and cannot be dropped. `b2_balance` gains a REQUIRED `kg_m` argument and `B2Position` echoes it | b1 re-derived at the inverted TCG (t = 0.35 exact, GZ at equilibrium < 5e-3); b3 asserts the Eq.(3-4) lever on both mirror cases; k3 re-inverted; `tests/test_stage3_b2.py`, `tests/test_stage3_kn.py` |
| 3.1 the equilibrium IS the GZ zero (declared property) | Under Eq.(3-4) the converged attitude is defined as the point where the transverse restoring arm vanishes, so a damage/loading report's "balanced heel" and its GZ curve's zero must coincide — the earlier 7.04° vs 15.08° split is exactly what the amendment removed | d12 samples the curve AT the reported heel on both mirror cases (|GZ| < 0.02 m); b1 asserts it in closed form |
| 3.1 two-path gate declaration | at 21-station table resolution the parabolic (Simpson) vs chordal/spline readings of the SAME data differ ~0.4 % on a curved hull (measured Series 60: 96 663 vs 96 301); the gate 5e-3 sits above that data signature while implementation bugs show order-1 discrepancies; the linear loft converges to the CHORDAL geometry (0.3 %, no subdivision density removes it) so the loft curves by Catmull-Rom (measured 2.97e-3 → 1.51e-3) | declaration + measurement notes in `b2.py`; gate refusal covered by the b-series |
| 3.2 KN cross curves (KG-independent shape ordinates) | `b2.kn_table`/`KNTable`: the even-keel slice DELEGATES to `gz_curve(KG=0)` (new `allow_zero_kg` flag; default contract verbatim) and reads its shape arms — the identity against the proven chain holds BY CONSTRUCTION; GZ = KN − KG·sinφ assembles identically; bilinear `kn_at` refuses outside both grid axes; TRIMMED KN deliberately not offered (nonzero trim breaks the classical assembly — trimmed GZ belongs to 3.4's B2 loading conditions) | k1/k2 exact identities vs the gz chain; barge KN 1.11878 vs the B2-projected B(y, z) 1.11912 (angle tolerance); `tests/test_stage3_kn.py` k1–k6 incl. the CLI subprocess contract |
| 3.3 true 3D compartments + sounding tables | `compartments.py`: task-book compartment boxes (name/kind/x/y/z) ∩ hull = net volume, centroid, sounding table. Both paths share ONE declared geometry and keep INDEPENDENT quadratures: path A sections the loft's sub-station rings (Sutherland-Hodgman clip to the box, piecewise-quadratic curves integrated ANALYTICALLY — exact at any compartment boundary), path B probes the tessellated mesh with transverse ray columns (midpoint x-z grid, y-intervals exact by parity walk) | barge closed form: volumes/centroids EXACT (fill 1.0, two-path ~1e-16), whole-hull box == hydrostatic volume; sounding rows closed-form per level, strictly monotone, top row == compartment volume; `tests/test_stage3_compartments.py` c1–c6 |
| 3.3 path-A geometry decision (measured) | the bare 21-station area (parabolic Bonjean) reading disagreed with the loft by **11 % on the Series 60 aft peak** (the whole-hull 0.4 % ambiguity concentrates on short high-curve compartments); capacity numbers must match the hull the user SEES, so path A also reads the Catmull-Rom loft — after the change the hardest compartment cross-checks at 3.3e-3 ≤ gate 5e-3, midbody holds at 4e-5 | measurement notes in `compartments.py`; c5 real-ship gate asserts |
| 3.3 ray-casting robustness | Möller–Trumbore's t is the ray PARAMETER (an absolute-y misread zeroes everything); a ray crossing a SHARED mesh edge (quad diagonal, ring border) is reported by BOTH adjacent triangles, collapsing the parity walk — crossings merge inside a tolerance before pairing | anchored by the closed-form tests (relB ≈ 0 on the barge, where every edge class is exercised) |
| 3.3 reporting conventions (declared) | volumes are the MIRRORED full-entry figures (2 × starboard slice: a full-beam box is the whole compartment, a wing box the P+S pair — the capacity-table convention); sounding tables assume the ship upright (v1 scope); `total_volume_m3` is the arithmetic sum, NOT a hull volume; `arrangement.Compartment` gains optional `y0_m`/`y1_m` (task-book fields of the same names, 2D behaviour untouched) | docstring declarations; c4 schema-extension asserts |
| 3.3 CLI `hull-compartments` | three input paths: a light compartment YAML (`--compartments`), a full task book's arrangement block (`--taskbook`), or the declared default bulk-carrier scheme; `--depth` closure height (refuses when it would shear a compartment top), `--levels`, `--columns`, `--csv` long-format sounding table; refusals: out-of-envelope bounds, empty spans, degenerate levels, a box that misses the hull entirely | c6 subprocess contract (JSON + CSV; exit-2 refusal with the four elements) |
| 3.4 standard loading conditions | `loading.py`: declared lightship (weight + centre) + compartment fill items → exact weighted assembly → the Stage 3.1 B2 balance for the attitude → the whitelisted Eq. (4-38) initial-stability summary. The fill ratio inverts the 3.3 capacity grid for the level (piecewise-exact on prismatic compartments), and the liquid weight/centre come from the exact slice geometry at that level; items are centreline-symmetric (3.3's mirroring), a full compartment carries no surface, and the summary reads even-keel hydrostatics at the balanced mid draft (the declared loading-computer convention, guarded against drafts beyond the table) | l1 assembly identity (hand-exact weighted totals); l2 read-back (B2 displaces exactly the assembled weight, rel ≤ 1e-6, B under G); l3 zero-item degeneration vs `floating_position`; `tests/test_stage3_loading.py` l1–l7 |
| 3.4 exact free-surface inertia | i_x = 2·∫(b³/12 + b·y_c²)dx — the Simpson-exact transverse second moment of the liquid surface (b = the starboard chord at the level, y_c measured FROM THE CENTRELINE); the mirrored surface's centroid sits on the centreline by symmetry, so no further parallel-axis shift (a first version that shifted to the slice's own centroid measured 80 vs the closed-form 1040 — caught by the anchor); a level exactly ON a ring node records the node as the crossing (the strict sign-change test misses both adjacent edges); the value feeds the whitelisted Eq. (4-38) via the existing Tank — no new stability formula | l5 closed forms: full-beam box 2560 = l·B³/12, wing pair 1040 = 2·l·(b³/12 + b·y_c²); fsc == Σρi/Δ exactly; l6 real ship: 86 738 t condition converges in 2 iterations, read-back 2e-6, corrected GM +4.86 m |
| 3.4 CLI `hull-loading` | `--condition` light YAML (name / lightship / items, every key audited) over the shared three-source arrangement resolution; refusals: lightship weight/centre out of range, item density and fill bounds, unknown or repeated compartment names (the declared names echoed), a balanced draft beyond the table, a read-back beyond the gate, an unfloatable over-heavy condition (the proven chain's own refusal, surfaced verbatim) | l7 subprocess contract (JSON assembly + attitude + stability) and three exit-2 refusals |
| 3.5 deterministic damage stability (lost buoyancy) | §5 amended BEFORE implementation (pages verified: Ship Theory vol. 1 book p.127 Table 6-1 permeabilities; book p.138 the deterministic criteria; book p.140 the passenger GM formulas - declared out). `damage.py`: declared compartments breach and FREE-FLOOD to the sea waterline; the fixed-displacement method re-balances the 3-DOF attitude against the effective buoyancy (hull clip minus mu * flood) on the SAME declared loft sub-station rings; path-B cross-checks gate the equilibrium (b2's tetrahedron clip for the hull, vertical ray columns - exact for the tessellated mesh - for the flood). Declared v1 boundaries: deterministic only (SOLAS 2009 s-factor out), instantaneous flooding (the 20 deg intermediate stage out), cargo stays aboard (fixed W), no down-flooding modelled (the residual area runs to the vanishing angle, truncated at the last computed angle when still positive), the margin-line criterion reported as the residual freeboard to the deck line, asymmetric ('S') damage skips the upright GM (declared symmetric-only), mu = 0 is the Table 6-1 liquid row | d1 closed form (midship-centered hold, mu 0.6/1/0: T = 1600/728, 1600/680, 2.0 exact, heel = trim = 0); d2 degeneration; d3 two-compartment additivity (trim 0, combined flood = two single floods); d4 GZ(phi) ≈ GM_eff·sin(phi); d5 criteria verdicts incl. the FAIL path and the skipped-GM path; d6 six refusals; d7 CLI subprocess + Series 60 real ship; `tests/test_stage3_damage.py` d1–d7 |
| 3.5 flood-curve boundary-jump fix (measured) | the flood area curve JUMPS at a compartment's x-bounds (full slice inside, zero outside); sampling only the sub-stations let the piecewise-quadratic smear the jump over two spans - a +0.8 % systematic flood overestimate on a Series 60 hold (constant across 8/16/32 ray-column densities, i.e. NOT quadrature). The cure: sample the declared loft's ring function AT the boundary x too (`b2.loft_ring_at`, exposed and now shared by the lofted mesh itself - the mesh stays byte-identical, pinned by the b-series) | the d-series two-path gate passes; the barge closed forms land at machine level |
| 3.5 GZ-curve angle cap (declared) | beyond ~30 deg a free-flooding damage's effective waterplane can thin until V_eff DECREASES with draft (the fixed displacement then cannot float at the pinned trim and the draft solve walks out of the span); the default grid now runs to 45 deg ABSOLUTE heel (amended 2026-12-01: under Eq.(3-4) the equilibrium itself reached 15.08 deg on a modest TCG, so a 30 deg top made the statutory 15 deg window unmeasurable — 45 − 15.08 = 29.9 > 15), and a curve still positive at the last computed angle reports `range_truncated_at_grid_edge = True` instead of passing the grid edge off as a vanishing angle | the default-angle declaration in `damage.py`; d12 asserts the flag on the mirror cases |
| 3.5 review round 2 (2026-12-01, same cross-agent probe chain) | The reviewer's finding — the port-heel GZ curve carried the world-frame sign, so the residual scan read the restoring arms as capsizing — was CONFIRMED by reproduction (mirror cases +TCG/−TCG returned PASS/FAIL on a symmetric hull). Root cause was deeper than the missing sign: the balance equation itself was missing Eq.(3-4)'s term (see the 3.1 amendment), so the "equilibrium" was not the curve's zero. Both fixed: `_damage_newton` balances Eq.(3-4) on the EFFECTIVE (hull − flood) buoyancy centre, and the damage GZ curve reports restoring-positive arms along the injury side (`heel_sign * arm_signed`). Also measured: the GZ geometry itself is mirror-exact (GZ(+φ) = −GZ(−φ) to 0.00e+00 on a symmetric case), so the asymmetry was entirely the two conventions above | mirror probe: heel ±15.077°, arms 0.4524 m, range 14.923°, area 0.05429 m·rad identical on both sides; d12 anchors the zero-at-equilibrium property, the mirror identity of every figure, and the grid-edge flag |
| 3.5 review-round corrections (same day, cross-agent measured probes) | FOUR corrections, each reproduced before the fix: (1) the path-B ray top came from the waterline alone, so a LIGHT high-freeboard ship's ray stopped mid-hull (odd parity read the flood as 0 m³ and refused at rel = 1.0) - the top now clears the mesh's highest point; (2) the upright GM's waterplane loss ignored (a) whether the LOCAL waterline lies inside the box's [z0, z1] - a flooded double bottom below the waterline keeps the surface intact (measured GM 3x too low) - and (b) the permeability itself (mu = 0.6 measured -17 %, mu = 0 measured -35 %); the rewrite removes only the mu share, only where the local waterline is inside the band, on a grid carrying every box bound, and only for boxes intersecting the starboard half (a mirrored port box double-counted the same segment, pushing the second moment negative and the GM to 0.40 vs the 0.84 slope); (3) a declared mu = 0.0 echoed as the kind default (the truthiness test) - `is not None` now, and each damage record carries its side; (4) a port heel (negative TCG) measured the RAISED deck edge (~1 m of overstated freeboard at 7 deg) - the residual freeboard now reads the LOW edge, and the damage GZ curve runs toward the injury side with SIGNED angles. ALSO: past the angle where the effective hull can no longer float the fixed displacement the waterline does not exist - the curve now TRUNCATES there and reports `curve_truncated_at_deg` (a light s60 with a flooded hold measured GZ negative from 2 deg and no solution at 30 deg - the honest answer, not a crash) | d8 light ship not refused (T 3.0927, 603.95 m³ per side); d9 upright GM vs the GZ slope in three z/mu cases (|Δ| <= 0.01 m, tolerance 0.02); d10 mu = 0 echo + side fields; d11 port heel low-edge freeboard + signed curve; 11 anchors green, ruff clean |
| 3.6 longitudinal strength: two declared wave-load routes (approved 2026-12-01) | `strength.py` implements BOTH routes and DECLARES them non-interchangeable: route 1 = the IACS/CCS rule envelope (`rule_wave_bending`, algebraic, the design path); route 2 = the classical trochoidal static-wave method (the teaching equivalent). MEASURED on the SAME L = 148 m / B = 25 m / Cb = 0.6297 ship: rule gives Mw(+) 581 525.7 / Mw(−) −710 931.9 kN·m, while the book's own trochoidal worked example gives Mw,max 358 366.8 kN·m — a factor 1.62 apart. The rule route is a statistical design envelope (Cb ≥ 0.60 floor, piecewise M/F factors, dynamic amplification); the static-wave route is a hydrostatic teaching equivalent. NEITHER validates the other; every report declares its route | s3 anchors the rule magnitudes (581 525.7 / 710 931.9, abs 2.0) and the Cb floor; the route string rides in the payload |
| 3.6 rule-wave tables (book pp. 011–016, page-verified per the §5 evidence note) | Wave coefficient C (Table 2.4) four segments incl. the textbook's L < 90 CCS extension; the moment factor M's four-point trapezoid (0,0)-(0.4,1)-(0.65,1)-(1,0); the shear factors F1/F2 knot sets with Y1 = 0.92·190·Cb/(110(Cb+0.7)), Y2 = 190·Cb/(110(Cb+0.7)); material conversion K 235→1.0 / 315→0.78 / 355→0.72 / 390→0.68 / 460→0.62; W0 = C·L²·B·(Cb+0.7)K; allowable [σ] = 175/K midship 0.4L, 125/K end 0.1L, linear between, Fd = Fb = 1.0 declared | s1 C-segments at every breakpoint (the 90 m seam steps 7.706811 → 7.707959, a 1.1e-3 print-table discontinuity, DECLARED not smoothed); s2 factors at knots; s6 allowable bands 175/125/150-linear |
| 3.6 trapezoid weight curve: the book's print defect solved by algebra | The book gives 4b+a+c = 6 and a−c = (108/7)(xg/L) (Eq. 3-21) but then prints "b = 1.95 / 1.74" and a second line with b where c belongs (Eqs. 3-22/3-23). Substituting 1.95/1.74 gives 4b+a+c = 9.02/8.26 and NEGATIVE end densities. The conserved reading is b = 1.195 / 1.174 (4·1.195+0.61+0.61 = 6.000). The code solves Eq. 3-21 IN FULL (two constraints: area = W, first moment = W·xg), which the closed form satisfies to 9e-10 — the printed a = 0.377 at xg = −4.464 would give a moment 2× the required W·xg | s4 area = W (rel 1e-12) and moment = W·xg (rel 1e-9) at four xg values; the printed 1.95/1.74 fail 4b+a+c = 6 by construction |
| 3.6 numeric trap: ∫w·x dx is quadratic (measured) | The trapezoid rule is exact on ∫w dx (piecewise-linear w) but NOT on ∫w·x dx (quadratic integrand) — measured loss 3.86e2 kN·m at xg = −4.464 (7.1e-4 relative). The girder's closure test therefore reads the ANALYTIC piecewise-linear totals (`_trapezoid_exact_totals`, error 9e-10), not the grid sums. Also: the weight grid carries nodes AT the kinks x = L/3, 2L/3 (a uniform grid missing them lost 1.8 % of the moment) | s4b asserts nodes on both kinks and a flat midbody; s5 checks the weight residual < 1e-9 |
| 3.6 still-water girder + strength verdicts | `still_water_girder`: weight = declared trapezoid idealisation minus the hull's own section buoyancy at the trimmed waterline; q = w − b, N = ∫q, M = ∫N by Simpson, then the closure residuals \|N(L)/Nmax\| and \|M(L)/Mmax\| are reported against the book's 5 % limit (Eqs. 3-32..3-34) and removed by the book's linear per-station correction. **`stations` is now honoured**: the weight and buoyancy curves are resampled onto a UNIFORM grid of exactly `stations` points (it used to be validated for oddness and then ignored — the girder always ran on the table's grid, and dx was taken from the first two stations, silently assuming equal spacing). `girder_strength_report`: FOUR cases, deck and keel in BOTH bending conditions — deck hogging = still max + wave hogging, deck sagging = \|still min − wave sagging\|, and the same two moments against the keel modulus; stress = M/Z against the allowable bands, and the envelope (the larger case per member) is what governs | s5 uniform barge closes to 1e-15 with the ends exactly zero after correction; s6 PASS/FAIL paths; **s10 the sagging-deck miss (review find, below); s10b all four cases reported and the envelope = max of the pair; s11 `stations=61` yields a 61-point uniform grid that converges to the 21-point result (rel 1e-4)** |
| 3.6 strength: the sagging-deck stress the first version MISSED (review find, fixed 2026-12-02) | The first version computed the deck stress from the HOGGING moment only and the keel stress from the SAGGING moment only. Both bending conditions stress BOTH members, so a sagging-dominated ship had its deck checked against a near-zero hogging number. Reproduced on the review's case (synthetic still-water sagging 129 362 kN·m, deck modulus 0.60 m³, keel 1.20 m³): the report said **deck 0.00 / PASS** while the true deck compressive stress in sagging was **215.60 N/mm² against a 175 allowable — a 23 % overshoot passed**. Fixed by checking four cases and reporting the governing (envelope) value per member; the same case now reports deck 215.60 / **FAIL** | s10 constructs the sagging-only still-water result and asserts deck 215.60, the deck_sagging check FAIL, the governing deck figure 215.60 (not 0.00) and overall FAIL |
| 3.6 real-ship closure precondition (measured on Series 60) | The girder closes on a REAL hull ONLY when the declared weight matches the buoyancy AND the LCG sits on the LCB. Measured at T = 10 m: a hand-set 96 000 t (3 % light) leaves a 3.2 % weight residual and a 46 % shear residual; matching W = 99 026 t and xg = LCB brings the moment closure to 1.1 % and the weight residual to 7e-6. This is a PHYSICAL precondition, not a numeric coincidence — pinned so a future caller cannot silently break it | s9 asserts the matched case (moment closure < 5 %, weight residual < 1e-4) and that a 3 % light case visibly breaks the closure (> 2 % weight, > 20 % shear) |
| 3.6 CLI `hull-strength` | `--weight` + `--cb` + `--modulus-deck/--modulus-keel` required; `--draft` (defaults to the ledger's design draft), `--xg`, `--full-form`, `--material-k`, `--density`; streams the still-water curves, the rule wave figures and the strength verdicts as one JSON document. DECLARED: the rule route only — the static-wave teaching route is NOT mixed in | s8 subprocess contract (JSON keys, weight residual, route string, two checks) |
| 3.7 MCP tool surface 13->17 | Four Stage 3 tools wired through the CLI-in-a-child-process wrapper (the harness discipline): `openhull_hull_kn`, `openhull_hull_loading`, `openhull_hull_damage`, `openhull_hull_strength`. The loading/damage tools take the CONDITION AS YAML TEXT (an agent has no filesystem of its own): the wrapper writes it into the call's temp dir and the CLI reads the path — an empty or malformed text is the CLI's own refusal, never a silently invented default condition | the server lists 17 `openhull_`-prefixed tools with non-empty descriptions; 6 new tests drive the real CLI child (KN grid, loading assembly + stability, damage equilibrium + five verdicts, the empty-text refusal, strength girder + verdicts) |
| 3.7 GUI heel slider (declared chain split) | `/api/hull/<id>/attitude` takes `heel`: at heel = 0 it returns the PROVEN two-path attitude chain unchanged; at heel != 0 it returns the Stage 3.1 B2 per-station section chain (`b2._buoyancy_heel_trim`), which is the whitelisted chain that actually carries heel (the attitude module's geometric clip declares heel = 0 only). A single path has no two-path residual, so `volume_rel_diff` reports **−1** rather than a fabricated zero | s/g7 heel 0 keeps the two-path source; g8 heel ±10 read the B2 chain and MIRROR exactly (same volume, `tcb` sign flipped), with `tcb = BM·tan(heel)` on a wall-sided barge measured at 0.7145 m against the closed form's 0.7145 m; g9 |heel| > 80 refuses with the four elements |
| 3.7 GUI compartment overlay | `/api/hull/<id>/compartments` returns the declared arrangement boxes (name / kind / metre bounds) — the schematic the loading and damage chains consume, explicitly NOT hull-clipped net capacity. A wing box's starboard band is mirrored so the overlay reads P+S like the capacity table. The `?compartments=<path>` override is read WHOLE (a second `[0]` on an already-flattened string had kept only the first character, so `?compartments=D:\dir\comp.yaml` tried to open a file named "D") | g10 asserts the box schema, the band ordering and the kind vocabulary; **g10b drives the real HTTP route with a multi-character path and asserts the override's own single box comes back** |
| 3.7 GUI heel RENDER (found by measurement, then fixed) | The first version tilted the WATER plane by the heel angle and never rotated the hull, so the ship stood upright at every heel. Caught by pixel dose-response (same camera, three heel angles, difference against the heel-0 frame): **0** changed pixels before the fix — the DOM was entirely correct and the screen was wrong. The fix rotates the rigid ship (hull + wireframe + compartment overlay) about its longitudinal axis while the sea stays level | after the fix the same probe reads 8 024 / 11 850 / 15 696 changed canvas pixels at 10 / 20 / 30 deg — monotonic, and the change sits inside the hull's bounding box. g11 pins the source contract (applyHeel targets the three ship groups; the water's own tilt is trim-only) |
| 3.7 GUI heel DIRECTION + surface-lines sync (review find, fixed 2026-12-02) | Two defects the pixel-count test could not see, because it only asked "did pixels change", never "which way". (1) **The ship heeled the WRONG WAY**: the backend declares +y = starboard and a POSITIVE heel sinks starboard (b2.py:38-40; measured: heel +20° returns tcb_m = +1.98), but three.js rotates about +x LIFTING the +y side, and the code used `+a`. Measured in the live view at heel +20°: the +y deck edge rose to z = 20.9 while the −y edge fell to 10.1 — the opposite of the TCB the panel showed. Fixed by negating the angle (`aThree = -a`). (2) **The surface 型线 did not turn with the hull** — `lines3dGroup` sits in its own top-level group and was not in the rotation list, so the green/blue lines hung upright while the shell heeled; added it. The `app.js` header comment also said "y port", contradicting the backend; corrected to "y STARBOARD" | after the fix the same live probe reads hull.rotation.x = −20° at heel +20°, the +y deck edge at z = 10.1 (LOWER, matching TCB) and the −y edge at 20.9, with lines3dGroup.rotation.x = −20° too. g11 now asserts the negation AND that lines3dGroup is in the rotation list |
| 3.7 GUI studio lighting (re-measured and re-done 2026-12-02) | **The first version of this row was wrong, because the measurement behind it was wrong.** It reported "79 % of hull pixels below luminance 25" from statistics over the WHOLE FRAME, where ~70 % of the pixels are dark backdrop and water. Measured properly — exact hull mask (a magenta-paint pass from the same live canvas, so alignment is exact), frozen camera (the camera is lerp-interpolated and was still animating mid-shot), one mask per view — the shipped build had the OPPOSITE problem: hull median **197/255, with 34 % of its pixels blown past 220 in beam view**. Three real causes, three fixes: (1) the environment was five DISCRETE softbox panels, and a large flat topside has one normal, so panels paint plateaus — replaced by a single continuous sky-to-water GRADIENT dome (5 stops, seen from inside) plus one overhead key panel, which is what actually models a low-curvature hull; (2) exposure 2.05 was tuned on the frame and blew the topsides — now 1.15, tuned on the hull mask; (3) clearcoat 0.34/0.26 laid a 234/255 specular hairline down a flat 110/255 topside — flattened to 0.08/0.50. The deck cap (a flat plate the plan view looks straight at) went 0x1d1d1d -> 0x303030 with a procedural seam texture, and the water plane's gradient stops finally carry a cool cast (its comment said "teal" while the stops were pure grey, r=g=b) | hull-mask dose-response, before -> after: iso p50 197 -> 125, blown 21.5 % -> **0 %**, spread 117 -> 129; beam p50 198 -> 128, blown 34.5 % -> **0 %**, spread 41 -> 97, flat share 56 % -> 43 %. The plan view stays flat by GEOMETRY (a flat deck plate has no normal variation) — stated, not hidden: 60/255 median, spread 7. g12 pins the gradient dome (>= 4 stops, no hairline strips), the hull-tuned exposure band and the flat clearcoat; g13 pins the offline single-file snapshot to the SAME dome / exposure / three-point rig (it is a separate renderer written as a template string and had silently kept exposure 1.04 and two strip lights, so the exported file opened as a black cut-out while the on-screen ship looked right); g14 pins the water plane's cool cast |
| Stage 3 last item — transition-craft resistance (Mercier-Savitsky) | `mercier_savitsky.py`: Eq.(9-5)'s 14-term unit-displacement regression with the **1973 primary-source coefficient table** (Mercier & Savitsky, Davidson Laboratory SIT-DL-73-1667 / DTIC AD-764 958, standard condition 100 000 lb = 45.36 t at 15 C on the Schoenherr line), Eq.(9-6) friction correction, Eq.(9-7) Reynolds number, Eq.(9-8a)/(9-8b) wet-area routes. Registered as `mercier_savitsky` in `RESISTANCE_ALGORITHMS`. **The Chinese 2nd-edition transcription of the same table carries SEVEN literal misprints** (A1@1.0 digits transposed, A5@1.0 leading zero dropped = 10x, A6@1.8 "0." printed as "1.", A7@2.0 "4" printed as "1", A15@1.8 "0." printed as "1.", A19@1.6 sign flipped, A19@1.9 digit error); those values are recorded in `_BOOK_MISPRINTS` for traceability and never used. An **eighth** defect was found independently in Eq.(9-7): the printed constant 55.342e6 should physically be nab^(2/3)*sqrt(g)/nu = 3.30e7 — high by sqrt(10); used as printed and flagged | **Which table ships was decided by measurement**, not assertion. On one NPL-shaped hull (L/B 5.41, M = L/nab^(1/3) = 6.5): the textbook table gives NEGATIVE resistance at Fr_vol 1.0 and spikes at 1.8, with the second difference of R_t/Delta across 1.0..2.0 peaking at 0.1033; the 1973 table is all-positive and monotone with the same measure peaking at **0.0036** (≈29x smoother). **Independent referee:** figure 9-9 of the same chapter (book p.338, NPL round-bilge at L/B 5.41) was read by PIXEL — gridline detection then least-squares axis calibration (M(x)=0.00505x+2.568 verifying x=777->6.491 and x=878->7.001; R(y)=-0.0009949y+1.166), curve crossings by column scan clear of each gridline — and, after adding the friction term back (the figure plots RESIDUAL resistance, the regression returns TOTAL), the 1973 coefficients agree at the SAME abscissa M=6.5 to **-3.3 % .. +1.6 %**. A first attempt compared at DIFFERENT abscissae and reported +15..26 %; that was a reading error, corrected. 15 tests: m1 source fidelity (the seven cells carry the report values), m2 smoothness (max second difference < 0.01, monotone, all positive), m3 the figure-9-9 referee at +-10 % plus the refusal family (Fr_vol > 2, M outside 4..9, transom larger than the maximum section, non-positive geometry) |
| Stage 3 last item — manoeuvrability K/T (Nomoto) | `manoeuvring.py`: the Nomoto first-order response `T·ṙ + r = K·δ` (Eq.2-15) with every supporting equation from part 4 ch.2 of Ship Theory vol.2 (book pp.287-293, read from the TYPESET PDF, not the OCR) — Eq.(2-14)'s four expressions in the ten hydrodynamic derivatives, Eq.(2-16)/(2-17)'s physical reading `T = I/N`, `K = M/N`, the step response (2-33), the steady rate (2-34), the turning diameter (2-35), the non-dimensional indices (2-36), the heading solutions (2-38)/(2-40)/(2-41), and Table 2-2's four K′/T′ bands as the plausibility referee. **DECLARED: K/T is NOT predicted from L, B, T.** The source states (p.293) the response parameters are normally MEASURED from trials, and prints no empirical regression on the principal dimensions. So the module offers a forward chain (derivatives -> K/T -> curves), an inverse chain (measured K/T -> curves/diameter/indices + Table 2-2 verdict), and an explicit REFUSAL (with the missing derivatives named) when asked to invent K/T from dimensions. A Kijima/Clarke regression is NOT implemented and NOT whitelisted — no page-verified source is on hand | **Algebra anchored on a hand-checkable derivative set** (m = Izz = u1 = 1, every derivative ±1), where Eq.(2-14) collapses to arithmetic: denominator 1, T1T2 = 4, T1+T2 = 4, T3 = 2, K = 1, T = 2 — all reproduced exactly. Four further identities hold to machine precision: (2-33) satisfies `T·ṙ + r = K·δ` (5.8e-14), (2-38) satisfies `dψ/dt = r` (1.3e-13), (2-41) equals ψ at δ = 1 (1.1e-16), (2-35) is D = 2Vc/(Kδ) bit-for-bit; and the heading lags the straight extrapolation by exactly T seconds (Eq.2-40). An earlier attempt fed a hand-invented "plausible" derivative set and got T = −293 s — the guard caught it, which is exactly what the refusal family is for. 19 tests in three layers (q1 algebra 8, q2 inverse chain + Table 2-2 6, q3 refusals 5) |
| Energy efficiency — EEDI / EEXI / CII (2026-12-05) | `energy_efficiency.py`: one formula kernel serves both design indices (MEPC.364(79) §2.1 and MEPC.350(78) §2.1 print the SAME skeleton; the EEXI guideline says its parameters follow the EEDI guideline), plus the annual CII per MEPC.352(78) G1 §4 (`attained CII = M/W`, `M = ΣFC_j·C_Fj`, `W = Capacity·D_t`) and the G4 rating bands. All coefficient tables transcribed from the seven IMO resolutions (downloaded from the official IMO CDN on 2026-12-05): C_F for 9 fuels (MEPC.364 p.5); EEDI reference lines a/b/c and X factors (Reg 24); Y factors (Reg 25); CII a/c with the two capacity-clamp directions (bulk >=279,000 DWT clamps down, LNG <65,000 DWT clamps up — G2 prints a different Capacity column); Z = 5/7/9/11 % for 2023-2026 (G3); exp(d1..d4) rating vectors (G4). **Declared refusals:** GT-capacity types (no GT chain), CII 2027-2030 (Z not set), required EEDI/EEXI for types whose Reg 24/25 rows are not transcribed (bulk carrier only), diesel-electric/turbine/hybrid arrangements, dual-fuel f_DFgas | **A1 analytic:** the 45,000 dwt hand chain term by term — attained 5.83875 = 0.75·9000·175·3.114/(45000·14) to 1e-12; reference line 961.79·45000^-0.477; phase-3 required = 0.70·ref (X = 30) and EEXI required = 0.80·ref (Y = 20); phase-2 + auxiliary and the EEXI power-limitation `min(0.83 MCR_lim, 0.75 MCR)` branches pinned. **A2 MEPC.364(79) Appendix 4, decomposed:** the printed dual-fuel EEDI 2.78 = the module's single-fuel LNG core (2.6423, hand-matching) + the hand-built pilot-fuel increment 0.1358 — agreements within the print's 3 significant figures; the example's f_DFgas 0.5068 re-derived from its own tank data. **A3:** G4's worked example (required 10, attained 9) rates B with all four boundaries 8.6/9.4/10.6/11.8, the CII hand chain matches, both capacity clamps pinned, Z table exact. **A4:** six refusal families (unknown type, GT-capacity CII, 2027+, undersized bulk, untranscribed X rows, unknown fuel) each name the missing element. **A5:** a task book without `energy:` produces no energy key and the energy-free payload is identical (checked on the full run payload); an incomplete block is an input error, not a silent skip | `tests/test_energy_efficiency.py` — 24 tests |
| 3.7 CLI hygiene | `.gitignore` gains the runtime artifacts the workbench writes (`.openhull_workspace.json`, `.openhull_models.json`, `openhull_out/`) so a local GUI session cannot dirty the tree | `git status` clean after a full GUI verification run |
| Regression | full suite green (799 after Stage 3 closeout), ruff clean; facade counts synced | `pytest`; `uvx ruff check src tests` |

## v1.9.0 — selectable resistance method

| Item | Disposition | Check |
|---|---|---|
| Registry (`performance.resistance_method`) | `RESISTANCE_ALGORITHMS` in resistance.py: `ayre` (default, byte-identical chain) + `holtrop_mennen` (implemented=True, the v1.5.0 page-verified module wired behind `chain_effective_power`). Unknown ids refuse naming the registry | registry/refusal unit tests |
| Dispatcher identities | ayre path == the pre-1.9 `ayre_effective_power(...).pe_bare_kw` verbatim; holtrop path == `holtrop_mennen_power(...).pe_kw` verbatim (same ONE-waterline LWL, displacement converted on 1.025 t/m³) | exact-equality unit tests |
| Applicability guard | Fr > 0.55 on LWL refused with the registered band and citation (registry applicability data, §5 unchanged — no new formulas) | small-craft Fr ~0.90 refusal test |
| Declared defaults | zero appendage / transom / bulb / c_stern / Cb-on-LWL each listed in `propeller_design.resistance.defaults_applied` (5 notes), never silent — the v1.8.0 discipline | defaults test |
| Chain on TB-001H (`examples/taskbook_bulk_carrier_holtrop.yaml`) | P_E 11,103.0 kW at 14.5 kn, Fr 0.1411 (inside the band), 1+k₁ 1.4359, S 19,235.8 m²; propeller designed from the holtrop P_E; `resistance_sensitivity` declares the Ayre-only skip; full chain (stability/freeboard/seakeeping/report) unaffected | `tests/test_holtrop_chain.py` chain fixture |
| Default-path refusal shape | TB-001 at 14.5 kn still refuses with `stage == "ayre"` (the JBC service speed sits below the speed-length band — the declared demo refusal, unchanged); no resistance block on the skipped path | refusal-shape test |
| Ayre success path | the lighter in-band task book pins `resistance.method == ayre`, empty defaults, C0-family diagnostics + Admiralty corridor present | success-path test |
| Scan honesty | a holtrop_mennen task book sent to `optimize` refuses (exit 2) naming `performance.resistance_method` and the scan's Ayre-specific internals — no silent method mixing | scan refusal test |
| Regression | full suite 496 passed (485 + 11 new), ruff clean | `pytest`; `uvx ruff check src tests` |

## Design-loop cage reconstruction — offsets table → Catmull-Clark cage (2026-12-08)

The reverse-engineering dossier's Gap 1 (P document) is landed as
`hull_cage.py` + `hull-cage`: a registered offsets table becomes a
sparse, symmetric, editable half-hull cage, registered in the workspace
subdivision sidecar so the local GUI can drag it.

| Check | Measured | Anchor |
|---|---|---|
| inverse contract | uniform cubic inverse satisfies `(C[i-1] + 4 C[i] + C[i+1]) / 6 = P[i]` on every interior row (1e-12); end controls pinned to the end samples | `test_uniform_inverse_satisfies_the_delftship_system` |
| default 13×9 cage (Series 60) | 145 half-cage vertices (13×11 grid + 2 end-cap centres), 140 faces; limit-surface deviation max 1.028 m, RMS 0.276 m = 0.6 % B/2; max relative 4.57 % | `test_cage_from_series60_is_sparse_and_deterministic`, `test_cage_deviation_within_calibrated_band` |
| 17×11 cage hydrostatics | displacement −0.589 %, Cb −0.00465, KM −0.190 % vs the source table at 16.5 m (AGENTS §4 gates: ≤1 %, ≤0.005, ≤2 %) | `test_17x11_cage_meets_the_hydrostatic_gates` |
| design loop | moving one shell vertex by 0.3 m moves the limit mesh by >0.1 m | `test_moving_a_cage_vertex_changes_the_limit_surface` |
| CLI round trip | `hull-register` → `hull-cage` writes the `openhull-subdiv-v1` sidecar and JSON; the stored cage matches the reported vertex count | `test_hull_cage_cli_registers_the_workspace_sidecar` |
| refusals | fewer than four or more than node control counts and empty names refuse via §6 | `test_bad_control_counts_refuse`, `test_unnamed_cage_refuses` |

Declared deviation: the cage is a **design starting point**; the source
offsets table remains the validated hydrostatic/stability input.  The
13×9 maximum deviation sits at the bow/stern (a single smooth B-spline
patch cannot carry every tabulated knuckle), which is exactly what the
designer refairs by dragging.

### Curvature comb (2026-12-08)

| Check | Measured | Anchor |
|---|---|---|
| circle anchor | 400 points on R = 10 m: interior curvature 0.100 1/m (atol 2e-3); normals point to the centre | `test_circle_curvature_is_one_over_radius` |
| parabola anchor | y = 0.2 x² vertex: kappa 0.400 1/m (2a, atol 2e-3) | `test_parabola_curvature_at_the_vertex` |
| comb law | segment length = |kappa| × scale; `--max-comb` caps every segment | `test_comb_segments_follow_kappa_and_the_cap` |
| cage midbody | Series 60 x = 140 m, 13×9 cage: 65 shell points (artificial flat bottom/lid panels trimmed at 95 % of the edge breadth); kappa max **0.330 1/m** at z = 0.38 m (the bilge) | `test_cage_section_comb_at_the_midbody` |
| table midbody | table section comb finite, > 50 points, cap respected | `test_table_section_comb_at_the_midbody` |
| CLI sheet | `hull-curvature --svg --out` writes a >1 kB SVG and the matching JSON | `test_hull_curvature_cli_writes_svg_and_json` |

The comb is a diagnostic; `fairness.py` remains the acceptance gate
(declared in the module docstring, matching `surface.curvature_report`).

### DELFTship `.fbm` container reader (2026-12-08)

The container (magic `/?&#/`, JPEG preview, zlib stream) and the fixed
metadata prefix are read; the geometry/entity block remains undecoded
(the dossier's D.5).  Manual check: all **9/9** installed sample
projects parse — headers 41 bytes (33 for the VW beetle trace), type
markers 311 (ship) and 216 (trace), previews 15–48 kB, streams
17 kB–2.69 MB.  Tests use synthetic envelopes only (no vendor data is
shipped): metadata/preview/stream extraction, both identifier/marker
flavours, bad magic, missing preview, corrupt zlib and the CLI
`--preview`/`--stream` extraction.

### Design-loop tool surface and workbench comb (2026-12-08)

| Check | Measured | Anchor |
|---|---|---|
| MCP cage | barge ledger, 17×11: cage registered, §4 displacement gate holds (<1 %), cage JSON artifact written | `test_tool_hull_cage_registers_and_reports` |
| MCP curvature | same ledger: source `table` before the cage exists, `cage` after it is registered; JSON + SVG artifacts | `test_tool_hull_curvature_reads_the_table_then_the_cage` |
| MCP `.fbm` probe | synthetic envelope: `geometry_decoded` false, preview JPEG and stream bytes round-trip | `test_mcp_fbm_probe_writes_preview_and_stream` |
| GUI route (table) | `/api/hull/s60/curvature?station=45`: ≥5 points, one tooth per point starting exactly on it, κ max > 0; a missing station refuses with `field == "station"` | `test_api_curvature_comb_table_source_and_refusal` |
| GUI route (cage) | cage registered in a temp ledger: the same query reports `source == "cage"` | `test_api_curvature_comb_reads_the_registered_cage` |
| GUI wiring | index carries the 曲率梳 toggle; `app.js` calls the curvature route and draws `combGroup` | `test_curvature_comb_is_wired_in_the_workbench_assets` |

The workbench view layer still computes nothing: every comb point and
κ comes from `hull_curvature.section_curvature` over HTTP (AGENTS §7).

### Review fix: CLI JSON under a non-UTF-8 Windows console (2026-12-08)

The third-party review (P0-1) measured the process-boundary JSON
contract failing on Chinese Windows: the child wrote cp936 while the
UTF-8 caller decoded the pipe, so `run --json` was invalid JSON at
byte 153.  `cli.main` now reconfigures both streams to UTF-8 at entry;
`run_captured` already used UTF-8 wrappers.

| Check | Measured | Anchor |
|---|---|---|
| forced cp936 pipe | `PYTHONIOENCODING=cp936` on the child still yields UTF-8 on the pipe; `json.loads` succeeds and the taskbook id survives | `test_json_stdout_stays_utf8_even_under_a_cp936_pipe` |
| original anchors | both process-boundary purity tests pass on the Chinese Windows host | `test_json_output_is_pure_at_the_process_boundary`, `test_json_purity_at_process_boundary` |
| Windows EOL root cause | `.gitattributes` pins `* text=auto eol=lf`; `git diff --numstat` on a CRLF worktree file shows only the content change, not a whole-file rewrite | `git diff --numstat` review |
| CI | one workflow (`tests.yml`): a ruff job running the dev-group pin via `uv run --frozen`, matrix `python-version` wired to setup-uv, and a 45-minute pytest timeout; `uv sync --frozen` makes lock/pyproject drift fail the build; `ci.yml` removed | workflow review |
| `.fbm` tool parity | `tool_fbm_probe` exposes `timeout_s`; the MCP round-trip passes it through | `test_mcp_fbm_probe_writes_preview_and_stream` |
| tool-count wording | `docs/mcp.md` marks the six main-only tools with † and states 23 released / 29 on main | docs review |
| EN/ZH whitelist parity | `AGENTS.md` and `AGENTS_zh.md` §5 now carry the same 25 sections; the three translated sections resolve the dangling “2026-10-05 entry” references | `grep -c '^**'` review |

## Statutory inputs: tonnage, inclining, floodable length (2026-12-09)

| Check | Measured | Anchor |
|---|---|---|
| GT anchors | V = 10 000 m³ → K1 = 0.28, GT = 2 800.0 exactly; V = 10⁶ → K1 = 0.32, GT = 320 000 | `test_gt_anchor_at_v_10000`, `test_gt_anchor_at_v_one_million` |
| NT floors | GT 10 000, Vc 5 000, T 10, D 15: the cargo term is floored to 0.25 GT = 2 500, then NT to 0.30 GT = 3 000; both caps reported | `test_nt_applies_the_0_25_gt_cargo_floor_then_the_0_30_gt_floor` |
| NT formula band | GT 10 000, Vc 20 000: cargo term 4 587.80 > both floors; K2 = 0.290 32, ratio² = 0.790 12 | `test_nt_is_the_formula_above_all_floors` |
| K2 has no cap | Vc = 60 000 m³ → K2 = 0.300341176…, not a rounded/capped 0.3; Vc = 100 000 → 0.305. The only caps are the ratio and the two NT floors | `test_nt_k2_has_no_hidden_cap` |
| NT caps and passengers | (4T/3D)² capped at 1; N1+N2 < 13 zeroes both counts; ≥13 adds K3(N1+N2/10) | `test_nt_caps_the_4t_3d_ratio_at_one`, `test_nt_zeroes_fewer_than_13_passengers`, `test_nt_counts_13_or_more_passengers` |
| Hull helper | Series 60 to D = 24.75 m: V = 256 847.4 m³ (body 166 002.0 + wall-sided 90 845.4), GT 79 158.7, NT 24 098.8 at Vc = 100 000 m³, T = 16.5; the extension is declared | `test_hull_helper_extends_the_top_ring_wall_sided`, `test_tonnage_from_hull_series60_is_positive_and_declared` |
| Inclining exact | Δ = 10 000 t, KM = 8 m, three shifts with tanφ = 0.1: GM = M/(Δ tanφ) = 1 000/(10 000×0.1) = 1.0 m, zG = 8−1 = 7.0 m, zero residual | `test_least_squares_recovers_the_exact_gm` |
| Inclining noise | four readings with ±0.10–0.15° noise: GM within 1 %, residual < 0.05 m | `test_least_squares_absorbs_reading_noise` |
| Inclining xG | zB = 4, BM = 4, trim 2°, xB = 1: xG = 1.1047 m | `test_zg_uses_km_and_xg_uses_trim` |
| Floodable barge (analytic) | 100 × 20 m barge, D = 12, d = 6, μ = 1: closed form l = L(1 − d/H) with H = D − 0.076 = 11.924 → **49.681 m** (11 848 / 238.48 = 49.681 315…), centroid 50 m; μ = 0.5 doubles the target volume and l; μ = 0.4 cannot reach the limit even with the whole ship | `test_flat_deck_barge_matches_the_hand_calculation`, `test_permeability_scales_the_compartment_volume`, `test_permeability_so_low_the_whole_ship_cannot_reach_the_limit` |
| Floodable Series 60 | D = 24.75, d = 16.5: l = **81.59 m** (lost 90 000 m³, centroid 141.35 m, compartment 100.5–182.1 m); μ = 0.85 → 96.02 m. These are the validated algorithm's application to the Series 60 margin-line area curve, NOT an independent hand anchor — the independent anchor is the rectangular-barge closed form above. | `test_series60_flat_deck_gives_a_finite_length` |
| Floodable sheer fan | a 1.5 m sine sheer produces ≥3 tangent records, every line at/below the margin line | `test_a_deck_sheer_profile_produces_the_tangent_fan` |
| Refusals | margin below the tabulated top, draft above the top, missing deck, μ/F outside (0,1] each refuse with four elements | `test_refuses_*` in `test_floodable_length.py`, `test_tonnage.py`, `test_inclining.py` |
| Atomic save | a simulated `os.replace` failure leaves the ledger byte-identical and no `.tmp` sibling | `test_save_is_atomic_and_leaves_no_temporary_file` |
| CI | `.github/workflows/tests.yml` runs ruff from the dev group (pinned 0.17.6) and the suite with `--frozen`, both `--extra seakeeping --extra mcp`, `pytest -q -rs`, 45-minute timeout; lock/pyproject drift now fails instead of silently re-locking. CI has no private JBC IGES archive, so its suite is 941 collected / 931 passed / 10 skipped (the archive-gated tests skip by design); a host carrying the archive reports 941 passed / 0 skipped | workflow review + `env -u OPENHULL_JBC_IGES_ARCHIVE pytest -q -rs` |
| JBC archive count | the ten tests gated by `OPENHULL_JBC_IGES_ARCHIVE` (5 in `test_hull_mesh.py`, 2 in `test_iges.py`, 1 each in `test_hull_import.py`, `test_hull_stitch.py`, `test_stage1_tools.py`) skip when the private file is absent. Docs state both counts explicitly instead of a bare "941/0": with the archive 941 passed / 0 skipped, without it 931 passed + 10 skipped (the total stays 941 in both cases) | `env -u OPENHULL_JBC_IGES_ARCHIVE pytest -q -rs` = 931 passed + 10 skipped |
| Docs build pin | `.github/workflows/docs.yml` installs `mkdocs==1.6.1` instead of an unpinned `pip install mkdocs`, so a theme/template or plugin change cannot alter the Pages site without a repository change | workflow review |
| MCP extra in CI | every earlier workflow revision installed only the seakeeping extra, so 8 MCP tests were skipped in CI from the first version (locally they only ran when `mcp` happened to be installed by hand). The review-round-6 lockfile cleanup exposed it; CI now installs `--extra mcp` and the two MCP test files run 48 passed / 0 skipped (previously 40 passed + 8 skipped) | `grep 'extra mcp' .github/workflows/tests.yml`; `pytest tests/test_mcp_server.py tests/test_stage1_tools.py -rs` |
| Lockfile provenance | all 1 303 Tsinghua mirror URLs replaced by the official PyPI registry (0 mirror strings, 79 `pypi.org/simple` records); `uv lock --check` passes under the official index; ruff 0.17.6 enters the dev group. CONTRIBUTING records that `uv lock` must be generated with `UV_INDEX_URL=https://pypi.org/simple` — a mirror-locked repo re-grows the mirror URLs | `grep -c 'tsinghua' uv.lock` = 0; `NO_PROXY='*' UV_INDEX_URL=https://pypi.org/simple uv lock --check` |
| Undeclared test dependency | `test_subdiv_and_cad_pdf` imports `pymupdf` at module level but no dependency group declared it; the previous 941 runs only passed because the maintainer's venv had it by hand, and a clean `uv sync` failed at collection. Declared `pymupdf>=1.24,<2` in `dev` (the 2.x line is a meta-package pulling onnxruntime/pymupdf4llm; the lock resolves 1.28.2) | clean `uv sync --frozen` + full suite |
| Test timeout | `pytest-timeout` 2.4.0 in `dev`: fast tests `timeout = 120` (slowest unmarked ~13 s), the 19 `slow` tests `@pytest.mark.timeout(600)` (slowest ~63 s; a 2-core CI runner can be several times slower). A hung wait fails one test instead of the 45-minute job, and a healthy slow test is not misread as a flake | `[tool.pytest.ini_options] timeout`; timeout markers on the 19 slow tests |
| Slow layering | 19 tests measured at ≥8 s in the full-suite duration report carry `slow`; `-m "not slow"` collects 922/941 and ran 922 passed / 0 skipped in 373.12 s on a host with the archive (418.03 s before the MCP extra was restored), against 604.28 s for the full 941 (941 passed / 0 skipped locally; 931 + 10 skipped on CI). CI still runs the full suite — the marker is a local loop, not a coverage reduction | `pytest --collect-only -q -m slow` = 19; measured timings |
| Chart-degradation scope | the test checks a grid-independent invariant, so it now passes a one-candidate grid instead of the 192-point default: 138.07 s → 0.14 s with identical assertions | `test_optimize_degrade_lists_no_phantom_chart_path` |
| CLI split step 1 | `run_taskbook` and its 20-symbol helper closure moved from `cli.py` to `chains.py`; all 20 AST segments are byte-identical to the previous file. `cli` re-exports the same names and `calcbook` imports `chains.run_taskbook`, removing the reverse dependency; no numerical/behavioural change — 922 fast-lane passed, full 941 passed | AST `get_source_segment` comparison (20/20 identical); `pytest -q -rs` |
| CLI package (split step 2a) | `cli.py` → `cli/__init__.py` + `cli/__main__.py`; the `openhull.cli:main` console entry and `python -m openhull.cli` (the MCP subprocess path) both verified; 68 relative imports rebased `.x` → `..x`; the lazy `write_tradeoff_chart` export now imports `..optimize` (the MCP optimize test caught the old `.optimize` before the suite) | `openhull --version`; `python -m openhull.cli --version`; fast 922 passed / 378.82 s; full 941 passed / 0 skipped (688.61 s) |
| CLI statutory family (split step 2c) | `_run_tonnage`, `_run_inclining`, `_run_floodable_length` moved verbatim to `cli/statutory.py`; 3/3 AST segments identical; the dispatch table imports them after `_emit_json` / `_hull_ctx` are defined; 40 targeted tests, fast lane 922 passed / 344.75 s, full 941 passed / 0 skipped (545.80 s) | AST `get_source_segment` comparison (3/3 identical); `pytest -q -rs` |
| CLI performance family (split step 2d) | `_run_mercier_savitsky`, `_run_manoeuvring`, `_run_energy_efficiency` moved verbatim to `cli/performance.py`; 3/3 AST segments identical; the handlers import `_path`/`_load_yaml_mapping` from `chains` and `_emit_json` from the package; 43 targeted tests, fast lane 922 passed / 482.68 s, full 941 passed / 0 skipped (813.87 s) | AST `get_source_segment` comparison (3/3 identical); `pytest -q -rs` |

## Reproducing

```bash
# CI installs both extras; use the same locally or the 8 MCP tests skip:
uv sync --extra seakeeping --extra mcp
uv run pytest -q -rs                 # 941 collected: 941 passed / 0 skipped with the private JBC archive; 931 passed + 10 skipped without it (the CI condition)
uv run pytest -m "not slow"          # local fast lane: 922 tests, heavy scans/JBC chains deselected
uv run openhull run examples/taskbook_bulk_carrier.yaml --csv > table.csv
```

