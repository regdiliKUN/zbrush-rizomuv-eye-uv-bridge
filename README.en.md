[简体中文](README.md) | **English** | [日本語](README.ja.md)

<p align="center"><img src="docs/images/icon.png" width="120" alt="icon"></p>

<h1 align="center">Figure Decal Auto UV</h1>

<p align="center">「手办水贴自动展UV」 · ZBrush → RizomUV 2024.1</p>

<p align="center">Automatically unwraps figure (garage-kit) water-slide decals extracted in ZBrush, such as eye decals, packs them neatly into the 0–1 tile (UDIM 1001), and checks them for stretching.</p>

<p align="center"><img src="docs/images/main.png" width="860" alt="Main window"></p>

> **Note:** the program's interface and messages are currently in **Chinese**. The steps below tell you which button does what.

## What it does

You mask the decal in ZBrush, Extract it, export it as OBJ and save it into a folder. Everything after that happens automatically:

1. It notices the newly exported OBJ (and waits until the file has finished writing);
2. Hands it to **RizomUV 2024.1** to unwrap and optimise the UVs; if the decal is too curved to lay flat it **automatically cuts extra seams and unwraps again**;
3. Puts the UVs into the 0–1 tile using only a single uniform scale and arranges them in the tile (it never stretches U and V separately to "fill the tile");
4. Checks every triangle for stretching, overlaps and flips, and tells you in plain words whether it passes; if it fails, it says so honestly instead of pretending it passed;
5. Puts the OBJ with UVs (file name ending in `_RizomUV`) into the result folder; the original file is untouched.

A real pair of eye decals extracted from ZBrush (21,000 points) takes about 6–25 s per run, with about 3.5% distortion (the default pass threshold is 20%).

## Download and use

1. Download `FigureDecalAutoUV-v*.zip` from [Releases](../../releases) and unzip it to any folder (paths may contain non-ASCII characters).
2. Double-click `手办水贴自动展UV.exe`. Nothing needs to be filled in the first time:
   - If Windows shows "Windows protected your PC" the first time, click **More info** → **Run anyway**. The program has no paid code-signing certificate; this appears only once;
   - The export folder defaults to `C:\ZBrushExport`;
   - RizomUV 2024.1 is found automatically (via install records and common locations; if it can't be found you choose the folder once, and it is remembered).
3. To see what it does first: click **"用示例眼贴试一下"** (Try the sample eye decal) on the right; you'll see the result in about half a minute.
4. Day to day it's the three steps on the left of the window:
   - ① In ZBrush, mask the decal, click Tool › SubTool › Extract (set Thick to 0), then click Accept;
   - ② Select the extracted SubTool, click Tool › Export and save it into the export folder (if the export panel has a Txr button, turn it off first);
   - ③ Wait a dozen seconds and pick up the file from the result folder.

Select a result and the panel below explains the reason and what to do next:

<p align="center"><img src="docs/images/failed.png" width="760" alt="Explanation when a result fails"></p>

Technical parameters (pass threshold, auto-cutting, UV spacing, etc.) are under "高级设置" (Advanced settings), each with an explanation; normally you don't need to change them:

<p align="center"><img src="docs/images/advanced.png" width="520" alt="Advanced settings"></p>

For more details see [使用说明.html](使用说明.html) (open it in a browser after downloading) or [使用说明（纯文本版）.md](使用说明（纯文本版）.md) (Chinese).

## Requirements

- Windows 10 / 11 (with the built-in .NET Framework 4.8; nothing extra to install).
- **RizomUV 2024.1**: commercial software; please buy and install it yourself. This project contains no RizomUV files.
  It uses RizomUV's bundled Python 3.10 and the RizomUVLink interface, so only 2024.1 works; older versions such as 2022 and 2023 do not.
- ZBrush (any version that can export OBJ).

## Layout

```
手办水贴自动展UV.exe        desktop program (provided in Releases; you can also compile it yourself, see below)
① 双击这里启动（浏览器版）.cmd     alternative entry: opens a control panel with the same features in the browser
使用说明.html / 使用说明（纯文本版）.md   user guide (Chinese)
bridge\
  bridge.py                  back end: detects new files, queues, processes, logs (local 127.0.0.1:8777)
  bridge_core.py             processing flow and pass/fail decision for a single file (including auto-cutting)
  rzpipeline.py              RizomUV session: start, connect, time-outs, rebuild after crashes
  uvmetrics.py               OBJ read/write and UV metrics (stretch, flips, overlaps)
  sample\示例眼贴.obj         sample: a real pair of eye decals mask-extracted from ZBrush
  app\                       desktop program source (C#), icon, build scripts; tests\ has a UI screenshot tool
  tests\                     metric self-tests, strongly curved test parts, launcher tests, etc.
```

## Compile it yourself

No Visual Studio needed; it uses the compiler built into Windows:

```bat
bridge\app\build.cmd "%CD%\手办水贴自动展UV.exe"
```

Without an argument it outputs `FigureDecalAutoUV.exe` in the package root. The icon is generated by `bridge\app\make_icon.py` (requires Pillow).

## Tests

```bat
python bridge\tests\selftest_metrics.py    &rem stretch metric self-test (plane = 1.0, 2x stretch on one axis = 2.0, etc.)
python bridge\tests\test_launcher.py       &rem alternative launcher path-selection test
python bridge\tests\gen_curved.py out_dir  &rem generate strongly curved test parts (half cylinder, spherical cap, deep eye decal)
```

## Notes

- This is a personal project with no affiliation with Rizom-Lab or Maxon (ZBrush); RizomUV and ZBrush are trademarks of their respective owners.
- Known limitation: only open thin sheets (ZBrush Extract's default result) are handled; closed shells with thickness need to be cut open first.

## License

[AGPL-3.0](LICENSE)
