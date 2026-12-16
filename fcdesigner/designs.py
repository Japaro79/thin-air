"""Design catalogue: every printable design, its sliders and its toolpath builder.

A design belongs to one technique family (how it gets material to stay where
a slicer would never put it). Each builder takes validated slider values and
the shared print settings and returns the ordered list of moves.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Callable

from fcdesigner import kit
from fcdesigner.patterns import PatternParams, build_moves
from fcdesigner.toolpath import Move
from fcdesigner.vase import VaseParams

BASE_LAYERS = 3
GOLDEN_ANGLE = math.pi * (3 - math.sqrt(5))


@dataclass(frozen=True)
class Param:
    key: str
    label: str
    min: float
    max: float
    default: float
    step: float = 1.0
    unit: str = ""
    group: str = "Forma"
    help: str = ""
    choices: tuple[str, ...] = ()

    @property
    def integer(self) -> bool:
        return bool(self.choices) or (float(self.step).is_integer() and float(self.min).is_integer())

    def clean(self, value) -> float:
        try:
            v = float(value)
        except (TypeError, ValueError):
            v = self.default
        if math.isnan(v):
            v = self.default
        v = min(self.max, max(self.min, v))
        return int(round(v)) if self.integer else v


@dataclass(frozen=True)
class Family:
    id: str
    name: str
    technique: str


@dataclass(frozen=True)
class Design:
    id: str
    name: str
    family: str
    blurb: str
    note: str
    params: tuple[Param, ...]
    build: Callable[[dict, SimpleNamespace], list[Move]] = field(repr=False)
    draws: bool = False  # takes a freehand drawing next to its sliders

    def clean(self, values: dict | None) -> dict:
        values = values or {}
        out = {p.key: p.clean(values.get(p.key, p.default)) for p in self.params}
        if self.draws:
            out["drawing"] = clean_drawing(values["drawing"]) if "drawing" in values else DEFAULT_DRAWING
        return out


MAX_STROKES, MAX_STROKE_POINTS = 40, 400

# One period of the nozzle's Z motion: u runs along the repeat, v is the height (0 lowest, 1 highest).
DEFAULT_DRAWING = [[[i / 48, round(0.5 - 0.5 * math.cos(2 * math.pi * i / 48), 4)] for i in range(49)]]


def clean_drawing(raw) -> list[list[list[float]]]:
    """Strokes of [u, v] points clamped to the unit tile; anything malformed is dropped."""
    strokes = []
    if not isinstance(raw, list):
        return strokes
    for stroke in raw:
        if not isinstance(stroke, list):
            continue
        points = []
        for point in stroke[:MAX_STROKE_POINTS]:
            try:
                u, v = float(point[0]), float(point[1])
            except (TypeError, ValueError, IndexError):
                continue
            if math.isfinite(u) and math.isfinite(v):
                points.append([min(1.0, max(0.0, u)), min(1.0, max(0.0, v))])
        if points:
            strokes.append(points)
        if len(strokes) == MAX_STROKES:
            break
    return strokes


def default_settings(**overrides) -> SimpleNamespace:
    s = SimpleNamespace(layer_height=0.2, extrusion_width=0.5, center_x=100.0, center_y=100.0)
    for k, v in overrides.items():
        setattr(s, k, v)
    return s


def choice(key: str, label: str, options: tuple[str, ...], default: int = 0, group: str = "Forma", help: str = "") -> Param:
    return Param(key, label, 0, len(options) - 1, default, 1, "", group, help, options)


# ---------------------------------------------------------------- path builder


class Path:
    """Collects moves in coordinates relative to the centre of the design."""

    def __init__(self, s: SimpleNamespace):
        self.s = s
        self.moves: list[Move] = []
        self.layer = 0

    def add(self, x: float, y: float, z: float, kind: str = "print", **extra) -> None:
        self.moves.append(Move(self.s.center_x + x, self.s.center_y + y, z, kind, self.layer, **extra))

    def polar(self, r: float, theta: float, z: float, kind: str = "print", **extra) -> None:
        self.add(r * math.cos(theta), r * math.sin(theta), z, kind, **extra)

    def start_at(self, x: float, y: float, z: float) -> None:
        """Travel to a point unless the nozzle is (almost) already there."""
        ax, ay = self.s.center_x + x, self.s.center_y + y
        if self.moves:
            last = self.moves[-1]
            if math.dist((last.x, last.y, last.z), (ax, ay, z)) <= 1.0:
                self.add(x, y, z, "print")
                return
        self.add(x, y, z, "travel")

    def hop(self, x: float, y: float, z: float, clear_z: float) -> None:
        """Lift, cross and come down: a travel that stays above what is already printed."""
        if self.moves:
            last = self.moves[-1]
            self.moves.append(Move(last.x, last.y, clear_z, "travel", self.layer))
        self.add(x, y, clear_z, "travel")
        self.add(x, y, z, "travel")

    def ring(self, r: float, z: float, start: float = 0.0, kind: str = "print") -> None:
        n = segments(r)
        self.start_at(r * math.cos(start), r * math.sin(start), z)
        for i in range(1, n + 1):
            self.polar(r, start + 2 * math.pi * i / n, z, kind)
        self.layer += 1

    def base(self, r: float, layers: int = BASE_LAYERS) -> float:
        """Flat spiral discs from the centre outwards. Returns the top Z."""
        w, eh = self.s.extrusion_width, self.s.layer_height
        n = segments(r)
        turns = max(1, math.ceil(r / w))
        z = 0.0
        for layer in range(layers):
            z = eh * (layer + 1)
            self.add(w / 2, 0.0, z, "travel")
            for i in range(1, turns * n + 1):
                theta = 2 * math.pi * i / n
                self.polar(min(w / 2 + w * i / n, r), theta, z)
            self.layer += 1
        return z


def segments(r: float) -> int:
    return int(min(180, max(48, round(2 * math.pi * r / 1.2))))


# ---------------------------------------------------------------------- lamp

LAMP = (
    choice("lamp", "Uso", ("Jarrón", "Lámpara"), 0, "Lámpara",
           "Como lámpara no lleva fondo: abajo se imprime el aro del kit LED 001. "
           "Si el radio inferior es mayor que el aro, este queda incrustado en un suelo que llega a la pared."),
)


def _floor(p: "Path", v: dict) -> tuple[dict, float]:
    """Print the floor the piece stands on, if it has one, and return the first free Z."""
    eh = p.s.layer_height
    return v, (p.base(v["bottom_radius"]) + eh if v["base"] == 0 else eh)


def _lamp(build):
    """Let a vase builder print the lamp kit's neck ring as its own bottom.

    A narrow vase stands on top of the ring. A wide one keeps its own radius: the ring is
    embedded in a flat floor that reaches the wall, and ring and wall climb together, one
    ring layer each time the wall gets that high, so the head never works beside a tall neighbour.
    """

    def wrapped(v: dict, s: SimpleNamespace) -> list[Move]:
        if v.get("lamp") != 1:
            return build(v, s)
        eh, w = s.layer_height, s.extrusion_width
        ring = kit.layers(eh, w)
        p = Path(s)

        def lay(j: int, floor_to: float = 0.0) -> None:
            z, lines = ring[j]
            for line in lines:
                p.start_at(line[0][0], line[0][1], z)
                for x, y in line[1:]:
                    p.add(x, y, z)
            r = kit.OUTER + w / 2
            while j < BASE_LAYERS and r <= floor_to - w + 1e-9:
                p.ring(r, z)
                p.layer -= 1
                r += w

        if v["bottom_radius"] < kit.OUTER + 3 * w:
            for j in range(len(ring)):
                lay(j)
                p.layer += 1
            wall = build(dict(v, bottom_radius=kit.SEAT, base=1), s)
            for m in wall:  # the wall starts on the ring's top face
                m.z += ring[-1][0]
                m.layer += p.layer
            return p.moves + wall

        wall = build(dict(v, base=1), s)
        j = 0
        last = None
        for m in wall:
            while j < len(ring) and m.kind != "travel" and m.z > ring[j][0] - eh / 2:
                p.layer = m.layer
                clear = max(ring[j][0], last.z if last else 0.0) + 2.0
                if last is not None:
                    p.moves.append(Move(last.x, last.y, clear, "travel", m.layer))
                first = ring[j][1][0][0]
                p.add(first[0], first[1], clear, "travel")
                lay(j, floor_to=v["bottom_radius"])
                tip = p.moves[-1]
                p.moves.append(Move(tip.x, tip.y, clear, "travel", m.layer))
                if last is not None:
                    p.moves.append(Move(last.x, last.y, clear, "travel", m.layer))
                    p.moves.append(Move(last.x, last.y, last.z, "travel", m.layer))
                j += 1
            p.moves.append(m)
            last = m
        p.layer = wall[-1].layer + 1 if wall else 0
        while j < len(ring):  # a wall lower than the ring
            lay(j, floor_to=v["bottom_radius"])
            p.layer += 1
            j += 1
        return p.moves

    return wrapped


# ------------------------------------------------------------------- strings


def _strings(v: dict, s: SimpleNamespace) -> list[Move]:
    """Low ring with threads bridged straight across it, tier above tier."""
    p = Path(s)
    eh = s.layer_height
    R, n = v["radius"], v["anchors"]
    pitch = 2 * math.pi / n
    z = eh
    while z <= v["rim_height"] + 1e-9:
        p.ring(R, z)
        z += eh
    clamp_layers = max(2, round(v["tier_gap"] / eh))
    for tier in range(v["tiers"]):
        k = int(min((n - 1) // 2, max(1, v["skip"] + tier * v["skip_step"])))
        phase = tier * v["twist"] * pitch
        angle = lambda i: phase + i * pitch
        for start in range(math.gcd(n, k)):
            p.start_at(R * math.cos(angle(start)), R * math.sin(angle(start)), z)
            i = start
            while True:
                i = (i + k) % n
                p.polar(R, angle(i), z, "bridge")
                if i == start:
                    break
        p.layer += 1
        last = phase + (math.gcd(n, k) - 1) * pitch
        z += eh
        for _ in range(clamp_layers):
            p.ring(R, z, start=last)
            z += eh
    return p.moves


STRINGS = Design(
    "strings", "Strings", "bridges",
    "Un aro bajo encordado como un instrumento. Cada hilo es un puente recto entre dos anclajes.",
    "Los hilos de más de unos 60 mm se comban. Usa el ventilador al máximo y una velocidad de puente baja.",
    (
        Param("radius", "Radio del aro", 20, 70, 40, 1, "mm"),
        Param("rim_height", "Borde bajo el primer nivel", 1, 20, 3, 0.5, "mm"),
        Param("anchors", "Anclajes en el aro", 8, 72, 36, 1, "", "Hilos"),
        Param("skip", "Anclajes que salta cada hilo", 2, 35, 13, 1, "", "Hilos",
              "Los valores altos acercan los hilos al centro."),
        Param("tiers", "Niveles de hilos", 1, 10, 4, 1, "", "Hilos"),
        Param("tier_gap", "Borde entre niveles", 0.4, 8, 2, 0.2, "mm", "Hilos"),
        Param("twist", "Giro por nivel", 0, 1, 0.5, 0.05, "anclaje", "Hilos"),
        Param("skip_step", "Cambio de salto por nivel", -4, 4, 0, 1, "", "Hilos"),
    ),
    _strings,
)


# --------------------------------------------------------------------- bloom


def _bloom(v: dict, s: SimpleNamespace) -> list[Move]:
    """Cup whose wall throws loops out into the air; they droop into petals."""
    p = Path(s)
    eh = s.layer_height
    v, z = _floor(p, v)
    H = v["height"]
    z_first = z
    since_row = math.inf
    row = 0
    N = v["petals"]
    while z <= H + 1e-9:
        f = (z - z_first) / max(H - z_first, eh)
        r = v["bottom_radius"] + (v["top_radius"] - v["bottom_radius"]) * f
        if z >= v["first_row"] and since_row >= v["row_gap"] - 1e-9 and z <= H - 2 * eh:
            length = v["petal_bottom"] + (v["petal_top"] - v["petal_bottom"]) * f
            half = min(v["loop_width"] / (2 * r), math.pi / N * 0.8)
            stagger = (row % 2) * math.pi / N
            step = 2 * math.pi / segments(r)
            theta = stagger - math.pi / N
            p.start_at(r * math.cos(theta), r * math.sin(theta), z)
            for i in range(N):
                centre = stagger + 2 * math.pi * i / N
                while theta + step < centre - half:
                    theta += step
                    p.polar(r, theta, z)
                p.polar(r, centre - half, z)
                p.polar(r + length, centre, z, "bridge")
                p.polar(r, centre + half, z, "bridge")
                theta = centre + half
            end = stagger - math.pi / N + 2 * math.pi
            while theta + step < end:
                theta += step
                p.polar(r, theta, z)
            p.polar(r, end, z)
            p.layer += 1
            since_row = 0.0
            row += 1
        else:
            p.ring(r, z)
            since_row += eh
        z += eh
    return p.moves


BLOOM = Design(
    "bloom", "Bloom", "drooloops",
    "Un vaso que lanza bucles de filamento al aire. La gravedad los dobla hasta formar pétalos.",
    "Los bucles se imprimen rectos hacia fuera y caen mientras se enfrían. Con menos ventilador caen más.",
    (
        Param("height", "Altura", 20, 150, 70, 1, "mm"),
        Param("bottom_radius", "Radio inferior", 8, 50, 18, 1, "mm"),
        Param("top_radius", "Radio superior", 8, 60, 26, 1, "mm"),
        choice("base", "Fondo", ("Cerrado", "Abierto")),
        Param("petals", "Pétalos por fila", 6, 48, 12, 1, "", "Pétalos"),
        Param("petal_bottom", "Longitud del pétalo abajo", 2, 40, 10, 0.5, "mm", "Pétalos"),
        Param("petal_top", "Longitud del pétalo arriba", 2, 40, 24, 0.5, "mm", "Pétalos"),
        Param("loop_width", "Ancho del bucle en la pared", 0.6, 16, 8, 0.2, "mm", "Pétalos"),
        Param("first_row", "Altura de la primera fila", 2, 40, 8, 1, "mm", "Pétalos"),
        Param("row_gap", "Pared entre filas", 1, 20, 7, 0.5, "mm", "Pétalos"),
    ) + LAMP,
    _lamp(_bloom),
)


# ---------------------------------------------------------------------- halo


def _halo(v: dict, s: SimpleNamespace) -> list[Move]:
    """Tube with a flat spiral shelf: every turn hangs off the turn before it."""
    p = Path(s)
    eh, w = s.layer_height, s.extrusion_width
    R = v["radius"]
    z = eh
    if v["base"] == 0:
        z = p.base(R) + eh
    while z <= v["wall_height"] + 1e-9:
        p.ring(R, z)
        z += eh
    z_top = z - eh
    inward = v["direction"] == 1
    width = min(v["width"], R - w) if inward else v["width"]
    pitch = w * (1 - v["overlap"] / 100)
    turns = max(1.0, width / pitch)
    n = segments(R if inward else R + width)
    total = int(turns * n)
    for i in range(1, total + 1):
        t = i / n
        f = i / total
        r = R - pitch * t if inward else R + pitch * t
        theta = 2 * math.pi * t
        zz = z_top + v["rise"] * f + v["ripple"] * f * math.sin(v["ripples"] * theta)
        p.polar(max(r, w / 2), theta, zz, "bridge")
        if i % n == 0:
            p.layer += 1
    return p.moves


HALO = Design(
    "halo", "Halo", "overhang",
    "Un tubo del que sale una repisa a 90 grados. La repisa es una sola espiral y cada vuelta se suelda a la anterior.",
    "La repisa necesita una velocidad de puente baja y un solape del 10 al 25 por ciento para sostenerse.",
    (
        Param("radius", "Radio del tubo", 10, 50, 22, 1, "mm"),
        Param("wall_height", "Altura del tubo", 3, 100, 28, 1, "mm"),
        choice("base", "Fondo", ("Cerrado", "Abierto"), 1),
        choice("direction", "La repisa crece", ("Hacia fuera", "Hacia dentro"), 0, "Repisa"),
        Param("width", "Ancho de la repisa", 3, 45, 24, 1, "mm", "Repisa"),
        Param("overlap", "Solape entre vueltas", 0, 40, 15, 1, "%", "Repisa"),
        Param("rise", "Subida a lo largo de la repisa", 0, 25, 0, 0.5, "mm", "Repisa",
              "Una repisa que sube se imprime mejor que una plana."),
        Param("ripple", "Ondulación del borde", 0, 4, 1.2, 0.1, "mm", "Repisa"),
        Param("ripples", "Ondas por vuelta", 2, 12, 6, 1, "", "Repisa"),
    ),
    _halo,
)


# ------------------------------------------------------------------- bristle

PROFILES = ("Cúpula", "Cuenco", "Onda", "Rampa en espiral")


def _bristle_height(profile: int, f: float, theta: float, lo: float, hi: float) -> float:
    if profile == 0:
        k = math.cos(f * math.pi / 2)
    elif profile == 1:
        k = f * f
    elif profile == 2:
        k = 0.5 + 0.5 * math.cos(f * 3 * math.pi)
    else:
        k = (theta % (2 * math.pi)) / (2 * math.pi)
    return lo + (hi - lo) * k


def _bristle(v: dict, s: SimpleNamespace) -> list[Move]:
    """Disc covered in vertical pins, grown a few millimetres at a time."""
    p = Path(s)
    R = v["radius"]
    z0 = p.base(R)
    lo, hi = min(v["min_height"], v["max_height"]), v["max_height"]
    field_r = max(R - 2.0, 1.0)
    pins = []
    for i in range(v["pins"]):
        f = math.sqrt((i + 0.5) / v["pins"])
        theta = i * GOLDEN_ANGLE
        h = _bristle_height(v["profile"], f, theta, lo, hi)
        pins.append((f * field_r * math.cos(theta), f * field_r * math.sin(theta), h))
    # visit in concentric bands so travels stay short
    pins.sort(key=lambda q: (int(math.hypot(q[0], q[1]) / 6), math.atan2(q[1], q[0])))
    stage = v["stage"]
    for k in range(math.ceil(hi / stage)):
        lo_z, clear = z0 + k * stage, z0 + (k + 1) * stage + 1.5
        for x, y, h in pins:
            if h <= k * stage + 1e-9:
                continue
            p.hop(x, y, lo_z, clear)
            p.add(x, y, z0 + min(h, (k + 1) * stage), "pin", dia=v["diameter"])
        p.layer += 1
    return p.moves


BRISTLE = Design(
    "bristle", "Bristle", "freeform",
    "Un disco de pines sueltos. Cada uno se dibuja hacia arriba sin nada alrededor.",
    "Los pines crecen por tramos cortos para que la boquilla trabaje siempre por encima del conjunto. Usa una velocidad de hebra muy baja.",
    (
        Param("radius", "Radio del disco", 10, 60, 28, 1, "mm"),
        Param("pins", "Pines", 6, 250, 90, 1, "", "Pines"),
        choice("profile", "Perfil de alturas", PROFILES, 0, "Pines"),
        Param("max_height", "Pin más alto", 3, 50, 22, 1, "mm", "Pines"),
        Param("min_height", "Pin más bajo", 0, 40, 4, 1, "mm", "Pines"),
        Param("diameter", "Diámetro del pin", 0.3, 1.2, 0.6, 0.05, "mm", "Pines"),
        Param("stage", "Altura del tramo", 1, 5, 2, 0.5, "mm", "Pines",
              "Menor que lo que sobresale la punta de la boquilla por debajo del hotend."),
    ),
    _bristle,
)


# ---------------------------------------------------------------------- coil


def _coil(v: dict, s: SimpleNamespace) -> list[Move]:
    """Springs drawn in mid-air, all of them growing one turn at a time."""
    p = Path(s)
    count, ring_r, r0 = v["coils"], v["ring_radius"], v["coil_radius"]
    if count == 1:
        ring_r = 0.0
    z0 = p.base(ring_r + r0 + 3.0)
    per_turn = 28
    turns = v["turns"]
    centres = [(ring_r * math.cos(2 * math.pi * c / count), ring_r * math.sin(2 * math.pi * c / count))
               for c in range(count)]

    def point(c: int, t: float):
        r = r0 * (1 - v["taper"] * t / turns)
        a = 2 * math.pi * t * (1 if c % 2 == 0 or v["mirror"] == 0 else -1)
        return centres[c][0] + r * math.cos(a), centres[c][1] + r * math.sin(a), z0 + v["pitch"] * t

    for turn in range(turns):
        clear = z0 + v["pitch"] * (turn + 1) + 1.5
        for c in range(count):
            x, y, z = point(c, turn)
            if count > 1 or turn == 0:
                p.hop(x, y, z, clear)
            for i in range(1, per_turn + 1):
                x, y, z = point(c, turn + i / per_turn)
                p.add(x, y, z, "pin", dia=v["diameter"])
        p.layer += 1
    return p.moves


COIL = Design(
    "coil", "Coil", "freeform",
    "Muelles dibujados en el aire. La hebra se enfría al salir de la boquilla y mantiene su curva.",
    "Imprime despacio y con el ventilador al máximo. Las hebras gruesas mantienen la curva mejor que las finas.",
    (
        Param("coils", "Muelles", 1, 8, 5, 1),
        Param("ring_radius", "Círculo donde se apoyan", 6, 45, 18, 1, "mm"),
        Param("coil_radius", "Radio del muelle", 2, 12, 5, 0.5, "mm", "Muelle"),
        Param("pitch", "Subida por vuelta", 2, 10, 4, 0.5, "mm", "Muelle"),
        Param("turns", "Vueltas", 1, 15, 6, 1, "", "Muelle"),
        Param("taper", "Estrechamiento hacia arriba", 0, 0.9, 0.3, 0.05, "", "Muelle"),
        choice("mirror", "Sentido de giro", ("Igual", "Alterno"), 1, "Muelle"),
        Param("diameter", "Diámetro de la hebra", 0.4, 1.2, 0.7, 0.05, "mm", "Muelle"),
    ),
    _coil,
)


# -------------------------------------------------------------------- pearls


def _pearls(v: dict, s: SimpleNamespace) -> list[Move]:
    """Vessel built from single blobs instead of lines."""
    p = Path(s)
    d = v["blob"]
    pitch = d * 0.72
    volume = math.pi / 6 * d ** 3 * 0.9
    z = d * 0.45
    layers = max(2, int((v["height"] - z) / pitch) + 1)
    for layer in range(layers):
        f = layer / (layers - 1)
        r = v["bottom_radius"] + (v["top_radius"] - v["bottom_radius"]) * f + v["bulge"] * math.sin(math.pi * f)
        r = max(r, d)
        count = max(6, int(2 * math.pi * r / (d * 0.95)))
        for i in range(count):
            theta = 2 * math.pi * (i + v["stagger"] * layer) / count
            p.polar(r, theta, z, "blob", volume=volume)
        p.layer += 1
        z += pitch
    return p.moves


PEARLS = Design(
    "pearls", "Pearls", "blobs",
    "Una vasija hecha de gotas. La boquilla se para, extruye una gota y sigue.",
    "El tamaño de la gota depende del filamento y la temperatura. Imprime una prueba baja antes de una alta.",
    (
        Param("height", "Altura", 10, 120, 48, 1, "mm"),
        Param("bottom_radius", "Radio inferior", 8, 50, 18, 1, "mm"),
        Param("top_radius", "Radio superior", 8, 50, 22, 1, "mm"),
        Param("bulge", "Panza", -15, 15, 7, 0.5, "mm"),
        Param("blob", "Tamaño de la gota", 1.5, 4, 2.6, 0.1, "mm", "Gotas"),
        Param("stagger", "Desfase por capa", 0, 1, 0.5, 0.05, "gota", "Gotas",
              "Con 0.5 se apilan como ladrillos. Los valores bajos dibujan espirales."),
    ),
    _pearls,
)


# --------------------------------------------------------------- weave / dew

WAVE_STEPS = 12  # points per wave; the crest is point 6
WELD = 0.1       # how far a crest pushes into the trough above it


WAVES = ("Seno", "Triángulo", "Trapecio")


def _wave(shape: int, x: float) -> float:
    """One period from -1 (trough, x = 0) to +1 (crest, x = 0.5) and back."""
    x %= 1.0
    if shape == 0:
        return -math.cos(2 * math.pi * x)
    triangle = 1 - 4 * abs(x - 0.5)
    return triangle if shape == 1 else min(1.0, max(-1.0, 1.8 * triangle))


def _weave_builder(drops: bool):
    """Wall woven from wavy strands: every trough lands on a crest of the row below."""

    def build(v: dict, s: SimpleNamespace) -> list[Move]:
        p = Path(s)
        eh = s.layer_height
        n, row = v["waves"], v["row"]
        amp = row / 2 + WELD
        v, z = _floor(p, v)
        rim_top = z + v["rim"]
        while z <= rim_top + 1e-9:
            p.ring(v["bottom_radius"], z)
            z += eh
        first = z + amp  # the troughs of the first row touch the rim
        rows = max(2, int((v["height"] - first - amp) / row) + 1)
        span = max((rows - 1) * row, row)
        twist = math.radians(v["twist_deg"])
        volume = math.pi / 6 * v.get("blob", 0.0) ** 3 * 0.9

        def point(k: int, i: int):
            theta = (k + 2 * i / WAVE_STEPS) * math.pi / n
            zc = first + k * row
            f = k * row / span
            r = v["bottom_radius"] + (v["top_radius"] - v["bottom_radius"]) * f + v["bulge"] * math.sin(math.pi * f)
            if v["lobes"]:
                grow = min(1.0, k * row / 10.0)  # the wall leaves the round rim gradually
                r += grow * v["lobe_depth"] * math.cos(v["lobes"] * (theta - twist * f))
            r = max(r, 4.0)
            return r * math.cos(theta), r * math.sin(theta), zc + amp * _wave(v["wave"], i / WAVE_STEPS)

        for k in range(rows):
            if k == 0:
                p.start_at(*point(0, 0))
            for i in range(1, n * WAVE_STEPS + 1):
                x, y, zz = point(k, i)
                p.add(x, y, zz, "pin", dia=v["diameter"])
                if drops and i % WAVE_STEPS == WAVE_STEPS // 2:
                    p.add(x, y, zz, "blob", volume=volume)
            if k < rows - 1:
                # climb half a wave again: the next row starts on this crest
                for i in range(1, WAVE_STEPS // 2 + 1):
                    p.add(*point(k, i), "pin", dia=v["diameter"])
            p.layer += 1
        return p.moves

    return build


_WEAVE_SHAPE = (
    Param("height", "Altura", 10, 150, 60, 1, "mm"),
    Param("bottom_radius", "Radio inferior", 10, 60, 24, 1, "mm"),
    Param("top_radius", "Radio superior", 10, 60, 28, 1, "mm"),
    Param("bulge", "Panza", -15, 15, 5, 0.5, "mm"),
    Param("lobes", "Lóbulos", 0, 8, 0, 1),
    Param("lobe_depth", "Profundidad de los lóbulos", 0, 8, 3, 0.5, "mm"),
    Param("twist_deg", "Torsión a lo largo de la altura", -180, 180, 0, 5, "grados"),
    choice("base", "Fondo", ("Cerrado", "Abierto")),
    Param("rim", "Borde macizo abajo", 0.4, 10, 1.2, 0.2, "mm"),
)

WEAVE = Design(
    "weave", "Weave", "nonplanar",
    "Una pared tejida con una sola hebra que sube y baja. Cada valle se suelda a la cresta de la fila anterior y entre ambos queda un hueco.",
    "La hebra solo se apoya en las crestas. Imprime despacio y con el ventilador al máximo. Sale mejor con boquilla de 0.6 u 0.8 mm que con 0.4.",
    _WEAVE_SHAPE + (
        Param("waves", "Ondas por vuelta", 6, 60, 26, 1, "", "Malla"),
        choice("wave", "Forma de la onda", WAVES, 0, "Malla"),
        Param("row", "Altura de la fila", 1, 6, 2, 0.1, "mm", "Malla",
              "La boquilla baja esta distancia entre dos crestas: debe caber su punta."),
        Param("diameter", "Diámetro de la hebra", 0.4, 1.2, 0.7, 0.05, "mm", "Malla"),
    ) + LAMP,
    _lamp(_weave_builder(drops=False)),
)

DEW = Design(
    "dew", "Dew", "blobs",
    "La misma malla tejida con una gota en cada cresta. La gota une dos filas y deja la pared llena de cuentas.",
    "La gota se extruye con la boquilla parada sobre la cresta. Si cuelga, baja su tamaño o la temperatura.",
    _WEAVE_SHAPE + (
        Param("waves", "Ondas por vuelta", 6, 60, 12, 1, "", "Malla"),
        choice("wave", "Forma de la onda", WAVES, 0, "Malla"),
        Param("row", "Altura de la fila", 1, 6, 2.5, 0.1, "mm", "Malla"),
        Param("diameter", "Diámetro de la hebra", 0.4, 1.2, 0.6, 0.05, "mm", "Malla"),
        Param("blob", "Tamaño de la gota", 1.5, 4, 2, 0.1, "mm", "Gotas"),
    ) + LAMP,
    _lamp(_weave_builder(drops=True)),
)


# -------------------------------------------------------------------- meadow


def _meadow(v: dict, s: SimpleNamespace) -> list[Move]:
    """Rings of springs over a disc, all growing one turn at a time."""
    p = Path(s)
    R, cr = v["radius"], v["coil_radius"]
    z0 = p.base(R)
    spacing = 2 * cr + v["gap"]
    outer = max(R - cr - 1.0, 0.0)
    lo, hi = min(v["min_turns"], v["max_turns"]), v["max_turns"]
    springs = []
    r = outer
    for _ in range(v["rings"]):
        count = int(2 * math.pi * r / spacing)
        if count < 3:
            springs.append((0.0, 0.0, 0.0, 0.0))
            break
        for j in range(count):
            theta = 2 * math.pi * j / count
            springs.append((r * math.cos(theta), r * math.sin(theta), r / outer, theta))
        r -= spacing
    turns = [max(1, round(_bristle_height(v["profile"], f, theta, lo, hi))) for _, _, f, theta in springs]
    per_turn = 20
    for turn in range(hi):
        clear = z0 + v["pitch"] * (turn + 1) + 1.5
        for (cx, cy, _, _), total in zip(springs, turns):
            if total <= turn:
                continue
            p.hop(cx + cr, cy, z0 + v["pitch"] * turn, clear)
            for i in range(1, per_turn + 1):
                a = 2 * math.pi * i / per_turn
                p.add(cx + cr * math.cos(a), cy + cr * math.sin(a), z0 + v["pitch"] * (turn + i / per_turn),
                      "pin", dia=v["diameter"])
        p.layer += 1
    return p.moves


MEADOW = Design(
    "meadow", "Meadow", "freeform",
    "Un plato cubierto de muelles en anillos. Todos crecen a la vez, vuelta a vuelta, y su altura dibuja el relieve.",
    "Deja hueco suficiente entre muelles para la boquilla. Imprime despacio y con el ventilador al máximo.",
    (
        Param("radius", "Radio del plato", 15, 60, 32, 1, "mm"),
        Param("rings", "Anillos de muelles", 1, 8, 3, 1),
        Param("gap", "Hueco entre muelles", 0.5, 8, 2, 0.5, "mm"),
        choice("profile", "Perfil de alturas", PROFILES, 1),
        Param("coil_radius", "Radio del muelle", 2, 8, 3.5, 0.5, "mm", "Muelle"),
        Param("pitch", "Subida por vuelta", 2, 8, 3, 0.5, "mm", "Muelle"),
        Param("max_turns", "Vueltas del muelle más alto", 1, 12, 6, 1, "", "Muelle"),
        Param("min_turns", "Vueltas del muelle más bajo", 1, 12, 2, 1, "", "Muelle"),
        Param("diameter", "Diámetro de la hebra", 0.4, 1.2, 0.7, 0.05, "mm", "Muelle"),
    ),
    _meadow,
)


# ---------------------------------------------------------------------- dune

MAX_SKIN, MIN_SKIN = 0.32, 0.08  # thickest and thinnest layer a 0.4 nozzle lays down cleanly
DUNE_PATTERNS = ("Dunas", "Ondas radiales", "Remolino", "Cúpula")


def _dune_shape(pattern: int, x: float, y: float, R: float, waves: int) -> float:
    r, theta = math.hypot(x, y), math.atan2(y, x)
    if pattern == 0:
        return 0.5 + 0.5 * math.sin(math.pi * waves * x / R + 0.7 * math.sin(math.pi * y / R))
    if pattern == 1:
        return 0.5 + 0.5 * math.cos(2 * math.pi * waves * r / R)
    if pattern == 2:
        return 0.5 + 0.5 * math.sin(2 * math.pi * waves * r / R + 3 * theta)
    return math.cos(math.pi * min(r / R, 1.0) / 2)


def _dune(v: dict, s: SimpleNamespace) -> list[Move]:
    """Solid relief with no stair steps: every layer is the same share of the local height."""
    p = Path(s)
    w, R, H = s.extrusion_width, v["radius"], v["height"]
    layers = math.ceil(H / MAX_SKIN)
    low = min(H, max(v["min_height"], layers * MIN_SKIN))
    spiral = []
    theta = 0.0
    while True:
        r = w / 2 + w * theta / (2 * math.pi)
        if r > R:
            break
        x, y = r * math.cos(theta), r * math.sin(theta)
        spiral.append((x, y, low + (H - low) * _dune_shape(v["pattern"], x, y, R, v["waves"])))
        theta += 1.2 / max(r, 1.2)
    for k in range(1, layers + 1):
        path = spiral if k % 2 else spiral[::-1]  # out, then back in: no travel between layers
        if k == 1:
            p.add(path[0][0], path[0][1], path[0][2] / layers, "travel")
        for x, y, h in path:
            p.add(x, y, h * k / layers, "print", gap=h / layers)
        p.layer += 1
    return p.moves


DUNE = Design(
    "dune", "Dune", "nonplanar",
    "Un relieve macizo sin escalones. Las capas no son planas: todas suben y bajan con la superficie y cambian de grosor.",
    "La boquilla sube y baja sobre la pieza. Con crestas altas y juntas puede rozar: empieza con pocas ondas.",
    (
        Param("radius", "Radio", 15, 45, 30, 1, "mm"),
        choice("pattern", "Relieve", DUNE_PATTERNS),
        Param("waves", "Ondas", 1, 8, 3, 1),
        Param("height", "Altura de la cresta", 1.5, 6, 4, 0.1, "mm"),
        Param("min_height", "Grosor en el valle", 0.6, 3, 1.2, 0.1, "mm", "Forma",
              "Sube solo si hace falta para que ninguna capa quede demasiado fina."),
    ),
    _dune,
)


# -------------------------------------------------------------------- basket


def _basket(v: dict, s: SimpleNamespace) -> list[Move]:
    """Spiral wall that swings in and out of its outline; the swing flips every few layers."""
    p = Path(s)
    eh, H = s.layer_height, v["height"]
    v, z0 = _floor(p, v)
    layers = max(2, int((H - z0) / eh))
    strands = v["strands"]
    n = int(max(48, min(360, strands * 12, 200_000 // layers)))
    p.start_at(v["bottom_radius"], 0.0, z0)
    for i in range(1, layers * n + 1):
        turn = (i - 1) // n
        theta = 2 * math.pi * i / n
        z = z0 + eh * max(0.0, i / n - 1)
        f = min(1.0, (z - z0) / max(H - z0, eh))
        r = v["bottom_radius"] + (v["top_radius"] - v["bottom_radius"]) * f + v["bulge"] * math.sin(math.pi * f)
        swing = v["depth"] * min(1.0, turn / 3) if v["base"] == 0 else v["depth"]  # leaves the round floor gradually
        flip = -1 if (turn // v["stack"]) % 2 else 1
        p.polar(max(r + flip * swing * math.sin(strands * theta), 4.0), theta, z)
        if i % n == 0:
            p.layer += 1
    return p.moves


BASKET = Design(
    "basket", "Basket", "relief",
    "Una pared que entra y sale de su contorno como el mimbre de una cesta. Cada pocas capas el vaivén se invierte.",
    "Se imprime como un jarrón en espiral normal. Con un vaivén mayor que el ancho de extrusión cada tira vuela sobre la anterior.",
    (
        Param("height", "Altura", 20, 150, 70, 1, "mm"),
        Param("bottom_radius", "Radio inferior", 15, 60, 26, 1, "mm"),
        Param("top_radius", "Radio superior", 15, 60, 34, 1, "mm"),
        Param("bulge", "Panza", -15, 15, 6, 0.5, "mm"),
        choice("base", "Fondo", ("Cerrado", "Abierto")),
        Param("strands", "Mimbres por vuelta", 4, 60, 22, 1, "", "Trenzado"),
        Param("depth", "Vaivén", 0.2, 3, 1.2, 0.1, "mm", "Trenzado"),
        Param("stack", "Capas por tira", 1, 30, 8, 1, "", "Trenzado"),
    ) + LAMP,
    _lamp(_basket),
)


# -------------------------------------------------------------------- cenefa

PROFILE_SAMPLES = 48
CURVE_STEPS = 24  # points per repeat; half a repeat is a whole number of them


def _profile(drawing) -> list[float]:
    """One period of the drawn curve as heights from -1 (lowest point) to +1 (highest)."""
    pts = sorted((u, v) for stroke in drawing for u, v in stroke)
    flat = [0.0] * PROFILE_SAMPLES
    if not pts:
        return flat
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    if hi - lo < 1e-6:
        return flat
    pts = [(pts[-1][0] - 1, pts[-1][1])] + pts + [(pts[0][0] + 1, pts[0][1])]  # the curve repeats
    table, j = [], 0
    for i in range(PROFILE_SAMPLES):
        u = i / PROFILE_SAMPLES
        while pts[j + 1][0] < u:
            j += 1
        (u0, v0), (u1, v1) = pts[j], pts[j + 1]
        v = v0 if u1 == u0 else v0 + (v1 - v0) * (u - u0) / (u1 - u0)
        table.append(2 * (v - lo) / (hi - lo) - 1)
    return table


def _cenefa(v: dict, s: SimpleNamespace) -> list[Move]:
    """Vase whose nozzle rides the drawn curve in Z, once per repeat, all the way round."""
    p = Path(s)
    eh, H, N, A = s.layer_height, v["height"], v["repeats"], v["amplitude"]
    table = _profile(v["drawing"])

    def g(x: float) -> float:
        x = (x % 1.0) * PROFILE_SAMPLES
        i = int(x) % PROFILE_SAMPLES
        return table[i] + (table[(i + 1) % PROFILE_SAMPLES] - table[i]) * (x - int(x))

    v, z0 = _floor(p, v)

    def radius(z: float) -> float:
        f = min(1.0, max(0.0, (z - z0) / max(H - z0, eh)))
        return max(v["bottom_radius"] + (v["top_radius"] - v["bottom_radius"]) * f
                   + v["bulge"] * math.sin(math.pi * f), 4.0)

    if v["mode"] == 0:
        # closed wall: one spiral, every turn carries the same curve, so each line lies on the last
        layers = max(2, int((H - z0 - A) / eh))
        n = int(max(48, min(720, N * CURVE_STEPS, 200_000 // layers)))
        lean = v["lean"] / 100 / 10  # periods per mm of height
        p.start_at(radius(z0), 0.0, z0)
        for i in range(1, layers * n + 1):
            theta = 2 * math.pi * i / n
            rise = eh * max(0.0, i / n - 1)  # one flat turn, then a steady climb
            grow = min(1.0, rise / (A + 2.0))  # the curve grows from the bed so nothing digs into it
            wave = g(N * i / n + lean * rise)
            # while it grows, crests sit further above the turn below and troughs closer: extrude for that gap
            gap = eh + A * wave * (grow - min(1.0, max(0.0, rise - eh) / (A + 2.0)))
            p.polar(radius(z0 + rise), theta, z0 + rise + A * grow * wave, gap=max(gap, 0.3 * eh))
            if i % n == 0:
                p.layer += 1
        return p.moves

    # open mesh: each row is shifted half a repeat and dropped until it touches the row below
    z = z0
    while z <= z0 + v["rim"] + 1e-9:
        p.ring(v["bottom_radius"], z)
        z += eh
    half = CURVE_STEPS // 2
    grid = [g(j / CURVE_STEPS) for j in range(CURVE_STEPS)]
    touch = max(range(CURVE_STEPS), key=lambda j: grid[j] - grid[(j + half) % CURVE_STEPS])
    pitch = max(A * (grid[touch] - grid[(touch + half) % CURVE_STEPS]) - 2 * WELD, 0.6)
    first = z + A  # the lowest points of the first row sit on the rim
    rows = max(2, int((H - first - A) / pitch) + 1)

    def point(k: int, j: int):
        zc = first + k * pitch
        theta = 2 * math.pi * j / (CURVE_STEPS * N)
        r = radius(zc)
        return r * math.cos(theta), r * math.sin(theta), zc + A * grid[(j + half * k) % CURVE_STEPS]

    start = min(range(CURVE_STEPS), key=lambda j: grid[j])
    p.start_at(*point(0, start))
    for k in range(rows):
        for j in range(start + 1, start + N * CURVE_STEPS + 1):
            p.add(*point(k, j), "pin", dia=v["diameter"])
        if k < rows - 1:
            # carry on along this row to the spot where the next one touches it
            nxt = (touch - half * k) % CURVE_STEPS
            for j in range(start + 1, start + (nxt - start) % CURVE_STEPS + 1):
                p.add(*point(k, j), "pin", dia=v["diameter"])
            start = nxt
        p.layer += 1
    return p.moves


CENEFA = Design(
    "cenefa", "Cenefa", "nonplanar",
    "Dibuja cómo sube y baja la boquilla en un tramo. El jarrón repite ese movimiento en Z a lo largo de cada vuelta.",
    "En pared cerrada cada línea se apoya en la anterior. En malla abierta la hebra solo toca la fila de abajo en un punto por tramo: imprime despacio.",
    (
        Param("height", "Altura", 20, 150, 70, 1, "mm"),
        Param("bottom_radius", "Radio inferior", 15, 60, 26, 1, "mm"),
        Param("top_radius", "Radio superior", 15, 60, 30, 1, "mm"),
        Param("bulge", "Panza", -15, 15, 5, 0.5, "mm"),
        choice("base", "Fondo", ("Cerrado", "Abierto")),
        choice("mode", "Tipo de pared", ("Pared cerrada", "Malla abierta"), 0, "Movimiento en Z"),
        Param("repeats", "Repeticiones por vuelta", 3, 60, 12, 1, "", "Movimiento en Z"),
        Param("amplitude", "Recorrido en Z", 0.5, 8, 2, 0.1, "mm", "Movimiento en Z",
              "La mitad de lo que hay entre el punto más bajo y el más alto. Si la subida es más empinada que el cono de la boquilla, choca."),
        Param("lean", "Inclinación (pared cerrada)", -50, 50, 0, 1, "% de tramo cada 10 mm", "Movimiento en Z"),
        Param("rim", "Borde macizo (malla abierta)", 0.4, 10, 1.2, 0.2, "mm", "Movimiento en Z"),
        Param("diameter", "Hebra (malla abierta)", 0.4, 1.2, 0.7, 0.05, "mm", "Movimiento en Z"),
    ) + LAMP,
    _lamp(_cenefa),
    draws=True,
)


# ------------------------------------------------- vase family (existing engine)

_SHAPE = (
    Param("height", "Altura", 10, 200, 80, 1, "mm"),
    Param("bottom_radius", "Radio inferior", 10, 80, 30, 1, "mm"),
    Param("top_radius", "Radio superior", 10, 80, 40, 1, "mm"),
    Param("bulge", "Panza", -20, 20, 8, 0.5, "mm"),
    Param("star_tips", "Puntas de estrella", 0, 12, 0, 1),
    Param("star_tip_length", "Longitud de las puntas", -10, 10, 3, 0.5, "mm"),
    Param("twist_deg", "Torsión a lo largo de la altura", -360, 360, 0, 5, "grados"),
    choice("base", "Fondo", ("Cerrado", "Abierto")),
)
_RINGS = (
    Param("cells", "Aberturas por vuelta", 3, 24, 8, 1, "", "Calado"),
    Param("bottom_ring", "Anillo macizo abajo", 0.6, 20, 3, 0.2, "mm", "Calado"),
    Param("top_ring", "Anillo macizo arriba", 0.6, 20, 3, 0.2, "mm", "Calado"),
)
_WINDOWS = (
    Param("pillar_fraction", "Ancho del pilar", 10, 80, 30, 1, "% de la celda", "Calado"),
    Param("window_height", "Altura de la ventana", 2, 40, 10, 0.5, "mm", "Calado"),
    Param("solid_band", "Banda maciza entre ventanas", 0.6, 20, 4, 0.2, "mm", "Calado"),
)


def _vase_builder(kind: str):
    def build(v: dict, s: SimpleNamespace) -> list[Move]:
        vp = VaseParams(
            height=v["height"], bottom_radius=v["bottom_radius"], top_radius=v["top_radius"],
            bulge=v["bulge"], star_tips=v["star_tips"], star_tip_length=v["star_tip_length"],
            twist_deg=v["twist_deg"], base_layers=BASE_LAYERS if v["base"] == 0 else 0,
            z_wave_amplitude=v.get("z_wave_amplitude", 0.0), z_wave_count=v.get("z_wave_count", 6),
            z_wave_ramp=v.get("z_wave_ramp", 5.0),
            layer_height=s.layer_height, extrusion_width=s.extrusion_width,
            center_x=s.center_x, center_y=s.center_y,
        )
        pp = PatternParams()
        for key in ("cells", "window_height", "solid_band", "bottom_ring", "top_ring", "arch_height",
                    "lattice_row_height", "lattice_passes"):
            if key in v:
                setattr(pp, key, v[key])
        if "pillar_fraction" in v:
            pp.pillar_fraction = v["pillar_fraction"] / 100
        return build_moves(kind, vp, pp)

    return _lamp(build)


RIPPLE = Design(
    "ripple", "Ripple", "nonplanar",
    "Una espiral continua cuyas capas suben y bajan a la vez, de modo que toda la pared ondula en Z.",
    "La onda crece desde la cama para que la primera capa quede plana. Comprueba la holgura de la boquilla con ondas altas.",
    _SHAPE + (
        Param("z_wave_amplitude", "Amplitud de la onda", 0, 10, 2, 0.1, "mm", "Onda"),
        Param("z_wave_count", "Ondas por vuelta", 0, 16, 7, 1, "", "Onda"),
        Param("z_wave_ramp", "Rampa desde la cama", 1, 30, 5, 1, "mm", "Onda"),
    ) + LAMP,
    _vase_builder("wave"),
)

COLONNADE = Design(
    "colonnade", "Colonnade", "bridges",
    "Filas de ventanas entre pilares. La capa sobre cada ventana la cruza con un puente recto.",
    "Cuanto más ancha la ventana, más largo el puente. Empieza con ocho aberturas o más.",
    _SHAPE + _RINGS + _WINDOWS + LAMP,
    _vase_builder("pillars"),
)

ARCADE = Design(
    "arcade", "Arcade", "bridges",
    "Pilares unidos por arcos. El puente sube sobre cada ventana y las capas siguientes lo aplanan.",
    "La banda sobre cada arco crece si hace falta para que ninguna capa mida menos de media altura de capa.",
    _SHAPE + _RINGS + _WINDOWS + (
        Param("arch_height", "Altura del arco", 0.5, 15, 4, 0.5, "mm", "Calado"),
    ) + LAMP,
    _vase_builder("arches"),
)

LATTICE = Design(
    "lattice", "Lattice", "bridges",
    "Hebras diagonales que se cierran en rombos. La primera pasada de cada hebra cuelga entre dos nudos.",
    "Más pasadas por hebra dan una celosía más rígida y disimulan la caída de la primera.",
    _SHAPE + _RINGS + (
        Param("lattice_row_height", "Media altura del rombo", 2, 30, 4, 0.5, "mm", "Calado",
              "Cada hebra sube esta altura de una vez: debe caber bajo el bloque calentador."),
        Param("lattice_passes", "Pasadas por hebra", 1, 8, 3, 1, "", "Calado"),
    ) + LAMP,
    _vase_builder("lattice"),
)


# ------------------------------------------------------------------ catalogue

FAMILIES: tuple[Family, ...] = (
    Family("bridges", "Puentes", "Tramos rectos tendidos entre dos apoyos."),
    Family("drooloops", "Drooloops", "Bucles dejados en el aire a propósito, moldeados por la gravedad."),
    Family("freeform", "Hebras libres", "Filamento dibujado en el vacío, hebra a hebra."),
    Family("overhang", "Voladizos planos", "Repisas a 90 grados, cada línea sujeta a la vecina."),
    Family("nonplanar", "Capas no planares", "Capas que salen del plano horizontal y se mueven en Z."),
    Family("blobs", "Gotas", "Gotas colocadas una a una en lugar de líneas."),
    Family("relief", "Relieve", "La pared entra y sale de su contorno siguiendo un patrón."),
)

DESIGNS: dict[str, Design] = {
    d.id: d for d in (STRINGS, WEAVE, CENEFA, BLOOM, BASKET, MEADOW, HALO, DEW, DUNE, BRISTLE, RIPPLE, PEARLS, COIL, ARCADE, LATTICE, COLONNADE)
}


def build(design_id: str, values: dict | None = None, settings: SimpleNamespace | None = None) -> list[Move]:
    design = DESIGNS[design_id]
    return design.build(design.clean(values), settings or default_settings())
