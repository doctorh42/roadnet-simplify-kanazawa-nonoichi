# 使用 neatnet 进行道路简化 — 说明

本脚本 (`kanazawa_neatnet.py`) 使用 **neatnet** 对金泽市的道路数据进行简化，并结合 OSMnx、GeoPandas 等工具输出多份结果文件。

---

## 1. 功能流程

1. **抓取原始道路网络**
   - 使用 OSMnx 获取金泽市的道路数据
   - 道路类型过滤：`motorway|trunk|primary|secondary`
   - 保持未简化的原始几何

2. **neatnet 简化**
   - 将原始道路转换为 **米制投影**
   - 调用 `neatnet.neatify` 进行道路线几何简化
   - 可设置迭代次数 `NEAT_LOOPS`（推荐 1–2）

3. **零偏移重建交叉口节点**
   - 从简化后线段的**端点**直接构建节点
   - 用 `ROUND_PREC_M`（米）进行“端点归并”（坐标网格化）
   - 计算每个节点的 degree（次数）
   - 保持“零偏移”，即不移动端点

4. **导出结果**
   - 简化后的道路线（米制 + WGS84）
   - 交叉口节点（米制 + WGS84）
   - 度数 ≥ 6 的节点清单（CSV）
   - 一份统计摘要（summary.txt）

---

## 2. 参数配置

脚本顶部可调整：

```python
PLACE = "金沢市, 石川県, 日本"         # 目标区域
OUTDIR = "./kanazawa_neatnet"          # 输出目录
CUSTOM_FILTER = '["highway"~"motorway|trunk|primary|secondary"]'
NEAT_LOOPS = 2       # neatnet 简化迭代次数
ROUND_PREC_M = 1.0   # 端点归并精度（米）
PROJECT_EPSG = 3857  # 投影坐标系（米制）
```

---

## 3. 环境依赖

脚本中直接使用的库：  
- `osmnx`
- `geopandas`
- `shapely`
- `neatnet`
- `networkx`

推荐使用 Conda 环境：

```bash
conda create -n neatnet_env python=3.11
conda activate neatnet_env
conda install -c conda-forge osmnx geopandas shapely pyproj rtree networkx pandas
pip install neatnet
```

---

## 4. 运行方法

```bash
python kanazawa_neatnet.py
```

运行后会生成以下文件：

| 文件名 | 坐标系 | 含义 |
|--------|--------|------|
| `kanazawa_raw.gpkg` | WGS84 | 原始未简化的节点和边 |
| `kanazawa_neatnet_edges_m.gpkg` | 米制 | neatnet 简化后的线 |
| `kanazawa_neatnet_edges.gpkg` | WGS84 | neatnet 简化后的线（投影回 WGS84） |
| `kanazawa_neatnet_nodes_m.gpkg` | 米制 | 由简化后线段端点生成的交叉口节点 + 度数 |
| `kanazawa_neatnet_nodes.gpkg` | WGS84 | 同上（WGS84 坐标系） |
| `nodes_degree_ge6.csv` | WGS84 | 度数 ≥ 6 的节点清单 |
| `summary.txt` | - | 总结统计（边数、长度、节点情况等） |

---

## 5. 注意事项

- neatnet 简化只作用于 **道路线几何**，不是图结构。
- 零偏移节点重建避免了“节点平移”，保证几何位置真实。
- 如 `nodes_degree_ge6.csv` 为空，说明当前区域没有度数 ≥ 6 的节点。
- OpenMP 相关的 RuntimeWarning（红色提示）一般不影响结果，可忽略。
