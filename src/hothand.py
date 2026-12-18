"""一个被忽略了三十年的概率陷阱。

渲染：python src/build.py（一键完成渲染 + 拼接 + 字幕）
单独预览：manim -pql src/hothand.py CoinTest

每个场景用 `with self.voice("片段id"):` 播放 audio/<id>.mp3，块内动画与该段旁白同步；
`self.cue("关键词")` 把动画卡在旁白读到该关键词的大致时刻（按字数比例估算，关键词取自配音文本）。
素材：assets/images（AI 生成道具）；assets/real（真实论文截图，风格化处理）。
"""
from __future__ import annotations

import json
import sys
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from manim import *

sys.path.insert(0, str(Path(__file__).parent))
from narration import TEXT  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
AUDIO = ROOT / "audio"
TIMELINE = ROOT / "build" / "timeline"
IMG = ROOT / "assets" / "images"
REAL = ROOT / "assets" / "real"
DUR = json.loads((AUDIO / "durations.json").read_text(encoding="utf-8"))
SIM = json.loads((ROOT / "data" / "sim.json").read_text(encoding="utf-8"))

# ---------------- 视觉风格：复古报纸剪贴 ----------------
FONT = "Microsoft YaHei"
SERIF = "Noto Serif SC"
BG = "#1a1814"
TEXT_C = "#EFE6D2"   # 米白纸色
SOFT = "#A89F8C"     # 次要文字
HIT = "#5FA8C8"      # 命中 / 正面：褪色蓝
MISS = "#E0604A"     # 投失 / 反面：印刷红
ACCENT = "#F2C14E"   # 强调：芥末黄
GREEN_C = "#8DBF6A"
INK = "#26221E"
GAP = 0.55

config.background_color = BG


def T(s, size=32, color=TEXT_C, font=FONT, **kw):
    return Text(s, font=font, font_size=size, color=color, **kw)


def H(s, size=44, color=TEXT_C, **kw):
    return Text(s, font=SERIF, font_size=size, color=color, weight=BOLD, **kw)


def M(*s, size=40, color=TEXT_C, **kw):
    return MathTex(*s, font_size=size, color=color, **kw)


def mx(*parts, size=32, color=TEXT_C):
    """中文与公式混排：以 $ 开头的片段按 LaTeX 渲染，其余按中文 Text 渲染。"""
    out = []
    for p in parts:
        if p.startswith("$"):
            out.append(MathTex(p[1:], font_size=size * 1.25, color=color))
        else:
            out.append(Text(p, font=FONT, font_size=size, color=color))
    return VGroup(*out).arrange(RIGHT, buff=0.08)


def pic(name, h=None, w=None):
    p = (REAL if name.startswith(("gvt", "ms")) else IMG) / f"{name}.png"
    im = ImageMobject(str(p))
    if h:
        im.scale_to_fit_height(h)
    if w:
        im.scale_to_fit_width(w)
    return im


def drop(m, **kw):
    return FadeIn(m, shift=0.25 * DOWN, scale=1.06, **kw)


def shot(hit: bool, r: float = 0.24) -> VGroup:
    col = HIT if hit else MISS
    disk = Circle(radius=r, stroke_color=col, stroke_width=2.5, fill_color=col, fill_opacity=0.9)
    label = T("中" if hit else "失", size=int(r * 80), color=INK)
    label.move_to(disk)
    return VGroup(disk, label)


def coin(face: str, r: float = 0.24) -> VGroup:
    col = HIT if face == "H" else MISS
    disk = Circle(radius=r, stroke_color=col, stroke_width=3, fill_color=col, fill_opacity=0.22)
    label = T("正" if face == "H" else "反", size=int(r * 82), color=col)
    label.move_to(disk)
    return VGroup(disk, label)


def img_box(im, fx0, fy0, fx1, fy1, color=ACCENT, sw=4):
    """在图片上按像素比例画框。"""
    l, r = im.get_left()[0], im.get_right()[0]
    t, b = im.get_top()[1], im.get_bottom()[1]
    W, Hh = r - l, t - b
    x0, x1 = l + fx0 * W, l + fx1 * W
    y0, y1 = t - fy0 * Hh, t - fy1 * Hh
    return Rectangle(width=x1 - x0, height=y0 - y1, color=color, stroke_width=sw).move_to([(x0 + x1) / 2, (y0 + y1) / 2, 0])


# 1985 年 Table 4 截图（assets/real/gvt1985_table4.png）中的位置：由 PDF 文字坐标换算
T4_W, T4_H, T4_PAD, T4_S, T4_X0, T4_Y0 = 1941, 1136, 60, 220 / 72, 0.05 * 648, 0.06 * 432


def t4(x0, y0, x1, y1):
    fx = lambda x: (T4_PAD + (x - T4_X0) * T4_S) / T4_W
    fy = lambda y: (T4_PAD + (y - T4_Y0) * T4_S) / T4_H
    return fx(x0), fy(y0), fx(x1), fy(y1)


T4_ROW_M1 = t4(58, 119.8, 580, 129.4)
T4_ROW_M8 = t4(58, 175.3, 580, 184.9)
T4_COL_3MISS = t4(112, 94, 162, 349)
T4_COL_3HIT = t4(488, 94, 532, 349)


class NarratedScene(Scene):
    """带旁白同步、复古底纹与章节卡的场景基类。"""

    def setup(self):
        self.timeline = []
        self._sid = None
        self.bg = ImageMobject(str(ROOT / "assets" / "bg.png")).scale_to_fit_height(config.frame_height)
        self.add(self.bg)
        self.header = None

    @contextmanager
    def voice(self, sid: str, gap: float = GAP):
        start = self.renderer.time
        d = DUR[sid]["duration"]
        self.add_sound(str(AUDIO / f"{sid}.mp3"))
        self._sid, self._start, self._dur = sid, start, d
        self.timeline.append({"id": sid, "start": round(start, 3), "dur": round(d, 3)})
        yield d
        remain = start + d + gap - self.renderer.time
        if remain > 0.02:
            self.wait(remain)
        elif remain < -0.3:
            print(f"[警告] {sid} 动画比旁白长 {-remain:.2f}s")

    def cue(self, key: str, offset: float = 0.0):
        text = TEXT[self._sid]
        idx = text.find(key)
        if idx < 0:
            raise KeyError(f"{key!r} 不在 {self._sid} 旁白中")
        t = self._start + self._dur * idx / len(text) + offset
        dt = t - self.renderer.time
        if dt > 0.02:
            self.wait(dt)
        elif dt < -0.6:
            print(f"[滞后] {self._sid} 「{key}」 画面比旁白晚 {-dt:.2f}s")

    def chapter(self, num, title, img=None, hold=0.7):
        """章节卡：图片 + 章节名，随后缩成左上角页眉。"""
        k = T(num, 26, SOFT, font=SERIF)
        t = H(title, 64)
        g = VGroup(k, t).arrange(DOWN, buff=0.3).shift(0.9 * DOWN if img else 0)
        line = Line(LEFT * 2.6, RIGHT * 2.6, color=ACCENT, stroke_width=2).next_to(g, DOWN, buff=0.35)
        anims = [FadeIn(k, shift=0.2 * UP), Write(t), Create(line)]
        im = None
        if img:
            im = pic(img, 2.4).next_to(g, UP, buff=0.45).rotate(-3 * DEGREES)
            anims.insert(0, drop(im))
        self.play(*anims, run_time=1.1)
        self.wait(hold)
        header = T(f"{num}　{title}", 20, SOFT, font=SERIF).to_corner(UL, buff=0.35)
        out = [FadeOut(line)] + ([FadeOut(im)] if im else [])
        if self.header is not None:
            out.append(FadeOut(self.header))
        self.play(*out, ReplacementTransform(g, header), run_time=0.6)
        self.header = header

    def clear_all(self, run_time=0.8, keep_header=False):
        keep = {self.bg} | ({self.header} if keep_header and self.header else set())
        ms = [m for m in self.mobjects if m not in keep]
        if ms:
            self.play(*[FadeOut(m) for m in ms], run_time=run_time)
        if not keep_header:
            self.header = None

    def tear_down(self):
        TIMELINE.mkdir(parents=True, exist_ok=True)
        out = {"scene": type(self).__name__, "segments": self.timeline, "total": round(self.renderer.time, 3)}
        (TIMELINE / f"{type(self).__name__}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


# =====================================================================
# 序章　篮筐变宽了
# =====================================================================
class Prologue(NarratedScene):
    def construct(self):
        hoop = pic("hoop", 3.8).move_to([4.3, 0.5, 0]).rotate(3 * DEGREES)
        lines = VGroup(
            T("“你进入了一个只属于自己的世界。", 38, font=SERIF),
            T("篮筐好像变得特别宽，", 38, font=SERIF),
            T("不管你怎么投，你都知道球会进。”", 38, font=SERIF),
        ).arrange(DOWN, aligned_edge=LEFT, buff=0.4).move_to([-2.3, 0.9, 0])
        who = T("—— 珀维斯·肖特（Purvis Short），NBA 金州勇士队", 24, SOFT).next_to(lines, DOWN, buff=0.6, aligned_edge=LEFT)

        with self.voice("p0a"):
            self.play(FadeIn(hoop, scale=1.04), run_time=0.8)
            hoop.add_updater(lambda m, dt: m.scale(1 + 0.012 * dt))
            self.play(AddTextLetterByLetter(lines[0]), run_time=1.6)
            self.cue("篮筐")
            self.play(AddTextLetterByLetter(lines[1]), run_time=1.1)
            self.cue("不管你")
            self.play(AddTextLetterByLetter(lines[2]), run_time=1.5)
            self.cue("NBA")
            self.play(FadeIn(who, shift=0.2 * UP), run_time=0.7)
            self.cue("手热")
            self.play(Indicate(lines[1], color=ACCENT, scale_factor=1.04), run_time=1.0)

        hoop.clear_updaters()
        shooter = pic("shooter", 4.4).move_to([-4.6, -0.3, 0])
        with self.voice("p0b"):
            self.play(FadeOut(lines), FadeOut(who), hoop.animate.scale_to_fit_height(2.8).move_to([4.6, 1.3, 0]), run_time=0.7)
            self.play(FadeIn(shooter, shift=0.3 * RIGHT), run_time=0.5)
            ball = pic("basketball", 0.55).move_to(shooter.get_top() + 0.25 * DOWN + 0.05 * RIGHT)
            arc = ArcBetweenPoints(ball.get_center(), hoop.get_center() + 0.55 * UP + 0.2 * LEFT, angle=-PI / 2.6)
            self.add(ball)
            self.play(MoveAlongPath(ball, arc), run_time=1.3, rate_func=linear)
            q = H("下一球，真的更容易进吗？", 40).move_to([0.2, -1.3, 0])
            self.play(FadeIn(q, shift=0.2 * UP), FadeOut(ball), run_time=0.6)
            self.cue("这个看似")
            tl = VGroup(T("1985", 30, ACCENT, font=SERIF), Line(LEFT * 2, RIGHT * 2, color=SOFT), T("2018", 30, ACCENT, font=SERIF)).arrange(RIGHT, buff=0.3).next_to(q, DOWN, buff=0.6)
            self.play(FadeIn(tl[0]), Create(tl[1]), FadeIn(tl[2]), run_time=1.0)
            cap = T("三十多年的争论", 24, SOFT).next_to(tl[1], DOWN, buff=0.15)
            self.play(FadeIn(cap), run_time=0.4)

        self.play(*[FadeOut(m) for m in self.mobjects if m is not self.bg], run_time=0.7)
        title = H("一个被忽略了三十年的概率陷阱", 60)
        bar = Line(LEFT * 4.2, RIGHT * 4.2, color=ACCENT, stroke_width=2.5).next_to(title, DOWN, buff=0.45)
        self.play(Write(title), run_time=1.4)
        self.play(Create(bar), run_time=0.6)
        self.wait(1.6)
        self.clear_all()


# =====================================================================
# 第一章　所有人都相信
# =====================================================================
def bars(values, labels, colors, width=1.3, scale=3.2, gap=2.6, base_y=-2.2, fmt="{:.0f}%"):
    g = VGroup()
    n = len(values)
    for i, (v, lab, col) in enumerate(zip(values, labels, colors)):
        x = (i - (n - 1) / 2) * gap
        r = Rectangle(width=width, height=v / 100 * scale, fill_color=col, fill_opacity=0.85, stroke_width=0)
        r.move_to([x, base_y, 0], aligned_edge=DOWN)
        num = T(fmt.format(v), 34, col, font=SERIF).next_to(r, UP, buff=0.12)
        name = T(lab, 22, TEXT_C).next_to(r, DOWN, buff=0.15)
        g.add(VGroup(r, num, name))
    return g


class Belief(NarratedScene):
    def construct(self):
        self.chapter("第一章", "所有人都相信", "fans")
        paper = pic("gvt1985_title", 4.4).move_to([-2.6, 0.2, 0]).rotate(2 * DEGREES)
        with self.voice("p1a"):
            self.play(drop(paper), run_time=0.8)
            yr = H("1985", 70, ACCENT).move_to([3.6, 1.2, 0])
            names = VGroup(T("吉洛维奇", 30), T("瓦隆", 30), T("特沃斯基", 30)).arrange(DOWN, buff=0.2).next_to(yr, DOWN, buff=0.4)
            self.play(FadeIn(yr, scale=1.2), run_time=0.6)
            self.cue("吉洛维奇")
            self.play(LaggedStart(*[FadeIn(n, shift=0.15 * LEFT) for n in names], lag_ratio=0.4), run_time=1.4)

        fans = pic("fans", 2.0).move_to([-3.6, 2.0, 0])
        survey = pic("survey", 2.8).move_to([-5.2, -1.0, 0]).rotate(-5 * DEGREES)
        with self.voice("p1b"):
            self.play(FadeOut(paper), FadeOut(yr), FadeOut(names), run_time=0.5)
            self.play(drop(fans), drop(survey), run_time=0.7)
            n100 = T("100 名资深球迷", 30, ACCENT).next_to(fans, RIGHT, buff=0.4)
            self.play(FadeIn(n100), run_time=0.4)
            b = bars([91, 84], ["连中两三球后，下一球更容易进", "应该把球传给手热的人"], [HIT, ACCENT], gap=4.2, width=1.5, base_y=-2.3).shift(1.6 * RIGHT)
            self.cue("百分之九十一")
            self.play(GrowFromEdge(b[0][0], DOWN), FadeIn(b[0][1:]), run_time=0.8)
            self.cue("百分之八十四")
            self.play(GrowFromEdge(b[1][0], DOWN), FadeIn(b[1][1:]), run_time=0.8)

        with self.voice("p1c"):
            self.play(FadeOut(VGroup(b, n100)), FadeOut(fans), FadeOut(survey), run_time=0.5)
            who = mx("命中率 ", "$50\\%", " 的球员：球迷的估计", size=30).to_edge(UP, buff=0.9)
            self.play(FadeIn(who), run_time=0.5)
            b2 = bars([61, 42], ["投进后", "投丢后"], [HIT, MISS], gap=3.2, width=1.6, scale=4.0, base_y=-2.2)
            self.cue("百分之六十一")
            self.play(GrowFromEdge(b2[0][0], DOWN), FadeIn(b2[0][1:]), run_time=0.7)
            self.cue("百分之四十二")
            self.play(GrowFromEdge(b2[1][0], DOWN), FadeIn(b2[1][1:]), run_time=0.7)
            self.cue("这种差距")
            br = BraceBetweenPoints(b2[1][0].get_corner(UR) + 0.25 * RIGHT, [b2[1][0].get_right()[0] + 0.25, b2[0][0].get_top()[1], 0], RIGHT, color=ACCENT)
            ql = T("真的存在吗？", 30, ACCENT).next_to(br, RIGHT, buff=0.15)
            self.play(GrowFromCenter(br), FadeIn(ql), run_time=0.7)
        self.clear_all()


# =====================================================================
# 第二章　一把尺子
# =====================================================================
SEQ20 = "中中中中失中失失失失中中中失中失失失中中"


class Ruler(NarratedScene):
    def construct(self):
        self.chapter("第二章", "一把尺子", "ruler")
        with self.voice("p2a"):
            h0 = mx("$H_0", "：每次投篮相互独立，命中概率恒为 ", "$p", size=32).move_to([0, 2.3, 0])
            self.play(Write(h0), run_time=1.4)
            self.cue("那么无论")
            l2 = mx("$p_H=P(", "中", "$\\mid", "连中3", "$)", size=34)
            l3 = mx("$p_M=P(", "中", "$\\mid", "连失3", "$)", size=34)
            VGroup(l2, l3).arrange(RIGHT, buff=1.2).move_to([0, 0.9, 0])
            l2[0].set_color(HIT); l3[0].set_color(MISS)
            self.play(FadeIn(l2, shift=0.2 * UP), FadeIn(l3, shift=0.2 * UP), run_time=0.9)
            self.cue("都还是")
            l4 = M(r"p_H=p_M=p", size=50).move_to([0, -0.4, 0])
            self.play(Write(l4), run_time=0.9)
            self.cue("差值为零")
            l5 = M(r"p_H-p_M=0", size=50, color=ACCENT).next_to(l4, DOWN, buff=0.4)
            self.play(Write(l5), run_time=0.8)
            self.cue("这是理论上")
            tag = T("理论概率：看不见", 24, SOFT).next_to(l5, RIGHT, buff=0.6)
            self.play(FadeIn(tag), run_time=0.4)

        dots = VGroup(*[shot(c == "中", 0.24) for c in SEQ20]).arrange(RIGHT, buff=0.1).move_to([0, 1.5, 0])
        idx = VGroup(*[T(str(i + 1), 16, SOFT).next_to(d, UP, buff=0.08) for i, d in enumerate(dots)])
        cupL = pic("record_card", 1.25).move_to([-3.2, -1.75, 0])
        cupR = pic("record_card", 1.25).move_to([3.2, -1.75, 0])
        labL = T("连中 3 球之后", 24, HIT).next_to(cupL, UP, buff=0.15)
        labR = T("连失 3 球之后", 24, MISS).next_to(cupR, UP, buff=0.15)
        win = SurroundingRectangle(dots[0:3], color=ACCENT, buff=0.06, stroke_width=4)
        slotsL, slotsR = [], []

        def slot(cup, k):
            return cup.get_center() + 0.18 * DOWN + (k - 1) * 0.46 * RIGHT

        def record(j, left=True, rt=0.6):
            lst = slotsL if left else slotsR
            tgt = shot(SEQ20[j] == "中", 0.2).move_to(slot(cupL if left else cupR, len(lst)))
            lst.append(tgt)
            self.play(Indicate(dots[j], color=ACCENT, scale_factor=1.3), TransformFromCopy(dots[j], tgt), run_time=rt)

        with self.voice("p2b"):
            self.play(FadeOut(VGroup(h0, l2, l3, l4, tag)), l5.animate.scale(0.55).to_corner(UR, buff=0.4), run_time=0.6)
            self.cue("只能用数据")
            self.play(LaggedStart(*[FadeIn(d, scale=0.5) for d in dots], lag_ratio=0.06), FadeIn(idx), run_time=1.3)
            self.play(drop(cupL), drop(cupR), FadeIn(labL), FadeIn(labR), run_time=0.6)
            self.cue("长度为三的窗口")
            self.play(Create(win), run_time=0.6)
            self.cue("就把紧接着")
            record(3)

        with self.voice("p2c"):
            self.play(win.animate.move_to(dots[1:4]), run_time=0.5)
            record(4)
            self.cue("第四球既是")
            twin = VGroup(T("结果", 22, ACCENT), T("条件", 22, ACCENT)).arrange(DOWN, buff=0.05).next_to(dots[3], DOWN, buff=0.15)
            self.play(Flash(dots[3], color=ACCENT), FadeIn(twin), run_time=0.8)
            self.play(Indicate(dots[3], color=ACCENT, scale_factor=1.4), run_time=0.7)
            self.cue("这就是")
            name = H("滑动窗口法", 34, ACCENT).move_to([0, -0.2, 0])
            self.play(FadeIn(name, shift=0.2 * UP), run_time=0.5)

        with self.voice("p2d"):
            self.play(FadeOut(twin), FadeOut(name), run_time=0.3)
            for i in range(2, 17):
                tri = SEQ20[i:i + 3]
                if tri in ("中中中", "失失失"):
                    self.play(win.animate.move_to(dots[i:i + 3]), run_time=0.12)
                    record(i + 3, tri == "中中中", 0.3)
            self.play(win.animate.move_to(dots[17:20]), run_time=0.15)
            self.play(FadeOut(win), run_time=0.2)
            self.cue("连中后的命中比例")
            fL = M(r"\hat p_H=\tfrac13", size=40, color=HIT).next_to(cupL, RIGHT, buff=0.3)
            self.play(Write(fL), run_time=0.6)
            self.cue("连失后是")
            fR = M(r"\hat p_M=\tfrac23", size=40, color=MISS).next_to(cupR, LEFT, buff=0.3)
            self.play(Write(fR), run_time=0.6)
            self.cue("两者相减")
            D = M(r"D=\hat p_H-\hat p_M=-\tfrac13", size=44, color=ACCENT).move_to([0, -0.25, 0])
            self.play(Write(D), run_time=0.9)
            pp = T("≈ −33 个百分点", 26, ACCENT).next_to(D, DOWN, buff=0.15)
            self.play(FadeIn(pp), run_time=0.4)

        with self.voice("p2e"):
            keep = [self.bg, self.header, l5]
            self.play(*[FadeOut(m) for m in self.mobjects if m not in keep], FadeOut(l5), run_time=0.6)
            rows = VGroup(
                mx("球员 1：", "$D_1", size=28), mx("球员 2：", "$D_2", size=28), M(r"\vdots", size=36), mx("球员 26：", "$D_{26}", size=28),
            ).arrange(DOWN, buff=0.2, aligned_edge=LEFT).move_to([-4.2, 0.7, 0])
            self.play(LaggedStart(*[FadeIn(r, shift=0.2 * RIGHT) for r in rows], lag_ratio=0.25), run_time=1.2)
            arr = Arrow([-2.6, 0.7, 0], [-1.2, 0.7, 0], color=SOFT, buff=0)
            avg = M(r"\bar D", size=56).next_to(arr, RIGHT, buff=0.3)
            self.play(GrowArrow(arr), Write(avg), run_time=0.8)
            self.cue("研究者认为")
            h0 = M(r"H_0\;\Rightarrow\;E(D)=0", size=50).move_to([2.9, 1.5, 0])
            self.play(Write(h0), run_time=1.0)
            tag = T("原研究的检验基准", 24, SOFT).next_to(h0, DOWN, buff=0.2)
            self.play(FadeIn(tag), run_time=0.4)
            self.cue("只有平均差值")
            ev = mx("$\\bar D", " 显著 ", "$>0", "  ⇒  热手的证据", size=30, color=ACCENT).move_to([1.6, -1.0, 0])
            self.play(FadeIn(ev, shift=0.2 * UP), run_time=0.7)
            self.cue("看起来很自然")
            self.play(Circumscribe(h0, color=ACCENT), run_time=1.2)
        self.clear_all()


# =====================================================================
# 第三章　一场受控实验
# =====================================================================
class Experiment(NarratedScene):
    def construct(self):
        self.chapter("第三章", "一场受控实验", "ball_rack")
        court = pic("court", 4.6).move_to([-3.2, 0.4, 0])
        with self.voice("p3d"):
            self.play(drop(court), run_time=0.8)
            c = court.get_top() + 0.85 * DOWN
            spots = VGroup(*[Dot(c + 2.0 * np.array([np.cos(a), -np.sin(a) * 0.95, 0]), radius=0.09, color=ACCENT)
                             for a in np.linspace(0.12 * PI, 0.88 * PI, 9)])
            self.cue("受控实验")
            self.play(LaggedStart(*[FadeIn(s, scale=2) for s in spots], lag_ratio=0.12), run_time=1.2)
            self.cue("康奈尔大学")
            info = VGroup(
                T("康奈尔大学男女校队", 30), mx("$26", " 名队员", size=30),
                T("各自命中率约 50% 的距离", 26, SOFT), mx("计划每人 ", "$100", " 球 · 每次换位置", size=26, color=SOFT),
            ).arrange(DOWN, aligned_edge=LEFT, buff=0.25).move_to([3.3, 1.0, 0])
            for k, key in ((0, None), (1, None), (2, "在各自"), (3, "计划每人")):
                if key:
                    self.cue(key)
                self.play(FadeIn(info[k], shift=0.2 * LEFT), run_time=0.45)
            self.play(LaggedStart(*[Flash(s, color=ACCENT, line_length=0.15) for s in spots], lag_ratio=0.1), run_time=1.2)
            self.cue("逐人计算")
            table = pic("gvt1985_table4", 3.9).move_to([0, 0.75, 0])
            self.play(FadeOut(VGroup(info, spots)), FadeOut(court), FadeIn(table, shift=0.2 * UP), run_time=0.8)
            b1 = img_box(table, *T4_COL_3HIT, color=HIT)
            b2 = img_box(table, *T4_COL_3MISS, color=MISS)
            self.play(Create(b1), Create(b2), run_time=0.7)
            src = T("原始数据：Gilovich, Vallone & Tversky (1985), Table 4", 18, SOFT).next_to(table, DOWN, buff=0.1)
            self.play(FadeIn(src), run_time=0.3)
            self.cue("约为正三")
            res = mx("逐人 ", "$D", " 的平均 ≈ ", "$+3", " 个百分点", size=32, color=ACCENT).move_to([0, -1.85, 0])
            self.play(FadeIn(res, shift=0.2 * UP), run_time=0.6)
            self.cue("结果不显著")
            ns = T("不显著", 30, SOFT).next_to(res, RIGHT, buff=0.4)
            note = T("25 人的 D 有定义（1 人没有连中三球后的记录）", 18, SOFT).next_to(res, DOWN, buff=0.15)
            self.play(FadeIn(ns, scale=1.2), FadeIn(note), run_time=0.5)

        chips = pic("chips", 1.9).move_to([-4.6, 1.3, 0])
        with self.voice("p3e"):
            self.play(FadeOut(Group(table, b1, b2, src, res, ns, note)), run_time=0.5)
            self.play(drop(chips), run_time=0.6)
            btns = VGroup(*[VGroup(RoundedRectangle(width=1.7, height=0.75, corner_radius=0.15, color=col, fill_opacity=0.15), T(s, 28, col))
                            for s, col in (("押中", HIT), ("押失", MISS))]).arrange(RIGHT, buff=0.4).next_to(chips, RIGHT, buff=0.7)
            for b_ in btns:
                b_[1].move_to(b_[0])
            self.play(FadeIn(btns, shift=0.2 * UP), run_time=0.5)
            self.cue("相关系数")
            x0 = -2.2
            rows = VGroup()
            for k, (lab, v, col) in enumerate((("与上一球的结果", 0.40, ACCENT), ("与即将投出的这一球", 0.02, SOFT))):
                y = -0.6 - 1.0 * k
                name = T(lab, 26).move_to([x0 - 0.2, y, 0], aligned_edge=RIGHT)
                bar = Rectangle(width=max(v * 10, 0.05), height=0.45, fill_color=col, fill_opacity=0.85, stroke_width=0).move_to([x0 + 0.1, y, 0], aligned_edge=LEFT)
                num = M(f"r\\approx{v:.2f}", size=36, color=col).next_to(bar, RIGHT, buff=0.2)
                rows.add(VGroup(name, bar, num))
            self.play(FadeIn(rows[0][0]), GrowFromEdge(rows[0][1], LEFT), FadeIn(rows[0][2]), run_time=0.8)
            self.cue("却只有")
            self.play(FadeIn(rows[1][0]), GrowFromEdge(rows[1][1], LEFT), FadeIn(rows[1][2]), run_time=0.8)
            self.cue("球员似乎")
            con = T("球员似乎无法预测下一球", 30, SOFT).move_to([0, -2.6, 0])
            self.play(FadeIn(con), run_time=0.5)
        self.clear_all()


# =====================================================================
# 第四章　判决
# =====================================================================
class Verdict(NarratedScene):
    def construct(self):
        self.chapter("第四章", "判决", "stamp")
        paper = pic("gvt1985_title", 4.6).move_to([-2.4, 0.1, 0])
        with self.voice("p4a"):
            self.play(drop(paper), run_time=0.7)
            t1 = T("差异不显著 ≠ 热手不存在", 28, SOFT).move_to([3.6, 2.4, 0])
            self.play(FadeIn(t1), run_time=0.5)
            self.cue("研究者提出")
            t2 = VGroup(T("热手 =", 30), T("对随机序列中", 30), T("连续命中的错误解读", 30, ACCENT)).arrange(DOWN, aligned_edge=LEFT, buff=0.15).move_to([3.6, 1.0, 0])
            self.play(FadeIn(t2, shift=0.2 * LEFT), run_time=0.8)
            self.cue("这被称为")
            stamp = pic("stamp", 2.2).move_to(paper.get_center() + 4.5 * UP)
            self.add(stamp)
            self.play(stamp.animate.move_to(paper.get_center() + 0.6 * UP), run_time=0.35, rate_func=rush_into)
            mark = VGroup(
                RoundedRectangle(width=4.0, height=1.5, corner_radius=0.1, color=MISS, stroke_width=6),
                VGroup(H("热手谬误", 50, MISS), T("HOT HAND FALLACY", 20, MISS, font=SERIF)).arrange(DOWN, buff=0.05),
            ).move_to(paper.get_center() + 0.2 * DOWN).rotate(-10 * DEGREES)
            mark[1].move_to(mark[0])
            self.add(mark)
            self.play(stamp.animate.shift(4.5 * UP), run_time=0.5, rate_func=rush_from)
            self.remove(stamp)
            self.cue("经典例子")
            books = pic("textbook", 1.7).move_to([3.6, -1.4, 0])
            self.play(FadeOut(t2), drop(books), run_time=0.6)
            tb = T("人类直觉不可靠的经典例子", 26, SOFT).next_to(books, DOWN, buff=0.15)
            self.play(FadeIn(tb), run_time=0.4)
            self.cue("故事似乎")
            self.play(*[m.animate.set_opacity(0.45) for m in (t1, tb)], run_time=0.8)
        self.clear_all()


# =====================================================================
# 第五章　裂缝
# =====================================================================
class Crack(NarratedScene):
    def construct(self):
        self.chapter("第五章", "裂缝", "magnifier")
        line = NumberLine(x_range=[1985, 2018, 5], length=10, color=SOFT, include_numbers=False).move_to([0, 1.6, 0])
        ticks = VGroup(*[T(str(y), 24, SOFT, font=SERIF).next_to(line.n2p(y), DOWN, buff=0.2) for y in (1985, 2014)])
        with self.voice("p5a"):
            self.play(Create(line), FadeIn(ticks[0]), run_time=0.6)
            mag = pic("magnifier", 1.4).move_to(line.n2p(1985) + 1.0 * DOWN)
            self.play(FadeIn(mag), run_time=0.2)
            self.play(mag.animate.move_to(line.n2p(2014) + 0.2 * UP), FadeIn(ticks[1]), run_time=0.8)
            self.cue("约书亚")
            names = VGroup(T("约书亚·米勒", 32), T("亚当·桑胡尔霍", 32)).arrange(RIGHT, buff=0.8).move_to([0, 0.0, 0])
            en = T("Joshua B. Miller · Adam Sanjurjo", 22, SOFT, font=SERIF).next_to(names, DOWN, buff=0.15)
            self.play(FadeIn(names, shift=0.2 * UP), FadeIn(en), run_time=0.7)
            self.cue("发现一些")
            f = T("一些球员连中后的确投得更准", 28, ACCENT).move_to([0, -1.6, 0])
            self.play(FadeIn(f), run_time=0.5)

        racks = Group(*[pic("ball_rack", 1.3) for _ in range(5)]).arrange(RIGHT, buff=0.35).move_to([0, 0.9, 0])
        with self.voice("p5c"):
            self.play(*[FadeOut(m) for m in (line, ticks, mag, names, en, f)], run_time=0.5)
            self.play(LaggedStart(*[drop(r) for r in racks], lag_ratio=0.15), run_time=0.9)
            lab = T("NBA 三分大赛　·　经典检验：没有发现热手", 26).next_to(racks, DOWN, buff=0.3)
            self.play(FadeIn(lab), run_time=0.4)
            self.cue("问题究竟")
            self.play(FadeOut(racks), FadeOut(lab), run_time=0.4)
            sh = pic("shooter", 2.8).move_to([-3.2, 0.2, 0])
            ru = pic("ruler", w=3.6).move_to([3.2, 0.3, 0])
            l1 = T("球员？", 32).next_to(sh, DOWN, buff=0.2)
            l2 = T("尺子？", 32, ACCENT).next_to(ru, DOWN, buff=0.6)
            self.play(FadeIn(sh), FadeIn(l1), run_time=0.5)
            self.cue("还是出在")
            self.play(drop(ru), FadeIn(l2), run_time=0.5)
            self.play(Indicate(l2, color=ACCENT), run_time=0.8)
        self.clear_all()


# =====================================================================
# 第六章　检验这把尺子
# =====================================================================
SEQS = ["TTT", "TTH", "THT", "HTT", "THH", "HTH", "HHT", "HHH"]
CN = {"H": "正", "T": "反"}


def cup_rec(s, after):
    return [s[i + 1] for i in range(len(s) - 1) if s[i] == after]


def frac_tex(rec):
    return r"\text{--}" if not rec else rf"{rec.count('H')}/{len(rec)}"


class CoinTest(NarratedScene):
    def construct(self):
        self.chapter("第六章", "检验这把尺子", "coin")
        c = pic("coin", 3.2).move_to([-3.4, 0.2, 0])
        with self.voice("p6a"):
            q = T("怎么检验一把尺子？", 36, font=SERIF).move_to([2.6, 2.0, 0])
            self.play(FadeIn(q), run_time=0.5)
            self.cue("拿答案已知")
            a = T("拿答案已知的东西去量", 28, ACCENT).next_to(q, DOWN, buff=0.3)
            self.play(FadeIn(a), run_time=0.5)
            self.cue("一枚公平硬币")
            self.play(drop(c), run_time=0.6)
            facts = VGroup(T("公平 · 每次独立", 28), T("→ 没有热手", 28, GREEN_C)).arrange(DOWN, buff=0.2, aligned_edge=LEFT).move_to([2.6, 0.0, 0])
            self.play(FadeIn(facts), run_time=0.6)
            self.cue("按原研究")
            pred = VGroup(T("原研究预测：", 26, SOFT), M(r"E(D)=0", size=44)).arrange(RIGHT, buff=0.2).move_to([2.6, -1.5, 0])
            tag = T("待检验", 22, ACCENT).next_to(pred, RIGHT, buff=0.3)
            self.play(FadeIn(pred), FadeIn(tag, scale=1.3), run_time=0.7)

        # 8 行表格
        X_SEQ, X_L, X_R, X_D = -5.5, -3.2, -1.0, 0.8
        heads = VGroup(T("三次抛掷", 24, SOFT).move_to([X_SEQ, 2.95, 0]), T("左栏·正面后", 24, HIT).move_to([X_L, 2.95, 0]),
                       T("右栏·反面后", 24, MISS).move_to([X_R, 2.95, 0]), M("D", size=36, color=ACCENT).move_to([X_D, 2.95, 0]))
        rows = {}
        for r, s in enumerate(SEQS):
            y = 2.3 - r * 0.62
            cs = VGroup(*[coin(f, 0.22) for f in s]).arrange(RIGHT, buff=0.12).move_to([X_SEQ, y, 0])
            L, R = cup_rec(s, "H"), cup_rec(s, "T")
            fl = M(frac_tex(L), size=34, color=HIT).move_to([X_L, y, 0])
            fr = M(frac_tex(R), size=34, color=MISS).move_to([X_R, y, 0])
            ok = bool(L) and bool(R)
            d = (L.count("H") / len(L) - R.count("H") / len(R)) if ok else None
            dm = M(("-1" if d == -1 else "0") if ok else r"\text{--}", size=36, color=ACCENT if ok else SOFT).move_to([X_D, y, 0])
            rows[s] = dict(cs=cs, fl=fl, fr=fr, dm=dm, ok=ok, y=y)

        with self.voice("p6b"):
            self.play(FadeOut(VGroup(q, a, facts, pred, tag)), c.animate.scale(0.35).to_corner(UR, buff=0.3), run_time=0.6)
            rule = VGroup(T("抛 3 次：", 28), coin("H", 0.26), T("= 命中", 28), coin("T", 0.26), T("= 失手", 28)).arrange(RIGHT, buff=0.2).move_to([0, 1.6, 0])
            self.play(FadeIn(rule), run_time=0.7)
            self.cue("把连中三球")
            simp = mx("连中三球  →  一次正面", size=28, color=ACCENT).next_to(rule, DOWN, buff=0.4)
            self.play(FadeIn(simp), run_time=0.5)
            self.cue("比较正面之后")
            cl = pic("record_card", 1.1).move_to([-2.2, -1.3, 0]); cr = pic("record_card", 1.1).move_to([2.2, -1.3, 0])
            ll = T("正面之后", 24, HIT).next_to(cl, DOWN, buff=0.1); lr = T("反面之后", 24, MISS).next_to(cr, DOWN, buff=0.1)
            self.play(drop(cl), drop(cr), FadeIn(ll), FadeIn(lr), run_time=0.7)
            self.play(FadeOut(Group(rule, simp, cl, cr, ll, lr)), run_time=0.5)
            self.play(FadeIn(heads), LaggedStart(*[FadeIn(rows[s]["cs"], shift=0.2 * RIGHT) for s in SEQS], lag_ratio=0.1), run_time=1.2)

        with self.voice("p6c"):
            r = rows["HTH"]
            box = SurroundingRectangle(VGroup(r["cs"], r["dm"]), color=ACCENT, buff=0.08)
            self.play(Create(box), run_time=0.5)
            self.cue("正面之后是反面")
            a1 = CurvedArrow(r["cs"][0].get_top() + 0.05 * UP, r["cs"][1].get_top() + 0.05 * UP, angle=-PI / 2, color=HIT)
            self.play(Create(a1), FadeIn(r["fl"]), run_time=0.7)
            self.cue("反面之后是正面")
            a2 = CurvedArrow(r["cs"][1].get_bottom() + 0.05 * DOWN, r["cs"][2].get_bottom() + 0.05 * DOWN, angle=PI / 2, color=MISS)
            self.play(Create(a2), FadeIn(r["fr"]), run_time=0.7)
            self.cue("D 就是")
            self.play(FadeIn(r["dm"], scale=1.4), run_time=0.5)
            self.cue("其余序列")
            self.play(FadeOut(VGroup(a1, a2, box)), *[FadeIn(VGroup(rows[s]["fl"], rows[s]["fr"], rows[s]["dm"])) for s in SEQS if s != "HTH"], run_time=1.0)

        with self.voice("p6d"):
            bad = [s for s in SEQS if not rows[s]["ok"]]
            self.play(*[VGroup(rows[s]["cs"], rows[s]["fl"], rows[s]["fr"], rows[s]["dm"]).animate.set_opacity(0.22) for s in bad], run_time=0.8)
            n4 = T("8 种序列中，4 种有效，且等可能", 24, SOFT).move_to([4.2, 2.2, 0])
            self.play(FadeIn(n4), run_time=0.5)
            self.cue("D 的平均值")
            eq = M(r"E(D)=\frac{-1+0+0-1}{4}", size=40).move_to([4.2, 1.0, 0])
            eq2 = M(r"=-\tfrac12", size=56, color=ACCENT).next_to(eq, DOWN, buff=0.3)
            self.play(Write(eq), run_time=1.0)
            self.play(Write(eq2), run_time=0.6)
            self.cue("也就是")
            pp = T("= −50 个百分点", 26, ACCENT).next_to(eq2, DOWN, buff=0.15)
            self.play(FadeIn(pp), run_time=0.4)
            self.cue("这不是模拟误差")
            ex = T("精确枚举 · 数学期望", 24, SOFT).next_to(pp, DOWN, buff=0.35)
            self.play(FadeIn(ex), run_time=0.5)
            self.cue("这把尺子却")
            sk = T("系统性偏向负数", 30, MISS).next_to(ex, DOWN, buff=0.3)
            self.play(FadeIn(sk, scale=1.2), Circumscribe(eq2, color=MISS), run_time=1.0)
        self.clear_all()


# =====================================================================
# 第七章　偏差从哪里来
# =====================================================================
class WhyBias(NarratedScene):
    def construct(self):
        self.chapter("第七章", "偏差从哪里来", "scale")
        XS, XR, XX, XY, XP = -5.7, -3.9, -2.75, -2.05, -1.15
        U, S0 = 1.6, -0.25   # 选票条：每票长度、起点
        heads = VGroup(T("三次抛掷", 22, SOFT).move_to([XS, 3.15, 0]), T("左栏记录", 22, SOFT).move_to([XR, 3.15, 0]),
                       M("X", size=32, color=HIT).move_to([XX, 3.15, 0]), M("Y", size=32).move_to([XY, 3.15, 0]),
                       M("X/Y", size=32, color=ACCENT).move_to([XP, 3.15, 0]))
        rows = []
        for r, s in enumerate(SEQS):
            y = 2.55 - r * 0.62
            rec = cup_rec(s, "H")
            cs = VGroup(*[coin(f, 0.21) for f in s]).arrange(RIGHT, buff=0.1).move_to([XS, y, 0])
            rc = VGroup(*[coin(f, 0.17) for f in rec]).arrange(RIGHT, buff=0.08).move_to([XR, y, 0]) if rec else T("—", 22, SOFT).move_to([XR, y, 0])
            xv = M(str(rec.count("H")), size=32).move_to([XX, y, 0])
            yv = M(str(len(rec)), size=32).move_to([XY, y, 0])
            pv = M({0: r"\text{--}"}.get(len(rec), {(0, 1): "0", (1, 1): "1", (1, 2): r"\tfrac12", (2, 2): "1"}.get((rec.count("H"), len(rec)), "")), size=32, color=ACCENT).move_to([XP, y, 0])
            strip = VGroup()
            if rec:
                w = U / len(rec)
                for k, f in enumerate(rec):
                    strip.add(Rectangle(width=w, height=0.34, fill_color=HIT if f == "H" else MISS, fill_opacity=0.85,
                                        stroke_color=TEXT_C, stroke_width=1.5).move_to([S0 + w * (k + 0.5), y, 0]))
            rows.append(dict(s=s, rec=rec, g=VGroup(cs, rc, xv, yv, pv), cs=cs, pv=pv, strip=strip, y=y))
        note = T("这是 8 种可能的结果，不是同一次实验的数据", 18, SOFT).move_to([-3.4, -2.55, 0])

        with self.voice("p7a"):
            self.play(FadeIn(heads), LaggedStart(*[FadeIn(r["g"]) for r in rows], lag_ratio=0.08), FadeIn(note), run_time=1.6)
            self.play(*[r["g"].animate.set_opacity(0.25) for r in rows[:2]], run_time=0.4)
            self.cue("各自算出比例")
            avg = M(r"\frac{0+0+1+0+\frac12+1}{6}=\frac{5}{12}", size=40, color=ACCENT).move_to([3.6, 1.6, 0])
            lab1 = T("逐序列平均", 24, ACCENT).next_to(avg, UP, buff=0.2)
            self.play(LaggedStart(*[Indicate(r["pv"], color=ACCENT) for r in rows[2:]], lag_ratio=0.1), FadeIn(lab1), run_time=1.0)
            self.play(Write(avg), run_time=1.0)
            self.cue("但把所有记录")
            pool = M(r"\frac{0+0+1+0+1+2}{1+1+1+1+2+2}=\frac48=\frac12", size=36, color=GREEN_C).move_to([3.6, -0.6, 0])
            lab2 = T("全部汇总", 24, GREEN_C).next_to(pool, UP, buff=0.2)
            self.play(FadeIn(lab2), Write(pool), run_time=1.4)
            self.cue("同样的硬币")
            qm = T("为什么不一样？", 30, TEXT_C, font=SERIF).move_to([3.6, -2.0, 0])
            self.play(FadeIn(qm, scale=1.2), run_time=0.6)

        valid = rows[2:]
        with self.voice("p7b"):
            self.play(FadeOut(VGroup(avg, lab1, pool, lab2, qm)), run_time=0.5)
            vt = T("每个序列 1 票", 22, ACCENT).move_to([S0 + U / 2, 3.15, 0])
            self.play(FadeIn(vt), LaggedStart(*[FadeIn(r["strip"], shift=0.2 * LEFT) for r in valid], lag_ratio=0.12), run_time=1.4)
            self.cue("再平分给")
            self.play(Indicate(rows[6]["strip"], color=ACCENT), Indicate(rows[7]["strip"], color=ACCENT), run_time=0.8)
            self.cue("拼起来")
            blues = [p for r in valid for p in r["strip"] if p.get_fill_color() == ManimColor(HIT)]
            reds = [p for r in valid for p in r["strip"] if p.get_fill_color() == ManimColor(MISS)]
            k = 0.85 / U   # 拼接时 1 票 = 0.85 单位
            xb, xr = 1.75, 1.75
            tb, tr = VGroup(), VGroup()
            for p in blues:
                q = p.copy().stretch(k, 0).move_to([xb + p.width * k / 2, 1.9, 0]); xb += p.width * k; tb.add(q)
            for p in reds:
                q = p.copy().stretch(k, 0).move_to([xr + p.width * k / 2, 1.1, 0]); xr += p.width * k; tr.add(q)
            self.play(*[TransformFromCopy(p, q) for p, q in zip(blues, tb)], run_time=1.1)
            lb = T("正面 2.5 票", 24, HIT).next_to(tb, RIGHT, buff=0.2)
            self.play(FadeIn(lb), run_time=0.3)
            self.play(*[TransformFromCopy(p, q) for p, q in zip(reds, tr)], run_time=1.1)
            lr = T("反面 3.5 票", 24, MISS).next_to(tr, RIGHT, buff=0.2)
            self.play(FadeIn(lr), run_time=0.3)
            self.cue("正面分到的")
            w4 = T("记录次数都是 4，权重却不同", 22, SOFT).move_to([4.3, 0.35, 0])
            self.play(FadeIn(w4), run_time=0.5)

        r_htt, r_hht = rows[3], rows[6]
        with self.voice("p7d"):
            self.play(*[r["g"].animate.set_opacity(0.25) for r in valid if r not in (r_htt, r_hht)],
                      *[r["strip"].animate.set_opacity(0.25) for r in valid if r not in (r_htt, r_hht)], FadeOut(w4), run_time=0.6)
            bx1 = SurroundingRectangle(VGroup(r_hht["cs"], r_hht["strip"]), color=HIT, buff=0.08)
            bx2 = SurroundingRectangle(VGroup(r_htt["cs"], r_htt["strip"]), color=MISS, buff=0.08)
            self.cue("如果第二次也是正面")
            self.play(Create(bx1), run_time=0.5)
            n1 = VGroup(T("第 2 次正面：既被记录，", 22, HIT), T("又让第 3 次获得记录资格", 22, HIT), T("→ 两次各分半票", 22, TEXT_C)).arrange(DOWN, aligned_edge=LEFT, buff=0.08).move_to([4.4, -1.0, 0])
            self.play(FadeIn(n1), Indicate(r_hht["strip"], color=ACCENT), run_time=0.9)
            self.cue("如果第二次是反面")
            self.play(Create(bx2), run_time=0.5)
            n2 = VGroup(T("第 2 次反面：记录就此中断", 22, MISS), T("→ 独占一整票", 22, TEXT_C)).arrange(DOWN, aligned_edge=LEFT, buff=0.08).move_to([4.4, -0.0, 0]).shift(0.15 * UP)
            self.play(FadeIn(n2), Indicate(r_htt["strip"], color=ACCENT), run_time=0.9)

        with self.voice("p7e"):
            keep = {self.bg, self.header}
            self.play(*[FadeOut(m) for m in self.mobjects if m not in keep], run_time=0.6)
            l1 = T("正面会创造新的记录机会", 32).move_to([0, 2.2, 0])
            l2 = T("→ 更容易落在记录多、单次权重小的序列里", 28, SOFT).next_to(l1, DOWN, buff=0.25)
            self.play(FadeIn(l1), run_time=0.6)
            self.play(FadeIn(l2), run_time=0.6)
            self.cue("问题出在分母")
            ineq = M(r"E\!\left(\frac{X}{Y}\,\middle|\,Y>0\right)", r"\neq", r"\frac{E(X)}{E(Y)}", size=56).move_to([0, -0.4, 0])
            ineq[1].set_color(MISS)
            self.play(Write(ineq), run_time=1.3)
            self.play(Circumscribe(ineq[0][3], color=ACCENT), run_time=0.8)
            self.cue("比值的期望")
            v1 = M(r"\tfrac{5}{12}", size=44, color=ACCENT).next_to(ineq[0], DOWN, buff=0.35)
            v2 = M(r"\tfrac{1}{2}", size=44, color=GREEN_C).next_to(ineq[2], DOWN, buff=0.35)
            self.play(FadeIn(v1), FadeIn(v2), run_time=0.6)
            yy = T("分母 Y（记录数）本身随结果变化", 24, SOFT).move_to([0, -2.55, 0])
            self.play(FadeIn(yy), run_time=0.4)

        with self.voice("p7f"):
            self.play(FadeOut(VGroup(l1, l2, ineq, v1, v2, yy)), run_time=0.5)
            cl = pic("record_card", 1.4).move_to([-3.2, 0.3, 0]); cr = pic("record_card", 1.4).move_to([2.8, 0.3, 0])
            tl = T("左栏：正面之后", 26, HIT).next_to(cl, UP, buff=0.2); tr = T("右栏：反面之后", 26, MISS).next_to(cr, UP, buff=0.2)
            self.play(drop(cl), drop(cr), FadeIn(tl), FadeIn(tr), run_time=0.6)
            al = Arrow(cl.get_right() + 0.3 * RIGHT + 0.6 * UP, cl.get_right() + 0.3 * RIGHT + 0.6 * DOWN, color=HIT, buff=0)
            tl2 = T("压低", 26, HIT).next_to(al, RIGHT, buff=0.1)
            self.play(GrowArrow(al), FadeIn(tl2), run_time=0.5)
            self.cue("反面让记录延续")
            ar = Arrow(cr.get_right() + 0.3 * RIGHT + 0.6 * DOWN, cr.get_right() + 0.3 * RIGHT + 0.6 * UP, color=MISS, buff=0)
            tr2 = T("推高", 26, MISS).next_to(ar, RIGHT, buff=0.1)
            self.cue("正面比例因此")
            self.play(GrowArrow(ar), FadeIn(tr2), run_time=0.6)
            self.cue("相减自然")
            eq = mx("$D", " = 左 − 右  →  偏向负数", size=32, color=ACCENT).move_to([0, -1.9, 0])
            self.play(Write(eq), run_time=0.9)
        self.clear_all()


# =====================================================================
# 第七章（续）　正确的基准怎么算？
# =====================================================================
class Baseline(NarratedScene):
    def construct(self):
        self.chapter("第七章", "正确的基准怎么算？", "computer")
        valid = ["THT", "HTT", "THH", "HTH"]
        dv = {"THT": "-1", "HTT": "0", "THH": "0", "HTH": "-1"}
        with self.voice("p7h"):
            rows = VGroup()
            for k, s in enumerate(valid):
                y = 2.1 - k * 0.6
                rows.add(VGroup(VGroup(*[coin(f, 0.2) for f in s]).arrange(RIGHT, buff=0.1).move_to([-5.0, y, 0]),
                                M(rf"D={dv[s]}", size=32, color=ACCENT).move_to([-3.2, y, 0]),
                                M(r"P=\tfrac18", size=32, color=SOFT).move_to([-1.6, y, 0])))
            self.play(LaggedStart(*[FadeIn(r) for r in rows], lag_ratio=0.15), run_time=1.0)
            e = M(r"E(D)=\frac{(-1+0+0-1)\cdot\frac18}{4\cdot\frac18}=-\frac12", size=36).move_to([2.6, 1.2, 0])
            self.play(Write(e), run_time=1.4)
            self.cue("回到篮球")
            ch = VGroup(M(r"n:\;3\to100", size=38, color=ACCENT), M(r"k:\;1\to3", size=38, color=ACCENT)).arrange(RIGHT, buff=1.2).move_to([0, -0.15, 0])
            self.play(FadeOut(rows), e.animate.scale(0.7).move_to([3.5, 2.7, 0]), FadeIn(ch, shift=0.2 * UP), run_time=0.8)
            self.cue("列出所有可能")
            steps = VGroup(T("① 假设每球独立", 24), T("② 列出所有可能序列 s", 24), T("③ 用滑动窗口算 D(s)", 24), T("④ 按出现概率加权平均", 24, ACCENT)).arrange(RIGHT, buff=0.45).move_to([0, -1.0, 0])
            self.play(LaggedStart(*[FadeIn(s_, shift=0.15 * UP) for s_ in steps[:3]], lag_ratio=0.5), run_time=1.6)
            self.cue("再按序列")
            self.play(FadeIn(steps[3], shift=0.15 * UP), run_time=0.5)
            f1 = M(r"P_p(s)=p^{m(s)}(1-p)^{\,n-m(s)}", size=38).move_to([-3.2, 1.2, 0])
            f2 = M(r"b(n,p,k)=\frac{\sum D(s)\,P_p(s)}{\sum P_p(s)}", size=40, color=ACCENT).move_to([2.9, 1.2, 0])
            only = T("只对 D 有定义的序列求和", 20, SOFT).next_to(f2, DOWN, buff=0.15)
            self.play(Write(f1), run_time=1.0)
            self.play(Write(f2), FadeIn(only), run_time=1.1)
            self.cue("这就是没有热手")
            self.play(Circumscribe(f2, color=ACCENT), run_time=1.0)

        with self.voice("p7h1"):
            self.play(FadeOut(VGroup(e, ch, steps, f1, f2, only)), run_time=0.5)
            # 概率树：逐层展开，再合并相同状态（示意）
            depth = 5
            nodes, edges = [], VGroup()
            for l in range(depth + 1):
                n = 2 ** l
                nodes.append([np.array([-6.0 + l * 1.12, (i - (n - 1) / 2) * (4.6 / max(n, 2)) + 0.3, 0]) for i in range(n)])
            for l in range(depth):
                for i, p in enumerate(nodes[l]):
                    for c_ in (2 * i, 2 * i + 1):
                        edges.add(Line(p, nodes[l + 1][c_], color=HIT if c_ % 2 == 0 else MISS, stroke_width=1.6))
            self.play(LaggedStart(*[Create(e_) for e_ in edges], lag_ratio=0.01), run_time=1.8)
            big = M(r"2^{100}\approx1.27\times10^{30}", size=44, color=ACCENT).move_to([3.5, 1.9, 0])
            big_l = T("种可能序列：无法逐一列举", 24).next_to(big, DOWN, buff=0.15)
            self.play(Write(big), FadeIn(big_l), run_time=0.9)
            self.cue("原论文用递推")
            lat_nodes = [[np.array([-6.0 + l * 1.12, (i - l / 2) * 0.75 + 0.3, 0]) for i in range(l + 1)] for l in range(depth + 1)]
            lat = VGroup()
            for l in range(depth):
                for i, p in enumerate(lat_nodes[l]):
                    lat.add(Line(p, lat_nodes[l + 1][i], color=MISS, stroke_width=3), Line(p, lat_nodes[l + 1][i + 1], color=HIT, stroke_width=3))
            dots_ = VGroup(*[Dot(p, radius=0.07, color=TEXT_C) for lv in lat_nodes for p in lv])
            self.play(ReplacementTransform(edges, lat), FadeIn(dots_), run_time=1.4)
            tag = VGroup(T("论文：精确递推", 26, ACCENT), T("相同统计状态合并，概率相加（示意）", 20, SOFT)).arrange(DOWN, buff=0.1).move_to([3.5, -0.3, 0])
            self.play(FadeIn(tag), run_time=0.5)

            self.cue("我们也可以用模拟")
            g = SIM["mc100"]
            edges_h = np.array(g["hist"]["edges"]); freq = np.array(g["hist"]["freq"])
            ymax = float(freq.max()) * 1.2
            ax = Axes(x_range=[-100, 100, 25], y_range=[0, ymax, ymax], x_length=9.5, y_length=3.6,
                      axis_config={"color": SOFT, "include_tip": False, "font_size": 22},
                      x_axis_config={"numbers_to_include": [-100, -50, 0, 50, 100]}).move_to([0, -0.05, 0])
            ax.y_axis.set_opacity(0)
            comp = pic("computer", 1.5).move_to([-5.6, 2.3, 0])
            ttl = VGroup(T("蒙特卡洛：40 万组独立投篮", 26), mx("$p=0.5,\\;n=100,\\;k=3", size=22, color=SOFT)).arrange(DOWN, buff=0.1).move_to([0.6, 2.75, 0])
            approx = T("近似演示", 20, ACCENT).next_to(ttl, RIGHT, buff=0.3)
            hb = VGroup()
            for lo, hi, f in zip(edges_h[:-1], edges_h[1:], freq):
                p0, p1 = ax.c2p(lo, 0), ax.c2p(hi, f)
                hb.add(Rectangle(width=p1[0] - p0[0], height=max(p1[1] - p0[1], 1e-3), fill_color=TEXT_C, fill_opacity=0.75,
                                 stroke_color=BG, stroke_width=1).move_to(p0, aligned_edge=DL))
            self.play(FadeOut(VGroup(lat, dots_, tag, big, big_l)), run_time=0.4)
            self.play(drop(comp), FadeIn(ttl), FadeIn(approx), Create(ax), run_time=0.7)
            self.play(LaggedStart(*[GrowFromEdge(b_, DOWN) for b_ in hb], lag_ratio=0.02), run_time=1.1)
            zero = DashedLine(ax.c2p(0, 0), ax.c2p(0, ymax), color=SOFT)
            self.play(Create(zero), run_time=0.3)
            self.cue("D 的平均值约为负八")
            mean = g["mean_pp"]
            ml = Line(ax.c2p(mean, 0), ax.c2p(mean, ymax), color=ACCENT, stroke_width=5)
            mt = T(f"100 球：均值 ≈ {mean:.0f}", 24, ACCENT).next_to(ml.get_top(), LEFT, buff=0.12)
            self.play(Create(ml), FadeIn(mt), run_time=0.6)
            self.cue("只投五十球")
            m50 = SIM["mc50"]["mean_pp"]
            ml2 = DashedLine(ax.c2p(m50, 0), ax.c2p(m50, ymax * 0.8), color=MISS, stroke_width=4)
            mt2 = T(f"50 球：≈ {m50:.0f}", 24, MISS).next_to(ml2.get_top(), LEFT, buff=0.12)
            self.play(Create(ml2), FadeIn(mt2), run_time=0.6)
            ex = SIM["exact"]
            exl = T(f"精确递推：{ex['b100']:.1f} / {ex['b50']:.1f} 个百分点", 18, SOFT).next_to(ax, DOWN, buff=0.45).align_to(ax, RIGHT)
            self.play(FadeIn(exl), run_time=0.3)
            self.cue("这不是球员手冷")
            name = VGroup(H("连串选择偏差", 40, ACCENT), T("Streak Selection Bias", 22, SOFT, font=SERIF)).arrange(DOWN, buff=0.08)
            name.move_to([3.9, 1.3, 0])
            bgbox = BackgroundRectangle(name, color=BG, fill_opacity=0.85, buff=0.15)
            self.cue("称为")
            self.play(FadeIn(bgbox), FadeIn(name, scale=1.15), run_time=0.7)
        self.clear_all()


# =====================================================================
# 第七章（续）　能不能换一把尺子？
# =====================================================================
class Alternatives(NarratedScene):
    def construct(self):
        self.chapter("第七章", "能不能换一把尺子？", "pencil")
        with self.voice("p7i"):
            l1 = mx("硬币：全部汇总  →  ", "$\\tfrac48=\\tfrac12", "  ✓", size=32, color=GREEN_C).move_to([0, 1.0, 0])
            self.play(FadeIn(l1), run_time=0.7)
            self.cue("为什么不")
            l2 = T("篮球数据：也这样汇总？", 34, ACCENT).move_to([0, -0.3, 0])
            self.play(FadeIn(l2, shift=0.2 * UP), run_time=0.6)

        def opt(n, s):
            return VGroup(T(f"方案{n}", 26, ACCENT, font=SERIF), T(s, 28)).arrange(RIGHT, buff=0.3).to_edge(UP, buff=0.75)

        with self.voice("p7j"):
            self.play(FadeOut(VGroup(l1, l2)), run_time=0.4)
            o1 = opt("一", "单人：所有窗口的记录汇总")
            self.play(FadeIn(o1), run_time=0.5)
            seq = "中中中中失中中中中失"
            ds = VGroup(*[shot(c == "中", 0.2) for c in seq]).arrange(RIGHT, buff=0.08).move_to([-3.2, 1.6, 0])
            w1 = SurroundingRectangle(ds[0:3], color=ACCENT, buff=0.04); w2 = SurroundingRectangle(ds[1:4], color=ACCENT, buff=0.04)
            self.play(FadeIn(ds), Create(w1), Create(w2), run_time=0.8)
            self.cue("这正是")
            same = mx("$=", " 1985 年的方法（第二章的公式）", size=28, color=MISS).move_to([2.8, 1.6, 0])
            self.play(FadeIn(same), run_time=0.6)
            self.cue("硬币例子")
            many = VGroup(*[VGroup(*[coin(f, 0.13) for f in s]).arrange(RIGHT, buff=0.05) for s in
                            ("HTH", "HHT", "TTH", "THH", "HTT", "HHH", "TTT", "THT")]).arrange(DOWN, buff=0.08).move_to([-3.4, -1.1, 0])
            ml = T("硬币：无数条可能序列", 24, GREEN_C).next_to(many, RIGHT, buff=0.3)
            self.play(LaggedStart(*[FadeIn(m) for m in many], lag_ratio=0.08), FadeIn(ml), run_time=1.0)
            self.cue("而每名球员")
            one = VGroup(*[shot(c == "中", 0.13) for c in SEQ20]).arrange(RIGHT, buff=0.04).move_to([2.9, -0.5, 0])
            ol = T("球员：只有一条真实序列", 24, MISS).next_to(one, DOWN, buff=0.2)
            self.play(FadeIn(one), FadeIn(ol), run_time=0.7)

        with self.voice("p7k"):
            self.play(FadeOut(VGroup(o1, ds, w1, w2, same, many, ml, one, ol)), run_time=0.4)
            o2 = opt("二", "跨球员：把不同球员的记录汇总")
            self.play(FadeIn(o2), run_time=0.5)
            pa = pic("shooter", 2.2).move_to([-5.3, 0.6, 0]); pb = pic("shooter", 2.2).move_to([-5.3, -1.7, 0])
            la = mx("甲 ", "$p=60\\%", size=24, color=HIT).next_to(pa, RIGHT, buff=0.2)
            lb = mx("乙 ", "$p=35\\%", size=24, color=MISS).next_to(pb, RIGHT, buff=0.2)
            na = T("都没有热手", 20, SOFT).next_to(la, DOWN, buff=0.1); nb = T("都没有热手", 20, SOFT).next_to(lb, DOWN, buff=0.1)
            self.play(FadeIn(pa), FadeIn(pb), FadeIn(la), FadeIn(lb), FadeIn(na), FadeIn(nb), run_time=0.7)
            self.cue("但球员不是")
            pool = SIM["pooled"]
            def cupbar(x, share_a, title, col):
                h = 3.0
                ra = Rectangle(width=1.3, height=h * share_a, fill_color=HIT, fill_opacity=0.85, stroke_width=0)
                rb = Rectangle(width=1.3, height=h * (1 - share_a), fill_color=MISS, fill_opacity=0.85, stroke_width=0)
                ra.move_to([x, -1.9, 0], aligned_edge=DOWN); rb.next_to(ra, UP, buff=0)
                frame = Rectangle(width=1.3, height=h, color=TEXT_C, stroke_width=2).move_to([x, -1.9 + h / 2, 0])
                t = T(title, 24, col).next_to(frame, UP, buff=0.15)
                pa_ = T(f"甲 {share_a*100:.0f}%", 20, INK).move_to(ra); pb_ = T(f"乙 {(1-share_a)*100:.0f}%", 20, INK).move_to(rb)
                return VGroup(frame, ra, rb, t, pa_, pb_)
            cH = cupbar(0.2, pool["share_a_in_hit_cup"], "连中栏", HIT)
            self.cue("命中率高的人")
            self.play(FadeIn(cH[0]), FadeIn(cH[3]), GrowFromEdge(cH[1], DOWN), GrowFromEdge(cH[2], DOWN), FadeIn(cH[4:]), run_time=0.9)
            self.cue("命中率低的人")
            cM = cupbar(2.6, pool["share_a_in_miss_cup"], "连失栏", MISS)
            self.play(FadeIn(cM[0]), FadeIn(cM[3]), GrowFromEdge(cM[1], DOWN), GrowFromEdge(cM[2], DOWN), FadeIn(cM[4:]), run_time=0.9)
            self.cue("即使谁都没有")
            res = VGroup(T("两栏的球员构成不同", 24, SOFT), mx("汇总 ", "$D>0", size=30, color=MISS), T("虚假的正差值", 24, MISS)).arrange(DOWN, buff=0.2).move_to([5.4, 0.0, 0])
            self.play(FadeIn(res), run_time=0.8)

        with self.voice("p7l"):
            self.play(FadeOut(Group(o2, pa, pb, la, lb, na, nb, cH, cM, res)), run_time=0.4)
            o3 = opt("三", "不重叠分组：25 个四球小组")
            self.play(FadeIn(o3), run_time=0.5)
            rng = np.random.default_rng(11)
            seq = (rng.random(100) < 0.5).astype(int)
            groups = VGroup()
            for gi in range(25):
                g4 = VGroup(*[shot(bool(seq[gi * 4 + j]), 0.12) for j in range(4)]).arrange(RIGHT, buff=0.03)
                groups.add(g4)
            groups.arrange_in_grid(5, 5, buff=(0.35, 0.25)).move_to([-3.0, 0.0, 0])
            self.play(LaggedStart(*[FadeIn(g4) for g4 in groups], lag_ratio=0.03), run_time=1.2)
            self.cue("前三球决定")
            marks = VGroup()
            for gi, g4 in enumerate(groups):
                first = seq[gi * 4:gi * 4 + 3]
                if first.sum() in (0, 3):
                    marks.add(SurroundingRectangle(g4[3], color=ACCENT, buff=0.03), SurroundingRectangle(g4[:3], color=SOFT, buff=0.03, stroke_width=1.5))
            self.play(Create(marks), run_time=0.8)
            self.cue("这样算的")
            good = mx("$E(D)=0", "  ✓", size=30, color=GREEN_C).move_to([3.6, 1.6, 0])
            self.play(FadeIn(good), run_time=0.5)
            self.cue("代价是")
            no = SIM["nonoverlap"]
            cmp_ = VGroup(
                mx("候选位置：", f"${no['windows_sliding']}\\to{no['windows_blocks']}", size=26),
                mx("连中后期望记录：", f"${no['E_records_sliding']:.1f}\\to{no['E_records_blocks']:.1f}", size=26),
                T("数据太少，估计不稳定  ✗", 26, MISS),
            ).arrange(DOWN, aligned_edge=LEFT, buff=0.3).move_to([3.7, -0.4, 0])
            self.play(FadeIn(cmp_[0]), run_time=0.5)
            self.cue("连中后的记录")
            self.play(FadeIn(cmp_[1]), run_time=0.5)
            self.play(FadeIn(cmp_[2]), run_time=0.5)

        with self.voice("p7m"):
            self.play(FadeOut(VGroup(o3, groups, marks, good, cmp_)), run_time=0.4)
            data = [("方案", "零假设下的基准", "数据利用"),
                    ("单人滑动窗口汇总", "负偏差", "全部窗口"),
                    ("跨球员直接汇总", "受球员差异影响", "全部窗口"),
                    ("非重叠分组汇总", "0（D 有定义时）", "约四分之一"),
                    ("原统计量 + 基准修正", "修正后为 0", "全部窗口")]
            tbl = VGroup()
            for i, row in enumerate(data):
                col = SOFT if i == 0 else (ACCENT if i == 4 else TEXT_C)
                tbl.add(VGroup(*[T(c_, 24, col).move_to([x, 2.4 - i * 0.55, 0]) for c_, x in zip(row, (-3.6, 0.6, 4.0))]))
            ln = Line([-6, 2.12, 0], [6, 2.12, 0], color=SOFT, stroke_width=1.5)
            self.play(FadeIn(tbl[0]), Create(ln), LaggedStart(*[FadeIn(r) for r in tbl[1:]], lag_ratio=0.25), run_time=1.4)
            hl = SurroundingRectangle(tbl[4], color=ACCENT, buff=0.08)
            self.play(Create(hl), run_time=0.5)
            self.cue("保留原统计量")
            ru = pic("ruler", w=3.0).move_to([-4.3, -1.3, 0])
            self.play(drop(ru), run_time=0.5)
            self.cue("基础命中率未知")
            f1 = M(r"\tilde p_i=\frac{m_i}{n_i}", size=38).move_to([0.0, -0.9, 0])
            f2 = M(r"b_i=b(n_i,\tilde p_i,3)", size=38).next_to(f1, RIGHT, buff=0.8)
            self.play(Write(f1), run_time=0.7)
            self.play(Write(f2), run_time=0.7)
            self.cue("实测的 D")
            f3 = M(r"D_{\text{adj},i}=D_i-b_i", size=46, color=ACCENT).move_to([1.8, -2.1, 0])
            self.play(Write(f3), run_time=0.9)
        self.clear_all()


# =====================================================================
# 第八章　反转
# =====================================================================
class Reversal(NarratedScene):
    def construct(self):
        self.chapter("第八章", "反转", "journal")
        P = SIM["paper"]
        with self.voice("p8a"):
            a = mx("真实条件概率之差 ", "$=0", size=32).move_to([-0.5, 1.6, 0])
            ok = T("✓", 40, GREEN_C).next_to(a, RIGHT, buff=0.4)
            self.play(FadeIn(a), run_time=0.6)
            self.play(FadeIn(ok, scale=1.4), run_time=0.3)
            self.cue("滑动窗口也可以用")
            b = mx("滑动窗口统计量 ", "$D", "  可以用", size=32).move_to([-0.5, 0.6, 0])
            ok2 = T("✓", 40, GREEN_C).next_to(b, RIGHT, buff=0.4)
            self.play(FadeIn(b), FadeIn(ok2), run_time=0.6)
            self.cue("错的是")
            c = mx("样本比例之差的期望 ", "$E(D)=0", size=32).move_to([-0.5, -0.6, 0])
            self.play(FadeIn(c), run_time=0.6)
            st = Line(c.get_left() + 0.1 * LEFT, c.get_right() + 0.1 * RIGHT, color=MISS, stroke_width=6)
            self.cue("直接当成")
            self.play(Create(st), run_time=0.5)
            fix = mx("100 球、", "$p=0.5", "：", "$E(D)\\approx-8\\%", size=28, color=ACCENT).next_to(c, DOWN, buff=0.4)
            self.play(FadeIn(fix, shift=0.2 * UP), run_time=0.6)

        table = pic("gvt1985_table4", 2.2).move_to([-3.6, 2.2, 0])
        nl1 = NumberLine(x_range=[-25, 30, 5], length=11.5, color=SOFT, include_numbers=True, font_size=22).move_to([0, -0.3, 0])
        nl2 = nl1.copy().move_to([0, -2.3, 0])

        def marks(nl, b, d, adj, col):
            db = Dot(nl.n2p(b), radius=0.11, color=MISS); dd = Dot(nl.n2p(d), radius=0.11, color=HIT)
            lb = T(f"基准 ≈ {b:+.0f}", 20, MISS).next_to(db, UP, buff=0.15)
            ld = T(f"原始 D ≈ {d:+.0f}", 20, HIT).next_to(dd, UP, buff=0.15)
            ar = CurvedArrow(nl.n2p(b) + 0.62 * UP, nl.n2p(d) + 0.62 * UP, angle=-PI / 4, color=col)
            la = T(f"修正后 {adj:+.0f}", 24, col).next_to(ar, UP, buff=0.02)
            return db, dd, lb, ld, ar, la

        with self.voice("p8b"):
            self.play(FadeOut(VGroup(a, ok, b, ok2, c, st, fix)), run_time=0.4)
            self.play(FadeIn(table), run_time=0.6)
            r1 = img_box(table, *T4_ROW_M1, color=ACCENT, sw=3)
            m1 = P["m1"]
            info = VGroup(T("男队 1 号", 28, ACCENT), mx("$100", " 球命中 ", "$54", " 球", size=24),
                          mx("连中 3 后 ", "$.50\\,(12)", "，连失 3 后 ", "$.44\\,(9)", size=22, color=SOFT)).arrange(DOWN, aligned_edge=LEFT, buff=0.15).move_to([3.0, 2.2, 0])
            self.play(Create(r1), FadeIn(info), run_time=0.8)
            self.play(Create(nl1), run_time=0.6)
            db, dd, lb, ld, ar, la = marks(nl1, SIM["exact"]["b100_p54"], m1["raw_pp"], m1["adj_pp"], ACCENT)
            self.cue("原始 D")
            self.play(FadeIn(dd, scale=1.5), FadeIn(ld), run_time=0.5)
            self.cue("以百分之五十四")
            bb = mx("$b(100,\\,0.54,\\,3)\\approx", f"${SIM['exact']['b100_p54']:.1f}\\%", size=22, color=MISS).next_to(info, DOWN, buff=0.2, aligned_edge=LEFT)
            self.play(FadeIn(bb), run_time=0.5)
            self.cue("基准约为负八")
            self.play(FadeIn(db, scale=1.5), FadeIn(lb), run_time=0.5)
            self.cue("修正后就是")
            self.play(Create(ar), FadeIn(la), run_time=0.8)
            self.cue("命中比例没有变")
            self.play(Indicate(ld, color=ACCENT), Indicate(lb, color=ACCENT), run_time=0.9)

        with self.voice("p8c"):
            r8 = img_box(table, *T4_ROW_M8, color=MISS, sw=3)
            m8 = P["m8"]
            info8 = VGroup(T("男队 8 号", 28, MISS), mx("只投了 ", "$50", " 球", size=24)).arrange(RIGHT, buff=0.3).move_to([4.3, -1.45, 0])
            self.play(Create(r8), FadeIn(info8), Create(nl2), run_time=0.8)
            db8, dd8, lb8, ld8, ar8, la8 = marks(nl2, m8["bias_pp"], m8["raw_pp"], m8["adj_pp"], MISS)
            self.cue("原始 D 是")
            self.play(FadeIn(dd8, scale=1.5), FadeIn(ld8), run_time=0.5)
            self.cue("基准却")
            self.play(FadeIn(db8, scale=1.5), FadeIn(lb8), run_time=0.5)
            self.cue("修正后是")
            self.play(Create(ar8), FadeIn(la8), run_time=0.8)
            self.cue("投篮数和命中率")
            note = T("每人分别计算基准", 24, ACCENT).move_to([4.6, 0.75, 0])
            self.play(FadeIn(note), run_time=0.5)

        with self.voice("p8d"):
            keep = {self.bg, self.header}
            self.play(*[FadeOut(m) for m in self.mobjects if m not in keep], run_time=0.5)
            vals = sorted(P["bias_adj"])
            ax = Axes(x_range=[0, 26, 5], y_range=[-40, 60, 20], x_length=8.6, y_length=4.4,
                      axis_config={"color": SOFT, "include_tip": False, "font_size": 22},
                      x_axis_config={"include_ticks": False},
                      y_axis_config={"numbers_to_include": [-40, -20, 0, 20, 40, 60]}).move_to([-1.6, 0.1, 0])
            yl = T("修正后的差值（百分点）", 20, SOFT).next_to(ax.y_axis, UP, buff=0.12).shift(1.0 * RIGHT)
            xl = T("25 名球员（按大小排序）", 20, SOFT).next_to(ax.c2p(13, -40), DOWN, buff=0.2)
            dots = VGroup(*[Dot(ax.c2p(i + 1, v * 100), radius=0.09, color=HIT if v > 0 else MISS) for i, v in enumerate(vals)])
            self.play(Create(ax), FadeIn(yl), FadeIn(xl), LaggedStart(*[FadeIn(d, scale=2) for d in dots], lag_ratio=0.04), run_time=0.9)
            self.cue("平均差值")
            m_raw = DashedLine(ax.c2p(0, 3), ax.c2p(26, 3), color=SOFT); t_raw = T("修正前 +3", 22, SOFT).next_to(m_raw, RIGHT, buff=0.1)
            m_adj = Line(ax.c2p(0, 13), ax.c2p(26, 13), color=ACCENT, stroke_width=4); t_adj = T("修正后 +13", 24, ACCENT).next_to(m_adj, RIGHT, buff=0.1)
            self.play(Create(m_raw), FadeIn(t_raw), run_time=0.5)
            self.play(TransformFromCopy(m_raw, m_adj), FadeIn(t_adj), run_time=0.8)
            self.cue("整体检验")
            pv = VGroup(M(r"p<0.01", size=40, color=ACCENT), T("整体检验，不是人人显著", 20, SOFT)).arrange(DOWN, buff=0.1).move_to([4.9, 1.9, 0])
            self.play(FadeIn(pv), run_time=0.6)
            self.cue("十九人")
            cnt = VGroup(M(r"19/25", size=48, color=HIT), T("修正差值为正", 22)).arrange(DOWN, buff=0.1).move_to([5.0, -1.4, 0])
            self.play(FadeIn(cnt), LaggedStart(*[Indicate(d, color=ACCENT, scale_factor=1.5) for d, v in zip(dots, vals) if v > 0], lag_ratio=0.03), run_time=1.0)

        with self.voice("p7n"):
            self.play(*[FadeOut(m) for m in self.mobjects if m not in keep], run_time=0.4)
            seq = "中失中中中失失中中失中中"
            row = VGroup(*[shot(c_ == "中", 0.22) for c_ in seq]).arrange(RIGHT, buff=0.1).move_to([0, 1.0, 0])
            lab = T("命中总数固定：8 中", 24, SOFT).next_to(row, UP, buff=0.25)
            self.play(FadeIn(row), FadeIn(lab), run_time=0.5)
            rng = np.random.default_rng(3)
            for _ in range(2):
                perm = rng.permutation(len(row))
                pos = [row[i].get_center() for i in range(len(row))]
                self.play(*[row[i].animate.move_to(pos[perm[i]]) for i in range(len(row))], run_time=0.6)
            self.cue("做了置换检验")
            t = VGroup(T("置换检验", 34, ACCENT, font=SERIF), T("打乱顺序 → 构造零假设分布 → 结论相同  ✓", 26)).arrange(DOWN, buff=0.25).move_to([0, -0.9, 0])
            self.play(FadeIn(t), run_time=0.6)

        with self.voice("p8e"):
            self.play(FadeOut(VGroup(row, lab, t)), run_time=0.4)
            chips = pic("chips", 1.8).move_to([-4.6, 1.0, 0])
            old = mx("原分析：", "$r\\approx0.02", size=24, color=SOFT).move_to([-4.6, -0.6, 0])
            self.play(drop(chips), FadeIn(old), run_time=0.7)
            self.cue("汇总来看")
            b1 = Rectangle(width=1.4, height=2.6, fill_color=HIT, fill_opacity=0.85, stroke_width=0).move_to([0.2, -2.0, 0], aligned_edge=DOWN)
            b2 = Rectangle(width=1.4, height=2.0, fill_color=SOFT, fill_opacity=0.7, stroke_width=0).move_to([2.6, -2.0, 0], aligned_edge=DOWN)
            l1 = T("被预测命中", 22).next_to(b1, DOWN, buff=0.1); l2 = T("被预测投失", 22).next_to(b2, DOWN, buff=0.1)
            yl = T("实际命中率（示意）", 18, SOFT).next_to(VGroup(b1, b2), UP, buff=0.9)
            self.play(GrowFromEdge(b1, DOWN), GrowFromEdge(b2, DOWN), FadeIn(l1), FadeIn(l2), FadeIn(yl), run_time=0.8)
            self.cue("实际命中率平均高出")
            br = BraceBetweenPoints([3.5, b2.get_top()[1], 0], [3.5, b1.get_top()[1], 0], RIGHT, color=ACCENT)
            bt = T("≈ +7 个百分点", 28, ACCENT).next_to(br, RIGHT, buff=0.1)
            self.play(GrowFromCenter(br), FadeIn(bt), run_time=0.6)

        with self.voice("p8f"):
            self.play(*[FadeOut(m) for m in self.mobjects if m not in keep], run_time=0.5)
            p85 = pic("gvt1985_title", 3.4).move_to([-3.3, 0.6, 0]).rotate(3 * DEGREES)
            p18 = pic("ms2018_title", 3.4).move_to([3.3, 0.6, 0]).rotate(-2 * DEGREES)
            self.play(drop(p85), run_time=0.6)
            self.play(drop(p18), run_time=0.6)
            ref = T("Econometrica 86(6), 2018 · DOI 10.3982/ECTA14943", 20, SOFT).next_to(p18, DOWN, buff=0.15)
            self.play(FadeIn(ref), run_time=0.4)
            self.cue("三十多年前")
            l85 = T("“热手不存在”", 24, SOFT).next_to(p85, DOWN, buff=0.15)
            self.play(FadeIn(l85), run_time=0.5)
            self.cue("反而成了")
            arr = Arrow(p85.get_right(), p18.get_left(), color=ACCENT, buff=0.1)
            self.play(GrowArrow(arr), run_time=0.5)
            l18 = T("同一份数据：热手存在的显著证据", 28, ACCENT).move_to([0, -2.5, 0])
            self.play(FadeIn(l18, shift=0.2 * UP), run_time=0.7)
        self.clear_all()


# =====================================================================
# 尾声　真相在中间
# =====================================================================
class Epilogue(NarratedScene):
    def construct(self):
        self.chapter("尾声", "真相在中间", "basketball")
        sh = pic("shooter", 4.2).move_to([-4.8, -0.2, 0])
        with self.voice("p9a"):
            self.play(drop(sh), run_time=0.3)
            items = VGroup(H("热手确实存在", 40, ACCENT), T("但球场上的情况远比实验复杂", 28),
                           T("连续进球之后：防守更严密、出手更困难", 28, SOFT),
                           T("下一球传不传？看场上局势", 28)).arrange(DOWN, aligned_edge=LEFT, buff=0.38).move_to([1.4, 0.3, 0])
            for it, key in zip(items, ("热手确实存在", "但球场上", "连续进球的射手", "至于下一球")):
                self.cue(key)
                self.play(FadeIn(it, shift=0.2 * LEFT), run_time=0.5)

        with self.voice("p9c"):
            self.play(FadeOut(items), FadeOut(sh), run_time=0.5)
            cards = VGroup(
                mx("① 独立性：", "$P(\\text{H}\\mid\\text{HHH})=p", size=26),
                mx("② 比值的期望：", "$E(X/Y)\\neq E(X)/E(Y)", size=26),
                mx("③ 假设检验：零假设下的分布要算", size=26),
            ).arrange(DOWN, aligned_edge=LEFT, buff=0.35).move_to([0, 1.5, 0])
            self.play(LaggedStart(*[FadeIn(c, shift=0.2 * RIGHT) for c in cards], lag_ratio=0.3), run_time=1.6)
            self.cue("要算，不能猜")
            big = H("要算，不能猜", 56, ACCENT).move_to([0, -0.9, 0])
            self.play(Write(big), run_time=1.0)
            self.cue("看起来最自然")
            z = M(r"0\;?", size=60, color=MISS).next_to(big, DOWN, buff=0.35)
            self.play(FadeIn(z, scale=1.4), run_time=0.6)

        with self.voice("p9d"):
            self.play(FadeOut(VGroup(cards, big, z)), run_time=0.5)
            tl = VGroup(T("常识", 32), Arrow(ORIGIN, RIGHT * 1.4, color=SOFT), T("谬误", 32, MISS), Arrow(ORIGIN, RIGHT * 1.4, color=SOFT), T("重新认识热手", 32, ACCENT)).arrange(RIGHT, buff=0.3).move_to([0, 1.6, 0])
            self.play(LaggedStart(*[FadeIn(m) for m in tl], lag_ratio=0.25), run_time=1.4)
            ru = pic("ruler", w=6.0).move_to([0, 0.0, 0])
            self.play(drop(ru), run_time=0.6)
            self.cue("感谢观看")
            th = H("感谢观看", 44).move_to([0, -1.5, 0])
            self.play(FadeIn(th), run_time=0.6)
        refs = VGroup(
            T("Gilovich, Vallone & Tversky (1985). Cognitive Psychology, 17(3), 295–314.", 18, SOFT),
            T("Miller & Sanjurjo (2018). Surprised by the Hot Hand Fallacy? Econometrica, 86(6), 2019–2047.", 18, SOFT),
        ).arrange(DOWN, aligned_edge=LEFT, buff=0.1).move_to([0, -2.6, 0])
        self.play(FadeIn(refs), run_time=0.6)
        self.wait(2.5)
        self.clear_all(1.2)
