"""One command: check a skin the way Tropalm does, and draw it the way Tropalm will show it.

    python -I run.py <skin.json> [--out DIR]

Prints the check (check.py: faults, warnings and notes, one line each), then draws every scene
of the game's profile (skin-profile.json) with Cuboidy's scene runner (cuboidy.profile): the idle,
the carry from the first-person eye at every pitch of the look and from outside, the bite of eat
and drink, and the crouch; and, close up, the face the body's `blink` moves, at rest and in the
middle of the blink. Writes into DIR (default: `out` beside the body):

    sheet.png      every picture on one page: look at this one
    <scene>.png    each picture on its own
    check.txt      the check's lines, as printed
    check.json     the check as one document (the game's `skin check --json`)
    report.json    what Cuboidy found in each picture (sockets, bounds, the clips that played)

Every picture carries a code of four letters in its corner, new on every run and written
nowhere else: say it when you say you looked.

Standard library only, Python 3.10 or later; works under `python -I`.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import random
import struct
import sys
import time
import zlib
from typing import Dict, List, Mapping, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "vendor"))

import check  # noqa: E402
from cuboidy.animation import AnimationTrack, InlineAnimation, Keyframe, Pose, sample_animation  # noqa: E402
from cuboidy.geometry.types import Vec3  # noqa: E402
from cuboidy.model import CuboidyModel  # noqa: E402
from cuboidy.profile import run_profile  # noqa: E402
from cuboidy.render.font import draw_text, text_width  # noqa: E402
from cuboidy.render.framebuffer import Framebuffer  # noqa: E402
from cuboidy.render.png import encode_png  # noqa: E402

ITEMS = os.path.join(HERE, "items")
TILE = (320, 180)
FP_TILE = (320, 180)
BAKED = "tropalm-pose."
CODE_LETTERS = "ACDEFHJKLMNPRTUVWXY"
BG = (34 / 255, 38 / 255, 46 / 255)
INK = (0.92, 0.93, 0.95)
CODE_INK = (1.0, 0.82, 0.25)


# --- the scenes, from the profile ------------------------------------------------------------

class Picture:
    """One picture: a scene, a camera, and for the first-person eye a pitch. A face picture draws
    only `only` (the face, close up), with the blink at `blink` seconds."""

    def __init__(self, scene: Mapping, camera: str, pitch: float, blink: float = 0.0,
                 only: Optional[List[str]] = None):
        self.scene, self.camera, self.pitch, self.blink, self.only = scene, camera, pitch, blink, only
        tag = "" if self.camera != "first-person" and pitch == 0 else _pitch_tag(pitch)
        self.name = f"{scene['name']}-{camera}{tag}" + ("-blink" if blink else "")

    @property
    def label(self) -> str:
        cam = "first person" if self.camera == "first-person" else self.camera
        return f"{self.scene['name']} {cam}" + (f" {check.pitch_words(self.pitch)}" if self.camera == "first-person" else "")             + (", mid-blink" if self.blink else "")


def _pitch_tag(pitch: float) -> str:
    whole = round(pitch)
    return "-level" if whole == 0 else (f"-up{whole}" if whole > 0 else f"-down{-whole}")


def pictures(rules: check.Rules) -> List[Picture]:
    """Each scene from each of its cameras; the carry's first-person eye at every pitch of the look,
    its outside views looking level."""
    out = []
    for scene in rules.profile["scenes"]["list"]:
        look = scene["look"]
        pitches = rules.look_pitches if isinstance(look, str) else [check.f32(look)]
        for camera in scene["cameras"]:
            if camera == "first-person":
                out += [Picture(scene, camera, p) for p in pitches]
            else:
                out.append(Picture(scene, camera, 0.0 if 0.0 in pitches else pitches[0]))
    return out


FACE_SCENE = {"name": "face", "layers": [{"layer": "base", "clip": "idle", "time": 0}], "look": 0, "item": None,
              "cameras": ["front", "side"]}


def face_pictures(body: check.Body) -> List[Picture]:
    """The face close up, from the front and the side: at rest, and in the middle of `blink`, where
    the game holds it while the body sleeps. Drawn is the part every part the blink keys hangs
    from, nearest them, and all that hangs on it; nothing for a skin whose blink keys nothing."""
    clip = body.model.clips.get("blink")
    keyed = [n for n, _ in body.parts if clip is not None and n in clip.parts]
    if not keyed:
        return []
    common: Optional[List[str]] = None
    for part in keyed:
        above = body.chain(part)[1:]
        common = above if common is None else [p for p in common if p in above]
    if not common:
        return []
    children, _, known = body._index()
    only = sorted(body._subtrees(children, known, [common[0]]))
    out = []
    for camera in FACE_SCENE["cameras"]:
        out.append(Picture(FACE_SCENE, camera, 0.0, 0.0, only))
        out.append(Picture(FACE_SCENE, camera, 0.0, clip.duration / 2, only))
    return out


def pose_for(body: check.Body, scene: Mapping, pitch: float, blink: float = 0.0):
    """The scene's pose as the game's animator lays it (check.Body.pose_of), and what each layer
    played."""
    rules = body.rules
    holding = scene.get("item") is not None
    base, base_time, once, once_time, crouch = None, 0.0, None, 0.0, False
    played = []
    for layer in scene["layers"]:
        name = layer["clip"]
        if layer["layer"] == "base":
            base = body.playable(name)
            base_time = float(layer["time"])
            played.append(name if base == name else f"{name} (plays {base})" if body.has(base) else f"{name} (missing)")
        elif layer["layer"] == "crouch":
            crouch = body.has(name)
            played.append(name if crouch else f"{name} (missing: the game squashes the body instead)")
        else:
            if not body.has(name):
                played.append(f"{name} (missing)")
                continue
            once = name
            once_time = bite_time(body, name) if layer["time"] == "bite" else float(layer["time"])
            played.append(f"{name} at {check.number(once_time, 2)} s")
    pose = body.pose_of(base, base_time, once, once_time, pitch, holding=holding, crouch=crouch)
    lay_face(body, pose, blink)
    if blink:
        played.append(f"blink at {check.number(blink, 3)} s")
    return pose, played


def lay_face(body: check.Body, pose: Dict[str, Pose], blink: float = 0.0) -> None:
    """The face layer laid last, as the game lays it with the mouth shut: the body's blink at
    `blink` seconds (0 between blinks) and its talk at 0, each Euler angle and offset added, each
    scale multiplied, and the visibility the clip's where it keys it -- so a skin whose blink swaps
    two drawings of its eyes shows the open one only between blinks."""
    for name, time in (("blink", blink), ("talk", 0.0)):
        clip = body.model.clips.get(name)
        if clip is None:
            continue
        for part, c in sample_animation(clip, time, body.model.rest_visible).items():
            p = pose.get(part) or body.rest(part)
            keyed = any(k.visible is not None for k in clip.parts[part].keys.values())
            pose[part] = Pose(
                Vec3(p.rot[0] + c.rot[0], p.rot[1] + c.rot[1], p.rot[2] + c.rot[2]),
                Vec3(p.pos[0] + c.pos[0], p.pos[1] + c.pos[1], p.pos[2] + c.pos[2]),
                Vec3(p.scale[0] * c.scale[0], p.scale[1] * c.scale[1], p.scale[2] * c.scale[2]),
                c.visible if keyed else p.visible)


def bite_time(body: check.Body, clip: str) -> float:
    """The tick of the clip at which the grip comes nearest the mouth (the check's own bite)."""
    notes: List[str] = []
    bites: List[Dict] = []
    # The scene's own clip measured, whether or not the check notes it (the drink is measured by what
    # reaches the eye, and pictured at its bite all the same).
    told, body.rules.mouth_clips = body.rules.mouth_clips, [clip]
    try:
        check.mouth_rule(body, notes, bites)
    finally:
        body.rules.mouth_clips = told
    for bite in bites:
        if bite["clip"] == clip:
            return bite["time"]
    return 0.0


def baked_clip(pose: Mapping) -> InlineAnimation:
    """A pose as a clip of one instant, every part keyed whole, for Cuboidy to draw as it is."""
    tracks = {part: AnimationTrack({"0.0": Keyframe(p.rot, p.pos, p.scale, p.visible)}) for part, p in pose.items()}
    return InlineAnimation(1.0, False, tracks)


def first_person_parts(body: check.Body) -> List[str]:
    """What first person draws of the body: the parts it marks firstPerson (or, with none, the parts
    its hand sockets hang on), what hangs under them, and the seats."""
    hidden = body.hidden_from_inside(body.first_person_of(), "forearms")
    return [n for n, _ in body.parts if n not in hidden]


def item_model(key: str, scale: float) -> Optional[CuboidyModel]:
    """A held item from items/<name>.json, at the size the game hangs it: every part's offset and
    size times `scale`, which scales the item about its own origin."""
    path = os.path.join(ITEMS, key.split(":", 1)[-1] + ".json")
    if not os.path.isfile(path):
        return None
    with io.open(path, encoding="utf-8") as f:
        manifest = json.load(f)
    for part in manifest.get("parts", []):
        part["position"] = [v * scale for v in part.get("position", [0, 0, 0])]
        part["scale"] = [v * scale for v in part.get("scale", [1, 1, 1])]
    r = CuboidyModel.load_files({"cuboidy.json": json.dumps(manifest)})
    return r.value if r.ok else None


def item_socket(body: check.Body, hold: str) -> str:
    """Where the game hangs it: a thing that rests on a palm on palm-r where the body publishes it,
    everything else on hand-r."""
    return "palm-r" if hold == "palm" and "palm-r" in body.sockets else body.rules.hand


def cuboidy_profile(body: check.Body, shots: List[Picture], fp_only: List[str]) -> Tuple[Dict, Dict, Dict]:
    """The pictures as a Cuboidy profile (docs/game-profiles.md): each pose baked into a clip of one
    instant, and the baked clips."""
    rules = body.rules
    held_scale = rules.profile["heldItem"]["packageScale"] * rules.profile["heldItem"]["clearOfTheHand"]
    clips = {}
    # Cuboidy's own word for a clip its tools tell missing: every clip the game plays on this skin,
    # so each one missing is told, as the game's check tells it.
    played = {name for name, _ in rules.clips_for(rules.hand in body.sockets)}
    for name, c in rules.clips.items():
        asked = {"required": name in played, "loop": c["loop"]}
        if c["length"].get("seconds") is not None:
            asked["duration"] = c["length"]["seconds"]
        if c.get("fallback"):
            asked["fallback"] = c["fallback"]
        clips[name] = asked
    scenes, baked, items = [], {}, {}
    for shot in shots:
        pose, played = pose_for(body, shot.scene, shot.pitch, shot.blink)
        clip = BAKED + shot.name
        baked[clip] = baked_clip(pose)
        scene = {"name": shot.name, "layers": [{"clip": clip, "time": 0.0}],
                 "note": "; ".join(played) + (f"; looking {check.pitch_words(shot.pitch)}" if shot.pitch else ""),
                 "size": list(FP_TILE if shot.camera == "first-person" else TILE)}
        item = shot.scene.get("item")
        if item is not None and rules.hand in body.sockets:
            name = item["key"].split(":", 1)[-1]
            if name not in items:
                items[name] = item_model(item["key"], held_scale)
            if items[name] is not None:
                scene["held"] = [{"item": name, "socket": item_socket(body, item["hold"])}]
        if shot.camera == "first-person":
            cam = rules.profile["cameras"]["first-person"]
            scene["camera"] = {"type": "eye", "at": [0.0, rules.eye, 0.0], "pitch": shot.pitch,
                               "fov": cam["verticalFov"], "near": cam["near"]}
            scene["only"] = fp_only
        else:
            scene["camera"] = shot.camera
            if shot.only is not None:
                scene["only"] = shot.only
        scenes.append(scene)
    profile = {"cuboidyProfile": 1, "name": "tropalm-skin", "clips": clips, "scenes": scenes}
    return profile, {k: v for k, v in items.items() if v is not None}, baked


# --- pictures ------------------------------------------------------------------------------

def read_png(data: bytes) -> Tuple[int, int, bytearray]:
    """An 8-bit RGB PNG, as Cuboidy writes one, back to its pixels."""
    pos, width, height, idat = 8, 0, 0, b""
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height = struct.unpack(">II", body[:8])
        elif kind == b"IDAT":
            idat += body
        pos += 12 + length
    raw = zlib.decompress(idat)
    stride = width * 3
    out = bytearray(stride * height)
    prev = bytearray(stride)
    for y in range(height):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for x in range(stride):
            a = line[x - 3] if x >= 3 else 0
            b = prev[x]
            c = prev[x - 3] if x >= 3 else 0
            if f == 1:
                line[x] = (line[x] + a) & 255
            elif f == 2:
                line[x] = (line[x] + b) & 255
            elif f == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return width, height, out


def framebuffer_of(data: bytes) -> Framebuffer:
    w, h, pixels = read_png(data)
    fb = Framebuffer(w, h, (0.0, 0.0, 0.0))
    fb.color[:] = pixels
    return fb


def stamp(fb: Framebuffer, code: str, scale: int = 2) -> None:
    w = text_width(code, scale)
    x, y = fb.width - w - 6, 4
    fb.fill_rect(x - 3, y - 2, w + 6, 7 * scale + 4, (0.0, 0.0, 0.0))
    draw_text(fb, x, y, code, scale, CODE_INK)


def png_of(fb: Framebuffer) -> bytes:
    return encode_png(fb.width, fb.height, bytes(fb.color))


def sheet(out_dir: str, shots: List[Picture], files: Mapping[str, str], title: str, code: str) -> str:
    """Every picture on one page, each under its label, the first-person eye's in a row of their own."""
    gap, head, label = 8, 34, 14
    fp = [s for s in shots if s.camera == "first-person" and s.scene["name"] == "carry"]
    rest = [s for s in shots if s not in fp]
    cols = 5
    cell_w, cell_h = TILE[0] + gap, TILE[1] + label + gap
    rows = (len(rest) + cols - 1) // cols + (len(fp) + cols - 1) // cols
    width = gap + cols * cell_w
    height = head + rows * cell_h + 2 * label
    fb = Framebuffer(width, height, BG)
    draw_text(fb, gap, 10, title, 2, INK)
    stamp(fb, code, 3)
    y = head

    def row_of(group: List[Picture], caption: str, y0: int) -> int:
        draw_text(fb, gap, y0 + 2, caption, 1, INK)
        y0 += label
        for i, shot in enumerate(group):
            cx, cy = gap + (i % cols) * cell_w, y0 + (i // cols) * cell_h
            draw_text(fb, cx, cy + 2, shot.label, 1, INK)
            path = files.get(shot.name)
            if path is not None:
                with open(path, "rb") as f:
                    fb.blit(framebuffer_of(f.read()), cx, cy + label)
        return y0 + ((len(group) + cols - 1) // cols) * cell_h

    y = row_of(rest, "outside, first person eating and drinking, and the face at rest and mid-blink", y)
    row_of(fp, "carry: first person, every pitch of the look (degrees, up positive)", y)
    path = os.path.join(out_dir, "sheet.png")
    with open(path, "wb") as f:
        f.write(png_of(fb))
    return path


# --- the run -------------------------------------------------------------------------------

def run(body_path: str, out_dir: str, profile_path: str = check.PROFILE, code: Optional[str] = None) -> int:
    rules = check.load_rules(profile_path)
    try:
        model = check.load_body(body_path)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        print(f"[skin] {body_path}: not read: {e}")
        return 2
    name = check.name_of(body_path)
    report = check.check(model, rules, name, check.load_items(ITEMS, list(rules.held_items)))
    said = check.version_notes(model, rules.profile) + check.lines(report, body_path, rules)
    for line in said:
        print(line)

    os.makedirs(out_dir, exist_ok=True)
    with io.open(os.path.join(out_dir, "check.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(said) + "\n")
    with io.open(os.path.join(out_dir, "check.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(check.to_json(report) + "\n")

    started = time.time()
    body = check.Body(model, rules)
    shots = pictures(rules) + face_pictures(body)
    profile, items, baked = cuboidy_profile(body, shots, first_person_parts(body))
    drawn = check.load_body(body_path)
    drawn.clips = {**drawn.clips, **baked}
    result = run_profile(drawn, profile, out_dir, items=items)
    result["clips"] = {k: v for k, v in result["clips"].items() if not k.startswith(BAKED)}
    for scene in result["scenes"]:
        scene["layers"] = [{"clip": "the game's pose", "mode": "base"}]
    with io.open(os.path.join(out_dir, "report.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")

    code = code or "".join(random.SystemRandom().choice(CODE_LETTERS) for _ in range(4))
    files = {}
    for scene in result["scenes"]:
        if "file" not in scene:
            print(f"picture {scene['name']}: not drawn: {scene.get('error')}")
            continue
        path = os.path.join(out_dir, scene["file"])
        with open(path, "rb") as f:
            fb = framebuffer_of(f.read())
        stamp(fb, code)
        with open(path, "wb") as f:
            f.write(png_of(fb))
        files[scene["name"]] = path
    title = f"{name}: {sum(1 for x in report['findings'] if x['severity'] == 'fault')} fault(s), " \
            f"{sum(1 for x in report['findings'] if x['severity'] == 'warning')} warning(s), {len(report['notes'])} note(s)"
    page = sheet(out_dir, shots, files, title, code)
    print(f"pictures: {len(files)} in {out_dir} ({time.time() - started:.0f} s); look at {page}: "
          "its corner carries a code of four letters, new each run and written nowhere else")
    return 1 if report["faulty"] else 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="run.py", description="Check a skin as Tropalm does, and draw it.")
    parser.add_argument("body", help="the body, one .json file")
    parser.add_argument("--out", help="where the pictures and the check go (default: out/ beside the body)")
    parser.add_argument("--profile", default=check.PROFILE, help="the game's skin-profile.json")
    args = parser.parse_args(argv)
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.body)), "out")
    return run(args.body, out, args.profile)


if __name__ == "__main__":
    sys.exit(main())
