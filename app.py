from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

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