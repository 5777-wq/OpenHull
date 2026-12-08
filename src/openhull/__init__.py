"""OpenHull — agent-orchestrated parametric ship preliminary design.

From a task book (ship type, deadweight, service speed, trading range)
to principal dimensions, hydrostatics, a lines plan, performance
estimates, and drawing outputs — with every quantity validated against
published benchmark ships (see AGENTS.md for the binding conventions).
"""

from importlib import import_module
from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("openhull")
except PackageNotFoundError:  # running from a source tree without install
    __version__ = "0.0.0.dev0"

_LAZY_GROUPS: dict[str, tuple[str, ...]] = {
    "drawing": (
        "draw_lines_plan",
        "save_lines_plan_dxf",
        "save_offsets_csv",
    ),
    "fairness": (
        "FairnessIssue",
        "FairnessReport",
        "check_fairness",
    ),
    "geometry": (
        "JBC_KM_TARGET_M",
        "OffsetsTable",
        "PARENT_HULL_ALGORITHMS",
        "ParentHullSpec",
        "build_parent_hull",
        "jbc_parent_offsets",
        "load_offsets_csv",
        "load_parent_offsets",
        "parent_hull_defaults_applied",
        "scale_offsets",
    ),
    "linesplan": (
        "LackenbyReport",
        "TRANSFORM_ALGORITHMS",
        "area_curve",
        "lackenby_transform",
        "parent_to_taskbook",
    ),
    "freeboard": (
        "FreeboardResult",
        "TABLE_3_9_BASIC_FREEBOARD",
        "minimum_freeboard",
        "tabular_basic_freeboard",
    ),
    "hydrostatics": (
        "bonjean_areas",
        "hydrostatics_at",
        "hydrostatics_table",
        "simpson",
        "trapezoid",
        "waterplane",
    ),
    "propulsion": (
        "PropulsionFactors",
        "SpeedSolution",
        "propulsion_factors",
        "solve_service_speed",
    ),
    "resistance": (
        "AYRE_V_SQRT_L_MAX",
        "AYRE_V_SQRT_L_MIN",
        "HOLTROP_MAX_FROUDE",
        "AyreCorrection",
        "AyreResult",
        "ChainPowerResult",
        "RESISTANCE_ALGORITHMS",
        "ResistanceAlgorithmInfo",
        "ayre_effective_power",
        "chain_effective_power",
        "resistance_algorithms",
    ),
    "main_dimensions": (
        "B_OVER_T_BAND",
        "DEFAULT_ALGORITHM",
        "MAIN_DIMENSION_ALGORITHMS",
        "AlgorithmInfo",
        "RatioParameters",
        "estimate_main_dimensions",
        "required_b_over_t_at_draft",
    ),
    "surface": (
        "SURFACE_DEGREE",
        "OffsetSurface",
        "curvature_report",
        "dense_offsets_table",
        "fit_offsets_surface",
        "raw_offsets_for_drawing",
    ),
    "intersections": (
        "INTERSECTION_ALGORITHMS",
        "CutCurve",
        "CutPlane",
        "SkinMesh",
        "curves_for_drawing",
        "cut_all",
        "cut_plane",
        "plane_set",
        "skin_mesh",
    ),
    "spec": (
        "BAND_REL_TOL",
        "SEAWATER_DENSITY",
        "Hydrostatics",
        "HydrostaticsTable",
        "ShipSpec",
        "SpecValidationError",
        "knots_to_ms",
        "ms_to_knots",
        "within_band",
    ),
    "stability": (
        "BUOYANCY_TOLERANCE",
        "GZ_MAX_ANGLE_DEG",
        "GZ_VOLUME_TOLERANCE",
        "LCG_TOLERANCE",
        "FloatingPosition",
        "GZCriterion",
        "GZCurveResult",
        "GZPoint",
        "InitialStability",
        "StabilityCriteriaResult",
        "Tank",
        "TrimStep",
        "WEATHER_GUST_FACTOR",
        "WEATHER_WIND_PRESSURE_PA",
        "WeatherCriterionResult",
        "floating_position",
        "free_surface_arm",
        "free_surface_correction",
        "gz_curve",
        "initial_stability",
        "intact_stability_criteria",
        "weather_criterion",
    ),
    "hull_fit": ("fit_surface_least_squares",),
    "hull_ffd": ("FFDLattice", "ffd_transform_mesh", "ffd_transform_model"),
    "hull_import": (
        "load_feature_curve_csv",
        "load_offsets_grid_csv",
        "load_scattered_offsets",
    ),
    "hull_mesh": (
        "ModelMesh",
        "assemble_model_mesh",
        "cut_model_all",
        "cut_model_plane",
        "model_mesh_volume",
    ),
    "hull_stitch": (
        "SeamDiagnosticReport",
        "StitchResult",
        "cut_triangle_mesh",
        "diagnose_mesh_seams",
        "stitch_model_mesh",
    ),
    "cfd_export": (
        "CFDExportReport",
        "export_cfd_batch",
        "export_hull_stl",
        "table_closed_polyhedron",
        "write_watertight_stl",
    ),
    "cad_layout": (
        "SHEET_SIZES_MM",
        "STANDARD_SCALES",
        "LinesSheetSpec",
        "convert_dxf_to_dwg",
        "dwg_converter_status",
        "save_engineering_lines_dwg",
        "save_engineering_lines_dxf",
        "save_engineering_lines_pdf",
        "save_engineering_lines_svg",
    ),
    "subdiv_hull": (
        "SUBDIV_PRESETS",
        "SubdivControlNet",
        "preset_subdiv_hull",
        "subdiv_fairness_metrics",
        "subdiv_to_model_mesh",
        "subdiv_to_offsets_table",
    ),
    "hull_cage": (
        "DEFAULT_CTRL_U",
        "DEFAULT_CTRL_V",
        "cage_control_points",
        "cage_deviation",
        "cage_from_offsets",
        "cage_hydrostatic_report",
    ),
    "fbm_import": ("FbmContainer", "read_fbm"),
    "hull_curvature": (
        "curvature_comb",
        "curve_curvature",
        "section_curvature",
    ),
    "tonnage": (
        "enclosed_volume_below_deck",
        "gross_tonnage",
        "net_tonnage",
        "tonnage",
        "tonnage_from_hull",
    ),
    "inclining": ("inclining_experiment",),
    "floodable_length": ("floodable_length",),
    "hull_templates": ("TEMPLATE_PARENTS", "TemplateBuild", "build_template"),
    "plate_unfold": ("UnfoldReport", "panel_curvature", "unfold_panel"),
    "ship_types": (
        "CB_FN_PAIRING",
        "CB_SPEED_FORMULAS",
        "DIMENSION_SUGGESTIONS",
        "SHIP_TYPES",
        "block_coefficient_estimate",
        "cb_fn_band",
        "deadweight_ratio_band",
        "ship_type_ids",
        "suggest_dimensions_from_dw",
        "type_bands",
        "type_fit_report",
    ),
    "hull_model": (
        "FEATURE_CONTINUITIES",
        "FEATURE_ROLES",
        "SYMMETRY_MODES",
        "FeatureCurve",
        "HullModel",
        "SurfacePatch",
        "SymmetrySpec",
        "patch_from_offsets_skin",
    ),
    "workspace": ("HullSnapshot", "Workspace", "WorkspaceEvent"),
    "calcbook": (
        "AuditTraceStep",
        "CalcBook",
        "build_calcbook",
        "build_calcbook_from_summary",
        "render_calcbook_html",
        "render_calcbook_latex",
        "render_calcbook_markdown",
        "write_calcbook",
    ),
    "weight_balance": (
        "BULK_CARRIER_STEEL_EXPONENTS",
        "DEFAULT_WEIGHT_ALGORITHM",
        "WEIGHT_ALGORITHMS",
        "BalanceStep",
        "ComponentWeightParameters",
        "LightweightBreakdown",
        "WeightAlgorithmInfo",
        "WeightBalanceResult",
        "bulkcarrier_deadweight_ratio_statistics",
        "outfit_area_coefficient_from_parent",
        "solve_weight_balance",
        "steel_cubic_coefficient_from_parent",
        "steel_exponent_coefficient_from_parent",
    ),
}

_LAZY_EXPORTS: dict[str, str] = {
    sym: mod for mod, syms in _LAZY_GROUPS.items() for sym in syms
}

__all__ = ["__version__", *_LAZY_EXPORTS]


def __getattr__(name: str):
    mod_name = _LAZY_EXPORTS.get(name)
    if mod_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f".{mod_name}", __name__), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
