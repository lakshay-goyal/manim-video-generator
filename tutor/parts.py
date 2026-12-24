"""Points scene agents to the kit's ready-made drawings, which they overlook in the long guide."""

from __future__ import annotations

import ast
import difflib
import json
import re

from .config import KIT_DIR

ICONS: dict[str, list] = json.loads((KIT_DIR / "icons.json").read_text())
# Icon names that briefs mostly use in another sense, or that the kit draws better itself.
OTHER_SENSE = {
    "activity", "article", "axe", "ban", "blob", "blocks", "bolt", "bow", "brightness", "button",
    "cast", "check", "checks", "click", "clock-play", "cone", "connection", "contrast", "cross",
    "cube", "curling", "current-location", "cylinder", "date", "details", "diamond", "disc",
    "drop", "exchange", "exposure", "fall", "flare", "focus", "friends", "glass", "globe",
    "graph", "grave", "grid-dots", "grill", "growth", "history", "id", "id-badge", "iron", "key",
    "ladder", "lane", "license", "light", "location", "logs", "macro", "man", "map", "memory",
    "message", "messages", "needle", "network", "note", "notes", "old", "orbit", "orbits",
    "package", "palette", "pick", "planet", "play", "pool", "power", "protocol", "pyramid",
    "question-mark", "report", "rings", "ripple", "road", "route", "run", "scale", "schema",
    "script", "search", "shadow", "shield", "shield-check", "sock", "sos", "spaces", "sphere",
    "spiral", "spray", "spy", "square", "star", "stars", "steam", "sun", "swimming", "tag",
    "tags", "tank", "target", "tax", "tie", "timeline", "track", "tree", "virus", "volume",
    "walk", "wall", "waveform", "weight", "wheel", "whirl", "wind", "woman", "world",
}

# What briefs say: the name of the icon.
SAME = {
    "refrigerator": "fridge", "freezer": "fridge", "carton": "milk", "house": "home", "syringe": "vaccine",
    "lightbulb": "bulb", "lamp": "bulb", "fire": "flame", "factory": "building-factory",
    "skyscraper": "building-skyscraper", "bank": "building-bank", "shop": "building-store",
    "warehouse": "building-warehouse", "airplane": "plane", "aeroplane": "plane",
    "bicycle": "bike", "laptop": "device-laptop", "computer": "device-desktop", "smartphone": "device-mobile",
    "television": "device-tv", "chip": "cpu", "processor": "cpu", "microchip": "cpu", "envelope": "mail",
    "email": "mail", "padlock": "lock",
    "boat": "sailboat", "rain": "cloud-rain", "raindrop": "droplet", "beaker": "flask",
    "turbine": "building-wind-turbine", "ice": "snowflake",
    "doctor": "stethoscope", "money": "cash",
}

# kit function: (what a brief says when it fits, names agents give to their own version, advice)
PARTS: dict[str, tuple[str, str, str]] = {
    "sun": (r"\bsun\b", r"sun",
            '`sun(radius, name="Sun")` for the Sun: rays joined evenly, name clear of the rays'),
    "person": (r"\b(person|stick figure|observer|viewer standing|standing figure)\b",
               r"person|human|figure|observer|stick_?(man|figure)",
               "`person(height)` for people"),
    "globe": (r"\b(globe|planet|tilted earth|earth'?s axis|north pole)\b", r"globe|earth|planet",
              "`globe(radius, tilt)` for a planet with its axis"),
    "landscape": (r"\b(sky|horizon|landscape)\b.*\b(panel|strip|ground)\b|\bground strip\b",
                  r"landscape|sky_?panel|panel_with_ground|sky",
                  "`landscape(width, height, sky, ground)` for a panel with sky and ground"),
    "spiked_ball": (r"\b(virus|viruses|spiky|spikes)\b", r"virus|spiked?_?ball",
                    "`spiked_ball(radius, spikes, tip=...)` for a virus; every tip points outwards"),
    "magnify": (r"\b(zooms?|zoomed|magnif\w+|close-?up|enlarged?)\b", r"zoom|magnif\w*|lens|inset",
                "`magnify(part, center, radius)` for a zoom on a detail, instead of a lone large copy"),
    "ray": (r"\b(rays?|sunlight|beams?|light path|arrows? from)\b", r"ray|beam",
            "`ray(a, b)` for light and for arrows between two objects: it starts and ends on their edges"),
    "beam": (r"\b(slant|slanted|direct(ly)? (light|sunlight|hit)|head[- ]on|spreads? (over|thinner))\b",
             r"beam|light_band|lit_(patch|arc)|footprint",
             "`beam(ball, low, high, start_x, lit=GOOD)` for light on a ball and the stretch it lights"),
    "pipe_loop": (r"\b(loop|circuit|coils?)\b.*\b(pipe|dots?|current|refrigerant|flow\w*|circulat\w*)\b",
                  r"pipe|pipe_loop|loop|coil|zig_?zag|circuit|(left|right|cold|hot)_coils?",
                  ("`pipe_loop(width, height, left=PRIMARY, right=BAD)` for a closed loop with coils in the "
                   "pipe; `loop.at(t)` places boxes on it and `loop.flow(dots, start, stop)` moves dots")),
    "tree": (r"\b(tree|doubles|doubling|doublings|splits into two|divides|branch(es|ing)?|generations?)\b",
             r"(cell_|binary_|doubling_)?tree|tree_\w+",
             "`tree(item, [1, 2, 4, 8])` for a tree or repeated doubling: sized, spaced and linked"),
    "bonded_ring": (r"\b(hexagon(al)? (rings?|cages?|lattice|clusters?)|molecular cage|crystal lattice|bonded)\b",
                    r"(hex|hexagon|bonded|molecule|crystal)_?(ring|cage|cell|cluster)",
                    ("`bonded_ring(6, radius, color, gap=BG)` for molecules or atoms joined in a ring: "
                     "without its bonds a ring of dots looks like a flower")),
    "tick": (r"\b(tick|check ?mark)\b", r"tick|check_?mark", "`tick(size)` for a check mark"),
    "cross": (r"\b(red cross|x mark|crosses out|small cross)\b", r"cross|x_?mark",
              "`cross(size)` for an X mark"),
}


def icons_for(text: str, limit: int = 10) -> list[str]:
    """Icons of things that the text names, in the order in which it names them."""
    words = re.findall(r"[a-z]+", text.lower())
    words = [w[:-1] if w.endswith("s") and w[:-1] in ICONS else w for w in words]
    found: dict[str, None] = {}
    for first, second in zip(words, [*words[1:], ""]):
        pair = f"{first}-{second}"
        name = pair if pair in ICONS else SAME.get(first, first)
        if name in ICONS and name not in OTHER_SENSE:
            found[name] = None
    return list(found)[:limit]


def closest_icons(name: str) -> list[str]:
    """Existing icons for a name that doesn't exist, by tag and by spelling."""
    word = name.lower().replace(" ", "-").replace("_", "-")
    tagged = sorted((n for n, (tags, _) in ICONS.items() if word in tags.lower().split()), key=len)
    near = difflib.get_close_matches(word, ICONS, 4, 0.6)
    return list(dict.fromkeys([*tagged[:6], *near]))


def fitting(text: str) -> list[str]:
    """Advice on every ready-made drawing that this brief seems to call for."""
    advice = [advice for wanted, _, advice in PARTS.values()
              if re.search(wanted, text, re.IGNORECASE | re.DOTALL)]
    if icons := icons_for(text):
        advice.append(f"`icon(name, height, color)` with these names: {', '.join(icons)}. Use one "
                      "wherever the brief has that object, even if it describes it as a plain box")
    return advice


def reinvented(code: str, brief: str = "") -> list[str]:
    """Functions in the scene that draw by hand what the kit already has."""
    found = []
    if re.search(r"\bmagnified\b|\bclose-?\s?up\b", brief, re.IGNORECASE) and not re.search(
            r"\b(magnify|zoom_lines)\(", code):
        found.append("nothing ties the close-up to the small original, so they look like two unrelated "
                     "pictures. Add `zoom_lines(small_part, panel)`, and make the small part at most half "
                     "as large as its enlarged copy")
    for node in ast.walk(ast.parse(code)):
        if not isinstance(node, ast.FunctionDef):
            continue
        calls = {n.func.id for n in ast.walk(node)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        name = re.sub(r"^(make|draw|build|create|get)_|_(shape|icon|group)$", "", node.name)
        for part, (_, own, advice) in PARTS.items():
            if re.fullmatch(own, name) and part not in calls:
                found.append(f"line {node.lineno}: `{node.name}` draws by hand what the kit has. Use {advice}")
                break
    return found + _guessed_light(code)


def _guessed_light(code: str) -> list[str]:
    """Lit stretches on a planet drawn as arcs with guessed angles: they miss the arrows."""
    tree = ast.parse(code)
    calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    if not {"globe", "ray"} <= calls or "beam" in calls:
        return []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)):
            continue
        name = node.targets[0].id
        if re.search(r"arc|patch|lit|light|glow", name) and any(map(_typed_angles, ast.walk(node.value))):
            return [(f"line {node.lineno}: `{name}` guesses where the light lands. Use "
                     "`beam(ball, low, high, start_x, lit=GOOD)` with the heights of the lowest and highest "
                     "arrow: its lit stretch then ends exactly where they land")]
    return []


def _typed_angles(node: ast.AST) -> bool:
    """An Arc whose angles are plain numbers instead of being worked out from other objects."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Arc"):
        return False
    angles = [k.value for k in node.keywords if k.arg in ("start_angle", "angle")]
    names = {n.id for angle in angles for n in ast.walk(angle) if isinstance(n, ast.Name)}
    return bool(angles) and names <= {"DEGREES", "PI", "TAU", "np"}
