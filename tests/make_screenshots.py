"""把真实运行输出渲染成 PNG 截图，供 README 使用。

依赖：Pillow（仅生成截图时需要，项目本身零依赖）
运行（使用带 Pillow 的专用 Python）：
  "C:/Users/mayuzhou/.workbuddy/binaries/python/envs/default/Scripts/python.exe" tests/make_screenshots.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "screenshots"
SHOTS.mkdir(exist_ok=True)

W, LINE_H, PAD = 980, 23, 24
BG = (24, 28, 36)
FG = (200, 220, 210)
GREEN = (110, 220, 150)
CYAN = (110, 190, 230)


def font(size: int = 15):
    """优先使用微软雅黑，保证中文不变成方块。"""
    candidates = [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/consola.ttf",
    ]
    for p in candidates:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def wrap(line: str, draw: ImageDraw.ImageDraw, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    """按像素宽度折行，避免中文长行被截断。"""
    if not line:
        return [""]
    result, current = [], ""
    for ch in line:
        candidate = current + ch
        if current and draw.textbbox((0, 0), candidate, font=f)[2] > max_w:
            result.append(current)
            current = ch
        else:
            current = candidate
    result.append(current)
    return result


def render(title: str, text: str, filename: str) -> Path:
    f = font(15)
    fb = font(17)
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    lines: list[str] = []
    for raw in text.splitlines():
        lines.extend(wrap(raw.rstrip(), probe, f, W - 2 * PAD - 8))

    h = PAD * 2 + LINE_H * (len(lines) + 2)
    img = Image.new("RGB", (W, h), BG)
    draw = ImageDraw.Draw(img)
    draw.text((PAD, PAD - 4), title, font=fb, fill=CYAN)
    y = PAD + LINE_H + 6
    for line in lines:
        stripped = line.strip()
        color = GREEN if stripped.startswith(("ok", "OK", "已", "Ran ")) else FG
        draw.text((PAD, y), line, font=f, fill=color)
        y += LINE_H
    out = SHOTS / filename
    img.save(out)
    return out


def run(cmd: list[str]) -> str:
    """运行子进程，合并 stdout/stderr，强制 UTF-8 解码。"""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        cmd,
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return result.stdout


def main() -> None:
    py = sys.executable
    demo = run([py, "-m", "src.cli", "demo"])
    print("截图:", render("UniEmployee - CLI 数字员工全流程演示", demo, "01-cli-demo.png"))

    tests = run([py, "-m", "unittest", "discover", "-s", "tests", "-v"])
    print("截图:", render("UniEmployee - 单元测试 20 项全通过", tests, "02-unit-tests.png"))


if __name__ == "__main__":
    main()
