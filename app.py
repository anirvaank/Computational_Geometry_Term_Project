import streamlit as st
import folium
import numpy as np
import pandas as pd
from scipy.spatial import Voronoi, KDTree
from shapely.geometry import Polygon
from streamlit_folium import st_folium
from geopy.distance import geodesic

st.set_page_config(layout="wide", page_title="India Health Voronoi Locator")
st.title("Voronoi-based Health Facility Locator")


@st.cache_data
def load_facilities():
    df = pd.read_csv("geocode_health_centre.csv")

    df["Latitude"] = pd.to_numeric(df["Latitude"], errors="coerce")
    df["Longitude"] = pd.to_numeric(df["Longitude"], errors="coerce")
    df = df[df["Latitude"].between(-90, 90) & df["Longitude"].between(-180, 180)]

    df["name"] = (
        df["Facility Name"].astype(str)
        + " ("
        + df["Facility Type"].astype(str)
        + ", "
        + df["District Name"].astype(str)
        + ")"
    )

    coords = df[["Longitude", "Latitude"]].to_numpy()
    names = df["name"].tolist()
    return df, coords, names


df_fac, all_coords, all_names = load_facilities()
tree = KDTree(all_coords)

# ----------------------------
# 2. Sample 1000 points for Voronoi
# ----------------------------

n_total = len(all_coords)
sample_size = min(1000, n_total)
rng = np.random.default_rng(42)
sample_idx = rng.choice(n_total, size=sample_size, replace=False)

coords_sample = all_coords[sample_idx]
names_sample = [all_names[i] for i in sample_idx]

# ----------------------------
# 3. Compute Voronoi on sampled points
# ----------------------------

vor = Voronoi(coords_sample)


def voronoi_polygons(vor_obj):
    polys = []
    for i, region_index in enumerate(vor_obj.point_region):
        vert_idx = vor_obj.regions[region_index]
        if -1 in vert_idx or len(vert_idx) == 0:
            continue
        poly_coords = vor_obj.vertices[vert_idx]
        polys.append((i, Polygon(poly_coords)))
    return polys


vor_polys = voronoi_polygons(vor)


def nearest_facility(qx, qy):
    # qx, qy = lon, lat of click
    dists = [geodesic((qy, qx), (y, x)).km for (x, y) in coords_sample]
    idx = int(np.argmin(dists))
    return idx, dists[idx]


show_voronoi = st.sidebar.checkbox("Show Voronoi polygons", value=True)
st.sidebar.write(f"Total facilities: {n_total}")
st.sidebar.write(f"Sampled for Voronoi: {sample_size}")

opt_mode = st.sidebar.selectbox(
    "Planning tool",
    ["Off", "Add candidate facility here"],
    index=0,
)

col1, col2 = st.columns(2)
click = None

with col1:
    st.subheader("Base Map (Click anywhere)")

    m = folium.Map(location=[20.5937, 78.9629], zoom_start=5, tiles="cartodbpositron")

    # Plot sampled facility points only (no polygons here)
    for (x, y), name in zip(coords_sample, names_sample):
        folium.CircleMarker(
            [y, x],
            radius=3,
            tooltip=name,
            color="red",
            fill=True,
            fill_opacity=0.9,
        ).add_to(m)

    st.markdown("Click anywhere to see the nearest facility (among sampled 1000).")

    map_data = st_folium(m, width=700, height=700, key="base_map")

    if map_data and "last_clicked" in map_data and map_data["last_clicked"]:
        click = map_data["last_clicked"]

    st.write("DEBUG click:", click)

with col2:
    st.subheader("Nearest Facility Result")

    if click:
        qx = float(click["lng"])
        qy = float(click["lat"])

        idx, d_km = nearest_facility(qx, qy)
        nearest_name = names_sample[idx]
        nx, ny = coords_sample[idx]
        row = df_fac.iloc[sample_idx[idx]]

        st.success(
            f"Nearest facility: {nearest_name}\n\n"
            f"- Distance ≈ {d_km:.1f} km\n"
            f"- Facility Type: {row['Facility Type']}\n"
            f"- State: {row['State Name']}\n"
            f"- District: {row['District Name']}"
        )

        # Second map: Voronoi + facilities + clicked point
        m2 = folium.Map(location=[qy, qx], zoom_start=7, tiles="cartodbpositron")

        if show_voronoi:
            colors = ["#%06x" % np.random.randint(0, 0xFFFFFF) for _ in vor_polys]
            for (i, poly), color in zip(vor_polys, colors):
                lonlat = np.array(poly.exterior.coords)
                folium.Polygon(
                    locations=[[lat, lon] for lon, lat in lonlat],
                    color="black",
                    weight=1,
                    fill=True,
                    fill_color=color,
                    fill_opacity=0.2,
                    tooltip=names_sample[i],
                ).add_to(m2)

        for (x, y), name in zip(coords_sample, names_sample):
            color = "green" if (name == nearest_name and x == nx and y == ny) else "red"
            folium.CircleMarker(
                [y, x],
                radius=3,
                tooltip=name,
                color=color,
                fill=True,
                fill_opacity=0.9,
            ).add_to(m2)

        folium.Marker(
            [qy, qx], tooltip="Clicked location", icon=folium.Icon(color="blue")
        ).add_to(m2)
        folium.PolyLine([[qy, qx], [ny, nx]], color="green", weight=3).add_to(m2)

        st_folium(m2, width=500, height=500)

        # --- Dynamic facility optimization (candidate at clicked point) ---

        if opt_mode == "Add candidate facility here":
            st.markdown("### If you built a new facility at this point")

            # Treat clicked point as a candidate facility
            cand_coord = np.array([qx, qy])

            # Distance from click to existing nearest facility
            base_dist = d_km

            # Distance from click to candidate (zero by definition)
            cand_dist = 0.0

            # Simple message
            st.write(
                f"- Current nearest facility: {nearest_name} at ≈ {base_dist:.1f} km."
            )

            # Optional: see how many sampled points are closer to candidate
            cand_dists = [geodesic((qy, qx), (y, x)).km for (x, y) in coords_sample]
            base_dists = [geodesic((y, x), (ny, nx)).km for (x, y) in coords_sample]
            improved = sum(1 for cd, bd in zip(cand_dists, base_dists) if cd < bd)
            st.write(
                f"- Among the {len(coords_sample)} sampled facilities, "
                f"{improved} locations would be closer to this new facility "
                f"than to {nearest_name}."
            )

            # Small visualization: show existing nearest + candidate
            m3 = folium.Map(location=[qy, qx], zoom_start=7, tiles="cartodbpositron")

            # Candidate facility at click
            folium.Marker(
                [qy, qx],
                tooltip="Candidate facility (new)",
                icon=folium.Icon(color="purple", icon="plus"),
            ).add_to(m3)

            # Existing nearest facility
            folium.Marker(
                [ny, nx],
                tooltip=f"Existing nearest: {nearest_name}",
                icon=folium.Icon(color="green"),
            ).add_to(m3)

            folium.PolyLine([[qy, qx], [ny, nx]], color="green", weight=3).add_to(m3)

            st_folium(m3, width=500, height=400)

    else:
        st.info("Click on the base map (left) to see the nearest facility.")
