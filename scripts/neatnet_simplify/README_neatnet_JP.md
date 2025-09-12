# neatnet を用いた道路簡略化 — 説明

本スクリプト (`kanazawa_neatnet.py`) は **neatnet** を用いて金沢市の道路データを簡略化し、OSMnx・GeoPandas などのツールと組み合わせて複数の成果ファイルを出力します。

---

## 1. 処理フロー

1. **元の道路ネットワーク取得**
   - OSMnx で金沢市の道路データを取得
   - 対象道路タイプ：`motorway|trunk|primary|secondary`
   - 未簡略化の元データを保持

2. **neatnet による簡略化**
   - 元の道路を **メートル座標系** に変換
   - `neatnet.neatify` を実行し道の線形を簡略化
   - `NEAT_LOOPS`（反復回数、推奨 1–2）を指定可能

3. **ゼロオフセットで交差点ノード再構築**
   - 簡略化後の線分端点からノードを構築
   - `ROUND_PREC_M`（メートル）で端点を「丸め」同一ノードに統合
   - 各ノードの次数を計算
   - 端点位置を移動せず（ゼロオフセット）

4. **結果出力**
   - 簡略化後の道路（メートル座標 + WGS84）
   - 交差点ノード（メートル座標 + WGS84）
   - 次数 ≥ 6 のノードリスト（CSV）
   - サマリー統計（summary.txt）

---

## 2. パラメータ設定

スクリプト冒頭で設定可能：

```python
PLACE = "金沢市, 石川県, 日本"
OUTDIR = "./kanazawa_neatnet"
CUSTOM_FILTER = '["highway"~"motorway|trunk|primary|secondary"]'
NEAT_LOOPS = 2       # neatnet 簡略化反復回数
ROUND_PREC_M = 1.0   # 端点統合の精度（メートル）
PROJECT_EPSG = 3857  # 投影座標系（メートル）
```

---

## 3. 環境依存関係

スクリプト内で直接使用しているライブラリ：  
- `osmnx`
- `geopandas`
- `shapely`
- `neatnet`
- `networkx`

Conda 環境の利用を推奨：

```bash
conda create -n neatnet_env python=3.11
conda activate neatnet_env
conda install -c conda-forge osmnx geopandas shapely pyproj rtree networkx pandas
pip install neatnet
```

---

## 4. 実行方法

```bash
python kanazawa_neatnet.py
```

実行後、以下のファイルが `OUTDIR` に生成されます：

| ファイル名 | 座標系 | 内容 |
|------------|--------|------|
| `kanazawa_raw.gpkg` | WGS84 | 未簡略化の元データ（ノード + エッジ） |
| `kanazawa_neatnet_edges_m.gpkg` | メートル座標 | neatnet 簡略化後の道路線 |
| `kanazawa_neatnet_edges.gpkg` | WGS84 | neatnet 簡略化後の道路線（WGS84 に変換） |
| `kanazawa_neatnet_nodes_m.gpkg` | メートル座標 | 簡略化後線分端点から生成された交差点ノード + 次数 |
| `kanazawa_neatnet_nodes.gpkg` | WGS84 | 同上（WGS84 座標系） |
| `nodes_degree_ge6.csv` | WGS84 | 次数 ≥ 6 のノードリスト |
| `summary.txt` | - | サマリー統計（エッジ数、総延長 km、ノード情報など） |

---

## 5. 注意事項

- neatnet は **道路の線形ジオメトリ** のみに作用し、グラフ構造には直接作用しません。
- ノード再構築は「ゼロオフセット」で行い、座標を移動させません。
- `nodes_degree_ge6.csv` が空の場合、その地域に次数 ≥ 6 の交差点が存在しないことを意味します。
- OpenMP に関する RuntimeWarning（赤字）は通常結果に影響しません。無視可能です。
