"""Deterministic, resizable terminal animations shared by startup and previews."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
import math
import random

from rich.text import Text

from .ui import ACCENT, BACKGROUND

BRIGHT, MEDIUM, DIM = "#eef3df", "#718d68", "#35483b"
SPLASH_SUBTITLE = "Engenharia da Computação - UFSC"


@dataclass(frozen=True)
class AnimationSpec:
    id: str
    label: str
    description: str
    slug: str


ANIMATION_OPTIONS = (
    AnimationSpec("snakes", "Cobrinhas", "Onze trilhas curvas chegam pelos quatro lados e desenham as letras.", "01-cobrinhas"),
    AnimationSpec("matrix", "Chuva digital", "Cascatas de símbolos revelam o logo no estilo Matrix.", "02-chuva-digital"),
    AnimationSpec("laser", "Laser", "Um feixe varre o terminal e grava o logo com pequenas faíscas.", "03-laser"),
    AnimationSpec("orbits", "Órbitas", "Partículas giram em espiral antes de se acomodar nas letras.", "04-orbitas"),
    AnimationSpec("slide", "Letras deslizantes", "Letras inteiras chegam de lados alternados com um pequeno rebote.", "05-letras-deslizantes"),
    AnimationSpec("decrypt", "Descriptografia", "Caracteres cifrados se estabilizam até revelar a marca.", "06-descriptografia"),
    AnimationSpec("waves", "Ondas", "O logo ondula em faixas e se alinha gradualmente.", "07-ondas"),
    AnimationSpec("grid", "Grade synth", "Uma grade luminosa acende os blocos do logo e depois se dissolve.", "08-grade-synth"),
)
ANIMATIONS = {effect.id: effect for effect in ANIMATION_OPTIONS}


FONT = {
    "W": ("10001", "10001", "10101", "10101", "01010"),
    "O": ("01110", "10001", "10001", "10001", "01110"),
    "R": ("11110", "10001", "11110", "10100", "10010"),
    "K": ("10001", "10010", "11100", "10010", "10001"),
    "F": ("11111", "10000", "11110", "10000", "10000"),
    "L": ("10000", "10000", "10000", "10000", "11111"),
    "C": ("01111", "10000", "10000", "10000", "01111"),
    "I": ("11111", "00100", "00100", "00100", "11111"),
}
WORD = "WORKFLOWCLI"
LOGO_LINES = tuple(
    " ".join("".join("█" if bit == "1" else " " for bit in FONT[letter][row]) for letter in WORD)
    for row in range(5)
)


@dataclass(frozen=True)
class Snake:
    points: tuple[tuple[float, float], ...]
    distances: tuple[float, ...]
    targets: tuple[tuple[int, int, str, float], ...]
    delay: float

    def position(self, distance: float) -> tuple[int, int] | None:
        if distance < 0 or distance > self.distances[-1]:
            return None
        index = min(bisect_right(self.distances, distance) - 1, len(self.points) - 2)
        x1, y1 = self.points[index]
        x2, y2 = self.points[index + 1]
        span = self.distances[index + 1] - self.distances[index]
        fraction = (distance - self.distances[index]) / span if span else 0
        return round(x1 + (x2 - x1) * fraction), round(y1 + (y2 - y1) * fraction)


class SplashRenderer:
    duration = 3.4
    tail_length = 12.0

    @lru_cache(maxsize=8)
    def layout(self, width: int, height: int) -> tuple[Snake, ...]:
        rng = random.Random(7129)
        large = width >= len(LOGO_LINES[0]) + 4 and height >= 10
        lines = LOGO_LINES if large else ("workflowCLI"[:width],)
        left = max(0, (width - len(lines[0])) // 2)
        top = max(0, (height - (9 if large else 1)) // 2)
        snakes = []
        for letter in range(len(WORD) if large else len(lines[0])):
            targets = []
            for row, line in enumerate(lines):
                columns = range(letter * 6, letter * 6 + 5) if large else (letter,)
                if row % 2:
                    columns = reversed(tuple(columns))
                for column in columns:
                    if line[column] != " ":
                        targets.append((left + column, top + row, line[column]))
            tx, ty, _ = targets[0]
            side = letter % 4
            origins = (
                (rng.uniform(0, width - 1), 0.0),
                (width - 1.0, rng.uniform(0, height - 1)),
                (rng.uniform(0, width - 1), height - 1.0),
                (0.0, rng.uniform(0, height - 1)),
            )
            sx, sy = origins[side]
            dx, dy = tx - sx, (ty - sy) * 2
            length = math.hypot(dx, dy) or 1
            nx, ny = -dy / length, dx / length
            amplitude = min(14.0, length * 0.24)
            phase = rng.uniform(-0.6, 0.6)
            points = []
            for step in range(81):
                t = step / 80
                wave = math.sin(2 * math.pi * t + phase) * math.sin(math.pi * t) * amplitude
                x = sx + (tx - sx) * t + nx * wave
                y = sy + (ty - sy) * t + ny * wave / 2
                points.append((max(0.0, min(width - 1.0, x)), max(0.0, min(height - 1.0, y))))
            points[-1] = (float(tx), float(ty))
            distances = [0.0]
            for a, b in zip(points, points[1:]):
                distances.append(distances[-1] + math.hypot(b[0] - a[0], (b[1] - a[1]) * 2))
            deposits = [(tx, ty, targets[0][2], distances[-1])]
            for x, y, char in targets[1:]:
                px, py = points[-1]
                points.append((float(x), float(y)))
                distances.append(distances[-1] + math.hypot(x - px, (y - py) * 2))
                deposits.append((x, y, char, distances[-1]))
            snakes.append(Snake(tuple(points), tuple(distances), tuple(deposits), rng.uniform(0, 0.14)))
        return tuple(snakes)

    def render(self, width: int, height: int, progress: float) -> Text:
        width, height = max(1, width), max(1, height)
        progress = max(0.0, min(progress, 1.0))
        cells: dict[tuple[int, int], tuple[str, str]] = {}
        settled: dict[tuple[int, int], tuple[str, str]] = {}
        large = width >= len(LOGO_LINES[0]) + 4 and height >= 10
        logo_width = len(LOGO_LINES[0]) if large else min(len(WORD), width)
        left = (width - logo_width) // 2
        sweep = (progress - 0.8) / 0.2 * (logo_width + 10) - 5
        for snake in self.layout(width, height):
            t = min(1.0, max(0.0, (progress - snake.delay) / 0.64))
            if progress < snake.delay:
                continue
            distance = (snake.distances[-1] + self.tail_length) * (1 - (1 - t) ** 1.4)
            for sample in range(32, -1, -1):
                offset = sample / 32 * self.tail_length
                position = snake.position(distance - offset)
                if position is None:
                    continue
                if sample < 4:
                    char, style = "█", "bold #e5efcc"
                elif sample < 12:
                    char, style = "▓", "#a7c080"
                elif sample < 23:
                    char, style = "▒", "#718d68"
                else:
                    char, style = "░", "#3c5143"
                cells[position] = (char, style)
            for x, y, char, arrival in snake.targets:
                if distance >= arrival:
                    glow = progress > 0.8 and abs(x - left - sweep) < 2.5
                    settled[(x, y)] = (char, "bold #eef3df" if glow else ACCENT)
        cells.update(settled)
        if progress > 0.8 and large:
            subtitle = SPLASH_SUBTITLE
            top = max(0, (height - 9) // 2)
            for index, char in enumerate(subtitle):
                cells[((width - len(subtitle)) // 2 + index, top + 7)] = (char, "#8c9690")
        text = Text(no_wrap=True, overflow="crop")
        for y in range(height):
            run: list[str] = []
            run_style = BACKGROUND
            for x in range(width):
                char, style = cells.get((x, y), (" ", BACKGROUND))
                if style != run_style:
                    text.append("".join(run), style=run_style)
                    run = []
                    run_style = style
                run.append(char)
            text.append("".join(run), style=run_style)
            if y < height - 1:
                text.append("\n")
        return text


@dataclass(frozen=True)
class Pixel:
    x: int
    y: int
    char: str
    delay: float
    angle: float
    radius: float


@dataclass(frozen=True)
class Canvas:
    width: int
    height: int
    left: int
    top: int
    logo_width: int
    large: bool
    letter_count: int
    letter_stride: int
    pixels: tuple[Pixel, ...]
    columns: tuple[tuple[int, float, int], ...]

    def put(self, cells, x, y, char="█", color=ACCENT):
        x, y = round(x), round(y)
        if 0 <= x < self.width and 0 <= y < self.height:
            cells[(x, y)] = (char, color)


class EffectRenderer:
    duration = 3.4

    def __init__(self, effect: str) -> None:
        self.effect = effect

    @lru_cache(maxsize=8)
    def layout(self, width: int, height: int) -> Canvas:
        rng = random.Random(7129)
        large = width >= len(LOGO_LINES[0]) + 4 and height >= 10
        lines = LOGO_LINES if large else ("workflowCLI"[:width],)
        left = (width - len(lines[0])) // 2
        top = max(0, (height - (9 if large else 1)) // 2)
        pixels = tuple(
            Pixel(left + x, top + y, char, rng.random(), rng.uniform(0, math.tau), rng.uniform(0.7, 1.1))
            for y, line in enumerate(lines) for x, char in enumerate(line) if char != " "
        )
        columns = tuple((x, rng.uniform(0, 15), rng.randint(5, 11)) for x in range(1, width, 2))
        return Canvas(width, height, left, top, len(lines[0]), large,
                      len(WORD) if large else len(lines[0]), 6 if large else 1, pixels, columns)

    def final(self, cells, progress, canvas):
        sweep = (progress - 0.84) / 0.16 * (canvas.logo_width + 10) - 5
        for pixel in canvas.pixels:
            glow = 0.84 < progress < 0.99 and abs(pixel.x - canvas.left - sweep) < 2
            canvas.put(cells, pixel.x, pixel.y, pixel.char, color=BRIGHT if glow else ACCENT)

    def rain(self, cells, p, canvas):
        frame = round(p * 75)
        for x, delay, tail in canvas.columns:
            head = p / 0.77 * (canvas.height + tail + 16) - delay
            for offset in range(tail):
                y = round(head - offset)
                symbol = random.Random(frame * 100003 + x * 127 + y).choice("01/<>:|+-")
                canvas.put(cells, x, y, symbol, BRIGHT if offset == 0 else MEDIUM if offset < 4 else DIM)
        for pixel in canvas.pixels:
            if p >= 0.27 + pixel.delay * 0.49:
                canvas.put(cells, pixel.x, pixel.y)

    def laser(self, cells, p, canvas):
        edge = canvas.left - 3 + p / 0.79 * (canvas.logo_width + 6)
        if p < 0.83:
            for y in range(3, canvas.height - 3):
                canvas.put(cells, edge, y, "│", DIM if y < canvas.top or y > canvas.top + 4 else BRIGHT)
            for x in range(3, min(canvas.width - 3, round(edge))):
                canvas.put(cells, x, canvas.top + 2, "─", DIM)
        rng = random.Random(round(p * 75))
        for pixel in canvas.pixels:
            if pixel.x <= edge:
                canvas.put(cells, pixel.x, pixel.y, color=BRIGHT if abs(pixel.x - edge) < 2 else ACCENT)
                if p < 0.8 and abs(pixel.x - edge) < 2:
                    canvas.put(cells, pixel.x + rng.randint(-3, 3), pixel.y + rng.randint(-3, 3), "·", BRIGHT)

    def orbits(self, cells, p, canvas):
        settled = {}
        cx, cy = (canvas.width - 1) / 2, canvas.top + 2
        for pixel in canvas.pixels:
            t = max(0, min(1, (p - pixel.delay * 0.15) / 0.65))
            ease = 1 - (1 - t) ** 3
            radius = canvas.width * 0.49 * pixel.radius * (1 - t) ** 2
            angle = pixel.angle + t * math.tau * 1.4
            x = cx + (pixel.x - cx) * ease + math.cos(angle) * radius
            y = cy + (pixel.y - cy) * ease + math.sin(angle) * radius / 2
            if t < 1:
                canvas.put(cells, x - math.sin(angle), y + math.cos(angle), "·", DIM)
                canvas.put(cells, x, y, "▓" if t > 0.5 else "▪", ACCENT if t > 0.5 else MEDIUM)
            else:
                canvas.put(settled, pixel.x, pixel.y)
        cells.update(settled)

    def slides(self, cells, p, canvas):
        trails, letters = {}, {}
        for letter in range(canvas.letter_count):
            delay = (letter % 4) * 0.045
            t = max(0, min(1, (p - delay) / 0.65))
            if p < delay:
                continue
            ease = 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2
            direction = ((-canvas.width, 0), (0, -canvas.height), (canvas.width, 0), (0, canvas.height))[letter % 4]
            for pixel in canvas.pixels:
                if (pixel.x - canvas.left) // canvas.letter_stride != letter:
                    continue
                if t < 0.9:
                    for lag in (0.06, 0.12):
                        old = max(0, t - lag)
                        old_ease = 1 + 2.70158 * (old - 1) ** 3 + 1.70158 * (old - 1) ** 2
                        canvas.put(trails, pixel.x + direction[0] * (1 - old_ease), pixel.y + direction[1] * (1 - old_ease), "░", DIM)
                canvas.put(letters, pixel.x + direction[0] * (1 - ease), pixel.y + direction[1] * (1 - ease), color=ACCENT)
        cells.update(trails)
        cells.update(letters)

    def decrypt(self, cells, p, canvas):
        frame = round(p * 48)
        for pixel in canvas.pixels:
            threshold = 0.18 + pixel.delay * 0.61
            if p >= threshold:
                canvas.put(cells, pixel.x, pixel.y)
            else:
                rng = random.Random(pixel.x * 71 + pixel.y * 23 + frame * 971)
                canvas.put(cells, pixel.x, pixel.y, rng.choice("01ABCDEF<>/{}%#"), BRIGHT if frame % 7 == 0 else MEDIUM)
        if p < 0.7:
            for x in range(canvas.left, canvas.left + canvas.logo_width, 3):
                canvas.put(cells, x, canvas.top - 2, random.Random(x + frame).choice("01· "), DIM)
                canvas.put(cells, x, canvas.top + 6, random.Random(x * 7 + frame).choice("01· "), DIM)

    def waves(self, cells, p, canvas):
        for pixel in canvas.pixels:
            delay = (pixel.x - canvas.left) / canvas.logo_width * 0.12
            t = max(0, min(1, (p - delay) / 0.68))
            amplitude = min(9, canvas.height * 0.35) * (1 - t) ** 1.4
            x = pixel.x + math.sin(t * 9 + pixel.y * 0.3) * amplitude * 0.5
            y = pixel.y + math.sin(pixel.x * 0.22 - t * 11) * amplitude
            canvas.put(cells, x, y, color=BRIGHT if abs(math.cos(pixel.x * 0.22 - t * 11)) < 0.2 else ACCENT)

    def grid(self, cells, p, canvas):
        if p < 0.82:
            fade = MEDIUM if p < 0.35 else DIM
            extent = min(1, p / 0.3)
            for x in range(5, canvas.width, 8):
                for y in range(round(canvas.height * extent)):
                    canvas.put(cells, x, y, "│", fade)
            for y in range(3, canvas.height, 4):
                for x in range(round(canvas.width * extent)):
                    canvas.put(cells, x, y, "┼" if (x - 5) % 8 == 0 else "─", fade)
            for x in range(5, canvas.width, 8):
                canvas.put(cells, x, (p * 40 + x / 8 * 3) % canvas.height, "▪", BRIGHT)
        for pixel in canvas.pixels:
            block = ((pixel.x - canvas.left) // 8 + (pixel.y - canvas.top) // 2) % 8
            threshold = 0.24 + block * 0.055
            if p >= threshold:
                canvas.put(cells, pixel.x, pixel.y, color=BRIGHT if p < threshold + 0.05 else ACCENT)

    def render(self, width: int, height: int, progress: float) -> Text:
        width, height = max(1, width), max(1, height)
        p = max(0.0, min(1.0, progress))
        canvas = self.layout(width, height)
        cells = {}
        effects = {"matrix": self.rain, "laser": self.laser, "orbits": self.orbits,
                   "slide": self.slides, "decrypt": self.decrypt, "waves": self.waves, "grid": self.grid}
        effects[self.effect](cells, p, canvas)
        if p >= 0.84:
            cells.clear()
            self.final(cells, p, canvas)
            if canvas.large:
                subtitle = SPLASH_SUBTITLE
                for offset, char in enumerate(subtitle):
                    canvas.put(cells, (width - len(subtitle)) // 2 + offset, canvas.top + 7, char, "#8c9690")
        text = Text(no_wrap=True, overflow="crop")
        for y in range(height):
            chars, style = [], BACKGROUND
            for x in range(width):
                char, next_style = cells.get((x, y), (" ", BACKGROUND))
                if style != next_style:
                    text.append("".join(chars), style=style)
                    chars, style = [], next_style
                chars.append(char)
            text.append("".join(chars), style=style)
            if y < height - 1:
                text.append("\n")
        return text


def create_renderer(animation: str = "snakes") -> SplashRenderer | EffectRenderer:
    if animation not in ANIMATIONS:
        raise ValueError(f"Animação desconhecida: {animation}")
    return SplashRenderer() if animation == "snakes" else EffectRenderer(animation)
