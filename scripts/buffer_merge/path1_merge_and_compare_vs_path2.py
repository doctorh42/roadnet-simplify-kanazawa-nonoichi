# -*- coding: utf-8 -*-
"""
Path1（inner_sub からマージ → 重複辺統合 + 次数） + Path2 比較（「両都市共通の C–A 接続辺」のみ使用）
ファイル読み込みは固定命名に基づく：
- inner_sub:   {slug}_{BUFFER}_mtpst_inner_sub.gpkg  （layers: nodes_inner / edges_inner）
- zoneA:       {slug}_{BUFFER}_mtpst_zoneA.gpkg      （layer : edges_connectors_C_A）
Path2（統合U）：優先的に U_{BUFFER}_inner_simple_dedup.gpkg を読み込む；なければ U_inner_simple_dedup.gpkg にフォールバック
"""

import os
import datetime
import geopandas as gpd
import pandas as pd
import osmnx as ox
from shapely.geometry import Polygon, MultiPolygon, LineString, LinearRing
from shapely.ops import unary_union

# ========= 必須パラメータ =========
# 都市名（日本語表記）は U 面生成用のみ；slug はファイル名結合用のみ
CITY_A = "野々市市, 石川県, 日本"; SLUG_A = "nonoichi"
CITY_B = "金沢市, 石川県, 日本";   SLUG_B = "kanazawa"

DIR_A = "./nonoichi_text_dualbuffer_9.3_CA"   # A 都市の出力ディレクトリ
DIR_B = "./kanazawa_text_dualbuffer_9.3_CA"   # B 都市の出力ディレクトリ
DIR_U = "./union_U_path2"                     # Path2 出力ディレクトリ

BUFFER_METERS = 1000        # ⭐ ファイル名と一致させること
PROJECT_EPSG   = 3857
TOL_M          = 2.0        # 端点許容差（メートル）
CLIP_TO_U      = True       # Path1 マージ後に U にクリップして比較するか
OUTDIR         = f"./consistency_from_inner_sub_{BUFFER_METERS}"
# ================================

# レイヤー名
LAYER_INNER_SUB_NODES = "nodes_inner"
LAYER_INNER_SUB_EDGES = "edges_inner"
LAYER_CONNECTORS      = "edges_connectors_C_A"
LAYER_COMPARE_EDGES   = "edges"

os.makedirs(OUTDIR, exist_ok=True)
ox.settings.use_cache = True
ox.settings.log_console = True
ox.settings.timeout = 180

# ---------- シンプルリーダー：命名規則に従ってパスを組み立て ----------
def _inner_sub_path(dir_path, slug, buf):
    p = os.path.join(dir_path, f"{slug}_{buf}_mtpst_inner_sub.gpkg")
    if not os.path.exists(p):
        raise FileNotFoundError(p)
    return p

def _zoneA_path(dir_path, slug, buf):
    p = os.path.join(dir_path, f"{slug}_{buf}_mtpst_zoneA.gpkg")
    if not os.path.exists(p):
        raise FileNotFoundError(p)
    return p

def _path2_file(dir_u, buf):
    # 半径付きを優先、なければ固定名にフォールバック
    p1 = os.path.join(dir_u, f"U_{buf}_inner_simple_dedup.gpkg")
    p2 = os.path.join(dir_u, "U_inner_simple_dedup.gpkg")
    if os.path.exists(p1): return p1
    if os.path.exists(p2): return p2
    raise FileNotFoundError(f"Path2 結果が見つかりません：{p1} または {p2}")

# ---------- 共通ユーティリティ ----------
def _get_city_poly(place):
    gdf = ox.geocode_to_gdf(place)
    try: poly = gdf.geometry.union_all()
    except Exception: poly = gdf.geometry.unary_union
    if not isinstance(poly, (Polygon, MultiPolygon)):
        raise RuntimeError(f"行政境界ジオメトリが異常です：{place}")
    return poly

def _add_len_m(gdf, epsg=PROJECT_EPSG, col="length_m"):
    if (col not in gdf.columns) or gdf[col].isna().any():
        gdf[col] = gdf.to_crs(epsg).length
    return gdf

def _overlay_clip(edges, poly_4326):
    edges = gpd.GeoDataFrame(edges.copy(), geometry="geometry", crs="EPSG:4326")
    U = gpd.GeoDataFrame(geometry=[poly_4326], crs="EPSG:4326")
    try:    return gpd.overlay(edges, U, how="intersection", keep_geom_type=False)
    except TypeError: return gpd.overlay(edges, U, how="intersection")

# —— Path1：u/v 無向重複削除（最短保持）+ 次数 ——
def _dedup_uv_keep_shortest(edges_gdf, nodes_dtype):
    e = edges_gdf.copy()
    e["u"] = e["u"].astype(nodes_dtype, copy=False)
    e["v"] = e["v"].astype(nodes_dtype, copy=False)
    e["u2"] = e[["u","v"]].min(axis=1); e["v2"] = e[["u","v"]].max(axis=1)
    if "length" not in e.columns or e["length"].isna().any():
        e["length"] = e.to_crs(PROJECT_EPSG).length
    keep = e.groupby(["u2","v2"])["length"].idxmin()
    out = e.loc[keep, ["u2","v2","geometry","length"]].rename(columns={"u2":"u","v2":"v"}).copy()
    out["key"] = 0
    return out[["u","v","key","geometry","length"]]

def _degree_from_edges(edges_uv, nodes_gdf):
    used = pd.Index(edges_uv["u"]).union(pd.Index(edges_uv["v"]))
    nodes = nodes_gdf.loc[nodes_gdf.index.intersection(used)].copy()
    deg = pd.concat([edges_uv["u"], edges_uv["v"]]).value_counts()
    nodes["degree_undirected"] = nodes.index.map(deg).fillna(0).astype(int)
    return nodes

# —— 共通接続辺（端点シグネチャの共通集合を取得） ——
def _edge_sig(line: LineString, tol=TOL_M, epsg=PROJECT_EPSG):
    if line is None or line.is_empty or not isinstance(line, LineString): return None
    gs = gpd.GeoSeries([line], crs="EPSG:4326").to_crs(epsg)
    a = gs.iloc[0].coords[0]; b = gs.iloc[0].coords[-1]
    ax, ay = round(a[0]/tol)*tol, round(a[1]/tol)*tol
    bx, by = round(b[0]/tol)*tol, round(b[1]/tol)*tol
    return tuple(sorted([(ax,ay),(bx,by)]))

def _common_connectors(connA, connB):
    a = connA.copy(); b = connB.copy()
    a["__sig__"] = a.geometry.apply(_edge_sig); b["__sig__"] = b.geometry.apply(_edge_sig)
    a = a[~a["__sig__"].isna()].copy(); b = b[~b["__sig__"].isna()].copy()
    inter = set(a["__sig__"]) & set(b["__sig__"])
    common = pd.concat([a[a["__sig__"].isin(inter)], b[b["__sig__"].isin(inter)]], ignore_index=True)
    common = common.drop_duplicates("__sig__").drop(columns="__sig__", errors="ignore")
    return common

def _prepare_for_compare(gdf):
    g = gdf.copy()
    g["__sig__"] = g.geometry.apply(_edge_sig)
    g = g[~g["__sig__"].isna()].copy()
    _add_len_m(g)
    return g

# ---------- メイン処理 ----------
def main():
    # U = C_A ∪ C_B
    polyA = _get_city_poly(CITY_A); polyB = _get_city_poly(CITY_B)
    polyU = unary_union([polyA, polyB])

    # 両都市 inner_sub & zoneA 読み込み（命名規則に従う）
    subA = _inner_sub_path(DIR_A, SLUG_A, BUFFER_METERS)
    subB = _inner_sub_path(DIR_B, SLUG_B, BUFFER_METERS)
    nodesA = gpd.read_file(subA, layer="nodes_inner"); edgesA = gpd.read_file(subA, layer="edges_inner")
    nodesB = gpd.read_file(subB, layer="nodes_inner"); edgesB = gpd.read_file(subB, layer="edges_inner")

    zA = _zoneA_path(DIR_A, SLUG_A, BUFFER_METERS)
    zB = _zoneA_path(DIR_B, SLUG_B, BUFFER_METERS)
    connA = gpd.read_file(zA, layer=LAYER_CONNECTORS)
    connB = gpd.read_file(zB, layer=LAYER_CONNECTORS)

    # 型と CRS
    nodesA = gpd.GeoDataFrame(nodesA, geometry="geometry", crs="EPSG:4326")
    nodesB = gpd.GeoDataFrame(nodesB, geometry="geometry", crs="EPSG:4326")
    edgesA = gpd.GeoDataFrame(edgesA, geometry="geometry", crs="EPSG:4326")
    edgesB = gpd.GeoDataFrame(edgesB, geometry="geometry", crs="EPSG:4326")
    connA  = gpd.GeoDataFrame(connA,  geometry="geometry", crs="EPSG:4326")
    connB  = gpd.GeoDataFrame(connB,  geometry="geometry", crs="EPSG:4326")

    # Path1 構築：両都市の inner_sub + 共通接続辺 → 重複削除 + 次数
    nodes_dtype = nodesA.index.dtype
    for df in (edgesA, edgesB, connA, connB):
        df["u"] = df["u"].astype(nodes_dtype, copy=False)
        df["v"] = df["v"].astype(nodes_dtype, copy=False)

    connectors_common = _common_connectors(connA, connB)

    edges_all = pd.concat(
        [edgesA[["u","v","geometry"]], edgesB[["u","v","geometry"]], connectors_common[["u","v","geometry"]]],
        ignore_index=True
    )
    edges_all = gpd.GeoDataFrame(edges_all, geometry="geometry", crs="EPSG:4326")

    edges_path1 = _dedup_uv_keep_shortest(edges_all, nodes_dtype)
    _add_len_m(edges_path1)
    nodes_all = pd.concat([nodesA, nodesB], axis=0)
    nodes_deg = _degree_from_edges(edges_path1, nodes_all)

    # 比較前に（任意で）U にクリップ
    edges_for_compare = edges_path1
    if CLIP_TO_U:
        edges_for_compare = _overlay_clip(edges_for_compare, polyU)

    # Path2（統合U）
    path2_file = _path2_file(DIR_U, BUFFER_METERS)
    path2_edges = gpd.read_file(path2_file, layer="edges_inner_simple")
    path2_edges = gpd.GeoDataFrame(path2_edges, geometry="geometry", crs="EPSG:4326")

    # 比較準備
    a = _prepare_for_compare(edges_for_compare)
    b = _prepare_for_compare(path2_edges)

    setA, setB = set(a["__sig__"]), set(b["__sig__"])
    inter, onlyA, onlyB = setA & setB, setA - setB, setB - setA
    a_int = a[a["__sig__"].isin(inter)].set_index("__sig__")["length_m"]
    b_int = b[b["__sig__"].isin(inter)].set_index("__sig__")["length_m"]
    diff = (a_int - b_int).abs()

    # 出力
    path1_gpkg = os.path.join(OUTDIR, "path1_from_inner_sub.gpkg")
    nodes_deg.to_file(path1_gpkg, layer="nodes_path1_with_deg", driver="GPKG")
    edges_path1.to_file(path1_gpkg, layer="edges_path1_simple", driver="GPKG")

    a.drop(columns="__sig__", errors="ignore").to_file(os.path.join(OUTDIR, "path1_compare_edges.gpkg"),
                                                       layer=LAYER_COMPARE_EDGES, driver="GPKG")
    b.drop(columns="__sig__", errors="ignore").to_file(os.path.join(OUTDIR, "path2_union_processed_dedup.gpkg"),
                                                       layer=LAYER_COMPARE_EDGES, driver="GPKG")
    if len(onlyA):
        a[a["__sig__"].isin(onlyA)].drop(columns="__sig__", errors="ignore") \
            .to_file(os.path.join(OUTDIR, "diff_only_path1.gpkg"), layer=LAYER_COMPARE_EDGES, driver="GPKG")
    if len(onlyB):
        b[b["__sig__"].isin(onlyB)].drop(columns="__sig__", errors="ignore") \
            .to_file(os.path.join(OUTDIR, "diff_only_path2.gpkg"), layer=LAYER_COMPARE_EDGES, driver="GPKG")

    # ログ
    with open(os.path.join(OUTDIR, "consistency_summary.txt"), "w", encoding="utf-8") as f:
        f.write("=== Path1(from inner_sub) vs Path2(Union-U) ===\n")
        f.write(f"日時: {datetime.datetime.now().isoformat()}\n")
        f.write(f"CITY_A: {CITY_A}  SLUG_A: {SLUG_A}\nCITY_B: {CITY_B}  SLUG_B: {SLUG_B}\n")
        f.write(f"BUFFER_METERS: {BUFFER_METERS}\nTOL_M: {TOL_M}  EPSG: {PROJECT_EPSG}\nCLIP_TO_U: {CLIP_TO_U}\n\n")
        f.write(f"一致数: {len(inter)}\nonly_path1: {len(onlyA)}\nonly_path2: {len(onlyB)}\n")
        if len(diff):
            f.write(f"長さ差 平均[m]: {float(diff.mean()):.3f}\n")
            f.write(f"長さ差 95%分位[m]: {float(diff.quantile(0.95)):.3f}\n")
            f.write(f"長さ差 最大[m]: {float(diff.max()):.3f}\n")
        f.write("\n出力ファイルは次のディレクトリに保存されています：{}\n".format(OUTDIR))

    print(" 完了、結果を出力しました →", OUTDIR)

if __name__ == "__main__":
    main()


