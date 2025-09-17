# -*- coding: utf-8 -*-
import os
import osmnx as ox
import geopandas as gpd
from shapely.geometry import Polygon, MultiPolygon

# ========= 参数区（按需修改） =========
AOI_FILE = "./tokyo_c4.gpkg"      # 你的多边形文件（GeoJSON/GPKG 都行）
OUTDIR   = "./osm_roads_in_aoi"         # 输出目录
OUT_GPKG = os.path.join(OUTDIR, "roads_motorway_trunk_primary.gpkg")

# 是否对面做米制缓冲（例如包含更多边界外的连接路段，单位：米）
# 0 表示不缓冲；比如可以设成 1000 表示向外 1km
BUFFER_METERS = 1000

# 仅抓取这些道路类型（含 link 连接）
CUSTOM_FILTER = '["highway"~"motorway|motorway_link|trunk|trunk_link|primary|primary_link"]'

# OSMnx 设置
ox.settings.use_cache = True
ox.settings.log_console = True
ox.settings.timeout = 180
# ====================================

os.makedirs(OUTDIR, exist_ok=True)

# 1) 读取多边形
aoi = gpd.read_file(AOI_FILE)
if aoi.crs is None or aoi.crs.to_epsg() != 4326:
    aoi = aoi.to_crs(epsg=4326)

geom = aoi.unary_union
if isinstance(geom, (MultiPolygon, Polygon)) is False:
    raise ValueError("AOI 不是 Polygon / MultiPolygon，请检查输入文件。")

# 2) 可选：做米制缓冲来扩大抓取范围（例如包含更多“连接部分”）
if BUFFER_METERS and BUFFER_METERS > 0:
    # 临时投影到米制坐标 -> 缓冲 -> 再投回 4326
    aoi_m = gpd.GeoSeries([geom], crs=4326).to_crs(epsg=3857)
    aoi_buf_m = aoi_m.buffer(BUFFER_METERS)
    geom = aoi_buf_m.to_crs(epsg=4326).iloc[0]

# 3) 按面抓取道路
#    - network_type="drive"：汽车可行道路
#    - custom_filter：仅 motorway/trunk/primary 及 *_link
#    - retain_all=True：保留可能不连通的所有子图
#    - truncate_by_edge=True：只要有交集就保留整条边（避免硬截断）
G = ox.graph_from_polygon(
    geom,
    network_type="drive",
    custom_filter=CUSTOM_FILTER,
    retain_all=True,
    simplify=True,
    truncate_by_edge=True
)

# 4) 导出为 GeoDataFrame 并保存
nodes, edges = ox.graph_to_gdfs(G, nodes=True, edges=True, fill_edge_geometry=True)

# 建议附上来源与参数记录
nodes = nodes.copy()
edges = edges.copy()
nodes["source"] = "OSM / Overpass"
edges["source"] = "OSM / Overpass"
edges["highway_sel"] = "motorway(+_link) | trunk(+_link) | primary(+_link)"

# 保存到 GPKG（两个图层）
nodes.to_file(OUT_GPKG, layer="nodes", driver="GPKG")
edges.to_file(OUT_GPKG, layer="edges", driver="GPKG")

print(f"✅ 完成！节点数: {len(nodes)}  边数: {len(edges)}")
print(f"输出文件: {OUT_GPKG}")
