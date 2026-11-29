from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

from core.economics import ControlAlternativeEconomics
from core.esp import dielectric_charge_factor
from core.scenarios import (
    ScenarioConfig,
    compare_scenarios,
    default_scenarios,
    run_scenario,
    run_temperature_scenarios,
    run_velocity_scenarios,
)
from utils.excel_export import build_excel_report_bytes

st.set_page_config(
    page_title="CALIDAD DEL AIRE - UNIVERSIDAD NACIONAL DE COLOMBIA SEDE PALMIRA",
    page_icon="🌬️",
    layout="wide",
)

# ==============================================================================
# TÍTULO INSTITUCIONAL OBLIGATORIO
# ==============================================================================
st.title("CALIDAD DEL AIRE - UNIVERSIDAD NACIONAL DE COLOMBIA SEDE PALMIRA")
st.markdown(
    "**AIRCONTROL | Programa de Ingeniería Ambiental — Parcial 2: Dimensionamiento de Sistemas de Control de Material Particulado (Grupo 4)**  \n"
    "**Integrantes:** Luisa Maria Melo, Andres Felipe Girón y Dany Santander  \n"
    "*Docente: Prof. Germán Rueda Saa | Sistema evaluado: Etapa 1 (Multiciclón Stairmand Alta Eficiencia) + Etapa 2 (PES Seco)*"
)
st.divider()

# Datos base del Parcial 2
DEFAULT_GRAN_DF = pd.DataFrame(
    {
        "Dp (μm)": [0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 25.0, 40.0],
        "% Masa": [25.0, 10.0, 15.0, 12.0, 10.0, 10.0, 8.0, 5.0, 5.0],
    }
)
DEFAULT_VEL_DF = pd.DataFrame(
    {"Velocidad (m/s)": [12.0, 15.0, 18.0, 21.0, 24.0, 27.0, 30.0, 33.0]}
)
DEFAULT_TEMP_DF = pd.DataFrame(
    {"Temperatura (°C)": [100.0, 200.0, 300.0, 400.0, 1000.0]}
)

# ==============================================================================
# PASO 1: CONDICIONES DE ENTRADA, PROPIEDADES DEL GAS Y GRANULOMETRÍA EDITABLE
# ==============================================================================
st.header("Paso 1. Condiciones de Entrada, Propiedades del Gas y Granulometría")

with st.expander("Metodología y Ecuaciones — Paso 1 (Propiedades del Gas y Remanente Inicial)", expanded=True):
    st.markdown(
        r"""
        1. **Propiedades dinámicas del gas en función de la temperatura ($T_K = T[^\circ\text{C}] + 273,15$):**
           $$\rho_g = \frac{P \cdot MW_s}{R \cdot T_K} \qquad ; \qquad \mu_g = 1,716\times 10^{-5}\left(\frac{T_K}{273,15}\right)^{1,5}\left(\frac{273,15 + 110,4}{T_K + 110,4}\right)$$
        2. **Carga contaminante o flujo másico total de entrada:**
           $$\dot{m}_{\text{in}} = Q \cdot C_{\text{in}} \cdot 3,6\times 10^{-3}\quad [\text{kg/h}]$$
        3. **Tratamiento del remanente en las condiciones de entrada:** Si al editar la distribución granulométrica la suma de los porcentajes clasificados es menor al $100\%$, el modelo asigna automáticamente la fracción faltante ($\%_{\text{rem,0}} = 100\% - \sum \%_i$) a un diámetro fino de referencia ($D_{p,\text{rem}}$) para cerrar el balance de masa al $100\%$.
        """
    )

col_in1, col_in2 = st.columns([1.1, 1.2])

with col_in1:
    st.subheader("1.1 Parámetros de la Corriente Gaseosa")
    c1a, c1b = st.columns(2)
    with c1a:
        flow_m3_s = st.number_input("Caudal Q [m³/s]", min_value=0.1, value=12.0, step=0.5)
        temp_c = st.number_input("Temperatura T [°C]", min_value=-20.0, max_value=1500.0, value=90.0, step=5.0)
        pressure_atm = st.number_input("Presión absoluta [atm]", min_value=0.2, max_value=5.0, value=1.0, step=0.05)
        moisture_pct = st.number_input("Humedad Bws [%]", min_value=0.0, max_value=80.0, value=5.0, step=0.5)
        o2_meas = st.number_input("O₂ medido base seca [%]", min_value=0.0, max_value=20.5, value=8.0, step=0.5)
    with c1b:
        inlet_conc = st.number_input("Concentración entrada [mg/m³]", min_value=1.0, value=950.0, step=10.0)
        standard_limit = st.number_input("Estándar admisible [mg/m³]", min_value=1.0, value=300.0, step=10.0)
        particle_density = st.number_input("Densidad partícula ρ_p [kg/m³]", min_value=100.0, max_value=8000.0, value=900.0, step=50.0)
        o2_ref = st.number_input("O₂ de referencia [%]", min_value=0.0, max_value=20.5, value=11.0, step=0.5)
        remainder_dp_um = st.number_input("Dp del remanente inicial [μm]", min_value=0.05, max_value=10.0, value=0.25, step=0.05)

with col_in2:
    st.subheader("1.2 Distribución Granulométrica Editable")
    st.caption("Edita los tamaños de partícula Dp (μm) o los % de masa, o agrega/elimina filas:")
    edited_gran_df = st.data_editor(
        DEFAULT_GRAN_DF,
        num_rows="dynamic",
        use_container_width=True,
        key="gran_editor",
    )
    clean_gran = edited_gran_df.dropna(subset=["Dp (μm)", "% Masa"]).copy()
    clean_gran = clean_gran[(clean_gran["Dp (μm)"] > 0) & (clean_gran["% Masa"] >= 0)]
    sum_mass_pct = float(clean_gran["% Masa"].sum())

    if sum_mass_pct > 100.001:
        st.error(f"La suma de % Masa es {sum_mass_pct:.2f}% (no puede superar 100%).")
        st.stop()
    elif sum_mass_pct < 99.999:
        st.warning(
            f"Suma clasificada: {sum_mass_pct:.2f}%. Se contabilizará un **remanente inicial de {100.0 - sum_mass_pct:.2f}%** con Dp = {remainder_dp_um} μm."
        )
    else:
        st.success("Suma granulométrica = 100.00% (Balance de entrada completo).")

    particle_size_list = list(zip(clean_gran["Dp (μm)"].astype(float), clean_gran["% Masa"].astype(float)))

st.divider()

# ==============================================================================
# PASO 2: ETAPA 1 — DIMENSIONAMIENTO DEL MULTICICLÓN STAIRMAND ALTA EFICIENCIA
# ==============================================================================
st.header("Paso 2. Etapa 1: Dimensionamiento del Multiciclón (Stairmand Alta Eficiencia)")

with st.expander("Metodología y Ecuaciones — Paso 2 (Geometría Stairmand HE, Lapple y Caída de Presión)", expanded=True):
    st.markdown(
        r"""
        1. **Proporciones geométricas Stairmand Alta Eficiencia** (en función del diámetro individual $D_c$):
           $a = 0,5 D_c$, $b = 0,2 D_c$, $D_e = 0,5 D_c$, $S = 0,5 D_c$, $h_{\text{cil}} = 1,5 D_c$, $H_{\text{total}} = 4,0 D_c$, $B_d = 0,375 D_c$.
        2. **Número de unidades en paralelo ($N_c$) y velocidad real de entrada ($V_i$):**
           $$N_c = \left\lceil \frac{Q}{V_{i,\text{obj}} \cdot (a \cdot b)} \right\rceil \qquad ; \qquad V_{i,\text{real}} = \frac{Q}{N_c \cdot (a \cdot b)}$$
        3. **Diámetro de corte ($d_{50}$) y eficiencia fraccional (Modelo de Lapple, $N_e = 5,5$ vueltas):**
           $$d_{50} = \sqrt{\frac{9\,\mu_g\,b}{2\pi\,N_e\,V_{i,\text{real}}\,(\rho_p - \rho_g)}} \qquad ; \qquad \eta_{i,\text{cic}} = \frac{1}{1 + (d_{50}/d_{pi})^2} \qquad ; \qquad \eta_{T,\text{cic}} = \sum f_{i,0}\,\eta_{i,\text{cic}}$$
        4. **Caída de presión (Shepherd y Lapple, $K = 16\frac{ab}{D_e^2} = 6,4$):**
           $$\Delta P_{\text{cic}} = \frac{1}{2}\,K\,\rho_g\,V_{i,\text{real}}^2\quad [\text{Pa}]$$
        """
    )

c_cyc1, c_cyc2, c_cyc3 = st.columns(3)
with c_cyc1:
    cyc_mode = st.selectbox(
        "Configuración de ciclón",
        options=["Multiciclón en paralelo (Recomendado)", "Ciclón convencional único (1 unidad)"],
        index=0,
    )
    is_multicyclone = "Multiciclón" in cyc_mode
with c_cyc2:
    unit_diameter_m = st.number_input(
        "Diámetro individual Dc [m] (solo Multiciclón)",
        min_value=0.10,
        max_value=2.00,
        value=0.25,
        step=0.05,
        disabled=not is_multicyclone,
    )
with c_cyc3:
    inlet_vel_ms = st.slider("Velocidad de entrada objetivo Vi [m/s]", min_value=10.0, max_value=35.0, value=18.0, step=1.0)

st.divider()

# ==============================================================================
# PASO 3 Y PASO 4: BALANCE DEL REMANENTE Y ETAPA 2 (PES SECO)
# ==============================================================================
st.header("Paso 3. Balance de Masa Remanente y Etapa 2: Precipitador Electrostático Seco (PES)")

with st.expander("Metodología y Ecuaciones — Paso 3 y Etapa 2 (Transición Remanente y Deutsch-Anderson)", expanded=True):
    st.markdown(
        r"""
        1. **Condiciones de entrada a la Etapa 2 (Remanente no capturado por el Multiciclón):**
           $$C_{\text{in, PES}} = C_{\text{in}}\,(1 - \eta_{T,\text{cic}}) \qquad ; \qquad \dot{m}_{\text{rem,1}} = \dot{m}_{\text{in}}\,(1 - \eta_{T,\text{cic}}) \qquad ; \qquad f_{i,\text{PES}} = \frac{f_{i,0}\,(1 - \eta_{i,\text{cic}})}{1 - \eta_{T,\text{cic}}}$$
        2. **Dimensionamiento geométrico y eléctrico del PES (Tema 6A):**
           $$A_r = A_{\text{esp}}\left(\frac{Q_{\text{cfm}}}{1000}\right) \quad ; \quad N_p = \left\lceil \frac{A_r}{H \cdot L} \right\rceil \quad ; \quad V_g = \frac{Q_{\text{placa}}}{(S/2)\,H} \in [1, 20]\ \text{pie/s} \quad ; \quad V = \frac{P}{I} \in [40, 50]\ \text{kV}$$
        3. **Velocidad de migración ($W$) y eficiencia fraccional (Ecuación de Deutsch-Anderson):**
           $$K_c = 1 + \frac{9,73\times 10^{-3}\,T_K^{1/2}}{d_{p(\mu\text{m})}} \quad ; \quad W_i = \frac{p\,\varepsilon_0\,E_c^2\,d_{p(\text{m})}}{3\,\mu_g}\,K_c \quad ; \quad \eta_{i,\text{PES}} = 1 - \exp\left(\frac{-W_{\text{fps}}\,(A_{\text{placa}}/2)}{Q_{\text{placa}}/2}\right)$$
        """
    )

ep1, ep2, ep3, ep4 = st.columns(4)
with ep1:
    esp_area = st.number_input("Área específica [pie²/1000 cfm]", 100.0, 800.0, 400.0, 20.0)
    d_diel = st.number_input("Constante dieléctrica polvo D", 1.5, 15.0, 5.0, 0.5)
with ep2:
    esp_h = st.number_input("Altura inicial placa H [pies]", 10.0, 50.0, 30.0, 1.0)
    esp_l = st.number_input("Longitud inicial placa L [pies]", 10.0, 50.0, 30.0, 1.0)
with ep3:
    esp_s = st.number_input("Separación entre placas S [pulg]", 8.0, 12.0, 10.0, 0.5)
with ep4:
    esp_p = st.number_input("Potencia corona [W/1000 cfm]", 50.0, 500.0, 430.0, 10.0)
    esp_i = st.number_input("Corriente corona [µA/pie²]", 5.0, 70.0, 26.0, 1.0)

charge_p = dielectric_charge_factor(d_diel)

# Ejecutar escenario activo completo
active_cfg = ScenarioConfig(
    name="Sistema 2 Etapas (Multiciclón + PES)",
    flow_m3_s=flow_m3_s,
    temp_c=temp_c,
    pressure_atm=pressure_atm,
    moisture_bws=moisture_pct / 100.0,
    viscosity_kg_ms=None,  # Calculada dinámicamente con T
    particle_density_kg_m3=particle_density,
    inlet_conc_mg_m3=inlet_conc,
    standard_limit_mg_m3=standard_limit,
    o2_measured_pct=o2_meas,
    o2_ref_pct=o2_ref,
    is_multicyclone=is_multicyclone,
    cyclone_unit_diameter_m=unit_diameter_m,
    cyclone_inlet_velocity_m_s=inlet_vel_ms,
    remainder_dp_um=remainder_dp_um,
    use_cyclone_precontrol=True,
    use_esp=True,
    esp_specific_area_ft2_per_1kcfm=esp_area,
    esp_spacing_in=esp_s,
    esp_height_ft=esp_h,
    esp_length_ft=esp_l,
    esp_corona_power_w_per_1kcfm=esp_p,
    esp_corona_current_ua_per_ft2=esp_i,
    esp_charge_factor_p=charge_p,
    particle_size_dist=particle_size_list,
    economics=ControlAlternativeEconomics(
        name="2 Etapas: Multiciclón + PES Seco (Serie)",
        capex_usd=730000.0,
        annual_om_usd=23000.0,
        annual_energy_usd=9500.0,
        salvage_value_usd=18000.0,
        life_years=15,
        discount_rate_ea=0.12,
    ),
)

res = run_scenario(active_cfg)
gas = res["gas"]
cyc_sum = res["cyclone"]["summary"]
esp_sum = res["esp"]["summary"]
mb = res["mass_balance"]

# Mostrar resultados de propiedades del gas, dimensiones y balance de remanente
st.subheader("3.1 Resultados del Dimensionamiento y Balance de Masa Remanente")

r_col1, r_col2, r_col3 = st.columns(3)

with r_col1:
    st.markdown("**Gas y Geometría Multiciclón (Etapa 1)**")
    st.dataframe(
        pd.DataFrame(
            {
                "Parámetro": [
                    "Densidad gas húmedo (ρ_g)",
                    "Viscosidad dinámica (μ_g)",
                    "N° unidades en paralelo (Nc)",
                    "Diámetro cuerpo (Dc)",
                    "Entrada (a × b)",
                    "Salida gas (De) / Altura (Hc)",
                    "Velocidad real entrada (Vi)",
                    "Diámetro de corte (d50)",
                    "Caída de presión (ΔP)",
                ],
                "Valor": [
                    f"{gas['rho_wet_kg_m3']:.4f} kg/m³",
                    f"{gas['viscosity_pa_s']:.3e} Pa·s",
                    f"{cyc_sum['n_units']} unidades",
                    f"{cyc_sum['diameter_m']:.3f} m",
                    f"{cyc_sum['inlet_height_m']:.3f} × {cyc_sum['inlet_width_m']:.3f} m",
                    f"{cyc_sum['outlet_duct_diameter_m']:.3f} m / {cyc_sum['total_height_m']:.2f} m",
                    f"{cyc_sum['inlet_velocity_m_s']:.2f} m/s",
                    f"{cyc_sum['d50_um']:.2f} μm",
                    f"{cyc_sum['delta_p_pa']:.1f} Pa",
                ],
            }
        ),
        hide_index=True,
        use_container_width=True,
    )

with r_col2:
    st.markdown("**Balance de Masa y Remanente entre Etapas**")
    st.dataframe(
        pd.DataFrame(
            {
                "Corriente": [
                    "1. Entrada Gas Crudo (Etapa 1)",
                    "2. Capturado en Multiciclón",
                    "3. Remanente Etapa 1 -> Entrada PES",
                    "4. Capturado en PES Seco",
                    "5. Emisión Remanente Final",
                ],
                "Flujo Másico (kg/h)": [
                    round(mb["mass_flow_in_kgh"], 3),
                    round(mb["mass_captured_stage1_kgh"], 3),
                    round(mb["mass_remainder_stage1_kgh"], 3),
                    round(mb["mass_captured_stage2_kgh"], 3),
                    round(mb["mass_emitted_final_kgh"], 3),
                ],
                "Conc. (mg/m³)": [
                    round(inlet_conc, 2),
                    "—",
                    round(res["remainder_entering_stage_2"]["inlet_conc_to_esp_mg_m3"], 2),
                    "—",
                    round(res["outlet_conc_mg_m3"], 2),
                ],
            }
        ),
        hide_index=True,
        use_container_width=True,
    )

with r_col3:
    st.markdown("**Dimensionamiento y Validación PES (Etapa 2)**")
    st.dataframe(
        pd.DataFrame(
            {
                "Parámetro PES": [
                    "Caudal volumétrico (Q)",
                    "Área colección requerida (Ar)",
                    "Número de placas (Np)",
                    "Dimensiones ajustadas (H × L)",
                    "Velocidad interna gas (Vg)",
                    "Potencia / Corriente corona",
                    "Voltaje aplicado (V)",
                    "Factor de carga dieléctrico (p)",
                ],
                "Valor": [
                    f"{esp_sum['flow_cfm']:,.1f} pie³/min",
                    f"{esp_sum['required_area_ft2']:,.1f} pie²",
                    f"{esp_sum['n_plates']} placas",
                    f"{esp_sum['height_ft']:.2f} × {esp_sum['length_ft']:.2f} pies",
                    f"{esp_sum['gas_velocity_fps']:.2f} pie/s ({esp_sum['velocity_check']})",
                    f"{esp_sum['corona_power_w']:.1f} W / {esp_sum['corona_current_a']*1000:.2f} mA",
                    f"{esp_sum['voltage_kv']:.2f} kV ({esp_sum['voltage_check']})",
                    f"{charge_p:.3f}",
                ],
            }
        ),
        hide_index=True,
        use_container_width=True,
    )

with st.expander("Ver tabla detallada por tamaño de partícula (Fracción inicial, Remanente hacia PES y Velocidad de migración W)"):
    cyc_tbl = res["cyclone"]["table"][["dp_um", "mass_pct", "eta_pct", "rem_norm_to_esp_pct"]].rename(
        columns={
            "dp_um": "Dp (μm)",
            "mass_pct": "% Masa Inicial",
            "eta_pct": "η Multiciclón (%)",
            "rem_norm_to_esp_pct": "% Masa Remanente -> PES",
        }
    )
    esp_tbl = res["esp"]["table"][["kc", "w_ms", "eta_pct"]].rename(
        columns={
            "kc": "Factor Kc",
            "w_ms": "Vel. Migración W (m/s)",
            "eta_pct": "η PES (%)",
        }
    )
    comb_tbl = res["combined_table"][["eta_comb_pct"]].rename(
        columns={"eta_comb_pct": "η Global 2 Etapas (%)"}
    )
    full_frac_df = pd.concat([cyc_tbl, esp_tbl, comb_tbl], axis=1)
    st.dataframe(
        full_frac_df.style.format(
            {
                "Dp (μm)": "{:.2f}",
                "% Masa Inicial": "{:.2f}",
                "η Multiciclón (%)": "{:.2f}",
                "% Masa Remanente -> PES": "{:.2f}",
                "Factor Kc": "{:.3f}",
                "Vel. Migración W (m/s)": "{:.5f}",
                "η PES (%)": "{:.2f}",
                "η Global 2 Etapas (%)": "{:.2f}",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )

st.divider()

# ==============================================================================
# PASO 4: PROCESO EN 2 ETAPAS (1 ETAPA vs 2 ETAPAS)
# ==============================================================================
st.header("Paso 4. Comparación del Proceso: 1 Etapa (Solo Ciclón) vs. 2 Etapas (Multiciclón + PES)")

with st.expander("Metodología y Ecuaciones — Paso 4 (Eficiencia Global en Serie y Cumplimiento)", expanded=True):
    st.markdown(
        r"""
        * **Proceso en 1 Etapa (Solo Multiciclón):** $C_{\text{salida, 1}} = C_{\text{in}}\,(1 - \eta_{T,\text{cic}})$.
        * **Proceso en 2 Etapas (Multiciclón + PES Seco en serie):**
          $$\eta_{\text{global}} = 1 - (1 - \eta_{T,\text{cic}})(1 - \eta_{T,\text{PES}}) \qquad ; \qquad C_{\text{salida, 2}} = C_{\text{in}}\,(1 - \eta_{\text{global}}) \le \text{Estándar}$$
        """
    )

s1 = res["stage_1_only_cyclone"]
s2 = res["stage_2_series_system"]
rem2 = res["remainder_entering_stage_2"]

st.info(
    f"**Diagrama del Proceso en 2 Etapas:**  \n"
    f"`Gas Crudo ({inlet_conc:.1f} mg/m³)` ➔ **[ETAPA 1: Multiciclón | η = {s1['efficiency_pct']:.2f}%]** ➔ "
    f"`Gas Remanente ({rem2['inlet_conc_to_esp_mg_m3']:.2f} mg/m³)` ➔ **[ETAPA 2: PES Seco | η = {s2['esp_efficiency_on_remainder_pct']:.2f}%]** ➔ "
    f"`Salida Final ({s2['final_outlet_conc_mg_m3']:.2f} mg/m³)`"
)
# ==============================================================================
# ANIMACIÓN INDUSTRIAL EN TIEMPO REAL (VISTA EXTERNA E INTERNA DEL PROCESO)
# ==============================================================================
st.subheader("Simulación Visual del Proceso Industrial en Tiempo Real")
vista_sim = st.radio(
    "Selecciona qué configuración deseas ver funcionando en la planta:",
    options=[
        "Proceso Completo en 2 Etapas (Multiciclón + PES Seco)",
        "Proceso en 1 Etapa (Solo Multiciclón — PES Apagado)",
    ],
    horizontal=True,
)
pes_activo_sim = "2 Etapas" in vista_sim
conc_chimenea_sim = s2["final_outlet_conc_mg_m3"] if pes_activo_sim else s1["outlet_conc_mg_m3"]
cumple_sim = conc_chimenea_sim <= standard_limit

html_animacion = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  body { margin: 0; padding: 0; background: transparent; font-family: 'Segoe UI', sans-serif; }
  .card {
    background: linear-gradient(180deg, #0f172a 0%, #1e293b 100%);
    border: 1px solid #334155;
    border-radius: 12px;
    padding: 12px;
    color: #f8fafc;
  }
  .legend {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    gap: 10px; margin-bottom: 8px; font-size: 13px; padding: 0 6px;
  }
  .badge {
    padding: 4px 10px; border-radius: 999px; font-weight: 600; font-size: 12px;
  }
  .ok { background: rgba(16, 185, 129, 0.2); color: #34d399; border: 1px solid #10b981; }
  .bad { background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid #ef4444; }
  .dots { display: flex; gap: 14px; align-items: center; color: #cbd5e1; }
  .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 5px; }
  canvas { width: 100%; height: auto; display: block; border-radius: 8px; background: #0b1120; }
</style>
</head>
<body>
<div class="card">
  <div class="legend">
    <div class="dots">
      <span><i class="dot" style="background:#f59e0b; width:12px; height:12px;"></i>Polvo grueso (atrapado en ciclón)</span>
      <span><i class="dot" style="background:#38bdf8;"></i>Polvo fino remanente (pasa al PES)</span>
      <span><i class="dot" style="background:#a7f3d0;"></i>Aire limpio tratado</span>
    </div>
    <div class="badge __BADGE_CLASS__">
      Chimenea: __CONC_OUT__ mg/m³ (Límite: __LIMIT__ mg/m³) — __STATUS_TEXT__
    </div>
  </div>
  <canvas id="plantCanvas" width="1120" height="360"></canvas>
</div>

<script>
const canvas = document.getElementById("plantCanvas");
const ctx = canvas.getContext("2d");

const INLET_CONC = __INLET_CONC__;
const ETA_CIC = __ETA_CIC__ / 100.0;
const ETA_PES = __ETA_PES__ / 100.0;
const REM_CONC = __REM_CONC__;
const OUT_CONC = __CONC_OUT__;
const VEL_IN = __VEL_IN__;
const N_UNITS = __N_UNITS__;
const PES_ON = __PES_ON__;
const COMPLIES = __COMPLIES__;

const particles = [];
const sparks = [];
const smokePlume = [];
let frame = 0;

// Cantidad de partículas proporcional a la concentración de entrada
const targetCount = Math.min(180, Math.max(45, Math.round(INLET_CONC / 7)));
const speedFactor = Math.max(0.7, Math.min(2.2, VEL_IN / 18.0));

function spawnParticle() {
  const caughtInCyclone = Math.random() < ETA_CIC;
  const caughtInESP = !caughtInCyclone && PES_ON && (Math.random() < ETA_PES);
  particles.push({
    stage: "inlet_duct",
    x: 135,
    y: 125 + (Math.random() - 0.5) * 18,
    vx: (2.2 + Math.random() * 0.8) * speedFactor,
    vy: (Math.random() - 0.5) * 0.4,
    angle: Math.random() * Math.PI * 2,
    swirlY: 115,
    caughtInCyclone,
    caughtInESP,
    radius: caughtInCyclone ? (3.5 + Math.random() * 2.0) : (2.0 + Math.random() * 1.2),
    targetPlateX: 685 + Math.floor(Math.random() * 4) * 48,
    alpha: 0.95
  });
}

function drawEquipment() {
  // Cielo y suelo industrial
  ctx.fillStyle = "#0b1120";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#1e293b";
  ctx.fillRect(0, 318, canvas.width, 42);

  // 1. CALDERA / HORNO INDUSTRIAL
  ctx.fillStyle = "#334155";
  ctx.strokeStyle = "#64748b";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.roundRect(22, 95, 115, 223, 8);
  ctx.fill(); ctx.stroke();

  // Fuego interno de caldera
  const glow = 0.65 + 0.25 * Math.sin(frame * 0.12);
  ctx.fillStyle = `rgba(249, 115, 22, ${glow})`;
  ctx.beginPath();
  ctx.roundRect(42, 225, 75, 65, 6);
  ctx.fill();

  ctx.fillStyle = "#f8fafc";
  ctx.font = "bold 13px Segoe UI";
  ctx.textAlign = "center";
  ctx.fillText("1. HORNO / CALDERA", 80, 122);
  ctx.font = "11px Segoe UI";
  ctx.fillStyle = "#cbd5e1";
  ctx.fillText("Gas sucio:", 80, 145);
  ctx.fillStyle = "#fbbf24";
  ctx.font = "bold 12px Segoe UI";
  ctx.fillText(`${INLET_CONC.toFixed(0)} mg/m³`, 80, 162);

  // Ducto entrada -> Multiciclón
  ctx.fillStyle = "#1e293b";
  ctx.fillRect(137, 112, 148, 26);
  ctx.strokeRect(137, 112, 148, 26);
  ctx.fillStyle = "#94a3b8";
  ctx.font = "11px Segoe UI";
  ctx.fillText(`Vi = ${VEL_IN.toFixed(1)} m/s`, 210, 104);

  // 2. ETAPA 1: MULTICICLÓN (Corte transparente)
  ctx.fillStyle = "rgba(30, 41, 59, 0.92)";
  ctx.strokeStyle = "#38bdf8";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(285, 95);
  ctx.lineTo(415, 95);
  ctx.lineTo(415, 185);
  ctx.lineTo(368, 262);
  ctx.lineTo(332, 262);
  ctx.lineTo(285, 185);
  ctx.closePath();
  ctx.fill(); ctx.stroke();

  // Tubo central de salida de gas (Vortex Finder)
  ctx.fillStyle = "#0f172a";
  ctx.fillRect(334, 72, 32, 72);
  ctx.strokeStyle = "#94a3b8";
  ctx.strokeRect(334, 72, 32, 72);

  // Tolva 1 (Polvo grueso capturado)
  ctx.fillStyle = "#1e293b";
  ctx.fillRect(315, 262, 70, 56);
  ctx.strokeRect(315, 262, 70, 56);
  // Montaña de polvo grueso
  ctx.fillStyle = "#d97706";
  ctx.beginPath();
  ctx.moveTo(318, 316);
  ctx.quadraticCurveTo(350, 275, 382, 316);
  ctx.fill();
  ctx.fillStyle = "#fef3c7";
  ctx.font = "bold 10px Segoe UI";
  ctx.fillText("Polvo Grueso", 350, 310);

  ctx.fillStyle = "#f8fafc";
  ctx.font = "bold 13px Segoe UI";
  ctx.fillText("2. MULTICICLÓN", 350, 42);
  ctx.font = "11px Segoe UI";
  ctx.fillStyle = "#38bdf8";
  ctx.fillText(`${N_UNITS} ciclones | η = ${(ETA_CIC*100).toFixed(1)}%`, 350, 58);

  // Ducto de Remanente (Etapa 1 -> Etapa 2)
  ctx.fillStyle = "#1e293b";
  ctx.strokeStyle = "#64748b";
  ctx.beginPath();
  ctx.moveTo(334, 72);
  ctx.lineTo(366, 72);
  ctx.lineTo(366, 98);
  ctx.lineTo(630, 98);
  ctx.lineTo(630, 124);
  ctx.lineTo(334, 124);
  ctx.closePath();
  ctx.fill(); ctx.stroke();

  ctx.fillStyle = "#e2e8f0";
  ctx.font = "bold 11px Segoe UI";
  ctx.fillText("Gas Remanente (Entrada PES)", 500, 88);
  ctx.fillStyle = "#38bdf8";
  ctx.fillText(`${REM_CONC.toFixed(1)} mg/m³`, 500, 140);

  // 3. ETAPA 2: PRECIPITADOR ELECTROSTÁTICO (PES SECO)
  ctx.fillStyle = PES_ON ? "rgba(30, 41, 59, 0.95)" : "rgba(30, 41, 59, 0.4)";
  ctx.strokeStyle = PES_ON ? "#818cf8" : "#475569";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.roundRect(630, 85, 250, 175, 8);
  ctx.fill(); ctx.stroke();

  // Placas colectoras verticales y campo eléctrico
  for (let i = 0; i < 4; i++) {
    const px = 685 + i * 48;
    ctx.fillStyle = PES_ON ? "#94a3b8" : "#475569";
    ctx.fillRect(px - 2, 102, 4, 142);
    if (PES_ON) {
      const pulse = 0.12 + 0.10 * Math.sin(frame * 0.15 + i);
      ctx.fillStyle = `rgba(99, 102, 241, ${pulse})`;
      ctx.fillRect(px - 18, 105, 36, 136);
    }
  }

  // Tolva 2 (Polvo fino capturado en PES)
  ctx.fillStyle = "#1e293b";
  ctx.strokeStyle = "#64748b";
  ctx.beginPath();
  ctx.moveTo(645, 260);
  ctx.lineTo(865, 260);
  ctx.lineTo(820, 318);
  ctx.lineTo(690, 318);
  ctx.closePath();
  ctx.fill(); ctx.stroke();

  if (PES_ON) {
    ctx.fillStyle = "#0284c7";
    ctx.beginPath();
    ctx.moveTo(695, 316);
    ctx.quadraticCurveTo(755, 282, 815, 316);
    ctx.fill();
    ctx.fillStyle = "#e0f2fe";
    ctx.font = "bold 10px Segoe UI";
    ctx.fillText("Polvo Fino Capturado", 755, 311);
  }

  ctx.fillStyle = "#f8fafc";
  ctx.font = "bold 13px Segoe UI";
  ctx.fillText("3. PRECIPITADOR ELECTROSTÁTICO", 755, 52);
  ctx.font = "11px Segoe UI";
  ctx.fillStyle = PES_ON ? "#a5b4fc" : "#f87171";
  ctx.fillText(PES_ON ? `ENCENDIDO | η = ${(ETA_PES*100).toFixed(1)}%` : "APAGADO (Bypass 1 Etapa)", 755, 69);

  // Ducto PES -> Chimenea
  ctx.fillStyle = "#1e293b";
  ctx.strokeStyle = "#64748b";
  ctx.fillRect(880, 145, 95, 26);
  ctx.strokeRect(880, 145, 95, 26);

  // 4. CHIMENEA FINAL
  ctx.fillStyle = "#475569";
  ctx.strokeStyle = "#94a3b8";
  ctx.beginPath();
  ctx.moveTo(975, 318);
  ctx.lineTo(985, 65);
  ctx.lineTo(1025, 65);
  ctx.lineTo(1035, 318);
  ctx.closePath();
  ctx.fill(); ctx.stroke();

  ctx.fillStyle = "#f8fafc";
  ctx.font = "bold 12px Segoe UI";
  ctx.fillText("4. CHIMENEA", 1005, 336);
}

function updateAndDrawParticles() {
  while (particles.length < targetCount) spawnParticle();

  for (let i = particles.length - 1; i >= 0; i--) {
    const p = particles[i];

    if (p.stage === "inlet_duct") {
      p.x += p.vx;
      p.y += p.vy;
      if (p.y < 116) p.y = 116;
      if (p.y > 134) p.y = 134;
      if (p.x >= 292) {
        p.stage = "cyclone_swirl";
        p.angle = 0;
        p.swirlY = 115;
      }
    } else if (p.stage === "cyclone_swirl") {
      p.angle += 0.22 * speedFactor;
      if (p.caughtInCyclone) {
        // Espiral descendente hacia las paredes y la tolva 1
        p.swirlY += 1.6 * speedFactor;
        const coneFactor = Math.max(0.35, 1 - (p.swirlY - 110) / 190);
        p.x = 350 + Math.cos(p.angle) * (54 * coneFactor);
        p.y = p.swirlY + Math.sin(p.angle) * 6;
        if (p.swirlY >= 268) {
          particles.splice(i, 1);
          continue;
        }
      } else {
        // Partícula fina sube por el vórtice central hacia el ducto de remanente
        p.swirlY -= 1.1 * speedFactor;
        p.x = 350 + Math.cos(p.angle) * 11;
        p.y = p.swirlY;
        if (p.swirlY <= 111) {
          p.stage = "rem_duct";
          p.x = 355;
          p.y = 111 + (Math.random() - 0.5) * 14;
        }
      }
    } else if (p.stage === "rem_duct") {
      p.x += 2.6 * speedFactor;
      if (p.x >= 635) {
        p.stage = "esp_chamber";
        p.y = 115 + Math.random() * 115;
      }
    } else if (p.stage === "esp_chamber") {
      if (p.caughtInESP) {
        // Atraída hacia placa colectora
        const dx = p.targetPlateX - p.x;
        if (Math.abs(dx) > 4) {
          p.x += Math.sign(dx) * 2.2 * speedFactor;
          p.y += (Math.random() - 0.4) * 1.2;
        } else {
          // Cae por la placa hacia la tolva 2
          p.y += 2.5 * speedFactor;
          if (Math.random() < 0.08) {
            sparks.push({ x: p.x, y: p.y, life: 8 });
          }
          if (p.y >= 268) {
            particles.splice(i, 1);
            continue;
          }
        }
      } else {
        // Cruza el PES (porque escapó o porque el PES está apagado)
        p.x += 2.6 * speedFactor;
        p.y += (158 - p.y) * 0.03;
        if (p.x >= 880) {
          p.stage = "outlet_duct";
        }
      }
    } else if (p.stage === "outlet_duct") {
      p.x += 2.6 * speedFactor;
      if (p.x >= 1005) {
        p.stage = "chimney";
        p.x = 1005 + (Math.random() - 0.5) * 16;
      }
    } else if (p.stage === "chimney") {
      p.y -= 3.2 * speedFactor;
      if (p.y <= 62) {
        smokePlume.push({
          x: p.x,
          y: 60,
          r: COMPLIES ? 7 : 10,
          alpha: COMPLIES ? 0.35 : 0.75
        });
        particles.splice(i, 1);
        continue;
      }
    }

    // Color de la partícula según etapa
    if (p.caughtInCyclone) {
      ctx.fillStyle = "#f59e0b";
    } else if (p.stage === "chimney" && COMPLIES) {
      ctx.fillStyle = "#a7f3d0";
    } else {
      ctx.fillStyle = "#38bdf8";
    }
    ctx.beginPath();
    ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
    ctx.fill();
  }

  // Chispas electrostáticas en placas PES
  for (let i = sparks.length - 1; i >= 0; i--) {
    const s = sparks[i];
    ctx.strokeStyle = `rgba(165, 180, 252, ${s.life / 8})`;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(s.x - 5, s.y);
    ctx.lineTo(s.x + 5, s.y - 3);
    ctx.stroke();
    s.life--;
    if (s.life <= 0) sparks.splice(i, 1);
  }

  // Pluma saliendo de la chimenea hacia el viento
  if (frame % 4 === 0) {
    smokePlume.push({
      x: 1005 + (Math.random() - 0.5) * 14,
      y: 60,
      r: COMPLIES ? 8 : 12,
      alpha: COMPLIES ? 0.28 : 0.65
    });
  }
  for (let i = smokePlume.length - 1; i >= 0; i--) {
    const sm = smokePlume[i];
    sm.x += 1.4;
    sm.y -= 0.7;
    sm.r += 0.35;
    sm.alpha -= 0.012;
    if (sm.alpha <= 0) {
      smokePlume.splice(i, 1);
      continue;
    }
    ctx.fillStyle = COMPLIES
      ? `rgba(209, 250, 229, ${sm.alpha})`
      : `rgba(148, 163, 184, ${sm.alpha})`;
    ctx.beginPath();
    ctx.arc(sm.x, sm.y, sm.r, 0, Math.PI * 2);
    ctx.fill();
  }
}

function loop() {
  frame++;
  drawEquipment();
  updateAndDrawParticles();
  requestAnimationFrame(loop);
}
loop();
</script>
</body>
</html>
"""

html_animacion = (
    html_animacion
    .replace("__INLET_CONC__", f"{inlet_conc:.2f}")
    .replace("__ETA_CIC__", f"{s1['efficiency_pct']:.2f}")
    .replace("__ETA_PES__", f"{s2['esp_efficiency_on_remainder_pct']:.2f}")
    .replace("__REM_CONC__", f"{rem2['inlet_conc_to_esp_mg_m3']:.2f}")
    .replace("__CONC_OUT__", f"{conc_chimenea_sim:.2f}")
    .replace("__LIMIT__", f"{standard_limit:.0f}")
    .replace("__VEL_IN__", f"{cyc_sum['inlet_velocity_m_s']:.2f}")
    .replace("__N_UNITS__", f"{cyc_sum['n_units']}")
    .replace("__PES_ON__", "true" if pes_activo_sim else "false")
    .replace("__COMPLIES__", "true" if cumple_sim else "false")
    .replace("__BADGE_CLASS__", "ok" if cumple_sim else "bad")
    .replace("__STATUS_TEXT__", "CUMPLE NORMA" if cumple_sim else "EXCEDE NORMA")
)

components.html(html_animacion, height=430)

c_stage1, c_stage2 = st.columns(2)

with c_stage1:
    st.subheader("Alternativa A: Proceso en 1 Etapa (Solo Multiciclón)")
    st.metric("Eficiencia Total (1 Etapa)", f"{s1['efficiency_pct']:.2f} %")
    st.metric("Concentración de Salida", f"{s1['outlet_conc_mg_m3']:.2f} mg/m³")
    st.metric("Caída de Presión", f"{s1['delta_p_pa']:.1f} Pa")
    if s1["complies_standard"]:
        st.success(f"CUMPLE el estándar de {standard_limit:.0f} mg/m³")
    else:
        st.error(
            f"NO CUMPLE el estándar de {standard_limit:.0f} mg/m³ "
            f"(Excede por {s1['outlet_conc_mg_m3'] - standard_limit:.2f} mg/m³)"
        )

with c_stage2:
    st.subheader("Alternativa B: Proceso en 2 Etapas (Multiciclón + PES Seco)")
    st.metric("Eficiencia Global (2 Etapas)", f"{s2['global_efficiency_pct']:.2f} %")
    st.metric("Concentración Final de Salida", f"{s2['final_outlet_conc_mg_m3']:.2f} mg/m³")
    st.metric("Caída de Presión Total (Cic + PES)", f"{s1['delta_p_pa'] + 249.1:.1f} Pa")
    if s2["complies_standard"]:
        st.success(f"CUMPLE el estándar de {standard_limit:.0f} mg/m³")
    else:
        st.error(f"NO CUMPLE el estándar de {standard_limit:.0f} mg/m³")

# Tabla comparativa técnico-económica de ambas configuraciones
comp_df = compare_scenarios(default_scenarios(active_cfg))
st.dataframe(comp_df, use_container_width=True, hide_index=True)

# Gráfico de eficiencia fraccional por etapa y global
fig_frac = go.Figure()
fig_frac.add_trace(
    go.Scatter(
        x=res["cyclone"]["table"]["dp_um"],
        y=res["cyclone"]["table"]["eta_pct"],
        mode="lines+markers",
        name="Etapa 1: Multiciclón (%)",
    )
)
fig_frac.add_trace(
    go.Scatter(
        x=res["esp"]["table"]["dp_um"],
        y=res["esp"]["table"]["eta_pct"],
        mode="lines+markers",
        name="Etapa 2: PES Seco (%)",
    )
)
fig_frac.add_trace(
    go.Scatter(
        x=res["combined_table"]["dp_um"],
        y=res["combined_table"]["eta_comb_pct"],
        mode="lines+markers",
        name="Sistema Global 2 Etapas (%)",
    )
)
fig_frac.update_xaxes(type="log", title="Diámetro de partícula Dp (μm)")
fig_frac.update_yaxes(title="Eficiencia fraccional (%)", range=[0, 105])
fig_frac.update_layout(title="Curva de Eficiencia Fraccional por Etapa y Global", height=400)
st.plotly_chart(fig_frac, use_container_width=True)

st.divider()

# ==============================================================================
# PASO 5: ESCENARIOS OPERACIONALES EDITABLES (VELOCIDAD Y TEMPERATURA)
# ==============================================================================
st.header("Paso 5. Evaluación de Escenarios Operacionales Editables")

with st.expander("Metodología y Ecuaciones — Paso 5 (Sensibilidad a Velocidad de Entrada y Temperatura)", expanded=True):
    st.markdown(
        r"""
        1. **Variación de velocidad de entrada ($V_i$):** Al aumentar $V_i$ disminuye $d_{50}$ (mejora $\eta_{\text{cic}}$), pero la caída de presión crece cuadráticamente ($\Delta P \propto V_i^2$). Por encima de $25\text{--}27\text{ m/s}$ existe riesgo práctico de re-arrastre (*saltation*) y erosión por ceniza de carbón.
        2. **Variación de temperatura ($T$):** Al incrementar $T$ aumenta la viscosidad del gas ($\mu_g$), reduciendo tanto la eficiencia del ciclón ($d_{50} \propto \sqrt{\mu_g}$) como la velocidad de migración en el PES ($W \propto 1/\mu_g$). A $1.000^\circ\text{C}$ se requiere enfriamiento previo por límites metalúrgicos ($>450^\circ\text{C}$) y ruptura dieléctrica del gas.
        """
    )

esc_col1, esc_col2 = st.columns(2)

with esc_col1:
    st.subheader("5.1 Escenarios Editables de Velocidad (m/s)")
    edited_vel_df = st.data_editor(
        DEFAULT_VEL_DF,
        num_rows="dynamic",
        use_container_width=True,
        key="vel_editor",
    )
    vel_list = [float(v) for v in edited_vel_df["Velocidad (m/s)"].dropna() if float(v) > 0]
    df_vel_res = run_velocity_scenarios(active_cfg, vel_list)
    st.dataframe(df_vel_res, use_container_width=True, hide_index=True)

    if not df_vel_res.empty:
        fig_v = go.Figure()
        fig_v.add_trace(
            go.Scatter(
                x=df_vel_res["Velocidad Objetivo (m/s)"],
                y=df_vel_res["Eficiencia 1 Etapa (%)"],
                mode="lines+markers",
                name="η 1 Etapa (%)",
                yaxis="y1",
            )
        )
        fig_v.add_trace(
            go.Scatter(
                x=df_vel_res["Velocidad Objetivo (m/s)"],
                y=df_vel_res["Eficiencia Global 2 Etapas (%)"],
                mode="lines+markers",
                name="η 2 Etapas (%)",
                yaxis="y1",
            )
        )
        fig_v.add_trace(
            go.Scatter(
                x=df_vel_res["Velocidad Objetivo (m/s)"],
                y=df_vel_res["ΔP Ciclón (Pa)"],
                mode="lines+markers",
                name="ΔP Ciclón (Pa)",
                yaxis="y2",
                line=dict(dash="dash"),
            )
        )
        fig_v.update_layout(
            title="Sensibilidad a la Velocidad: Eficiencia y Caída de Presión",
            xaxis=dict(title="Velocidad de Entrada (m/s)"),
            yaxis=dict(title="Eficiencia (%)", range=[0, 105]),
            yaxis2=dict(title="Caída de Presión (Pa)", overlaying="y", side="right"),
            height=380,
        )
        st.plotly_chart(fig_v, use_container_width=True)

with esc_col2:
    st.subheader("5.2 Escenarios Editables de Temperatura (°C)")
    expand_flow_T = st.checkbox(
        "Considerar expansión térmica del caudal Q(T) a flujo másico constante",
        value=False,
    )
    edited_temp_df = st.data_editor(
        DEFAULT_TEMP_DF,
        num_rows="dynamic",
        use_container_width=True,
        key="temp_editor",
    )
    temp_list = [float(t) for t in edited_temp_df["Temperatura (°C)"].dropna()]
    df_temp_res = run_temperature_scenarios(active_cfg, temp_list, expand_flow_with_temp=expand_flow_T)
    st.dataframe(df_temp_res, use_container_width=True, hide_index=True)

    if not df_temp_res.empty:
        fig_t = go.Figure()
        fig_t.add_trace(
            go.Scatter(
                x=df_temp_res["Temperatura (°C)"],
                y=df_temp_res["Salida Final (mg/m³)"],
                mode="lines+markers",
                name="Conc. Salida 2 Etapas (mg/m³)",
            )
        )
        fig_t.add_hline(
            y=standard_limit,
            line_dash="dot",
            line_color="red",
            annotation_text=f"Estándar ({standard_limit:.0f} mg/m³)",
        )
        fig_t.update_layout(
            title="Sensibilidad a la Temperatura: Concentración de Salida",
            xaxis_title="Temperatura (°C)",
            yaxis_title="Concentración de Salida (mg/m³)",
            height=380,
        )
        st.plotly_chart(fig_t, use_container_width=True)

st.divider()

# ==============================================================================
# PASO 6: CONCLUSIONES DE INGENIERÍA Y EXPORTACIÓN A EXCEL
# ==============================================================================
st.header("Paso 6. Análisis Técnico, Limitaciones y Exportación a Excel")

st.markdown(
    """
    * **Selección de configuración:** El **sistema en 2 etapas (Multiciclón Stairmand HE + PES Seco)** es la configuración recomendada. Dado que el $62\\%$ de la masa del polvo de carbón bituminoso tiene diámetros $\\le 3\\ \\mu\\text{m}$ y baja densidad ($900\\ \\text{kg/m}^3$), el multiciclón por sí solo (1 etapa) no alcanza a cumplir el estándar de $300\\ \\text{mg/m}^3$, pero retiene la fracción gruesa y reduce la carga de entrada al PES.
    * **Condición recomendada de operación:** Velocidad de entrada al multiciclón entre **$18\\text{ y }21\\ \\text{m/s}$** (equilibrio entre eficiencia de corte y caída de presión sin *saltation*) y temperatura de operación por debajo de **$300\\text{--}400^\\circ\\text{C}$** (requiriendo intercambiador de calor o dilución si los gases salen a $1.000^\\circ\\text{C}$).
    """
)

excel_bytes = build_excel_report_bytes(
    comparison_df=comp_df,
    scenario_result=res,
    extra_tables={
        "Escenarios_Velocidad": df_vel_res,
        "Escenarios_Temperatura": df_temp_res,
    },
)
st.download_button(
    label="Descargar Reporte Completo en Excel (.xlsx)",
    data=excel_bytes,
    file_name="Parcial2_Grupo4_CalidadDelAire_UNAL_Palmira.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)