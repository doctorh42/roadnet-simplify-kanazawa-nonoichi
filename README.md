# Roadnet Simplify Kanazawa-Nonoichi

本リポジトリは、2025年9月に金沢大学でのインターンシップ期間中に行った **道路ネットワークの簡略化と融合実験** をまとめたものです。  
内容は大きく3つの部分に分かれており、それぞれ独立したフォルダと詳細な説明ドキュメントを含んでいます。

---

## プロジェクト構成

- **`buffer_merge/`**  
  - 内容：金沢市と野々市市など、2つのエリア間の道路データの融合を検証。  
  - 方法：**バッファ (buffer)** を利用し、異なる半径で融合結果を比較。  

- **`osmnx_simplify/`**  
  - 内容：**OSMnx** による道路ネットワークの処理。  
  - 方法：金沢市の道路データを取得 → 簡略化（次数=2 ノード削除） → 交差点統合（複数半径） → 一方通行道路の処理。  

- **`neatnet/`**  
  - 内容：**neatnet** アルゴリズムを用いた道路簡略化の試行。  
  - 方法：元の道路ジオメトリを簡略化し、端点から交差点ノードを再構築。  

---

## 使い方

環境を作成（Conda 推奨）：
   ```bash
   conda create -n roadnet_env python=3.11
   conda activate roadnet_env
   conda install -c conda-forge osmnx geopandas shapely pyproj rtree networkx pandas
   pip install neatnet
   ```

各フォルダに移動し、同梱されている **README.md** または説明書に従ってスクリプトを実行：
   ```bash
   cd osmnx_simplify
   python kanazawa_simplify.py
   ```

---

## 詳細ドキュメント
- 各サブフォルダには、パラメータ設定・実行方法・出力ファイル内容を解説した **README.md** が含まれています。  
- 生成された `.gpkg` ファイルは、QGIS などの GIS ソフトで読み込み、異なる手法による簡略化・融合結果を視覚的に比較することを推奨します。
