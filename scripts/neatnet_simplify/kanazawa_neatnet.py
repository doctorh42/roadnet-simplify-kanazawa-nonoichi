# -*- coding: utf-8 -*-
"""
金沢市 道路簡略化 (motorway|trunk|primary|secondary) with neatnet
ゼロオフセットで交差点ノードを再構築（簡略化後の線分端点から直接構図）

出力:
  1) ./kanazawa_neatnet/kanazawa_raw.gpkg                 (WGS84, 元のノード/エッジ)
  2) ./kanazawa_neatnet/kanazawa_neatnet_edges_m.gpkg     (メートル座標, 簡略化後の線)
  3) ./kanazawa_neatnet/kanazawa_neatnet_edges.gpkg       (WGS84, 簡略化後の線)
  4) ./kanazawa_neatnet/kanazawa_neatnet_nodes_m.gpkg     (メートル座標, 交差点ノード + degree) ← ゼロオフセット
  5) ./kanazawa_neatnet/kanazawa_neatnet_nodes.gpkg       (WGS84, 交差点ノード + degree)
  6) ./kanazawa_neatnet/nodes_degree_ge6.csv              (WGS84, 次数≥6 ノード一覧)
  7) ./kanazawa_neatnet/summary.txt                       (統計サマリー)
"""

import os
import geopandas as gpd
import osmnx as ox
from shapely.geometry import Point, LineString, MultiLineString
import neatnet as nn
import networkx as nx

# ---------------- パラメータ設定（必要に応じて調整） ---------------- #
PLACE = "金沢市, 石川県, 日本"
OUTDIR = "./kanazawa_neatnet"
CUSTOM_FILTER = '["highway"~"motorway|trunk|primary|secondary"]'

# neatnet 簡略化の繰り返し回数（推奨 1~2）
NEAT_LOOPS = 2

# 「端点重複排除」の丸め精度（メートル）：値が小さいほど厳密、0.5~1.0m で十分
ROUND_PREC_M = 1.0

# 長さ/集約に使用する投影座標系（単位=メートル）
PROJECT_EPSG = 3857
# --------------------------------------------------- #

ox.settings.use_cache = True
ox.settings.log_console = True
ox.settings.timeout = 180
os.makedirs(OUTDIR, exist_ok=True)


# ========== ユーティリティ関数 ==========
def iter_lines(geom):
    """(Multi)LineString を単一の LineString としてイテレーション"""
    if geom is None:
        return
    if isinstance(geom, MultiLineString):
        for g in geom.geoms:
            yield g
    elif isinstance(geom, LineString):
        yield geom


def build_nodes_from_edge_endpoints(edges_m: gpd.GeoDataFrame,
                                    round_prec_m: float = 1.0) -> gpd.GeoDataFrame:
    """
    ゼロオフセットでノードを再構築：
    - 各（簡略化後の）線分の端点を抽出
    - 端点座標を与えられた精度で丸め、「同一ノード」キーを作成（座標自体は変更せず、統合のみ）
    - NetworkX でグラフを構築し、次数を計算
    - ノードの GeoDataFrame を返す（geometry は元の端点座標、移動なし）
    """
    # 1) 端点を抽出し、キーで統合
    def key_of(pt: Point):
        return (round(pt.x / round_prec_m) * round_prec_m,
                round(pt.y / round_prec_m) * round_prec_m)

    key_to_point = {}   # 代表点（最初に出現した端点座標を保持）
    edges_uv = []       # (key_u, key_v)

    for geom in edges_m.geometry:
        for ls in iter_lines(geom):
            coords = list(ls.coords)
            if len(coords) < 2:
                continue
            p0 = Point(coords[0]); p1 = Point(coords[-1])
            ku = key_of(p0); kv = key_of(p1)
            if ku not in key_to_point:
                key_to_point[ku] = p0
            if kv not in key_to_point:
                key_to_point[kv] = p1
            edges_uv.append((ku, kv))

    # 2) key を使って無向グラフを構築し次数を計算
    G = nx.Graph()
    for ku, kv in edges_uv:
        G.add_node(ku)
        G.add_node(kv)
        if ku != kv:
            G.add_edge(ku, kv)

    deg = dict(G.degree())

    # 3) ノード GDF を生成（geometry は「元の端点」→ゼロオフセット）
    rows = []
    for k, d in deg.items():
        pt = key_to_point[k]   # 元の端点座標
        rows.append({"degree": int(d), "geometry": pt})
    nodes_m = gpd.GeoDataFrame(rows, crs=edges_m.crs)

    return nodes_m
# =============================


def main():
    print("① OSM の元ネットワークを取得（未簡略化） …")
    G_raw = ox.graph_from_place(
        PLACE, network_type="drive",
        custom_filter=CUSTOM_FILTER,
        simplify=False, retain_all=True
    )
    nodes_raw, edges_raw = ox.graph_to_gdfs(G_raw)
    raw_path = os.path.join(OUTDIR, "kanazawa_raw.gpkg")
    edges_raw.to_file(raw_path, layer="edges", driver="GPKG")
    nodes_raw.to_file(raw_path, layer="nodes", driver="GPKG")
    print(f"元データ: {len(nodes_raw)} nodes, {len(edges_raw)} edges → {raw_path}")

    print(f"② neatnet 簡略化 (n_loops={NEAT_LOOPS}) …")
    # neatnet の入力はメートル座標が必要
    edges_m_in = edges_raw.to_crs(epsg=PROJECT_EPSG)
    edges_m_out = nn.neatify(edges_m_in, n_loops=NEAT_LOOPS)

    # メートル座標と WGS84 に戻した 2 つの結果（線）を保存
    edges_m_path = os.path.join(OUTDIR, "kanazawa_neatnet_edges_m.gpkg")
    edges_m_out.to_file(edges_m_path, driver="GPKG")
    edges_wgs = edges_m_out.to_crs(epsg=4326)
    edges_wgs_path = os.path.join(OUTDIR, "kanazawa_neatnet_edges.gpkg")
    edges_wgs.to_file(edges_wgs_path, driver="GPKG")
    print(f"簡略化後の線(メートル座標): {edges_m_path}")
    print(f"簡略化後の線(WGS84): {edges_wgs_path}")

    print("③ ゼロオフセット：簡略化後線分端点から交差点ノードを再構築し次数を計算 …")
    nodes_m = build_nodes_from_edge_endpoints(edges_m_out, round_prec_m=ROUND_PREC_M)

    # ノードを保存（メートル座標 & WGS84）
    nodes_m_path = os.path.join(OUTDIR, "kanazawa_neatnet_nodes_m.gpkg")
    nodes_m.to_file(nodes_m_path, driver="GPKG")
    nodes_wgs = nodes_m.to_crs(epsg=4326)
    nodes_wgs_path = os.path.join(OUTDIR, "kanazawa_neatnet_nodes.gpkg")
    nodes_wgs.to_file(nodes_wgs_path, driver="GPKG")
    print(f"交差点ノード(メートル座標): {nodes_m_path}")
    print(f"交差点ノード(WGS84): {nodes_wgs_path}")

    print("④ 次数≥6 のノードリストを出力 …")
    high = nodes_wgs[nodes_wgs["degree"] >= 6].copy()
    high["lon"] = high.geometry.x
    high["lat"] = high.geometry.y
    high_csv = os.path.join(OUTDIR, "nodes_degree_ge6.csv")
    high[["lon", "lat", "degree"]].to_csv(high_csv, index=False, encoding="utf-8-sig")
    print(f"CSV: {high_csv} (rows={len(high)})")

    # 簡単な統計
    edges_len_km = edges_m_out.length.sum() / 1000.0
    with open(os.path.join(OUTDIR, "summary.txt"), "w", encoding="utf-8") as f:
        f.write(f"PLACE: {PLACE}\\n")
        f.write(f"filter: {CUSTOM_FILTER}\\n")
        f.write(f"neatnet n_loops: {NEAT_LOOPS}\\n")
        f.write(f"edges (raw): {len(edges_raw)}\\n")
        f.write(f"edges (simplified): {len(edges_m_out)}\\n")
        f.write(f"total length (km, simplified): {edges_len_km:.2f}\\n")
        f.write(f"nodes (>=6 degree): {len(high)}\\n")

    print("完了")


if __name__ == "__main__":
    main()
