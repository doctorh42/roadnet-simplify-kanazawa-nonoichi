import os
import datetime
import osmnx as ox
import geopandas as gpd
import pandas as pd
from shapely.geometry import Polygon, MultiPolygon

# ========= パラメータ設定 =========
PLACE_NAME = "野々市市, 石川県, 日本"
BUFFER_METERS = 1000
CUSTOM_FILTER = '["highway"~"motorway|trunk|primary|secondary|tertiary"]'
SIMPLIFY = True
RETAIN_ALL = True
OUTDIR = "./nonoichi_text_dualbuffer_9.3_CA"
PROJECT_EPSG = 3857
# ================================

os.makedirs(OUTDIR, exist_ok=True)
ox.settings.use_cache = True
ox.settings.log_console = True
ox.settings.timeout = 180

def edges_uv_series(edges_gdf: gpd.GeoDataFrame):
    """MultiIndex と通常列の両方に対応し、安全に (u_series, v_series) を返す"""
    if isinstance(edges_gdf.index, pd.MultiIndex) and set(edges_gdf.index.names) >= {"u", "v"}:
        u = edges_gdf.index.get_level_values("u")
        v = edges_gdf.index.get_level_values("v")
    else:
        u = edges_gdf["u"]
        v = edges_gdf["v"]
    return u, v

# ---------- 1) 行政境界の取得 ----------
gdf_place = ox.geocode_to_gdf(PLACE_NAME)  # EPSG:4326
if gdf_place.empty:
    raise RuntimeError("地名から行政境界を取得できません。PLACE_NAME を確認してください。")

inner_poly_wgs = gdf_place.geometry.unary_union
if not isinstance(inner_poly_wgs, (MultiPolygon, Polygon)):
    raise RuntimeError("行政境界のジオメトリが異常です。")

# ---------- 2) 二重バッファ領域の作成 ----------
gdf_place_m = gdf_place.to_crs(PROJECT_EPSG)
inner_poly_m = gdf_place_m.geometry.unary_union              # C
outer_poly_m = inner_poly_m.buffer(BUFFER_METERS)            # C の外側に拡張

outer_poly_wgs = gpd.GeoSeries([outer_poly_m], crs=f"EPSG:{PROJECT_EPSG}").to_crs(4326).iloc[0]
inner_poly_wgs = gpd.GeoSeries([inner_poly_m], crs=f"EPSG:{PROJECT_EPSG}").to_crs(4326).iloc[0]

# ---------- 3) 外側バッファ領域で主要道路を取得 ----------
G_outer = ox.graph_from_polygon(
    outer_poly_wgs,
    network_type="drive",
    simplify=SIMPLIFY,
    retain_all=RETAIN_ALL,
    custom_filter=CUSTOM_FILTER,
)

outer_graphml = os.path.join(OUTDIR, f"nonoichi_{BUFFER_METERS}_mtpst_outer_raw.graphml")
ox.save_graphml(G_outer, filepath=outer_graphml)

nodes_outer, edges_outer = ox.graph_to_gdfs(G_outer, nodes=True, edges=True)
edges_outer = edges_outer.reset_index()  # 'u','v','key' 列を統一

# ---------- 4) C（内部）と A（外部）のノード集合 ----------
nodes_outer = nodes_outer.copy()
nodes_outer["in_C"] = nodes_outer.within(inner_poly_wgs).fillna(False)
inC_ids = set(nodes_outer[nodes_outer["in_C"]].index)

# A = outer - inner
zoneA_poly_wgs = gpd.GeoSeries([outer_poly_wgs], crs="EPSG:4326").difference(
    gpd.GeoSeries([inner_poly_wgs], crs="EPSG:4326")
).iloc[0]
nodes_outer["in_A"] = nodes_outer.within(zoneA_poly_wgs).fillna(False)
inA_ids = set(nodes_outer[nodes_outer["in_A"]].index)

# C–C の辺のみを保持
edges_inC = edges_outer[
    edges_outer["u"].isin(inC_ids) & edges_outer["v"].isin(inC_ids)
].copy()

# 内部サブグラフ（C）
G_C = G_outer.subgraph(inC_ids).copy()

# ---------- 5) 孤立ノードの削除（任意） ----------
nodes_C, edges_C = ox.graph_to_gdfs(G_C)
u_ser, v_ser = edges_uv_series(edges_C)
connected_ids = set(u_ser).union(set(v_ser))
isolated = nodes_C.index.difference(connected_ids)
if len(isolated) > 0:
    G_C.remove_nodes_from(list(isolated))
    nodes_C, edges_C = ox.graph_to_gdfs(G_C)

# ---------- 6) 基本出力（元のまま保持） ----------
inner_graphml = os.path.join(OUTDIR, f"nonoichi_{BUFFER_METERS}_mtpst_inner_sub.graphml")
ox.save_graphml(G_C, filepath=inner_graphml)

outer_gpkg = os.path.join(OUTDIR, f"nonoichi_{BUFFER_METERS}_mtpst_outer_raw.gpkg")
nodes_outer.to_file(outer_gpkg, layer="nodes_outer", driver="GPKG")
edges_outer.to_file(outer_gpkg, layer="edges_outer", driver="GPKG")

inner_gpkg = os.path.join(OUTDIR, f"nonoichi_{BUFFER_METERS}_mtpst_inner_sub.gpkg")
nodes_C.to_file(inner_gpkg, layer="nodes_inner", driver="GPKG")
edges_C.reset_index().to_file(inner_gpkg, layer="edges_inner", driver="GPKG")

# ---------- 7) 外部 A の出力 ----------
zoneA_gpkg = os.path.join(OUTDIR, f"nonoichi_{BUFFER_METERS}_mtpst_zoneA.gpkg")
gpd.GeoSeries([zoneA_poly_wgs], crs="EPSG:4326").to_file(
    zoneA_gpkg, layer="A_polygon", driver="GPKG"
)

# A に関連するすべての辺（端点が A に含まれる）
edges_A_all = edges_outer[
    edges_outer["u"].isin(inA_ids) | edges_outer["v"].isin(inA_ids)
].copy()
edges_A_all.to_file(zoneA_gpkg, layer="edges_A_all", driver="GPKG")

# **C–A 接続辺**（片方が C、もう片方が A）
edges_connectors_C_A = edges_outer[
    (edges_outer["u"].isin(inC_ids) & edges_outer["v"].isin(inA_ids)) |
    (edges_outer["v"].isin(inC_ids) & edges_outer["u"].isin(inA_ids))
].copy()
edges_connectors_C_A.to_file(zoneA_gpkg, layer="edges_connectors_C_A", driver="GPKG")

# **A–A の辺**（両端が A）
edges_A_only_A_A = edges_outer[
    edges_outer["u"].isin(inA_ids) & edges_outer["v"].isin(inA_ids)
].copy()
edges_A_only_A_A.to_file(zoneA_gpkg, layer="edges_A_only_A_A", driver="GPKG")

# ---------- 8) C 内部：無向化 + 重複辺削除（最短保持） + 次数 ----------
edges_Cu = edges_C.reset_index().copy()  # u,v,key,geometry,...
edges_Cu["u2"] = edges_Cu[["u", "v"]].min(axis=1)
edges_Cu["v2"] = edges_Cu[["u", "v"]].max(axis=1)

# length フィールドを確認
if ("length" not in edges_Cu.columns) or edges_Cu["length"].isna().any():
    edges_proj = edges_Cu.to_crs(PROJECT_EPSG)
    edges_Cu["length"] = edges_proj.geometry.length.values

idx_keep = edges_Cu.groupby(["u2", "v2"])["length"].idxmin()
edges_min = edges_Cu.loc[idx_keep, ["u2", "v2", "geometry", "length"]].copy()
edges_min = edges_min.rename(columns={"u2": "u", "v2": "v"})
edges_min["key"] = 0

# —— 8.1 使用されるノードのみ保持し、無向次数を計算 ——
edges_min_out_for_deg = edges_min[["u", "v"]]
used_nodes = pd.Index(edges_min_out_for_deg["u"]).union(pd.Index(edges_min_out_for_deg["v"]))
nodes_simple = nodes_C.loc[nodes_C.index.intersection(used_nodes)].copy()
deg_series = pd.concat([edges_min_out_for_deg["u"], edges_min_out_for_deg["v"]]).value_counts()
nodes_simple["degree_undirected"] = nodes_simple.index.map(deg_series).fillna(0).astype(int)

# —— 8.2 GPKG 出力 ——
inner_gpkg_simple = os.path.join(OUTDIR, f"nonoichi_{BUFFER_METERS}_mtpst_inner_simple_dedup.gpkg")
nodes_simple.to_file(inner_gpkg_simple, layer="nodes_inner_with_deg", driver="GPKG")
edges_min.reset_index(drop=True).to_file(inner_gpkg_simple, layer="edges_inner_simple", driver="GPKG")

# —— 8.3 グラフ構築 ——
node_id_dtype = nodes_simple.index.dtype
edges_min["u"] = edges_min["u"].astype(node_id_dtype, copy=False)
edges_min["v"] = edges_min["v"].astype(node_id_dtype, copy=False)

edges_min_mi = edges_min.set_index(["u", "v", "key"]).sort_index()

if "x" not in nodes_simple.columns or "y" not in nodes_simple.columns:
    nodes_simple = nodes_simple.copy()
    nodes_simple["x"] = nodes_simple.geometry.x
    nodes_simple["y"] = nodes_simple.geometry.y

G_simple = ox.graph_from_gdfs(nodes_simple, edges_min_mi)
inner_graphml_simple = os.path.join(OUTDIR, f"nonoichi_{BUFFER_METERS}_mtpst_inner_simple_dedup.graphml")
ox.save_graphml(G_simple, filepath=inner_graphml_simple)

# ---------- 9) ログ ----------
log_path = os.path.join(OUTDIR, f"process_log_mtpst_{BUFFER_METERS}.txt")
with open(log_path, "w", encoding="utf-8") as f:
    f.write("=== 野々市市 主要道路 二重バッファ領域（C と A）取得・切り出し ===\n")
    f.write(f"日時: {datetime.datetime.now().isoformat()}\n")
    f.write(f"行政区: {PLACE_NAME}\n")
    f.write(f"バッファ: {BUFFER_METERS} m (EPSG:{PROJECT_EPSG})\n")
    f.write(f"道路フィルタ: {CUSTOM_FILTER}\n")
    f.write(f"simplify: {SIMPLIFY}, retain_all: {RETAIN_ALL}\n")

    f.write("\n--- 統計（元データ） ---\n")
    f.write(f"外側バッファ グラフ ノード: {len(nodes_outer):>6}, エッジ: {len(edges_outer):>6}\n")
    f.write(f"内部サブグラフ (C) ノード: {len(nodes_C):>6}, エッジ: {len(edges_C):>6}\n")

    f.write("\n--- A 領域と接続 ---\n")
    f.write(f"A 領域関連のエッジ（端点が A）: {len(edges_A_all):>6}\n")
    f.write(f"C–A 接続エッジ（個別保存）     : {len(edges_connectors_C_A):>6}\n")
    f.write(f"A–A エッジ（A 内部）            : {len(edges_A_only_A_A):>6}\n")

    undirected_pairs_before = len(
        edges_C.reset_index()[["u","v"]]
        .assign(u2=lambda df: df[["u","v"]].min(axis=1),
                v2=lambda df: df[["u","v"]].max(axis=1))
        .drop_duplicates(subset=["u2","v2"])
    )

    f.write("\n--- 統計（C 内部：無向化＋重複削除後） ---\n")
    f.write(f"処理前 無向端点ペア数(重複除去): {undirected_pairs_before:>6}\n")
    f.write(f"処理後 ノード: {len(nodes_simple):>6}, エッジ(端点ペア): {len(edges_min_mi):>6}\n")

    f.write("\n--- 次数分布（無向, C 内部） ---\n")
    degree_counts = nodes_simple["degree_undirected"].value_counts().sort_index()
    for d, cnt in degree_counts.items():
        f.write(f"次数={int(d):>2} : {int(cnt):>6}\n")

    f.write("\n--- 出力ファイル ---\n")
    f.write(f"{outer_graphml}\n{inner_graphml}\n{outer_gpkg}\n{inner_gpkg}\n")
    f.write(f"{zoneA_gpkg}\n{inner_gpkg_simple}\n{inner_graphml_simple}\n")

print(" 完了：データが出力されました →", OUTDIR)

