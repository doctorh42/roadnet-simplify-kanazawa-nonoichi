# 金大实习：金沢道路ネットワーク簡略化と交差点統合 — 使用说明

本项目脚本基于 **OSMnx**，以金泽市为例，对道路网络进行抓取、简化、交叉点合并（多半径对比）以及 **平行边去重（保留最短边）**。输出结果为多个 `.gpkg` 文件，可在 QGIS 等 GIS 软件中进行可视化和后续网络分析。

---

## 1. 功能概览

脚本顺序执行以下步骤：

1. **下载原始道路网络（未简化）**
   - 过滤道路类型：`motorway | trunk | primary | secondary`
   - `simplify=False` 保留原始几何

2. **图简化（删除中间节点）**
   - 调用 `ox.simplify_graph` 删除次数=2 的中间节点
   - 添加每个节点的 **无向度数**

3. **交叉点合并（多半径实验）**
   - 将图投影至 **米制坐标系**
   - 遍历多个半径（如 `25, 35, 45, 55, 75, 95, 200, 300 m`）进行交叉点合并
   - 每个半径输出一份结果

4. **平行边去重（保留最短边）**
   - 在 **米制投影** 下进行平行边去重
   - 同一无向端点对 `{u,v}` 仅保留最短的边
   - 再投回 WGS84 并输出

---

## 2. 目录与主要文件

- `Kanazawa_road_simplification.py`：主脚本（含日语注释）
- 输出目录：`./kanazawa_roads_gpkg/`
  - `kanazawa_m-t-p-s_unsimplified.gpkg` → 原始未简化
  - `kanazawa_m-t-p-s_simplified_deg.gpkg` → 简化+度数
  - `..._intersections_merged_deg_tol{tol}m.gpkg` → 多半径交叉点合并
  - `..._intersections_merged_uniqueedge_deg_tol{tol}m.gpkg` → 合并+平行边去重（保留最短）

---

## 3. 环境与依赖

推荐使用 Conda：

```bash
conda create -n osmnx_env python=3.11
conda activate osmnx_env
conda install -c conda-forge osmnx geopandas shapely pyproj rtree networkx matplotlib tqdm
```

依赖说明：
- `osmnx`：抓取与简化道路网络
- `networkx`：图计算

---

## 4. 参数配置

脚本顶部可修改：

```python
PLACE_NAME   = "金沢市, 石川県, 日本"   # 区域
CUSTOM_FILTER= '["highway"~"motorway|trunk|primary|secondary"]'  # 道路类型
OUTDIR       = "./kanazawa_roads_gpkg"  # 输出目录
TOL_LIST     = [25, 35, 45, 55, 75, 95, 200, 300]  # 半径（米）
```

---

## 5. 运行方法

```bash
python Kanazawa_road_simplification.py
```

脚本会依次输出：
- 原始图（未简化）
- 简化图（删除中间节点，附带度数）
- 多半径交叉点合并结果
- 平行边去重后的结果

---

## 6. 输出文件解释

| 文件名示例 | 含义 | 用途 |
|------------|------|------|
| `kanazawa_m-t-p-s_unsimplified.gpkg` | 原始网络（未简化） | 与简化后结果对照 |
| `kanazawa_m-t-p-s_simplified_deg.gpkg` | 删除中间节点+度数 | 后续合并的基础 |
| `..._merged_deg_tol25m.gpkg` | 25m 半径合并 | 精细化交叉点合并 |
| `..._merged_deg_tol95m.gpkg` | 95m 半径合并 | 中尺度合并 |
| `..._merged_deg_tol300m.gpkg` | 300m 半径合并 | 大范围合并 |
| `..._merged_uniqueedge_deg_tol{tol}m.gpkg` | 在 tol 下去重平行边（保留最短） | 网络规整化，避免重复边 |

---

## 7. 核心函数说明

### `add_undirected_degree(G, attr_name="degree")`
- 转为无向图并去重边
- 计算节点无向度数并写入属性

### `collapse_parallel_edges_keep_one(G, keep="shortest")`
- 按 `{u,v}` 对分组
- 比较 `geometry.length`
- 默认保留 **最短边**

> 注意：必须在 **投影坐标（米制）** 下运行，否则长度计算会变成“度”。

---

## 8. 使用建议

- 在 QGIS 中加载不同 tol 的结果文件，比较节点/边数变化
- 合并半径过大可能导致过度合并，应根据实际道路尺度选择
- 去平行边有助于减少冗余，提高后续指标（如平均度数、路径长度）的准确性


