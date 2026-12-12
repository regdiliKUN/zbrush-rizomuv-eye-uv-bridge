**简体中文** | [English](README.en.md) | [日本語](README.ja.md)

<p align="center"><img src="docs/images/icon.png" width="120" alt="icon"></p>

<h1 align="center">手办水贴自动展UV</h1>

<p align="center"><b>Figure Decal Auto UV</b> · ZBrush → RizomUV 2024.1</p>

<p align="center">把 ZBrush 里提取的手办水贴（比如眼贴）自动展开 UV，整齐放进 0–1 方框（UDIM 1001），并检查有没有拉伸变形。</p>

<p align="center"><img src="docs/images/main.png" width="860" alt="主界面"></p>

## 它做什么

你在 ZBrush 里遮罩出水贴、提取（Extract）、导出成 OBJ，存进一个文件夹。之后的事它都自动做完：

1. 发现新导出的 OBJ（等文件写完才开始）；
2. 交给 **RizomUV 2024.1** 展开 UV、优化，水贴太弯铺不平时**自动剪开再展开**；
3. 只用单一比例缩放把 UV 放进 0–1 方框，并在方框里排好（绝不把 U、V 分开拉伸去「填满方框」）；
4. 逐个三角形检查拉伸变形、重叠、翻转，用大白话告诉你合不合格；不合格就照实标出来，不会冒充合格；
5. 把带 UV 的 OBJ（文件名末尾带 `_RizomUV`）放进结果文件夹，原来的文件不动。

真实 ZBrush 提取的双眼贴（2.1 万点）一次约 6–25 秒，变形约 3.5%（默认合格标准是 20%）。

## 下载和使用

1. 到 [Releases](../../releases) 下载 `FigureDecalAutoUV-v*.zip`，解压到任意文件夹（路径可以有中文）。
2. 双击 `手办水贴自动展UV.exe`。第一次什么都不用填：
   - 第一次打开时 Windows 如果弹出「Windows 已保护你的电脑」，点「更多信息」→「仍要运行」。这是因为程序没有付费的数字签名，只会弹这一次；
   - 导出文件夹默认 `C:\ZBrushExport`；
   - RizomUV 2024.1 会自动找到（查安装登记、常见位置；找不到时会让你选一次文件夹，之后记住）。
3. 想先看看效果：点右边的 **「用示例眼贴试一下」**，大约半分钟就能看到结果。
4. 日常就是窗口左边的三步：
   - ① 在 ZBrush 里用遮罩选出水贴，点 Tool › SubTool › Extract（Thick 设成 0），再点 Accept；
   - ② 选中提取出的子工具，点 Tool › Export，存到导出文件夹（导出面板里如果有 Txr 按钮，先关掉）；
   - ③ 等十几秒，到结果文件夹拿文件。

选中一条结果，下面会说明原因和下一步怎么做：

<p align="center"><img src="docs/images/failed.png" width="760" alt="失败时的说明"></p>

技术参数（合格标准、自动剪开、UV 间距等）都在「高级设置」里，每项都有说明，一般不用改：

<p align="center"><img src="docs/images/advanced.png" width="520" alt="高级设置"></p>

更详细的说明见 [使用说明.html](使用说明.html)（下载后用浏览器打开）或 [使用说明（纯文本版）.md](使用说明（纯文本版）.md)。

## 需要

- Windows 10 / 11（自带 .NET Framework 4.8，不用另装）。
- **RizomUV 2024.1**：商业软件，请自行购买并安装。本项目不包含 RizomUV 的任何文件。
  它用 RizomUV 自带的 Python 3.10 和 RizomUVLink 接口，所以只认 2024.1，2022、2023 等旧版本不行。
- ZBrush（任意能导出 OBJ 的版本）。

## 目录

```
手办水贴自动展UV.exe          桌面程序（Releases 里提供；也可以自己编译，见下）
① 双击这里启动（浏览器版）.cmd   备用入口：用浏览器打开同样功能的控制面板
使用说明.html / 使用说明（纯文本版）.md
bridge\
  bridge.py                  后台：发现新文件、排队、处理、记录（本机 127.0.0.1:8777）
  bridge_core.py             单个文件的处理流程和合格判定（含自动剪开）
  rzpipeline.py              RizomUV 会话：启动、连接、超时、崩溃后重建
  uvmetrics.py               OBJ 读写和 UV 度量（拉伸、翻转、重叠）
  sample\示例眼贴.obj         示例：真实从 ZBrush 遮罩提取的双眼贴
  app\                       桌面程序源码（C#）、图标、编译脚本；tests\ 里是界面截图工具
  tests\                     度量自检、强曲面测试件、启动器测试等
```

## 自己编译

不需要 Visual Studio，用 Windows 自带的编译器：

```bat
bridge\app\build.cmd "%CD%\手办水贴自动展UV.exe"
```

不带参数时输出到包体根目录的 `FigureDecalAutoUV.exe`。图标由 `bridge\app\make_icon.py` 生成（需要 Pillow）。

## 测试

```bat
python bridge\tests\selftest_metrics.py    &rem 拉伸度量自检（平面=1.0、单轴拉伸 2 倍=2.0 等）
python bridge\tests\test_launcher.py       &rem 备用启动器选路测试
python bridge\tests\gen_curved.py out_dir  &rem 生成强曲面测试件（半圆柱、球冠、深眼贴）
```

## 说明

- 这是个人项目，与 Rizom-Lab、Maxon（ZBrush）没有任何关联；RizomUV、ZBrush 是各自所有者的商标。
- 已知限制：只处理开口的薄片（ZBrush Extract 的默认结果）；带厚度的封闭壳体需要先切开。

## English (short)

Figure Decal Auto UV is a small Windows tool for figure (garage-kit) water-slide decals such as eyes.
It watches a folder for decal OBJs exported from ZBrush, unwraps them with
RizomUV 2024.1 (auto-cutting extra seams when a decal is too curved), packs them into the 0–1 UV tile
with a single uniform scale, checks per-triangle stretch / overlaps / flips, and explains the result in
plain Chinese. Requires your own RizomUV 2024.1 licence. AGPL-3.0 licensed.

## 许可证

[AGPL-3.0](LICENSE)
