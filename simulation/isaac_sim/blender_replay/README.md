# 走行と開幕4球のBlender再生

[OB会用の動画と試験条件](../../../output/sim-review/ob-20261219/README.md) の生成手順。Isaac Simや実機の制御は起動しない。記録済みの軌道と物体の位置を、当時のUSDの表示用メッシュに適用する。

## 入力

- 走行は12月19日の**1 kHz版**、`tmp/straight-f405-lab-20261219-night/`。先頭2組の `batches/search-00{0,1}.{json,result.json,npz}`、`batches/inputs/cross20.json`、`control-contract.json`。50 Hz版と混ぜない。
- 開幕は `tmp/four-ball-entry/integration-six-repeat/{trace.jsonl,summary.json}`。11月30日の[統合試験](../README.md#赤側の開幕4球を同じphysxステージで確認)の記録。いずれの生ログもGit外に保管する。
- 走行は11/28の接地用USD、開幕は11/29の低位置LiDAR版とキャッチャー取付補正を合成したUSD。競技フィールドと金網かごは [fields](../fields/README.md) のUSDを使う。部品の向きと形状はCADに従い、光沢・色・照明と走行床の目盛は上映用に調整した。
- 作成環境はUbuntu、Blender 5.2.5 LTS、Isaac Sim用PythonのNumPy、SciPy、OpenUSD、Pillow、imageio-ffmpeg。字幕には Noto Sans CJK JP、Ubuntu Sans と Ubuntu Sans Mono を使用した。

## 再生成

リポジトリ直下から実行する。画像やメッシュと個別シーンは作業フォルダー内に作る。レンダリングは既存の連番をスキップするため、条件を変更したときは新しい作業フォルダーを使う。次の例では完成品と別の場所へ出力する。

```bash
set -eu
src=simulation/isaac_sim/blender_replay
work=$(mktemp -d tmp/blender-replay.XXXXXXXX)
out="$work/export"
py="$HOME/isaacsim-env/bin/python"
export OPENBLAS_NUM_THREADS=1
mkdir -p "$work/checks" "$out"

"$py" "$src/cad_export.py" "$work"
"$py" "$src/replay_data.py" "$work"
for rig in drive opening; do
  blender --background --factory-startup --python-exit-code 1 --python "$src/studio.py" -- "$work" "$rig"
done

# 構図の確認だけならここまでの準備と次のコマンドでよい。
blender --background --factory-startup --python-exit-code 1 --python "$src/director.py" -- \
  "$work" cover cross pickup drop finale --check 1 60 -1 --percent 50 --samples 6

# レンダリングに使うデバイスは環境に合わせて cpu、optix、cuda から選ぶ。
blender --background --factory-startup --python-exit-code 1 --python "$src/director.py" -- \
  "$work" cover --blur --device cpu --samples 20 --animate
blender --background --factory-startup --python-exit-code 1 --python "$src/director.py" -- \
  "$work" module baseline cross offset clear approach pickup lift drop second red09 third red10 around red11 finale \
  --samples 24 --blur --device optix --animate
blender --background --factory-startup --python-exit-code 1 --python "$src/parallel.py" -- \
  "$work" --night tmp/straight-f405-lab-20261219-night --samples 12 --device cpu --animate

blender --background --factory-startup --python-exit-code 1 --python "$src/assemble.py" -- \
  "$work" "$out/swerve-ob.blend"
"$py" "$src/edit.py" "$work" "$out" cover short full drive field parallel
"$py" "$src/verify.py" "$work" "$out" short full drive field parallel
cp output/sim-review/ob-20261219/README.md "$out/"
"$py" "$src/package_show.py" "$work" "$out"
```

`--animate` を省くとキーフレーム付きのシーンだけを保存する。CADと字幕の処理を分離しており、編集用の `.blend` では字幕・速度計・比較棒グラフを除いた3D映像を確認できる。スクリプトが使う `work` は一時データの置き場。フレームの再利用時はファイルの有無だけでなく、版・画角・解像度を確認する。

## 各工程の確認

1. [cad_export.py](cad_export.py) はインスタンスを含むUSDを合成し、表示用の面と材質、リンクの親子関係を取り出す。物理用の代理形状は描画しない。
2. [replay_data.py](replay_data.py) は走行ログのハッシュと条件を照合し、車体中心XY・方位、舵角、輪速、J4/J5/J6を10 ms間隔で読み取る。ログID 1・2・3をCADモジュール2・1・3に対応させる。輪速の積分と歯車比から回転を復元する。開幕は球の保持中心と車体姿勢から3軸を逆算し、共通の順運動学で照合する。
3. [story.py](story.py) で時刻と倍率を指定し、[director.py](director.py) で各カメラと姿勢を記録する。[parallel.py](parallel.py) は同じバッチの48走を並べ替え、各機のXYと方位を独立に再生する。
4. [assemble.py](assemble.py) が同じ版のメッシュを共有し、全カットのシーンストリップを一つのファイルに保存する。再読込後、全フレームを元の位置、関節、球の保持中心と照合する。ログとの描画誤差と、シムそのものの精度は別に評価する。
5. [titles.py](titles.py) と [edit.py](edit.py) で日本語字幕、速度計、各試行の結果を合成する。[verify.py](verify.py) がMP4を最後まで復号し、解像度、時間、フレーム数、各カットの冒頭・中間・末尾と合成前のフレームから再生成した画像の差を確認する。

[package_show.py](package_show.py) は検査済みの動画・タイトル画像・読み上げメモだけを上映用ZIPにまとめる。再計算したファイルのSHA-256が検査記録と一致しない場合は中止する。
