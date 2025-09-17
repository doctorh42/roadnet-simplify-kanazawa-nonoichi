# -*- coding: utf-8 -*-
"""
对现有 GPKG (edges) 运行 neatnet 简化，并用“零位移端点聚合”重建交叉点节点。
依赖: pip install neatnet geopandas shapely fiona networkx

输入:
  IN_GPKG    = ./osm_roads_in_aoi/roads_motorway_trunk_primary_simplified.gpkg
  EDGES_LYR  = "edges"   # 如果不同，可修改；脚本也有自动兜底

输出(与输入同目录):
  *_neat_edges_m.gpkg, *_neat_edges.gpkg,
  *_neat_nodes_m.gpkg, *_neat_nodes.gpkg,
  *_nodes_degree_ge6.csv, *_summary.txt
"""

import os
import fiona
import geopandas as gpd
import networkx as nx
from shapely.geometry import Point, LineString, MultiLineString
import neatnet as nn

# ========= 参数 =========
IN_GPKG   = r"./osm_roads_in_aoi/roads_motorway_trunk_primary_simplified.gpkg"
EDGES_LYR = "edges"      # 若你的线图层不是这个名，可改；脚本也会自动兜底
PROJECT_EPSG = 3857      # 米制坐标（可换为当地更合适的 EPSG）
NEAT_LOOPS  = 2          # neatnet迭代次数(1~2即可)
ROUND_PREC_M = 1.0       # 端点聚合时的坐标“取整”精度(米)
# =======================

# ---------- 小工具 ----------
def iter_lines(geom):
    if geom is None:
        return
    if isinstance(geom, MultiLineString):
        for g in geom.geoms:
            yield g
    elif isinstance(geom, LineString):
        yield geom

def build_nodes_from_edge_endpoints(edges_m: gpd.GeoDataFrame, round_prec_m: float) -> gpd.GeoDataFrame:
    """零位移端点聚合：不移动几何，只按四舍五入后的栅格键聚合端点，计算次数"""
    def key_of(pt: Point):
        return (round(pt.x / round_prec_m) * round_prec_m,
                round(pt.y / round_prec_m) * round_prec_m)

    key_to_point = {}
    edges_uv = []
    for geom in edges_m.geometry:
        for ls in iter_lines(geom):
            coords = list(ls.coords)
            if len(coords) < 2:
                continue
            p0 = Point(coords[0]); p1 = Point(coords[-1])
            ku = key_of(p0); kv = key_of(p1)
            if ku not in key_to_point: key_to_point[ku] = p0
            if kv not in key_to_point: key_to_point[kv] = p1
            edges_uv.append((ku, kv))

    G = nx.Graph()
    for ku, kv in edges_uv:
        G.add_node(ku); G.add_node(kv)
        if ku != kv:
            G.add_edge(ku, kv)

    deg = dict(G.degree())
    rows = [{"degree": int(d), "geometry": key_to_point[k]} for k, d in deg.items()]
    return gpd.GeoDataFrame(rows, crs=edges_m.crs)

# ---------- 读取输入 ----------
in_dir  = os.path.dirname(os.path.abspath(IN_GPKG))
in_stem = os.path.splitext(os.path.basename(IN_GPKG))[0]

layers = fiona.listlayers(IN_GPKG)
layer_to_use = EDGES_LYR if EDGES_LYR in layers else None
if layer_to_use is None:
    # 兜底：找第一个线图层
    for lyr in layers:
        g = gpd.read_file(IN_GPKG, layer=lyr, rows=1)
        if g.geom_type.iloc[0].lower().endswith("linestring"):
            layer_to_use = lyr
            break
if layer_to_use is None:
    raise ValueError(f"在 {IN_GPKG} 里找不到线图层（edges）。可用图层: {layers}")

edges = gpd.read_file(IN_GPKG, layer=layer_to_use)
if edges.empty:
    raise ValueError("读取到的 edges 为空，请检查输入。")

if edges.crs is None:
    raise ValueError("输入图层缺少 CRS；请在 QGIS 中先设定坐标参考系。")

# ---------- 投影到米制 ----------
edges_m_in = edges.to_crs(epsg=PROJECT_EPSG)

# ---------- neatnet 简化 ----------
print(f"Running neatnet.neatify (n_loops={NEAT_LOOPS}) on layer '{layer_to_use}' …")
edges_m_out = nn.neatify(edges_m_in, n_loops=NEAT_LOOPS)

# ---------- 重建交叉点并计算次数 ----------
nodes_m = build_nodes_from_edge_endpoints(edges_m_out, round_prec_m=ROUND_PREC_M)

# ---------- 导出 ----------
out_edges_m = os.path.join(in_dir, f"{in_stem}_neat_edges_m.gpkg")
out_edges_w = os.path.join(in_dir, f"{in_stem}_neat_edges.gpkg")
out_nodes_m = os.path.join(in_dir, f"{in_stem}_neat_nodes_m.gpkg")
out_nodes_w = os.path.join(in_dir, f"{in_stem}_neat_nodes.gpkg")
out_csv     = os.path.join(in_dir, f"{in_stem}_nodes_degree_ge6.csv")
out_txt     = os.path.join(in_dir, f"{in_stem}_summary.txt")

edges_m_out.to_file(out_edges_m, driver="GPKG")
edges_m_out.to_crs(epsg=4326).to_file(out_edges_w, driver="GPKG")
nodes_m.to_file(out_nodes_m, driver="GPKG")
nodes_m.to_crs(epsg=4326).to_file(out_nodes_w, driver="GPKG")

high = nodes_m.to_crs(epsg=4326)
high = high[high["degree"] >= 6].copy()
high["lon"] = high.geometry.x
high["lat"] = high.geometry.y
high[["lon", "lat", "degree"]].to_csv(out_csv, index=False, encoding="utf-8-sig")

# 简要统计
total_km = edges_m_out.length.sum() / 1000.0
with open(out_txt, "w", encoding="utf-8") as f:
    f.write(f"input: {IN_GPKG}\n")
    f.write(f"layer: {layer_to_use}\n")
    f.write(f"project_epsg: {PROJECT_EPSG}\n")
    f.write(f"neat_loops: {NEAT_LOOPS}\n")
    f.write(f"edges_out: {len(edges_m_out)}\n")
    f.write(f"nodes_out: {len(nodes_m)}\n")
    f.write(f"total_length_km (simplified): {total_km:.2f}\n")
    f.write(f"nodes_deg>=6: {len(high)}\n")

print("✅ 完成")
print("输出：")
print("  ", out_edges_m)
print("  ", out_edges_w)
print("  ", out_nodes_m)
print("  ", out_nodes_w)
print("  ", out_csv)
print("  ", out_txt)
