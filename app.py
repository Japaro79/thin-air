"""Streamlit UI: sliders -> 3D preview -> G-code download.

Run with:  streamlit run app.py
"""

import plotly.graph_objects as go
import streamlit as st

from fcdesigner.printers import PRINTERS, printer_id
from fcdesigner.patterns import PatternParams, build_moves
from fcdesigner.toolpath import moves_to_gcode, preview_traces
from fcdesigner.vase import VaseParams

st.set_page_config(page_title="FullControl Designer", layout="wide")
st.title("FullControl Designer: vase / lampshade with non-planar Z")

with st.sidebar:
    st.header("Shape")
    kind = st.radio("Type", ["Vase (with base)", "Lampshade (open)"])
    height = st.slider("Height (mm)", 10.0, 200.0, 80.0)
    bottom_r = st.slider("Bottom radius (mm)", 10.0, 80.0, 30.0)
    top_r = st.slider("Top radius (mm)", 10.0, 80.0, 40.0)
    bulge = st.slider("Bulge (mm)", -20.0, 20.0, 8.0)
    star_tips = st.slider("Star tips", 0, 12, 0)
    star_len = st.slider("Star tip length (mm)", -10.0, 10.0, 3.0)
    twist = st.slider("Twist (degrees over the full height)", -360.0, 360.0, 0.0)

    st.header("Wall")
    WALLS = {"Wavy wall (solid)": "wave", "Pillars + straight bridges": "pillars",
             "Arches between pillars": "arches", "Diagonal lattice": "lattice"}
    wall = WALLS[st.radio("Wall type", list(WALLS))]
    z_amp, z_count, z_ramp = 0.0, 6, 5.0
    pat = PatternParams()
    if wall == "wave":
        z_amp = st.slider("Wave amplitude (mm)", 0.0, 10.0, 2.0)
        z_count = st.slider("Waves per turn", 0, 16, 6)
        z_ramp = st.slider("Ramp from the bed (mm)", 1.0, 30.0, 5.0,
                           help="The wave grows from zero over this height so the first layer stays flat.")
    else:
        pat.cells = st.slider("Openings around", 3, 24, 8)
        pat.bottom_ring = st.slider("Solid ring at the bottom (mm)", 0.5, 20.0, 3.0)
        pat.top_ring = st.slider("Solid ring at the top (mm)", 0.5, 20.0, 3.0)
        if wall in ("pillars", "arches"):
            pat.pillar_fraction = st.slider("Pillar width (% of each cell)", 10, 80, 30) / 100
            pat.window_height = st.slider("Window height (mm)", 2.0, 40.0, 10.0)
            pat.solid_band = st.slider("Solid band between windows (mm)", 0.5, 20.0, 4.0)
        if wall == "arches":
            pat.arch_height = st.slider("Arch height (mm)", 0.5, 15.0, 4.0,
                                        help="The band above each arch grows if needed: each layer "
                                             "may flatten the arch by at most half a layer height.")
        if wall == "lattice":
            pat.lattice_row_height = st.slider("Diamond half height (mm)", 2.0, 30.0, 8.0)
            pat.lattice_passes = st.slider("Passes per strand", 1, 8, 3,
                                           help="The first pass hangs in the air; the rest stack on it.")

    st.header("Printer")
    brands = list(PRINTERS)
    brand = st.selectbox("Brand", brands, index=brands.index("Creality"))
    model = st.selectbox("Model", list(PRINTERS[brand]))
    printer = printer_id(brand, model)
    layer_h = st.number_input("Layer height (mm)", 0.08, 0.6, 0.2, 0.02)
    ext_w = st.number_input("Extrusion width (mm)", 0.2, 1.2, 0.5, 0.05)
    nozzle = st.number_input("Nozzle temp (°C)", 150, 300, 210)
    bed = st.number_input("Bed temp (°C)", 0, 120, 60)
    speed = st.number_input("Print speed (mm/min)", 300, 10000, 1500, 100)
    bridge_speed = st.number_input("Bridge speed (mm/min)", 100, 5000, 600, 50,
                                   help="Speed for moves with nothing underneath.")
    fan = st.slider("Fan (%)", 0, 100, 100)

params = VaseParams(
    height=height, bottom_radius=bottom_r, top_radius=top_r, bulge=bulge,
    star_tips=star_tips, star_tip_length=star_len, twist_deg=twist,
    z_wave_amplitude=z_amp, z_wave_count=z_count, z_wave_ramp=z_ramp,
    base_layers=3 if kind.startswith("Vase") else 0,
    layer_height=layer_h, extrusion_width=ext_w,
)
moves = build_moves(wall, params, pat)

total_layers = moves[-1].layer + 1
every_n = st.slider("Preview: show 1 of every N layers", 1, 50, 1,
                    help="Only thins out the drawing; the G-code always has every layer.")
traces = preview_traces(moves, every_n_layers=every_n)
fig = go.Figure()
for name, color, label in (("print", "#1D9E75", "Supported"), ("bridge", "#D85A30", "Bridge (in the air)")):
    xs, ys, zs = traces[name]
    if xs:
        fig.add_trace(go.Scatter3d(x=xs, y=ys, z=zs, mode="lines", connectgaps=False, name=label,
                                   line=dict(color=color, width=3)))
fig.update_layout(scene=dict(aspectmode="data"), height=700, margin=dict(l=0, r=0, t=0, b=0),
                  legend=dict(x=0, y=1))
st.plotly_chart(fig, width="stretch")
n_bridge = sum(m.kind == "bridge" for m in moves)
st.caption(f"{len(moves):,} moves · {n_bridge:,} bridge moves · {total_layers} layers · "
           f"max Z {max(m.z for m in moves):.1f} mm · printer: {brand} {model}")

if st.button("Generate G-code"):
    with st.spinner("Generating G-code with FullControl..."):
        gcode = moves_to_gcode(moves, params, printer_name=printer, nozzle_temp=nozzle, bed_temp=bed,
                               print_speed=speed, bridge_speed=bridge_speed, fan_percent=fan)
    st.download_button("Download G-code", gcode, file_name=f"fc_{wall}.gcode", mime="text/plain")
