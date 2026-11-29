from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

PI_UM_TO_M: float = 1.0e-6

# Proporciones geométricas de referencia tipo Stairmand (alta eficiencia)
STAIRMAND_HE_RATIOS: Dict[str, float] = {
    "a_over_d": 0.50,    # Altura de entrada / diámetro del cuerpo
    "b_over_d": 0.20,    # Ancho de entrada / diámetro del cuerpo
    "s_over_d": 0.50,    # Profundidad del tubo de salida / diámetro
    "h_over_d": 4.00,    # Altura total del ciclón / diámetro
    "l_over_d": 1.50,    # Altura del cilindro / diámetro
    "d_e_over_d": 0.50,  # Diámetro del ducto de salida de gas / diámetro
    "b_d_over_d": 0.375, # Diámetro de descarga de sólidos / diámetro
}


@dataclass
class CycloneDesignInputs:
    flow_m3_s: float  # Caudal volumétrico a condiciones de operación [m³/s]
    gas_density_kg_m3: float  # Densidad del gas [kg/m³]
    gas_viscosity_pa_s: float  # Viscosidad dinámica del gas [Pa*s = kg/(m*s)]
    particle_density_kg_m3: float  # Densidad real de la partícula [kg/m³]
    inlet_velocity_target_m_s: float = 18.0  # Velocidad de entrada objetivo [m/s]
    config_type: str = "Stairmand HE"
    is_multicyclone: bool = True  # True: multiciclón en paralelo; False: ciclón único
    unit_diameter_m: float = 0.25  # Diámetro individual de cada unidad en multiciclón [m]
    remainder_dp_um: float = 0.25  # Dp asignado al remanente inicial si % Masa < 100%
    particle_size_dist: Optional[List[Tuple[float, float]]] = None

    def __post_init__(self) -> None:
        if self.particle_size_dist is None:
            # Distribución granulométrica base del Parcial 2
            self.particle_size_dist = [
                (0.5, 25.0),
                (1.0, 10.0),
                (2.0, 15.0),
                (3.0, 12.0),
                (5.0, 10.0),
                (8.0, 10.0),
                (12.0, 8.0),
                (25.0, 5.0),
                (40.0, 5.0),
            ]


def cyclone_cut_diameter_um(
    diameter_m: float,
    inlet_velocity_m_s: float,
    gas_viscosity_pa_s: float,
    particle_density_kg_m3: float,
    gas_density_kg_m3: float,
    n_turns: float = 5.5,
    b_over_d: float = 0.20,
) -> float:
    """
    Diámetro de corte d50 [µm] (modelo de Lapple):
    d50 = sqrt((9 * mu * b) / (2 * pi * Ne * Vi * (rho_p - rho_g)))
    """
    delta_rho = particle_density_kg_m3 - gas_density_kg_m3
    if delta_rho <= 0:
        raise ValueError("La densidad de la partícula debe superar la densidad del gas.")
    if inlet_velocity_m_s <= 0 or gas_viscosity_pa_s <= 0 or diameter_m <= 0:
        raise ValueError("Velocidad, viscosidad y diámetro deben ser mayores que cero.")

    b_m = b_over_d * diameter_m
    d50_m = math.sqrt(
        (9.0 * gas_viscosity_pa_s * b_m)
        / (2.0 * math.pi * n_turns * inlet_velocity_m_s * delta_rho)
    )
    return d50_m / PI_UM_TO_M


def cyclone_pressure_drop_pa(
    gas_density_kg_m3: float,
    inlet_velocity_m_s: float,
    k_head: float = 6.4,
) -> float:
    """Caída de presión en el ciclón (Shepherd y Lapple): Delta_P = 0.5 * K * rho_g * Vi^2 [Pa]."""
    return 0.5 * k_head * gas_density_kg_m3 * (inlet_velocity_m_s ** 2)


def lapple_fractional_efficiency(dp_um: float, d50_um: float) -> float:
    """Eficiencia fraccional curva Lapple: eta_i = 1 / (1 + (d50 / dp)^2)."""
    if dp_um <= 0 or d50_um <= 0:
        raise ValueError("dp_um y d50_um deben ser mayores que cero.")
    return 1.0 / (1.0 + ((d50_um / dp_um) ** 2))


def dimension_cyclone(inputs: CycloneDesignInputs) -> Dict[str, object]:
    """Calcula geometría, número de unidades, caída de presión, eficiencias y remanente."""
    if inputs.flow_m3_s <= 0 or inputs.inlet_velocity_target_m_s <= 0:
        raise ValueError("Caudal y velocidad de entrada deben ser mayores que cero.")

    a_over_d = STAIRMAND_HE_RATIOS["a_over_d"]
    b_over_d = STAIRMAND_HE_RATIOS["b_over_d"]

    if inputs.is_multicyclone:
        diameter_m = inputs.unit_diameter_m
        inlet_height_m = a_over_d * diameter_m
        inlet_width_m = b_over_d * diameter_m
        unit_inlet_area = inlet_height_m * inlet_width_m
        n_units = max(
            1,
            int(math.ceil(inputs.flow_m3_s / (inputs.inlet_velocity_target_m_s * unit_inlet_area))),
        )
        actual_inlet_velocity_m_s = inputs.flow_m3_s / (n_units * unit_inlet_area)
    else:
        n_units = 1
        inlet_area_target_m2 = inputs.flow_m3_s / inputs.inlet_velocity_target_m_s
        diameter_m = math.sqrt(inlet_area_target_m2 / (a_over_d * b_over_d))
        inlet_height_m = a_over_d * diameter_m
        inlet_width_m = b_over_d * diameter_m
        actual_inlet_velocity_m_s = inputs.flow_m3_s / (inlet_height_m * inlet_width_m)

    d50_um = cyclone_cut_diameter_um(
        diameter_m=diameter_m,
        inlet_velocity_m_s=actual_inlet_velocity_m_s,
        gas_viscosity_pa_s=inputs.gas_viscosity_pa_s,
        particle_density_kg_m3=inputs.particle_density_kg_m3,
        gas_density_kg_m3=inputs.gas_density_kg_m3,
        n_turns=5.5,
        b_over_d=b_over_d,
    )
    delta_p_pa = cyclone_pressure_drop_pa(
        gas_density_kg_m3=inputs.gas_density_kg_m3,
        inlet_velocity_m_s=actual_inlet_velocity_m_s,
        k_head=6.4,
    )

    # Manejo del remanente en condiciones de entrada si % Masa < 100%
    dist_list = list(inputs.particle_size_dist or [])
    dist_df = pd.DataFrame(dist_list, columns=["dp_um", "mass_pct"])
    total_mass_pct = float(dist_df["mass_pct"].sum())
    initial_remainder_pct = 0.0

    if total_mass_pct > 100.001:
        raise ValueError(
            f"La suma de % en masa no puede superar 100% (actual: {total_mass_pct:.4f}%)."
        )
    if total_mass_pct < 99.999:
        initial_remainder_pct = round(100.0 - total_mass_pct, 4)
        rem_row = pd.DataFrame(
            [{"dp_um": inputs.remainder_dp_um, "mass_pct": initial_remainder_pct}]
        )
        dist_df = pd.concat([rem_row, dist_df], ignore_index=True)

    rows = []
    for _, r in dist_df.iterrows():
        dp_um = float(r["dp_um"])
        mass_pct = float(r["mass_pct"])
        eta_i = lapple_fractional_efficiency(dp_um=dp_um, d50_um=d50_um)
        contrib_pct = eta_i * mass_pct
        rem_mass_pct = mass_pct * (1.0 - eta_i)
        rows.append(
            {
                "dp_um": dp_um,
                "mass_pct": mass_pct,
                "eta_frac": eta_i,
                "eta_pct": eta_i * 100.0,
                "contrib_pct": contrib_pct,
                "rem_mass_pct": rem_mass_pct,
            }
        )

    table_df = pd.DataFrame(rows)
    total_efficiency_pct = float(table_df["contrib_pct"].sum())
    outlet_remainder_pct = max(1e-9, 100.0 - total_efficiency_pct)

    # Distribución granulométrica remanente renormalizada al 100% (entrada al PES)
    table_df["rem_norm_to_esp_pct"] = (
        table_df["rem_mass_pct"] / outlet_remainder_pct
    ) * 100.0
    remainder_dist_for_esp = list(
        zip(table_df["dp_um"], table_df["rem_norm_to_esp_pct"])
    )

    summary = {
        "config_type": inputs.config_type,
        "is_multicyclone": inputs.is_multicyclone,
        "n_units": n_units,
        "flow_m3_s": inputs.flow_m3_s,
        "diameter_m": diameter_m,
        "inlet_height_m": inlet_height_m,
        "inlet_width_m": inlet_width_m,
        "cylinder_height_m": STAIRMAND_HE_RATIOS["l_over_d"] * diameter_m,
        "outlet_duct_diameter_m": STAIRMAND_HE_RATIOS["d_e_over_d"] * diameter_m,
        "vortex_finder_m": STAIRMAND_HE_RATIOS["s_over_d"] * diameter_m,
        "total_height_m": STAIRMAND_HE_RATIOS["h_over_d"] * diameter_m,
        "solids_discharge_m": STAIRMAND_HE_RATIOS["b_d_over_d"] * diameter_m,
        "inlet_velocity_m_s": actual_inlet_velocity_m_s,
        "d50_um": d50_um,
        "delta_p_pa": delta_p_pa,
        "initial_remainder_pct": initial_remainder_pct,
        "total_efficiency_pct": total_efficiency_pct,
        "outlet_remainder_pct": outlet_remainder_pct,
    }
    return {
        "summary": summary,
        "table": table_df,
        "remainder_particle_size_dist": remainder_dist_for_esp,
    }


if __name__ == "__main__":
    out = dimension_cyclone(
        CycloneDesignInputs(
            flow_m3_s=12.0,
            gas_density_kg_m3=0.972,
            gas_viscosity_pa_s=2.13e-5,
            particle_density_kg_m3=900.0,
            inlet_velocity_target_m_s=18.0,
            is_multicyclone=True,
            unit_diameter_m=0.25,
        )
    )
    for k, v in out["summary"].items():
        print(f"{k}: {v}")
    print("\n=== EFICIENCIA FRACCIONAL Y REMANENTE MULTICICLÓN ===")
    print(out["table"].to_string(index=False))