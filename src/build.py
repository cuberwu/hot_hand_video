"""一键构建：渲染全部场景 → 拼接 → 生成字幕 → 烧录字幕 → 输出成片。

用法：
    python src/build.py            # 1080p30 成片
    python src/build.py -q l       # 480p15 快速预览
    python src/build.py -q h Intro CoinPuzzle   # 只重渲染指定场景，再重新拼接
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from narration import SCENES, SUB as TEXT  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
OUT = ROOT / "output"
PY = sys.executable
QUALITY = {"l": ("-ql", "480p15"), "m": ("-qm", "720p30"), "h": ("--resolution", "1920,1080")}


def run(cmd, **kw):
    print(">", " ".join(str(c) for c in cmd))
    subprocess.run(cmd, check=True, **kw)


def probe(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def vid_path(scene: str, q: str) -> Path:
    folder = "1080p30" if q == "h" else QUALITY[q][1]
    return BUILD / f"m_{scene}" / "videos" / "hothand" / folder / f"{scene}.mp4"


def render_all(scenes, q: str, jobs: int = 4):
    """并行渲染；每个场景用独立的 media_dir，避免 LaTeX 缓存文件互相占用。"""
    from concurrent.futures import ThreadPoolExecutor
    (BUILD / "logs").mkdir(parents=True, exist_ok=True)

    def one(scene):
        cmd = [PY, "-m", "manim", "render", str(ROOT / "src" / "hothand.py"), scene, "--disable_caching",
               "--media_dir", str(BUILD / f"m_{scene}"), "-o", scene]
        cmd += ["--resolution", "1920,1080", "--frame_rate", "30"] if q == "h" else [QUALITY[q][0]]
        with open(BUILD / "logs" / f"{scene}.log", "wb") as f:
            r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT)
        log = (BUILD / "logs" / f"{scene}.log").read_bytes().decode("gbk", "replace")
        warns = [l.strip() for l in log.splitlines() if "[警告]" in l or "[滞后]" in l]
        return scene, r.returncode, warns

    with ThreadPoolExecutor(jobs) as ex:
        for scene, code, warns in ex.map(one, scenes):
            print(f"[渲染] {scene} exit={code}", *warns, sep="\n  ")
            if code:
                raise SystemExit(f"{scene} 渲染失败，见 build/logs/{scene}.log")


def split_sub(text: str, limit: int = 22):
    parts = [p for p in re.split(r"(?<=[。！？；])(?![”’」])|(?<=[。！？；][”’」])", text) if p.strip()]
    out = []
    for p in parts:
        if len(p) <= limit:
            out.append(p)
            continue
        buf = ""
        for piece in re.split(r"(?<=[，：、])", p):
            if buf and len(buf) + len(piece) > limit:
                out.append(buf)
                buf = piece
            else:
                buf += piece
        if buf:
            out.append(buf)
    return [s.strip().rstrip("，；：、。") for s in out if s.strip()]


def ts(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def make_srt(offsets: dict[str, float]) -> str:
    lines, n = [], 1
    for scene in SCENES:
        tl = json.loads((BUILD / "timeline" / f"{scene}.json").read_text(encoding="utf-8"))
        for seg in tl["segments"]:
            pieces = split_sub(TEXT[seg["id"]])
            weights = [len(p) + 2 for p in pieces]  # +2 近似标点处的停顿
            t = offsets[scene] + seg["start"]
            for p, w in zip(pieces, weights):
                d = seg["dur"] * w / sum(weights)
                lines.append(f"{n}\n{ts(t)} --> {ts(t + d - 0.05)}\n{p}\n")
                n += 1
                t += d
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-q", default="h", choices=list(QUALITY))
    ap.add_argument("-j", "--jobs", type=int, default=4)
    ap.add_argument("scenes", nargs="*", help="只渲染这些场景（其余沿用已有视频）")
    a = ap.parse_args()

    if not (ROOT / "data" / "sim.json").exists():
        run([PY, str(ROOT / "src" / "simulate.py")])

    todo = [s for s in SCENES if not a.scenes or s in a.scenes or not vid_path(s, a.q).exists()]
    if todo:
        render_all(todo, a.q, a.jobs)
    vids = {s: vid_path(s, a.q) for s in SCENES}

    offsets, t = {}, 0.0
    for s in SCENES:
        offsets[s] = t
        t += probe(vids[s])
    print(f"总时长 {t/60:.2f} 分钟")

    concat = BUILD / f"concat_{a.q}.txt"
    concat.write_text("".join(f"file '{vids[s].as_posix()}'\n" for s in SCENES), encoding="utf-8")
    raw = BUILD / f"joined_{a.q}.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(raw)])

    OUT.mkdir(exist_ok=True)
    srt = OUT / "字幕.srt"
    srt.write_text(make_srt(offsets), encoding="utf-8")
    (BUILD / "subs.srt").write_text(srt.read_text(encoding="utf-8"), encoding="utf-8")

    size = 20 if a.q == "h" else 18
    style = f"FontName=Microsoft YaHei,FontSize={size},PrimaryColour=&H00F0F0F0,OutlineColour=&H00101010,BorderStyle=1,Outline=1.6,Shadow=0,MarginV=22"
    final = OUT / ("一个被忽略了三十年的概率陷阱.mp4" if a.q == "h" else f"preview_{a.q}.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-i", raw.name, "-vf", f"subtitles=subs.srt:force_style='{style}'",
         "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(final)], cwd=BUILD)
    print("完成：", final, f"{probe(final)/60:.2f} 分钟")


if __name__ == "__main__":
    main()
