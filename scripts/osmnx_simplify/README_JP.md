# 金大インターン：金沢道路ネットワーク簡略化と交差点統合 — 使用説明

このスクリプトは **OSMnx** を利用し、金沢市の道路ネットワークを取得・簡略化し、複数半径で交差点を統合し、さらに **平行辺を削除（最短辺を保持）** します。出力は複数の `.gpkg` ファイルで、QGIS などの GIS ソフトで可視化・解析可能です。

---

## 1. 処理概要

スクリプトは次の順序で処理します：

1. **元データ（未簡略化）の取得**
   - 道路タイプ：`motorway | trunk | primary | secondary`
   - `simplify=False` で生の形状を保持

2. **グラフ簡略化（中間ノード削除）**
   - `ox.simplify_graph` を使用し次数=2 のノードを削除
   - 各ノードに **無向次数** を付与

3. **交差点統合（複数半径）**
   - グラフを **メートル座標系** に投影
   - `25, 35, 45, 55, 75, 95, 200, 300 m` の半径で交差点統合を実施
   - 各半径で結果を出力

4. **平行辺削除（最短辺保持）**
   - 投影座標で平行辺を削除
   - `{u,v}` 間で最短の辺を保持
   - WGS84 に戻して保存

---

## 2. ディレクトリと主要ファイル

- `Kanazawa_road_simplification.py`：メインスクリプト（日文コメント付き）
- 出力先：`./kanazawa_roads_gpkg/`
  - `kanazawa_m-t-p-s_unsimplified.gpkg` → 元データ（未簡略化）
  - `kanazawa_m-t-p-s_simplified_deg.gpkg` → 簡略化+次数
  - `..._intersections_merged_deg_tol{tol}m.gpkg` → 交差点統合結果
  - `..._intersections_merged_uniqueedge_deg_tol{tol}m.gpkg` → 統合+平行辺削除（最短保持）

---

## 3. 環境依存関係

Conda 推奨：

```bash
conda create -n osmnx_env python=3.11
conda activate osmnx_env
conda install -c conda-forge osmnx geopandas shapely pyproj rtree networkx matplotlib tqdm
```

依存ライブラリ：
- `osmnx`：道路ネットワーク取得・簡略化
- `networkx`：グラフ計算


---

## 4. パラメータ設定

スクリプト冒頭で設定可能：

```python
PLACE_NAME   = "金沢市, 石川県, 日本"
CUSTOM_FILTER= '["highway"~"motorway|trunk|primary|secondary"]'
OUTDIR       = "./kanazawa_roads_gpkg"
TOL_LIST     = [25, 35, 45, 55, 75, 95, 200, 300]
```

---

## 5. 実行方法

```bash
python Kanazawa_road_simplification.py
```

処理結果：
- 元データ（未簡略化）
- 簡略化データ（次数付き）
- 複数半径の交差点統合結果
- 平行辺削除後の結果（最短保持）

---

## 6. 出力ファイル解説

| ファイル名例 | 意味 | 用途 |
|--------------|------|------|
| `..._unsimplified.gpkg` | 元データ（未簡略化） | 簡略化後との比較 |
| `..._simplified_deg.gpkg` | 簡略化+次数 | 交差点統合の基盤 |
| `..._merged_deg_tol25m.gpkg` | 半径 25m 統合 | 細かい交差点統合 |
| `..._merged_deg_tol95m.gpkg` | 半径 95m 統合 | 中規模統合 |
| `..._merged_deg_tol300m.gpkg` | 半径 300m 統合 | 広範囲統合 |
| `..._uniqueedge_deg_tol{tol}m.gpkg` | 平行辺削除（最短保持） | 冗長削減・ネットワーク整理 |

---

## 7. 核心関数

### `add_undirected_degree(G, attr_name="degree")`
- 無向化・平行辺除去
- ノードの無向次数を計算し属性に追加

### `collapse_parallel_edges_keep_one(G, keep="shortest")`
- `{u,v}` ごとにグループ化
- `geometry.length` で比較
- デフォルトは **最短辺を保持**

> 注意：必ず **メートル座標** 上で実行すること。WGS84（緯度経度）では距離が「度」として計算され誤差が大きい。

---

## 8. 利用上の注意

- QGIS で複数の tol の結果を重ね、交差点統合の度合いを比較可能
- tol が大きすぎると過剰に統合されるので注意
- 平行辺削除は指標計算の精度向上に有効
