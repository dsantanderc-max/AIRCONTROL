from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

import pandas as pd

from core.cyclone import CycloneDesignInputs, dimension_cyclone
from core.economics import (
    ControlAlternativeEconomics,
    compare_alternatives,
    evaluate_alternative,
)
from core.esp import ESPDesignInputs, dimension_esp
from core.gas_properties import (
    DryGasComposition,
    gas_viscosity_pa_s,
    summarize_gas_stream,
)


@dataclass
class ScenarioConfig:
    name: str
    flow_m3_s: float = 12.0  # Dato base Parcial 2: 12 m³/s
    flow_cfm: Optional[float] = None
    temp_c: float = 90.0  # Dato base Parcial 2: 90 °C
    pressure_atm: float = 1.0
    moisture_bws: float = 0.05
    viscosity_kg_ms: Optional[float] = None  # Si es None, se calcula con T
    particle_density_kg_m3: float = 900.0  # Dato base Parcial 2: 900 kg/m³
    inlet_conc_mg_m3: float = 950.0  # Dato base Parcial 2: 950 mg/m³
    standard_limit_mg_m3: float = 300.0  # Dato base Parcial 2: 300 mg/m³
    o2_measured_pct: float = 8.0
    o2_ref_pct: float = 11.0
    # Parámetros Etapa 1 (Ciclón / Multiciclón)
    is_multicyclone: bool = True
    cyclone_unit_diameter_m: float = 0.25
    cyclone_inlet_velocity_m_s: float = 18.0
    remainder_dp_um: float = 0.25
    use_cyclone_precontrol: bool = True
    # Parámetros Etapa 2 (PES Seco)
    use_esp: bool = True
    esp_specific_area_ft2_per_1kcfm: float = 400.0
    esp_spacing_in: float = 10.0
    esp_height_ft: float = 30.0
    esp_length_ft: float = 30.0
    esp_corona_power_w_per_1kcfm: float = 430.0
    esp_corona_current_ua_per_ft2: float = 26.0
    esp_charge_factor_p: float = 2.14
    particle_size_dist: Optional[List[Tuple[float, float]]] = None
    economics: Optional[ControlAlternativeEconomics] = None


def combine_series_efficiencies(
    dist_df: pd.DataFrame,
    eta_1_pct: Optional[pd.Series] = None,
    eta_2_pct: Optional[pd.Series] = None,
) -> pd.DataFrame:
    """Calcula eficiencia fraccional y total en serie para 0, 1 o 2 etapas."""
    out = dist_df[["dp_um", "mass_pct"]].copy()
    f1 = (eta_1_pct / 100.0) if eta_1_pct is not None else pd.Series(0.0, index=out.index)
    f2 = (eta_2_pct / 100.0) if eta_2_pct is not None else pd.Series(0.0, index=out.index)

    eta_comb_frac = 1.0 - (1.0 - f1) * (1.0 - f2)
    out["eta_comb_pct"] = eta_comb_frac * 100.0
    out["contrib_comb_pct"] = out["eta_comb_pct"] * (out["mass_pct"] / 100.0)
    return out


def run_scenario(cfg: ScenarioConfig) -> Dict[str, object]:
    """Ejecuta el proceso en 2 etapas: Etapa 1 (Multiciclón) -> Remanente -> Etapa 2 (PES)."""
    flow_m3_s = (
        cfg.flow_cfm * 0.00047194745
        if cfg.flow_cfm is not None
        else cfg.flow_m3_s
    )
    flow_cfm = flow_m3_s / 0.00047194745
    mu_g = (
        cfg.viscosity_kg_ms
        if cfg.viscosity_kg_ms is not None
        else gas_viscosity_pa_s(cfg.temp_c)
    )

    gas_summary = summarize_gas_stream(
        flow_m3_s=flow_m3_s,
        temp_c=cfg.temp_c,
        pressure_atm=cfg.pressure_atm,
        moisture_bws=cfg.moisture_bws,
        composition=DryGasComposition(o2_pct=cfg.o2_measured_pct),
        conc_mg_m3=cfg.inlet_conc_mg_m3,
        o2_ref_pct=cfg.o2_ref_pct,
        standard_limit_mg_m3=cfg.standard_limit_mg_m3,
    )

    cyclone_out = None
    esp_out = None
    eta_cyc_series = None
    eta_esp_series = None
    eta_cyc_pct_total = 0.0
    conc_after_cyc_mg_m3 = cfg.inlet_conc_mg_m3
    esp_input_dist = cfg.particle_size_dist

    # ETAPA 1: MULTICICLÓN / CICLÓN
    if cfg.use_cyclone_precontrol:
        cyc_inputs = CycloneDesignInputs(
            flow_m3_s=flow_m3_s,
            gas_density_kg_m3=float(gas_summary["rho_wet_kg_m3"] or 0.95),
            gas_viscosity_pa_s=mu_g,
            particle_density_kg_m3=cfg.particle_density_kg_m3,
            inlet_velocity_target_m_s=cfg.cyclone_inlet_velocity_m_s,
            is_multicyclone=cfg.is_multicyclone,
            unit_diameter_m=cfg.cyclone_unit_diameter_m,
            remainder_dp_um=cfg.remainder_dp_um,
            particle_size_dist=cfg.particle_size_dist,
        )
        cyclone_out = dimension_cyclone(cyc_inputs)
        eta_cyc_series = cyclone_out["table"]["eta_pct"]
        eta_cyc_pct_total = float(cyclone_out["summary"]["total_efficiency_pct"])

        # Condiciones de entrada a Etapa 2 = REMANENTE que escapa del multiciclón
        conc_after_cyc_mg_m3 = cfg.inlet_conc_mg_m3 * (1.0 - eta_cyc_pct_total / 100.0)
        esp_input_dist = cyclone_out["remainder_particle_size_dist"]

    # ETAPA 2: PRECIPITADOR ELECTROSTÁTICO SECO (PES)
    eta_esp_pct_on_remainder = 0.0
    if cfg.use_esp:
        esp_inputs = ESPDesignInputs(
            flow_cfm=flow_cfm,
            temp_c=cfg.temp_c,
            viscosity_kg_ms=mu_g,
            moisture_pct=cfg.moisture_bws * 100.0,
            specific_area_ft2_per_1kcfm=cfg.esp_specific_area_ft2_per_1kcfm,
            spacing_in=cfg.esp_spacing_in,
            height_ft=cfg.esp_height_ft,
            length_ft=cfg.esp_length_ft,
            corona_power_w_per_1kcfm=cfg.esp_corona_power_w_per_1kcfm,
            corona_current_ua_per_ft2=cfg.esp_corona_current_ua_per_ft2,
            charge_factor_p=cfg.esp_charge_factor_p,
            remainder_dp_um=cfg.remainder_dp_um,
            particle_size_dist=esp_input_dist,
        )
        esp_out = dimension_esp(esp_inputs)
        eta_esp_series = esp_out["table"]["eta_pct"]
        eta_esp_pct_on_remainder = float(esp_out["summary"]["total_efficiency_pct"])

    base_table = (
        cyclone_out["table"]
        if cyclone_out is not None
        else (
            esp_out["table"]
            if esp_out is not None
            else pd.DataFrame(
                cfg.particle_size_dist
                or [
                    (0.5, 25.0),
                    (1.0, 10.0),
                    (2.0, 15.0),
                    (3.0, 12.0),
                    (5.0, 10.0),
                    (8.0, 10.0),
                    (12.0, 8.0),
                    (25.0, 5.0),
                    (40.0, 5.0),
                ],
                columns=["dp_um", "mass_pct"],
            )
        )
    )

    combined_df = combine_series_efficiencies(
        dist_df=base_table,
        eta_1_pct=eta_cyc_series,
        eta_2_pct=eta_esp_series,
    )
    total_eff_pct = float(combined_df["contrib_comb_pct"].sum())
    outlet_conc_mg_m3 = cfg.inlet_conc_mg_m3 * (1.0 - total_eff_pct / 100.0)
    complies_standard = outlet_conc_mg_m3 <= cfg.standard_limit_mg_m3

    # Balance de flujo másico (kg/h)
    mass_flow_in_kgh = flow_m3_s * cfg.inlet_conc_mg_m3 * 3.6e-3
    mass_captured_stage1_kgh = mass_flow_in_kgh * (eta_cyc_pct_total / 100.0)
    mass_remainder_stage1_kgh = mass_flow_in_kgh - mass_captured_stage1_kgh
    mass_captured_stage2_kgh = mass_remainder_stage1_kgh * (eta_esp_pct_on_remainder / 100.0)
    mass_emitted_final_kgh = mass_remainder_stage1_kgh - mass_captured_stage2_kgh

    econ_summary = (
        evaluate_alternative(cfg.economics) if cfg.economics is not None else None
    )

    return {
        "scenario_name": cfg.name,
        "gas": gas_summary,
        "cyclone": cyclone_out,
        "esp": esp_out,
        "combined_table": combined_df,
        "mass_balance": {
            "mass_flow_in_kgh": mass_flow_in_kgh,
            "mass_captured_stage1_kgh": mass_captured_stage1_kgh,
            "mass_remainder_stage1_kgh": mass_remainder_stage1_kgh,
            "mass_captured_stage2_kgh": mass_captured_stage2_kgh,
            "mass_emitted_final_kgh": mass_emitted_final_kgh,
        },
        "stage_1_only_cyclone": {
            "efficiency_pct": eta_cyc_pct_total,
            "outlet_conc_mg_m3": conc_after_cyc_mg_m3,
            "delta_p_pa": float(cyclone_out["summary"]["delta_p_pa"]) if cyclone_out else 0.0,
            "complies_standard": conc_after_cyc_mg_m3 <= cfg.standard_limit_mg_m3,
        },
        "remainder_entering_stage_2": {
            "inlet_conc_to_esp_mg_m3": conc_after_cyc_mg_m3,
            "remainder_mass_pct": 100.0 - eta_cyc_pct_total,
            "remainder_dist": esp_input_dist,
        },
        "stage_2_series_system": {
            "esp_efficiency_on_remainder_pct": eta_esp_pct_on_remainder,
            "global_efficiency_pct": total_eff_pct,
            "final_outlet_conc_mg_m3": outlet_conc_mg_m3,
            "complies_standard": complies_standard,
        },
        "total_efficiency_pct": total_eff_pct,
        "outlet_conc_mg_m3": outlet_conc_mg_m3,
        "standard_limit_mg_m3": cfg.standard_limit_mg_m3,
        "complies_standard": complies_standard,
        "economics": econ_summary,
    }


def run_velocity_scenarios(
    base_cfg: ScenarioConfig,
    velocities_ms: Optional[List[float]] = None,
) -> pd.DataFrame:
    """Evalúa los escenarios editables de velocidad de entrada [m/s]."""
    vels = velocities_ms or [12.0, 15.0, 18.0, 21.0, 24.0, 27.0, 30.0, 33.0]
    rows = []
    for v in vels:
        cfg_v = replace(
            base_cfg,
            cyclone_inlet_velocity_m_s=float(v),
            viscosity_kg_ms=None,
        )
        res = run_scenario(cfg_v)
        cyc_s = res["cyclone"]["summary"]
        rows.append(
            {
                "Velocidad Objetivo (m/s)": float(v),
                "N° Ciclones": cyc_s["n_units"],
                "Velocidad Real (m/s)": round(cyc_s["inlet_velocity_m_s"], 2),
                "d50 (μm)": round(cyc_s["d50_um"], 2),
                "ΔP Ciclón (Pa)": round(cyc_s["delta_p_pa"], 1),
                "Eficiencia 1 Etapa (%)": round(res["stage_1_only_cyclone"]["efficiency_pct"], 2),
                "Remanente -> PES (mg/m³)": round(
                    res["remainder_entering_stage_2"]["inlet_conc_to_esp_mg_m3"], 2
                ),
                "Eficiencia Global 2 Etapas (%)": round(res["total_efficiency_pct"], 2),
                "Salida Final (mg/m³)": round(res["outlet_conc_mg_m3"], 2),
                "Cumple": "Sí" if res["complies_standard"] else "No",
            }
        )
    return pd.DataFrame(rows)


def run_temperature_scenarios(
    base_cfg: ScenarioConfig,
    temperatures_c: Optional[List[float]] = None,
    expand_flow_with_temp: bool = False,
) -> pd.DataFrame:
    """Evalúa los escenarios editables de temperatura [°C]."""
    temps = temperatures_c or [100.0, 200.0, 300.0, 400.0, 1000.0]
    base_q = (
        base_cfg.flow_cfm * 0.00047194745
        if base_cfg.flow_cfm is not None
        else base_cfg.flow_m3_s
    )
    rows = []
    for t in temps:
        q_t = (
            base_q * ((float(t) + 273.15) / (base_cfg.temp_c + 273.15))
            if expand_flow_with_temp
            else base_q
        )
        cfg_t = replace(
            base_cfg,
            temp_c=float(t),
            flow_m3_s=q_t,
            flow_cfm=None,
            viscosity_kg_ms=None,
        )
        res = run_scenario(cfg_t)
        cyc_s = res["cyclone"]["summary"]
        rows.append(
            {
                "Temperatura (°C)": float(t),
                "Caudal Operación (m³/s)": round(q_t, 2),
                "Viscosidad Gas (×10⁻⁵ Pa·s)": round(
                    float(res["gas"]["viscosity_pa_s"]) * 1e5, 3
                ),
                "ΔP Ciclón (Pa)": round(cyc_s["delta_p_pa"], 1),
                "Eficiencia 1 Etapa (%)": round(res["stage_1_only_cyclone"]["efficiency_pct"], 2),
                "Eficiencia PES (%)": round(
                    res["stage_2_series_system"]["esp_efficiency_on_remainder_pct"], 2
                ),
                "Eficiencia Global 2 Etapas (%)": round(res["total_efficiency_pct"], 2),
                "Salida Final (mg/m³)": round(res["outlet_conc_mg_m3"], 2),
                "Cumple": "Sí" if res["complies_standard"] else "No",
            }
        )
    return pd.DataFrame(rows)


def default_scenarios(base_cfg: Optional[ScenarioConfig] = None) -> List[ScenarioConfig]:
    """Devuelve escenarios base del Parcial 2: 1 Etapa vs 2 Etapas."""
    ref = base_cfg or ScenarioConfig(name="Base")
    return [
        replace(
            ref,
            name="1 Etapa: Multiciclón Stairmand HE (Solo)",
            use_cyclone_precontrol=True,
            use_esp=False,
            economics=ControlAlternativeEconomics(
                name="1 Etapa: Multiciclón Stairmand HE (Solo)",
                capex_usd=85000.0,
                annual_om_usd=6000.0,
                annual_energy_usd=4500.0,
                salvage_value_usd=5000.0,
                life_years=15,
                discount_rate_ea=0.12,
            ),
        ),
        replace(
            ref,
            name="2 Etapas: Multiciclón + PES Seco (Serie)",
            use_cyclone_precontrol=True,
            use_esp=True,
            economics=ControlAlternativeEconomics(
                name="2 Etapas: Multiciclón + PES Seco (Serie)",
                capex_usd=730000.0,
                annual_om_usd=23000.0,
                annual_energy_usd=9500.0,
                salvage_value_usd=18000.0,
                life_years=15,
                discount_rate_ea=0.12,
            ),
        ),
    ]


def compare_scenarios(scenarios: List[ScenarioConfig]) -> pd.DataFrame:
    """Genera una tabla comparativa de desempeño técnico y económico."""
    records = []
    econ_list = [s.economics for s in scenarios if s.economics is not None]
    ranked_econ = (
        {item["alternative"]: item for item in compare_alternatives(econ_list)}
        if econ_list
        else {}
    )

    for sc in scenarios:
        res = run_scenario(sc)
        econ = ranked_econ.get(sc.name, {})
        records.append(
            {
                "Alternativa": sc.name,
                "Eficiencia Total (%)": round(float(res["total_efficiency_pct"]), 2),
                "Conc. Salida (mg/m³)": round(float(res["outlet_conc_mg_m3"]), 2),
                "Estándar (mg/m³)": sc.standard_limit_mg_m3,
                "Cumple Estándar": "Sí" if res["complies_standard"] else "No",
                "CAE (USD/año)": round(
                    float(econ.get("equivalent_annual_cost_usd", 0.0)), 2
                ),
            }
        )
    return pd.DataFrame(records)