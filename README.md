# Sky Fighter 2

<p align="center">
  <img src="screenshots/01_title.png" alt="Sky Fighter 2 title screen" width="280">
</p>

<p align="center">
  <strong>A 22-stage vertical shooter for Android.</strong><br>
  10 fighters &middot; 18 skins &middot; 4 difficulty levels &middot; built with Python, pygame, and Grok
</p>

Sky Fighter 2 is a portrait shmup you can sideload as an APK or run on a desktop with Python. Every sprite, background, and sound is drawn or synthesized in code — there are no external art or audio files.

**Current version: [v2.2.0](https://github.com/kojihis0803-dev/sky-fighter-2/releases/tag/v2.2.0)**

## Screenshots

<p align="center">
  <img src="screenshots/02_select_page1_NORMAL.png" alt="World 1 stage select" width="150">
  <img src="screenshots/02_select_page2_NORMAL.png" alt="World 2 stage select" width="150">
  <img src="screenshots/03_hangar.png" alt="Hangar and upgrades" width="150">
  <img src="screenshots/05_skins.png" alt="Skin select" width="150">
</p>
<p align="center">
  <img src="screenshots/stage01_play.png" alt="Stage 1 gameplay" width="150">
  <img src="screenshots/stage01_boss.png" alt="Stage 1 boss" width="150">
  <img src="screenshots/stage20_boss.png" alt="Stage 20 final-world boss" width="150">
  <img src="screenshots/skill_nova.png" alt="NOVA using the Hellfire skill" width="150">
</p>

<p align="center">
  <img src="screenshots/_sheet_new_fighters_hangar.png" alt="Hangar pages for the six skill fighters" width="720">
</p>

## Features

- **22 stages** — World 1 (10 stages), World 2 (10 stages), and two Extra boss-rush stages that chain earlier bosses together
- **Unique bosses** on every stage, including mid-bosses and multi-phase final encounters (one World 2 boss even pulls the player in)
- **10 fighters** — FALCON, VIPER, TITAN, and PHANTOM, plus six specialists with their own weapons and special skills:
  - **NOVA** — heavy spread cannon / Hellfire
  - **AEGIS** — armored tank / Mirror Barrier (reflects enemy shots)
  - **CHRONO** — rapid needles and homing rounds / Time Slow
  - **STORM** — chaining lightning / Thunder God
  - **DRAKE** — explosive fireballs / Dragon Breath (burns bullets)
  - **SINGULARITY** — gravity shots / Black Hole
- **18 skins** that change the ship's colors, bullet tint, and engine trail (some are bought with coins, others unlock by clearing stages or difficulties)
- **4 difficulties** — EASY, NORMAL, HARD, and INSANE (stars and high scores are tracked per difficulty)
- **Hangar upgrades** — spend coins on lives, bombs, starting power, missiles, a magnet, and shields
- Pause, boss health bars, warning cues, optional sound, and a skill button beside the bomb button

### Controls

**Android:** drag to move, hold to fire automatically, **BOMB** in the lower right, **SKILL** just to its left (when the gauge is ready).

**Desktop:** arrow keys or WASD to move, Space / Z to shoot, B / X / Shift to bomb, C / V to use a skill.

## Built with Grok

This game was built with **Grok Bot**, an AI assistant. Grok wrote the Python / pygame code and packaged it as an Android APK with Buildozer. I directed the design and kept iterating from playtests with friends. Their feedback is what shaped the version history:

| Version | What changed and why |
| --- | --- |
| **v2.0.0** | The sequel: 10 stages, 4 ships, a hangar, and new power-ups |
| **v2.1.0** | Friends said v2.0 was too easy, and asked for more stages and skins. Added four difficulty levels, 12 more stages (22 total, including boss rushes), and 18 skins |
| **v2.2.0** | Friends asked for stronger characters. Added six new fighters, each with a unique weapon and a special skill |

## Install (Android)

1. Open the **[v2.2.0 Release](https://github.com/kojihis0803-dev/sky-fighter-2/releases/tag/v2.2.0)** and download `SkyFighter2_v2.2.0.apk`.
2. Open the file on your phone. Android may ask you to allow installs from that source — permit it just for this install.
3. Tap Install, then Open.

It is a standalone app (package `org.kilonova.skyfighter2`), so it will not replace other games on the device. Updating from v2.0.0 or v2.1.0 keeps your save data. Uninstalling erases it.

Requires Android 7.0 or later (API 24+). Built for `arm64-v8a` and `armeabi-v7a`.

## Run on a computer

```bash
pip install pygame
python main.py
```

## Build the APK

The Android package is built with [Buildozer](https://buildozer.readthedocs.io/) (python-for-android, SDL2 bootstrap) on Linux.

- OpenJDK 21
- Android NDK r25b (Buildozer downloads the SDK/NDK on the first run)
- Python dependencies are pinned in `buildozer.spec` because the pygame recipe fails on newer Python:
  `python3==3.10.14,hostpython3==3.10.14,pygame`

```bash
pip install buildozer
buildozer android debug
```

The APK is written to `bin/`. Debug builds are signed with the standard Android debug keystore, so you can overwrite an earlier debug install.

## Tech stack

- Python 3.10 and pygame
- Procedural graphics and sound (no image or audio asset packs)
- Buildozer / python-for-android for the APK
- Save data in `ANDROID_PRIVATE` on the device, or next to `main.py` on desktop

## License

Source in this repository is provided for viewing and building the game. Please do not republish the APK under a different name without permission.

---

# スカイファイター2

<p align="center">
  <img src="screenshots/01_title.png" alt="スカイファイター2のタイトル画面" width="280">
</p>

Android 向けの縦スクロールシューティングです。ステージ 22 面、機体 10 機、スキン 18 種類、難易度は 4 段階。Python と pygame、そして Grok で作りました。スプライト、背景、効果音はすべてプログラムで描画・生成しています。

**現行版: [v2.2.0](https://github.com/kojihis0803-dev/sky-fighter-2/releases/tag/v2.2.0)**

## スクリーンショット

上の英語セクションと同じ画像を掲載しています。

## 特徴

- **ステージ 22 面** — WORLD 1（10 面）、WORLD 2（10 面）、過去のボスと連戦する EXTRA ボスラッシュが 2 本
- 各面に専用ボス。中ボスや複数段階の戦闘あり（WORLD 2 には自機を吸い寄せるボスも）
- **機体 10 機** — FALCON、VIPER、TITAN、PHANTOM に加え、専用武器と必殺技を持つ 6 機:
  - **NOVA** — 広範囲の重砲 / ヘルファイア
  - **AEGIS** — 高耐久 / ミラーバリア（敵弾を反射）
  - **CHRONO** — 連射する針弾と追尾弾 / タイムスロー
  - **STORM** — 連鎖する稲妻 / サンダーゴッド
  - **DRAKE** — 爆発する火球 / ドラゴンブレス（敵弾を焼き消す）
  - **SINGULARITY** — 重力弾 / ブラックホール
- **スキン 18 種類** — 機体の色、弾の色、エンジンの軌跡が変化。コイン購入と、ステージ / 難易度クリアで解放
- **難易度 4 段階** — EASY / NORMAL / HARD / INSANE（星とハイスコアは難易度ごとに保存）
- **ハンガー** — コインで残機、ボム、初期ショット、ミサイル、マグネット、シールドを強化
- 一時停止、ボスの体力バー、WARNING 演出、音声の ON/OFF、ボムの隣のスキルボタン

### 操作

**Android:** ドラッグで移動、押し続けで自動連射、右下の **BOMB**、その左の **SKILL**（ゲージが溜まると使用可）。

**パソコン:** 矢印キーまたは WASD で移動、スペース / Z でショット、B / X / Shift でボム、C / V でスキル。

## Grok で作りました

このゲームは、AI アシスタントの **Grok Bot** と一緒に作りました。コード（Python / pygame）と Android APK へのパッケージ（Buildozer）は Grok が担当し、デザインの方針は私が指示しています。友達に遊んでもらった感想が、バージョンアップのきっかけです。

| バージョン | 内容 |
| --- | --- |
| **v2.0.0** | 続編の初版。ステージ 10 面、機体 4 機、ハンガーと新しいパワーアップ |
| **v2.1.0** | 「簡単すぎる」「ステージとスキンを増やして」という声を受けて、難易度 4 段階、ステージ 12 面追加（ボスラッシュ込みで全 22 面）、スキン 18 種類を追加 |
| **v2.2.0** | 「強いキャラクターを増やして」という声を受けて、専用武器と必殺技を持つ新機体 6 機を追加 |

## インストール（Android）

1. **[v2.2.0 のリリース](https://github.com/kojihis0803-dev/sky-fighter-2/releases/tag/v2.2.0)** から `SkyFighter2_v2.2.0.apk` をダウンロードします。
2. スマホでファイルを開きます。「提供元不明のアプリを許可」と出たら、今回使うアプリだけ許可してください。
3. インストールして開きます。

パッケージ名は `org.kilonova.skyfighter2` で、端末内の別ゲームを上書きしません。v2.0.0 / v2.1.0 からの上書きインストールではセーブが残ります。アンインストールすると消えます。

Android 7.0 以降（API 24+）。対応 ABI は `arm64-v8a` と `armeabi-v7a` です。

パソコンでの起動方法と APK のビルド手順は、上の英語セクションと同じです。
