# 一个被忽略了三十年的概率陷阱

基于 **Manim Community Edition** 制作的概率论与数理统计课程视频作业，围绕篮球“热手效应”（The Hot Hand）从 1985 年到 2018 年的统计反转，系统拆解有限样本下的**连串选择偏差（Streak Selection Bias）**。

## 目录结构

```text
.
├── src/
│   ├── narration.py   # 全片 12 场景、41 段旁白（配音文本与字幕文本分离）
│   ├── exact.py       # 前向动态规划精确计算零假设基准 b(n, p, k)
│   ├── simulate.py    # 抛币枚举、精确递推曲线、40 万次蒙特卡洛与替代方案验证
│   ├── hothand.py     # 12 个 Manim 场景与音画同步基类 NarratedScene
│   └── build.py       # 一键并行渲染 → FFmpeg 拼接 → 自动生成并烧录字幕
├── assets/
│   ├── bg.png         # 复古纸纹背景底图
│   ├── images/        # 21 张透明背景剪贴素材 + manifest.json
│   └── real/          # 3 张真实论文 PDF 风格化剪贴图 + README.md
├── audio/             # 已预生成的 41 段旁白 MP3 与时长元数据 durations.json
├── docs/分镜脚本.md    # 全片 12 场景分镜画面、屏显公式与旁白脚本
└── requirements.txt   # Python 依赖清单（仅 manim + numpy）
```

## 环境要求

- **Python 3.12**
- **FFmpeg**
- **LaTeX 发行版**（MiKTeX / TeX Live，供 Manim `MathTex` 渲染公式）
- **字体**：`Noto Serif SC`（思源宋体）与 `Microsoft YaHei`（微软雅黑，Linux/macOS 可在 `src/hothand.py` 中替换为本地中文字体）

## 快速开始

```bash
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\pip install -r requirements.txt
# macOS / Linux:
# source .venv/bin/activate && pip install -r requirements.txt

# 2. 一键渲染完整视频预览（480p15 → output/preview_l.mp4；首次运行会自动先生成 data/sim.json）
.venv\Scripts\python src/build.py -q l

# 3. 一键渲染最终 1080p30 成片（→ output/一个被忽略了三十年的概率陷阱.mp4 + output/字幕.srt）
.venv\Scripts\python src/build.py
```

### 常用可选命令

```bash
# 单独生成模拟与精确递推数据（data/sim.json）
.venv\Scripts\python src/simulate.py

# 单独快速预览某个场景（需先生成 data/sim.json）
.venv\Scripts\python -m manim -pql src/hothand.py Prologue

# 仅重渲染指定场景并重新拼接成片
.venv\Scripts\python src/build.py -q h Prologue CoinTest

# 单独验证精确递推结果 b(n, p, k)
.venv\Scripts\python src/exact.py
```

## 参考文献

- Gilovich, T., Vallone, R., & Tversky, A. (1985). *The Hot Hand in Basketball: On the Misperception of Random Sequences*. Cognitive Psychology, 17(3), 295–314.
- Tversky, A., & Gilovich, T. (1989). *The Cold Facts About the “Hot Hand” in Basketball*. CHANCE, 2(1), 16–21.
- Miller, J. B., & Sanjurjo, A. (2018). *Surprised by the Hot Hand Fallacy? A Truth in the Law of Small Numbers*. Econometrica, 86(6), 2019–2047.
