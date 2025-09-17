# -*- coding: utf-8 -*-
import os
import pandas as pd
import geopandas as gpd
import osmnx as ox
import networkx as nx

# ========= 路径设置 =========
IN_GPKG   = r"./osm_roads_in_aoi/roads_motorway_trunk_primary.gpkg"
NODES_LYR = "nodes"
EDGES_LYR = "edges"
OUTDIR    = r"./osm_roads_in_aoi"
OUT_GPKG  = os.path.join(OUTDIR, "roads_motorway_trunk_primary_simplified.gpkg")
# ===========================

ox.settings.use_cache = True
ox.settings.log_console = True

print("OSMnx version:", ox.__version__)
print("读取 nodes/edges 图层 …")
nodes = gpd.read_file(IN_GPKG, layer=NODES_LYR)
edges = gpd.read_file(IN_GPKG, layer=EDGES_LYR)

# —— CRS 统一到 WGS84 —— #
if nodes.crs is None or nodes.crs.to_epsg() != 4326:
    nodes = nodes.to_crs(epsg=4326)
if edges.crs is None or edges.crs.to_epsg() != 4326:
    edges = edges.to_crs(epsg=4326)

# —— 修复 nodes 索引（osmid/node_id/id 任一）—— #
if nodes.index.name not in ("osmid", "node_id", "id"):
    if "osmid" in nodes.columns:
        nodes = nodes.set_index("osmid")
    elif "node_id" in nodes.columns:
        nodes = nodes.set_index("node_id")
    elif "id" in nodes.columns:
        nodes = nodes.set_index("id")
    else:
        raise ValueError("nodes 图层缺少节点ID列（osmid/node_id/id）")

# —— 修复 edges MultiIndex：(u, v, key) —— #
if not {"u", "v"}.issubset(edges.columns):
    raise ValueError("edges 图层缺少 u/v 列，无法重建拓扑")

if "key" not in edges.columns:
    edges["key"] = edges.groupby(["u", "v"]).cumcount()

# 类型统一
for c in ["u", "v", "key"]:
    edges[c] = edges[c].astype(str)
    if edges[c].str.fullmatch(r"-?\d+").all():
        edges[c] = edges[c].astype("int64")

# 让 nodes.index 与 edges[u,v] 类型一致
if pd.api.types.is_integer_dtype(edges["u"]):
    if not pd.api.types.is_integer_dtype(nodes.index):
        nodes.index = nodes.index.astype("int64")
else:
    nodes.index = nodes.index.astype(str)
    edges["u"] = edges["u"].astype(str)
    edges["v"] = edges["v"].astype(str)

edges = edges.set_index(["u", "v", "key"])
edges.index = edges.index.set_names(["u", "v", "key"])

print("由 nodes/edges 构建图 …")
G = ox.graph_from_gdfs(nodes, edges)

# —— 去除孤立节点（用 NetworkX，兼容各版本）—— #
iso = list(nx.isolates(G))
if iso:
    G.remove_nodes_from(iso)

print("进行 simplify_graph 简化（去掉度数=2中间点） …")
# 旧版本不支持 strict / remove_rings 参数
G_simpl = ox.simplify_graph(G)

# —— 导出为 GPKG —— #
nodes_s, edges_s = ox.graph_to_gdfs(G_simpl, nodes=True, edges=True, fill_edge_geometry=True)

# 确保有长度字段：若无 length，则计算米单位长度
if "length" not in edges_s.columns or edges_s["length"].isna().all():
    edges_s["length_m"] = edges_s.to_crs(3857).geometry.length
else:
    edges_s.rename(columns={"length": "length_m"}, inplace=True)

nodes_s["simplified"] = True
edges_s["simplified"] = True

os.makedirs(OUTDIR, exist_ok=True)
nodes_s.to_file(OUT_GPKG, layer="nodes", driver="GPKG")
edges_s.to_file(OUT_GPKG, layer="edges", driver="GPKG")

print(f"✅ 简化完成！节点: {len(nodes_s)}  边: {len(edges_s)}")
print(f"输出：{OUT_GPKG}")
