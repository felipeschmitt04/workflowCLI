"""Render candidate terminal animations without changing the application's splash.

Run: uv run python scripts/preview_animations.py
Requires ffmpeg with the librsvg decoder. Only the existing Rich dependency is used.
"""
from __future__ import annotations

import argparse
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from rich.console import Console
from rich.terminal_theme import TerminalTheme
from rich.text import Text

from workflowcli.animations import ANIMATION_OPTIONS, create_renderer

WIDTH, HEIGHT = 100, 26
THEME = TerminalTheme(
    (17, 19, 21), (226, 227, 221),
    [(17, 19, 21), (230, 152, 117), (167, 192, 128), (219, 188, 127),
     (135, 183, 178), (183, 158, 188), (135, 183, 178), (226, 227, 221)],
)


class Candidates:
    names = tuple((effect.slug, effect.label, effect.description) for effect in ANIMATION_OPTIONS)

    def __init__(self) -> None:
        self.renderers = tuple(create_renderer(effect.id) for effect in ANIMATION_OPTIONS)

    def render(self, index: int, p: float) -> Text:
        return self.renderers[index].render(WIDTH, HEIGHT, p)


def build_comparison(output: Path) -> None:
    inputs = []
    scales = []
    labels = []
    positions = []
    for index, (slug, _, _) in enumerate(Candidates.names):
        inputs.extend(["-ignore_loop", "1", "-i", str(output / f"{slug}.gif")])
        scales.append(f"[{index}:v]fps=12,scale=480:280,setsar=1[v{index}]")
        labels.append(f"[v{index}]")
        positions.append(f"{index % 2 * 480}_{index // 2 * 280}")
    stack = "".join(labels) + "xstack=inputs=8:layout=" + "|".join(positions)
    graph = ";".join(scales) + ";" + stack
    subprocess.run([
        "ffmpeg", "-v", "error", *inputs, "-filter_complex", graph,
        "-ss", "1.4", "-frames:v", "1", "-y", str(output / "comparativo.png"),
    ], check=True)
    subprocess.run([
        "ffmpeg", "-v", "error", *inputs, "-filter_complex",
        graph + ",split[a][b];[a]palettegen=max_colors=64:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=3",
        "-loop", "0", "-y", str(output / "comparativo.gif"),
    ], check=True)
    with ZipFile(output / "workflowcli-animacoes.zip", "w", ZIP_DEFLATED) as archive:
        for slug, _, _ in Candidates.names:
            archive.write(output / f"{slug}.gif", f"{slug}.gif")
        for name in ("index.html", "README.md", "comparativo.gif", "comparativo.png"):
            archive.write(output / name, name)
    print("Comparativo animado e pacote ZIP prontos.", flush=True)


def generate(output: Path, fps: int) -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise SystemExit("Instale ffmpeg com os utilitários ffmpeg/ffprobe e o decoder librsvg.")
    output.mkdir(parents=True, exist_ok=True)
    candidates = Candidates()
    animation_frames = round(3.4 * fps)
    hold_frames = round(0.9 * fps)
    for index, (slug, name, description) in enumerate(candidates.names):
        with tempfile.TemporaryDirectory(prefix="workflow-animation-") as temporary:
            frames = Path(temporary)
            final = candidates.render(index, 1).plain
            assert "▓" not in final and "▒" not in final and "░" not in final
            for frame in range(animation_frames + hold_frames):
                progress = min(1, frame / (animation_frames - 1))
                text = candidates.render(index, progress)
                assert len(text.plain.splitlines()) == HEIGHT
                assert all(len(line) == WIDTH for line in text.plain.splitlines())
                console = Console(record=True, width=WIDTH, height=HEIGHT, force_terminal=True,
                                  color_system="truecolor", file=StringIO(), no_color=False)
                console.print(text, end="")
                console.save_svg(frames / f"frame-{frame:03d}.svg", title=f"{index + 1:02d} / {name}", theme=THEME)
            gif = output / f"{slug}.gif"
            command = [
                "ffmpeg", "-v", "error", "-framerate", str(fps), "-width", "960", "-height", "560",
                "-i", str(frames / "frame-%03d.svg"),
                "-filter_complex", "split[a][b];[a]palettegen=max_colors=64:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=3",
                "-loop", "0", "-y", str(gif),
            ]
            subprocess.run(command, check=True)
            subprocess.run([
                "ffmpeg", "-v", "error", "-width", "960", "-height", "560",
                "-i", str(frames / f"frame-{round((animation_frames - 1) * 0.4):03d}.svg"),
                "-frames:v", "1", "-y", str(output / f"{slug}.png"),
            ], check=True)
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=width,height,nb_read_frames:format=duration",
                "-of", "json", str(gif),
            ], check=True, capture_output=True, text=True)
            info = json.loads(probe.stdout)
            assert int(info["streams"][0]["nb_read_frames"]) == animation_frames + hold_frames
            print(f"{index + 1:02d} {name}: {gif.stat().st_size // 1024} KiB · {info['format']['duration']}s", flush=True)
    links = []
    for index, (slug, name, description) in enumerate(candidates.names):
        links.append(f"| {index + 1:02d} | [{name}]({slug}.gif) | {description} |")
    (output / "README.md").write_text(
        "# Estudos de animação\n\nOito propostas com o mesmo logo, paleta, resolução e duração para facilitar a escolha. "
        "A primeira é a animação atual. As demais são estudos próprios inspirados nos efeitos de texto do Omarchy/TTE. "
        "Nenhuma opção foi ativada automaticamente.\n\n"
        "[Comparativo animado](comparativo.gif) · [Baixar todos](workflowcli-animacoes.zip) · [Galeria](index.html)\n\n"
        "| Opção | GIF | Movimento |\n| --- | --- | --- |\n" + "\n".join(links) +
        "\n\nReferências: [Omarchy](https://omarchy.org/screensaver/), "
        "[TerminalTextEffects](https://github.com/ChrisBuilds/terminaltexteffects).\n\n"
        "Para regenerar: `uv run python scripts/preview_animations.py`. Requer ffmpeg com librsvg.\n",
        encoding="utf-8",
    )
    cards = "\n".join(
        f'<article><h2>{i + 1:02d} · {name}</h2><img src="{slug}.gif" alt="{name}"><p>{description}</p><a href="{slug}.gif" download>Baixar GIF</a></article>'
        for i, (slug, name, description) in enumerate(candidates.names)
    )
    (output / "index.html").write_text(
        '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Animações · workflowCLI</title><style>body{background:#111315;color:#e2e3dd;font:16px system-ui;margin:32px auto;max-width:1440px;padding:0 20px}'
        'h1,h2,a{color:#a7c080}h1{margin-bottom:8px}header p{color:#8c9690}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,520px),1fr));gap:24px}'
        'article{border:1px solid #35483b;border-radius:12px;padding:20px;background:#191c1e}h2{font-size:20px}img{width:100%;display:block}article p{color:#b5beb6;min-height:42px}a{font-size:14px}</style>'
        '<header><h1>Qual movimento combina com o workflowCLI?</h1><p>Oito opções. Mesmo logo, mesma paleta. A opção 01 é a atual.</p></header><main>'
        + cards + '</main></html>', encoding="utf-8",
    )
    build_comparison(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("docs/animation-previews"))
    parser.add_argument("--fps", type=int, default=18)
    args = parser.parse_args()
    if not 5 <= args.fps <= 60:
        parser.error("--fps deve ficar entre 5 e 60.")
    generate(args.output, args.fps)
