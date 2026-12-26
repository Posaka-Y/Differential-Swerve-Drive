# シミュレーション

- [春ロボ2027の180秒対戦](match_strategy/README.md) — カメラ補正済み開幕から赤青の全試合を再生。搭載権・奪還・異常回復の比較と[作戦帳](../output/sim-review/match-20261226/README.md)。
- [Blenderで走行と開幕4球を再生](isaac_sim/blender_replay/README.md) — 記録済みの姿勢とCADから、上映用動画と編集可能な3Dシーンを生成。
- [Isaac Sim 実行ガイド](isaac_sim/README.md) — USD、足回り、ROS 2、Isaac Lab、上半身の操作。
- [カメラとフィールド](isaac_sim/perception/README.md) — ボールとかごの配置、映像の作成、画像認識。

`simulation/` には実行コードと設定例を置く。ローカルの試行DB、録画、画像、検出結果はGit管理外の `tmp/` に出す。CADの出力と作業用データの場所は [プロジェクト文書索引](../docs/PROJECT_DOCUMENT_INDEX.md) を参照。

- [関東春ロボコン2027 競技フィールド](isaac_sim/fields/README.md) — 競技用USD、図面座標、床材、マーカー、かご。
