# ====== Kanazawa road simplification & multi-radius intersection merging ======
# 出力：
#   1) 元データ（未簡略化）
#   2) 簡略化（次数付き）
#   3) 交差点統合（次数付き） for tolerance in TOL_LIST (meters)
#   3b) 交差点統合 + 平行辺削除（次数付き，最短辺を保持） for each tolerance

import os
import networkx as nx
import osmnx as ox

# ---------- パラメータ ----------
PLACE_NAME = "金沢市, 石川県, 日本"
CUSTOM_FILTER = '["highway"~"motorway|trunk|primary|secondary"]'
NETWORK_TYPE = "drive"
RETAIN_ALL = True
TIMEOUT = 180
OUTDIR = "./kanazawa_roads_gpkg"  # 出力先ディレクトリ
TOL_LIST = [25, 35, 45, 55, 75, 95, 200, 300]  # 交差点統合の半径（メートル）

RAW_GPKG   = "kanazawa_m-t-p-s_unsimplified.gpkg"
SIMPL_GPKG = "kanazawa_m-t-p-s_simplified_deg.gpkg"

# ---------- OSMnx 設定 ----------
ox.settings.use_cache = True
ox.settings.log_console = True
ox.settings.timeout = TIMEOUT
os.makedirs(OUTDIR, exist_ok=True)

# ---------- ユーティリティ ----------
def add_undirected_degree(G, attr_name="degree"):
    """
    無向次数（一意の隣接数）をノード属性に書き込む（旧版 OSMnx 互換）。
    - 有向 MultiGraph を無向化→単純無向グラフ化（平行辺除去）→次数を計算
    """
    G_u_multi = G.to_undirected()      # 方向を無視した MultiGraph
    G_u = nx.Graph(G_u_multi)          # 単純無向グラフ（平行辺なし）
    nx.set_node_attributes(G, dict(G_u.degree()), attr_name)
    return G

def collapse_parallel_edges_keep_one(G, keep="shortest"):
    """
    平行辺の重複除去：同一の無向端点ペア {u, v} に対して 1 本のみ残す。
    - keep: "longest" | "shortest" | "first"
    - 注意：長さ比較に geometry.length を用いるため、必ず投影座標（メートル）で実行すること。
    """
    nodes_gdf, edges_gdf = ox.graph_to_gdfs(G)

    # u/v を取得（列にあれば列優先、なければ MultiIndex/位置から取得）
    if {"u", "v"}.issubset(edges_gdf.columns):
        u_series = edges_gdf["u"]
        v_series = edges_gdf["v"]
    else:
        idx = edges_gdf.index
        try:
            u_series = idx.get_level_values("u")
            v_series = idx.get_level_values("v")
        except Exception:
            u_series = idx.get_level_values(0)
            v_series = idx.get_level_values(1)

    # 無向キーの作成： (u,v) と (v,u) を同一グループにする
    uv_min = u_series.where(u_series <= v_series, v_series)
    uv_max = v_series.where(u_series <= v_series, u_series)
    edges_gdf["_uvkey"] = list(zip(uv_min, uv_max))

    # 比較用の length 列（投影座標なら単位はメートル）
    if "length" not in edges_gdf.columns:
        edges_gdf["length"] = edges_gdf.geometry.length

    # 各 {u,v} グループで代表辺を選択
    grp = edges_gdf.groupby("_uvkey")["length"]
    if keep == "shortest":
        idx_keep = grp.idxmin()      # ← 最短を保持（修正済み）
    elif keep == "longest":
        idx_keep = grp.idxmax()
    else:  # "first"
        idx_keep = edges_gdf.groupby("_uvkey").head(1).index

    edges_unique = edges_gdf.loc[idx_keep].copy()
    if "_uvkey" in edges_unique.columns:
        edges_unique.drop(columns=["_uvkey"], inplace=True)

    # 一意の辺でグラフを再構築
    G_unique = ox.graph_from_gdfs(nodes_gdf, edges_unique)
    return G_unique

# ---------- 1) 元データ（未簡略化） ----------
print("\n[1/8] Downloading raw graph (unsimplified)...")
G_raw = ox.graph_from_place(
    PLACE_NAME,
    network_type=NETWORK_TYPE,
    custom_filter=CUSTOM_FILTER,
    simplify=False,          # 未簡略化で取得
    retain_all=RETAIN_ALL
)
print(ox.basic_stats(G_raw))
raw_path = os.path.join(OUTDIR, RAW_GPKG)
print(f"[2/8] Saving RAW -> {raw_path}")
ox.save_graph_geopackage(G_raw, filepath=raw_path)

# ---------- 2) 簡略化（中間ノード削除） ----------
print("\n[3/8] Simplifying graph...")
G_simpl = ox.simplify_graph(G_raw)     # 次数=2 の中間ノードを巻き取り
print(ox.basic_stats(G_simpl))
G_simpl = add_undirected_degree(G_simpl, attr_name="degree")
simpl_path = os.path.join(OUTDIR, SIMPL_GPKG)
print(f"[4/8] Saving SIMPLIFIED (with degree) -> {simpl_path}")
ox.save_graph_geopackage(G_simpl, filepath=simpl_path)

# ---------- 交差点統合に備えて、簡略化グラフを一度投影（メートル制） ----------
print("\n[5/8] Projecting simplified graph to metric CRS for intersection merging...")
G_proj_base = ox.project_graph(G_simpl)  # 以後の tolerance(半径) はメートル基準

# ---------- 3 & 3b) 複数半径で交差点統合 + 平行辺削除（最短保持） ----------
for tol in TOL_LIST:
    print(f"\n[6/8] Consolidating intersections with tolerance = {tol} m ...")
    G_merged_proj = ox.consolidate_intersections(
        G_proj_base, tolerance=tol, rebuild_graph=True, dead_ends="ignore"
    )

    # （参考出力）統合結果を WGS84 に戻して保存（次数を付与）
    G_merged_wgs84 = ox.project_graph(G_merged_proj, to_crs="EPSG:4326")
    G_merged_wgs84 = add_undirected_degree(G_merged_wgs84, attr_name="degree")
    merged_fname = f"kanazawa_m-t-p-s_intersections_merged_deg_tol{tol}m.gpkg"
    merged_path = os.path.join(OUTDIR, merged_fname)
    print(f"[7/8] Saving MERGED-INTERSECTIONS (tol={tol}m) -> {merged_path}")
    ox.save_graph_geopackage(G_merged_wgs84, filepath=merged_path)

    # 投影座標（メートル）で平行辺を削除（最短を保持）→ その後 WGS84 へ戻す
    print(f"[8/8] Collapsing parallel edges on merged graph (tol={tol}m, keep shortest in meters)...")
    G_inter_unique_proj = collapse_parallel_edges_keep_one(G_merged_proj, keep="shortest")
    G_inter_unique = ox.project_graph(G_inter_unique_proj, to_crs="EPSG:4326")
    G_inter_unique = add_undirected_degree(G_inter_unique, attr_name="degree")

    inter_uniq_fname = f"kanazawa_m-t-p-s_intersections_merged_uniqueedge_deg_tol{tol}m.gpkg"
    inter_uniq_path = os.path.join(OUTDIR, inter_uniq_fname)
    print(f"Saving MERGED-INTERSECTIONS-UNIQUE (tol={tol}m, shortest kept) -> {inter_uniq_path}")
    ox.save_graph_geopackage(G_inter_unique, filepath=inter_uniq_path)

print("\nDone.")
print(f"- RAW:                  {raw_path}")
print(f"- SIMPLIFIED:           {simpl_path}")
for tol in TOL_LIST:
    print(f"- MERGED-INTERSECTIONS (tol={tol}m): "
          f"{os.path.join(OUTDIR, f'kanazawa_m-t-p-s_intersections_merged_deg_tol{tol}m.gpkg')}")
    print(f"- MERGED-INTERSECTIONS-UNIQUE (tol={tol}m, shortest kept): "
          f"{os.path.join(OUTDIR, f'kanazawa_m-t-p-s_intersections_merged_uniqueedge_deg_tol{tol}m.gpkg')}")
