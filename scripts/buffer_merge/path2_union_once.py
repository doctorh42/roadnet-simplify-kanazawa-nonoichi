"""
経路②（複数都市版、PLACES に都市を追加/削除するだけ）:
PLACES に含まれる全都市の和集合 U を一括取得・処理し，出力：
- U_polygon.gpkg（U、外側バッファ、各都市ポリゴン）
- U_outer_raw.gpkg（outer で取得した nodes/edges の生データ）
- U_inner_sub.gpkg（U 内サブグラフ nodes/edges）
- U_inner_simple_dedup.gpkg（重複辺統合後の無向結果：edges_inner_simple + nodes_inner_with_deg）
- U_inner_sub.graphml / U_inner_simple_dedup.graphml
- process_log_U.txt（ログ）
"""

import os
import datetime
import osmnx as ox
import geopandas as gpd
import pandas as pd
from shapely.geometry import Polygon, MultiPolygon
from shapely.ops import unary_union

# ========= パラメータ（ここだけ変更） =========
PLACES = [
    "野々市市, 石川県, 日本",
    "金沢市, 石川県, 日本",
    # 都市を追加したい場合は以下に記入：
    # "白山市, 石川県, 日本",
]
BUFFER_METERS = 1000
CUSTOM_FILTER = '["highway"~"motorway|trunk|primary|secondary|tertiary"]'
SIMPLIFY = True
RETAIN_ALL = True
PROJECT_EPSG = 3857
OUTDIR = "./union_U_path2"   # 出力ディレクトリ
# ==================================

os.makedirs(OUTDIR, exist_ok=True)
ox.settings.use_cache = True
ox.settings.log_console = True
ox.settings.timeout = 180

def _get_place_poly(place):
    gdf = ox.geocode_to_gdf(place)  # 4326
    if gdf.empty:
        raise RuntimeError(f"行政区を取得できませんでした：{place}")
    poly = gdf.geometry.unary_union
    if not isinstance(poly, (Polygon, MultiPolygon)):
        raise RuntimeError(f"行政境界のジオメトリが異常です：{place}")
    return poly

def _add_length_if_missing(edges_gdf, epsg=PROJECT_EPSG, col="length"):
    if (col not in edges_gdf.columns) or edges_gdf[col].isna().any():
        edges_gdf[col] = edges_gdf.to_crs(epsg).length
    return edges_gdf

def main():
    # 1) 複数都市の和集合 U と外側バッファを構築
    place_polys = []
    for p in PLACES:
        place_polys.append(_get_place_poly(p))
    polyU_4326 = unary_union(place_polys)

    U_m = gpd.GeoSeries([polyU_4326], crs="EPSG:4326").to_crs(PROJECT_EPSG).iloc[0]
    outerU_m = U_m.buffer(BUFFER_METERS)
    outerU_4326 = gpd.GeoSeries([outerU_m], crs=f"EPSG:{PROJECT_EPSG}").to_crs(4326).iloc[0]

    # U と都市ポリゴンを保存
    poly_gpkg = os.path.join(OUTDIR, "U_polygon.gpkg")
    gpd.GeoSeries([polyU_4326], crs="EPSG:4326").to_file(poly_gpkg, layer="U_polygon", driver="GPKG")
    gpd.GeoSeries([outerU_4326], crs="EPSG:4326").to_file(poly_gpkg, layer="U_outer_polygon", driver="GPKG")
    gpd.GeoDataFrame({"place": PLACES, "geometry": place_polys}, crs="EPSG:4326") \
        .to_file(poly_gpkg, layer="places", driver="GPKG")

    # 2) outerU を取得
    G_outer = ox.graph_from_polygon(
        outerU_4326,
        network_type="drive",
        simplify=SIMPLIFY,
        retain_all=RETAIN_ALL,
        custom_filter=CUSTOM_FILTER,
    )
    nodes_outer, edges_outer = ox.graph_to_gdfs(G_outer, nodes=True, edges=True)
    edges_outer = edges_outer.reset_index()

    # outer の生データ出力
    outer_gpkg = os.path.join(OUTDIR, f"U_{BUFFER_METERS}_outer_raw.gpkg")
    nodes_outer.to_file(outer_gpkg, layer="nodes_outer", driver="GPKG")
    edges_outer.to_file(outer_gpkg, layer="edges_outer", driver="GPKG")

    # 3) U 内ノードのみ保持してサブグラフを構築
    nodes_outer = nodes_outer.copy()
    nodes_outer["in_U"] = nodes_outer.within(polyU_4326).fillna(False)
    inU = set(nodes_outer[nodes_outer["in_U"]].index)

    G_U = G_outer.subgraph(inU).copy()
    nodes_U, edges_U = ox.graph_to_gdfs(G_U)

    # inner_sub（U 内）出力
    inner_sub_gpkg = os.path.join(OUTDIR, f"U_{BUFFER_METERS}_inner_sub.gpkg")
    nodes_U.to_file(inner_sub_gpkg, layer="nodes_inner", driver="GPKG")
    edges_U.reset_index().to_file(inner_sub_gpkg, layer="edges_inner", driver="GPKG")

    inner_sub_graphml = os.path.join(OUTDIR, f"U_{BUFFER_METERS}_inner_sub.graphml")
    ox.save_graphml(G_U, inner_sub_graphml)

    # 4) 無向化 + 重複辺削除（最短保持） + 次数計算
    eu = edges_U.reset_index().copy()
    eu["u2"] = eu[["u", "v"]].min(axis=1)
    eu["v2"] = eu[["u", "v"]].max(axis=1)
    _add_length_if_missing(eu, PROJECT_EPSG, col="length")

    keep_idx = eu.groupby(["u2", "v2"])["length"].idxmin()
    e_min = eu.loc[keep_idx, ["u2", "v2", "geometry", "length"]].rename(columns={"u2":"u","v2":"v"}).copy()
    e_min["key"] = 0
    e_min = e_min[["u","v","key","geometry","length"]].copy()

    used_nodes = pd.Index(e_min["u"]).union(pd.Index(e_min["v"]))
    nodes_simple = nodes_U.loc[nodes_U.index.intersection(used_nodes)].copy()

    deg = pd.concat([e_min["u"], e_min["v"]]).value_counts()
    nodes_simple["degree_undirected"] = nodes_simple.index.map(deg).fillna(0).astype(int)

    # 重複削除後の出力（GPKG + GraphML）
    inner_simple_gpkg = os.path.join(OUTDIR, f"U_{BUFFER_METERS}_inner_simple_dedup.gpkg")
    nodes_simple.to_file(inner_simple_gpkg, layer="nodes_inner_with_deg", driver="GPKG")
    e_min.reset_index(drop=True).to_file(inner_simple_gpkg, layer="edges_inner_simple", driver="GPKG")

    # MultiIndex で構築して GraphML を出力
    e_min_mi = e_min.copy()
    dtype_idx = nodes_simple.index.dtype
    e_min_mi["u"] = e_min_mi["u"].astype(dtype_idx, copy=False)
    e_min_mi["v"] = e_min_mi["v"].astype(dtype_idx, copy=False)
    if "x" not in nodes_simple.columns or "y" not in nodes_simple.columns:
        nodes_simple["x"] = nodes_simple.geometry.x
        nodes_simple["y"] = nodes_simple.geometry.y
    e_min_mi = e_min_mi.set_index(["u", "v", "key"]).sort_index()

    G_simple = ox.graph_from_gdfs(nodes_simple, e_min_mi)
    inner_simple_graphml = os.path.join(OUTDIR, f"U_{BUFFER_METERS}_inner_simple_dedup.graphml")
    ox.save_graphml(G_simple, inner_simple_graphml)

    # 5) ログ
    log = os.path.join(OUTDIR, f"process_log_U_{BUFFER_METERS}.txt")
    with open(log, "w", encoding="utf-8") as f:
        f.write("=== 経路②：統合領域 U の一括処理（複数都市版） ===\n")
        f.write(f"日時: {datetime.datetime.now().isoformat()}\n")
        f.write("PLACES:\n- " + "\n- ".join(PLACES) + "\n")
        f.write(f"バッファ: {BUFFER_METERS} m | EPSG: {PROJECT_EPSG}\n")
        f.write(f"フィルタ: {CUSTOM_FILTER}\n")
        f.write(f"simplify={SIMPLIFY}, retain_all={RETAIN_ALL}\n\n")
        f.write(f"outer ノード数: {len(nodes_outer):6d}, エッジ数: {len(edges_outer):6d}\n")
        f.write(f"U 内部ノード数: {len(nodes_U):6d}, エッジ数: {len(edges_U):6d}\n")
        f.write(f"U 簡略ノード数: {len(nodes_simple):6d}, 無向エッジ数: {len(e_min):6d}\n")
        f.write("\n出力ファイル：\n")
        f.write(f"{poly_gpkg}\n{outer_gpkg}\n{inner_sub_gpkg}\n")
        f.write(f"{inner_sub_graphml}\n{inner_simple_gpkg}\n{inner_simple_graphml}\n")

    print("完了、結果を出力しました →", OUTDIR)

if __name__ == "__main__":
    main()
