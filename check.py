"""Tropalm's skin check, in Python: what a skin a person wears does not give the game.

    python -I check.py <skin.json> [--profile skin-profile.json] [--json]

The same rules, parts, clips and lines as the game's own check (Tropalm.Render's SkinCheck),
read against the profile the game wrote from its code (skin-profile.json): the clips the game
asks for by name, their lengths where the world times them, and, as notes that find nothing
wrong, the food at the mouth when eating and drinking, an idle that does no more than breathe,
what first person shows of what the body holds and of what holds it, against the standard
body's, and an arrow drawn far off where the body looks (a line of the card too). Only a skin
that does not work is a fault: one past a limit, which the game draws as the standard skin. A
clip the game plays missing is a warning, every one alike: that motion does not play (clips "with"
hand-r only on a skin that publishes it). A clip whose length is not the world's is a warning. So
are two parts that keep their places to each other, drawn at once, laying faces of different
colours on one plane where they overlap (rules 5.4, a face of plates). Everything else is a note,
and a skin is never refused.

The posing is the game's animator's: the base clip whole, a one-shot laid over it for each of
rot, pos, scale and visible it keys, the look while holding added at the pitch (each Euler angle
added, as the game adds them), and the right arm turned with the look where the game turns it.
Cuboidy (vendor/cuboidy, standard library only) samples the clips, places the parts and finds the
sockets. Python 3.10 or later, nothing else.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import struct
import sys
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))

from cuboidy.animation import DEFAULT_POSE, Pose, sample_animation  # noqa: E402
from cuboidy.geometry.types import Vec3  # noqa: E402
from cuboidy.geometry.voxel_row import AIR  # noqa: E402
from cuboidy.model import CuboidyModel, Placement  # noqa: E402
from cuboidy.rig_transform import Quat, quat_from_euler_zxy_deg, quat_multiply, quat_rotate_vec3  # noqa: E402

PROFILE = os.path.join(HERE, "skin-profile.json")
KIT = os.path.join(HERE, "kit.json")
ITEMS = os.path.join(HERE, "items")

# The check's own document: raised when a field changes meaning or goes (the game's
# SkinCommand.CheckVersion).
CHECK_VERSION = 1

HOLD_SUFFIX = "_hold"


# --- numbers as the game writes them ---------------------------------------------------------

def f32(x: float) -> float:
    """`x` as a 32-bit float holds it: the game keeps pitches, the eye and the arm's turn in them."""
    return struct.unpack("<f", struct.pack("<f", x))[0]


def number(value: float, places: int, sign: bool = False) -> str:
    """`value` to `places` decimals, a half rounded away from zero, as the game's lines print it
    (.NET's custom formats "0", "0.0", "0.00", "+0.0;-0.0")."""
    q = Decimal(1).scaleb(-places)
    d = Decimal(value).quantize(q, rounding=ROUND_HALF_UP)
    text = f"{abs(d):.{places}f}"
    if sign:
        # "+0.0;-0.0": a negative that rounds to zero takes the first section.
        return ("-" if d < 0 else "+") + text
    # One section: a negative that rounds to zero keeps its sign, as .NET Core writes it.
    return ("-" if value < 0 else "") + text


def pitch_words(pitch: float) -> str:
    """A pitch as the lines say it: whole degrees, up with a plus (.NET's "+0;-0;0")."""
    whole = round(pitch)  # half to even, as Math.Round
    return "0" if whole == 0 else (f"+{whole}" if whole > 0 else f"{whole}")


def round4(value: float) -> float:
    """Four places, half to even, as the game's JSON keeps its numbers (Math.Round(v, 4))."""
    r = round(value * 10000.0) / 10000.0
    return math.copysign(0.0, value) if r == 0 else r


def degrees(radians: float) -> float:
    return radians * 180.0 / math.pi


# --- the profile ---------------------------------------------------------------------------

class Rules:
    """What the check reads from the profile: every number it judges by."""

    def __init__(self, profile: Mapping):
        self.profile = profile
        self.version = profile.get("version")
        self.rules_doc = profile["rulesDoc"]
        self.hz = profile["units"]["ticksPerSecond"]
        box = profile["box"]
        self.eye = f32(box["eye"])
        limits = profile["limits"]
        self.max_faces = limits["faces"]
        self.max_parts = limits["parts"]
        self.max_depth = limits["depth"]
        self.max_reach = limits["reach"]
        self.sample_work = limits["sampleWork"]
        self.between = limits["between"]
        self.voxels_per_block = profile["units"]["voxelsPerBlock"]
        self.clips = profile["clips"]
        layers = {layer["layer"]: layer for layer in profile["layers"]}
        clock = layers["look"]["clock"]
        self.look_level = clock["level"]
        self.look_min = clock["pitchMin"]
        self.look_max = clock["pitchMax"]
        sockets = profile["sockets"]
        self.hand = "hand-r"
        self.mouth_socket = profile["checks"]["mouth"]["socket"]
        assert self.hand in sockets and self.mouth_socket in sockets
        self.seat_prefix = profile["seats"]["prefix"]
        arm = profile["armTurn"]
        self.arm = arm["arm"]
        self.forearm = arm["forearm"]
        self.max_shoulder = f32(arm["maxShoulder"])
        self.max_forearm = f32(arm["maxForearm"])
        fp = profile["firstPerson"]
        self.hand_sockets = list(fp["handSockets"])
        self.look_pitches = [f32(p) for p in fp["lookPitches"]]
        self.standard_in_view = [f32(p) for p in fp["standardSkin"]["gripInViewAt"]]
        self.standard_nearest = fp["standardSkin"]["nearestGrip"]
        cam = profile["cameras"]["first-person"]
        self.view_tall = cam["verticalFov"]
        self.view_aspect = 16.0 / 9.0 if abs(cam["aspect"] - 16.0 / 9.0) < 1e-4 else cam["aspect"]
        self.view_near = cam["near"]
        self.half_wide = degrees(math.atan(math.tan(self.view_tall / 2 * math.pi / 180) * self.view_aspect))
        mouth = profile["checks"]["mouth"]
        self.mouth_clips = list(mouth["clips"])
        self.sideways_max = mouth["sidewaysMax"]
        self.sideways_clips = set(mouth["sidewaysClips"])
        self.front_min = mouth["frontMin"]
        self.front_max = mouth["frontMax"]
        self.idle_max_turn = profile["checks"]["idleStill"]["maxTurn"]
        arrow = profile["checks"]["drawnArrow"]
        self.arrow_seat = arrow["seat"]
        self.arrow_socket = arrow["socket"]
        self.arrow_base = arrow["base"]
        self.arrow_clip = arrow["clip"]
        self.arrow_at = arrow["at"]
        self.arrow_in_the_hold = Vec3(*arrow["arrowInTheHold"])
        self.arrow_max_off = arrow["maxOff"]
        self.plate_steps = profile["checks"]["samePlane"]["stepsPerVoxel"]
        held = fp["held"]
        self.hotbar_top = fp["hotbarTop"]
        self.held_items = {key: {"block": bool(v.get("block")), "palm": v["hold"] == "palm"}
                           for key, v in held["items"].items()}
        self.held_kinds = list(held["kinds"])
        self.walk_phases = held["walkPhases"]
        self.standard_held = {name: {s: [f32(p) for p in v[s]] for s in ("standing", "walking")}
                              for name, v in held["standardSkin"].items()}
        block = profile["heldItem"]["eyeBlock"]
        self.eye_block_side = block["side"]
        self.eye_block_raise = block["raise"]
        self.eye_block_cells = block["cells"]
        self.eye_block_turn = (block["armTurn"][0], block["armTurn"][1])
        self.seen_share = held["seenShare"]
        self.bar_share = held["barShare"]
        self.held_scale = profile["heldItem"]["packageScale"] * profile["heldItem"]["clearOfTheHand"]
        self.grip_socket = profile["heldItem"]["grip"]
        self.palm = "palm-r"
        assert self.palm in sockets
        self.carry_prefix = "hold_"
        eye = profile["checks"]["inTheEye"]
        self.eye_clips = [(c["clip"], c["item"]) for c in eye["clips"]]
        self.eye_hands_clips = {c["clip"] for c in eye["clips"] if c["hands"]}
        self.eye_reach = eye["reach"]
        self.eye_mouth_clips = {c["clip"] for c in eye["clips"] if c.get("section") == "7"}
        self.full_draw = profile["checks"]["drawnArrow"]["at"]
        self.bed = dict(profile["checks"]["bed"])
        self.bed_slack = self.bed["slack"]
        self.sidestep = dict(profile["checks"]["sidestep"])
        self.joints = dict(profile["checks"]["jointRange"])
        self.speed = dict(profile["checks"]["speedJump"])
        self.throw = dict(profile["checks"]["throw"])
        self.room_samples = 32
        # The draw's stance (FigureRig.StanceShare, StanceTurnDeg, MaxStanceRaiseDeg).
        self.stance_clip = "draw"
        self.torso = "torso"
        self.stance_turn = 60.0
        self.max_stance_raise = 50.0
        ext = profile["extensions"]
        self.namespace = ext["namespace"]
        self.first_person_field = "firstPerson"
        self.step_at_field = "stepAt"
        self.shade_field = "shade"
        self.hang_field = "hang"
        self.retired_model_fields = list(ext["retired"]["model"])
        self.fields = [n for n, f in ext["fields"].items() if f["on"] == "part"]
        self.model_fields = [n for n, f in ext["fields"].items() if f["on"] == "model"]
        assert set(self.fields) == {self.first_person_field, self.step_at_field, self.shade_field, self.hang_field}
        shade = ext["fields"][self.shade_field]
        self.shade_styles = list(shade["styles"])
        self.shade_tones = (shade["tones"]["min"], shade["tones"]["max"])
        self.shade_channel_min = int(shade["shadow"]["channelMin"], 16)
        self.shade_expected = shade["expected"]
        hang = ext["fields"][self.hang_field]
        self.hang_when = list(hang["when"])
        self.hang_expected = hang["expected"]
        self.hang_margin = hang["clearMargin"]
        assert self.model_fields == []
        self.default_steps = [(s["part"], s["at"]) for s in profile["footsteps"]["default"]]
        # The head the game pitches without a look clip, and by how much (the look's "without").
        self.head = "head"
        self.max_head_pitch = 48

    def clips_for(self, hand: bool) -> List[Tuple[str, Mapping]]:
        """The clips the game plays on the skin: every one, but those "with" the hand on a skin
        without it."""
        return [(n, c) for n, c in self.clips.items() if hand or c["with"] != self.hand]

    def world_lengths(self) -> List[Tuple[str, int]]:
        return [(n, c["length"]["ticks"]) for n, c in self.clips.items()
                if c["length"].get("world") and "ticks" in c["length"]]

    def clock_lengths(self) -> List[Tuple[str, float]]:
        """The face clips whose length is their clock's: the talk, its clock how far open the mouth is."""
        return [(n, c["length"]["seconds"]) for n, c in self.clips.items()
                if c["layer"] == "face" and c["length"].get("world") and "seconds" in c["length"]]

    def look_time(self, pitch: float) -> float:
        return (min(max(pitch, self.look_min), self.look_max) - self.look_min) / 100.0


LAYER_WORDS = {
    "base": "a base loop",
    "hands": "a hands clip",
    "once": "a one-shot",
    "crouch": "one instant of changes",
    "look": "the look, its clock the pitch",
    "face": "a face clip, laid last",
}


# --- the body ------------------------------------------------------------------------------

def load_body(path: str) -> CuboidyModel:
    """One file, as the game reads a skin a person brought: the manifest alone, nothing beside it.
    A package folder (or its cuboidy.json) is read with the files it names."""
    if os.path.isdir(path):
        r = CuboidyModel.load(path)
    elif os.path.basename(path) == "cuboidy.json":
        r = CuboidyModel.load(os.path.dirname(os.path.abspath(path)))
    else:
        with io.open(path, "rb") as f:
            text = f.read().decode("utf-8")
        r = CuboidyModel.load_files({"cuboidy.json": text})
    if not r.ok:
        raise ValueError(f"{path}: not read: {r.code}: {r.message}")
    return r.value


def name_of(path: str) -> str:
    full = os.path.abspath(path).rstrip("\\/")
    if os.path.isdir(full):
        return os.path.basename(full)
    if os.path.basename(full) == "cuboidy.json":
        return os.path.basename(os.path.dirname(full))
    return os.path.splitext(os.path.basename(full))[0]


class Body:
    """A skin and the game's ways of reading it."""

    def __init__(self, model: CuboidyModel, rules: Rules):
        self.model = model
        self.rules = rules
        self.parts = [(p.name, p.parent) for p in model.manifest.parts]
        self.sockets = model.manifest.sockets
        self._rooms: Dict[Tuple[str, str, Optional[str]], Tuple[float, float, float, float]] = {}

    def has(self, clip: str) -> bool:
        return clip in self.model.clips

    def playable(self, clip: str) -> str:
        """The game's fallback: a holding variant plays the clip without its suffix."""
        if self.has(clip):
            return clip
        return clip[: -len(HOLD_SUFFIX)] if clip.endswith(HOLD_SUFFIX) else clip

    def sample(self, clip: str, time: float) -> Optional[Dict[str, Pose]]:
        animation = self.model.clips.get(clip)
        return None if animation is None else sample_animation(animation, time, self.model.rest_visible)

    def rest(self, part: str) -> Pose:
        """A part at rest, drawn by its rest visibility (Cuboidy SPEC 6.2)."""
        return DEFAULT_POSE._replace(visible=self.model.rest_visible(part))

    def chain(self, part: str) -> List[str]:
        """The part and every part it hangs from, up to the root."""
        parents = {}
        for name, parent in self.parts:
            parents[name] = parent
        out: List[str] = []
        at: Optional[str] = part
        while at is not None and at not in out:
            out.append(at)
            at = parents.get(at)
        return out

    def extensions(self) -> Tuple[List[str], List[Tuple[str, float]], List[str],
                                  List[Tuple[str, bool, List[str]]]]:
        """The game's own fields (extensions.tropalm): the parts marked firstPerson, the parts
        given a stepAt, as the check's notes say them the values it left out (the model's first;
        a retired field on the model, a skin's old profile stamp, is passed over without a word),
        and the parts that hang (the part, whether always, the names its clear gives)."""
        r = self.rules
        first_person: List[str] = []
        steps: List[Tuple[str, float]] = []
        problems: List[str] = []
        hangs: List[Tuple[str, bool, List[str]]] = []

        def problem(part: Optional[str], field: Optional[str], value, expected: Optional[str]) -> None:
            at = f"extensions.{r.namespace}" + (f".{field}" if field else "")
            on = "the model" if part is None else f"part {part}"
            if expected is None:
                problems.append(f"{on}: {at} is no field the game reads, and is left out; "
                                + ("it reads none on the model" if part is None
                                   else f"it reads {' and '.join(r.fields)}"))
            else:
                instead = ", and the part is lit voxel" if field == r.shade_field else ""
                problems.append(f"{on}: {at} is {_raw(value)}, not {expected}, and is left out{instead}")
        model = (self.model.manifest.extensions or {}).get(r.namespace, _ABSENT)
        if model is not _ABSENT:
            if not isinstance(model, dict):
                problem(None, None, model, "an object")
            else:
                for field, value in model.items():
                    if field not in r.retired_model_fields:
                        problem(None, field, value, None)
        for part in self.model.manifest.parts:
            ours = (part.extensions or {}).get(r.namespace, _ABSENT)
            if ours is _ABSENT:
                continue
            if not isinstance(ours, dict):
                problem(part.name, None, ours, "an object")
                continue
            for field, value in ours.items():
                if field == r.first_person_field:
                    if value is True:
                        first_person.append(part.name)
                    elif value is not False:
                        problem(part.name, field, value, "true or false")
                elif field == r.step_at_field:
                    places = _step_places(value)
                    if places is None:
                        problem(part.name, field, value, "a number from 0 to 1, or a list of one or more of them")
                    else:
                        steps.extend((part.name, at) for at in places)
                elif field == r.shade_field:
                    if not _shade_reads(value, r):
                        problem(part.name, field, value, r.shade_expected)
                elif field == r.hang_field:
                    read = _hang_reads(value, r)
                    if read is _ABSENT:
                        problem(part.name, field, value, r.hang_expected)
                    elif read is not None:
                        hangs.append((part.name, read[0], read[1]))
                else:
                    problem(part.name, field, value, None)
        return first_person, steps, problems, hangs

    def first_person_of(self) -> List[str]:
        """What first person draws of the body: the parts it marks, or, with none, its holders."""
        marked = self.extensions()[0]
        return marked if marked else self.holders()

    def steps_of(self) -> List[Tuple[str, float]]:
        """Where the body lands in the stride: the steps it gives, or the default's it has."""
        given = self.extensions()[1]
        if given:
            return given
        return [(p, at) for p, at in self.rules.default_steps if p in self.model.project.parts]

    def holders(self) -> List[str]:
        """The parts the hand sockets hang on, in the sockets' order, each once."""
        out: List[str] = []
        for socket in self.rules.hand_sockets:
            published = self.sockets.get(socket)
            if published is not None and published.part not in out:
                out.append(published.part)
        return out

    def turns_arm_with_look(self) -> bool:
        """Whether the game turns arm-r with the look: hand-r hangs under it and neither look clip
        keys a part from hand-r's part up to the root (a skin without hand-r: yes)."""
        hand = self.sockets.get(self.rules.hand)
        if hand is None:
            return True
        chain = set(self.chain(hand.part))
        if self.rules.arm not in chain:
            return False
        for clip in ("look", "look" + HOLD_SUFFIX):
            animation = self.model.clips.get(clip)
            if animation is not None and any(k in chain for k in animation.parts):
                return False
        return True

    # What first person draws: the subtrees of `roots`, and the seats.
    def _index(self):
        children: Dict[str, List[str]] = {}
        all_parts: List[str] = []
        for name, parent in self.parts:
            all_parts.append(name)
            if parent is not None:
                children.setdefault(parent, []).append(name)
        return children, all_parts, set(all_parts)

    @staticmethod
    def _subtrees(children, known, roots) -> set:
        reached = set()
        pending: List[str] = []
        for root in roots:
            if root in known and root not in reached:
                reached.add(root)
                pending.append(root)
        while pending:
            for child in children.get(pending.pop(0), []):
                if child not in reached:
                    reached.add(child)
                    pending.append(child)
        return reached

    def hidden_from_inside(self, holders: Sequence[str], drawn: str) -> set:
        """The parts first person does not draw: `forearms` keeps the holders' subtrees and the
        seats, `item` the seats alone (the game's FigureRig.HiddenFromInside)."""
        children, all_parts, known = self._index()
        seats = [n for n in all_parts if n.startswith(self.rules.seat_prefix)]
        roots = list(holders) if drawn == "forearms" else seats
        reached = self._subtrees(children, known, roots)
        if not reached:
            reached = self._subtrees(children, known, seats)
            return {n for n in all_parts if n not in reached}
        reached |= self._subtrees(children, known, seats)
        return {n for n in all_parts if n not in reached}

    def head_of(self) -> Optional[str]:
        """The part the body looks with: the one `look` keys furthest down the rig, or, without
        it, the part named head."""
        look = self.model.clips.get("look")
        if look is not None and len(look.parts) > 0:
            keyed = set(look.parts)
            deepest = None
            for name, _ in self.parts:
                if name not in keyed:
                    continue
                below = any(other != name and name in self.chain(other) for other in keyed)
                if not below:
                    deepest = name
            if deepest is not None:
                return deepest
        return self.rules.head if any(n == self.rules.head for n, _ in self.parts) else None

    # --- posing, as the animator lays it ---

    def arm_room(self, clip: str, arm: str, forearm: Optional[str]) -> Tuple[float, float, float, float]:
        """How far the clip leaves the arm to turn: (shoulder down, shoulder up, hand down, hand
        up), each from the clip's own pitches to straight down and straight up."""
        key = (clip, arm, forearm)
        if key not in self._rooms:
            self._rooms[key] = self._arm_room(clip, arm, forearm)
        return self._rooms[key]

    def _arm_room(self, clip: str, arm: str, forearm: Optional[str]) -> Tuple[float, float, float, float]:
        animation = self.model.clips.get(clip)
        instants = []
        if clip and animation is not None:
            for i in range(33):
                poses = sample_animation(animation, animation.duration * i / 32)
                a = poses.get(arm)
                f = poses.get(forearm) if forearm is not None else None
                instants.append((a.rot[0] if a is not None else 0.0, f.rot[0] if f is not None else 0.0))
        low_arm = high_arm = low_hand = high_hand = 0.0
        for i, (shoulder, fore) in enumerate(instants):
            hand = shoulder + fore
            low_arm = shoulder if i == 0 else min(low_arm, shoulder)
            high_arm = shoulder if i == 0 else max(high_arm, shoulder)
            low_hand = hand if i == 0 else min(low_hand, hand)
            high_hand = hand if i == 0 else max(high_hand, hand)

        def room(d: float) -> float:
            return f32(max(0.0, d))
        return room(low_arm - 0.0), room(180.0 - high_arm), room(low_hand - 0.0), room(180.0 - high_hand)

    def whole_room(self) -> Tuple[float, float, float, float]:
        total = f32(self.rules.max_shoulder + self.rules.max_forearm)
        return self.rules.max_shoulder, self.rules.max_shoulder, total, total

    def aim_arm(self, aim: float, shoulder_deg: float, forearm_deg: float, room) -> Tuple[float, float]:
        """The game's FigureRig.AimArm, in its 32-bit floats."""
        down, up, hand_down, hand_up = room
        ms, total_max = self.rules.max_shoulder, f32(self.rules.max_shoulder + self.rules.max_forearm)

        def clamp(v, lo, hi):
            return lo if v < lo else hi if v > hi else v
        arm_pitch = clamp(aim, -ms, ms)
        total = clamp(aim, -total_max, total_max)
        forearm_pitch = f32(total - clamp(total, -ms, ms))
        to_shoulder = clamp(arm_pitch, -down, up)
        to_hand = clamp(f32(to_shoulder + forearm_pitch), -hand_down, hand_up)

        def bounded(pitch, by):
            return clamp(f32(pitch + by), min(pitch, 0.0), max(pitch, 180.0))
        shoulder = bounded(shoulder_deg, to_shoulder)
        hand = bounded(f32(shoulder_deg + forearm_deg), to_hand)
        return f32(shoulder - shoulder_deg), f32(f32(hand - shoulder) - forearm_deg)

    def pose_of(self, base: str, base_time: float, once: Optional[str], once_time: float,
                pitch: float = 0.0, holding: bool = True, crouch: bool = False, hands: bool = False,
                turn: Tuple[float, float] = (0.0, 0.0)) -> Dict[str, Pose]:
        """The body standing with something in its hand looking at `pitch`: `base` at its time,
        `once` laid over it whole for what it keys, the look while holding added, and the arm the
        game turns with the look turned. Empty-handed (`holding` false) the look is `look`; with
        `crouch` the body's crouch clip is added, whole, before the look. With `hands`, `once` is a
        hands clip (a draw, a carry of its own), and an arm it keys, or whose forearm it keys, is held by
        it and carries none of the look (the game's SkinCheck.PoseOf). `turn` (degrees toward the
        body's left, and up) is laid on that arm after the look, as the game raises the arm that holds
        a block before the eye (FirstPersonHeld, Third)."""
        pose: Dict[str, Pose] = dict(self.sample(base, base_time) or {})

        once_clip = self.model.clips.get(once) if once is not None else None
        if once_clip is not None:
            for part, over in sample_animation(once_clip, once_time, self.model.rest_visible).items():
                keys = once_clip.parts[part].keys.values()
                under = pose.get(part) or self.rest(part)
                pose[part] = Pose(
                    over.rot if any(k.rot is not None for k in keys) else under.rot,
                    over.pos if any(k.pos is not None for k in keys) else under.pos,
                    over.scale if any(k.scale is not None for k in keys) else under.scale,
                    over.visible if any(k.visible is not None for k in keys) else under.visible)

        if crouch:
            _add(self, pose, self.sample("crouch", 0.0))
        # A draw carries the look in the torso: pitched at the waist by as much of the look as the
        # draw has turned it into its stance, the look clip given the rest (FigureAnimator.Look).
        stance = 0.0
        if hands and once_clip is not None and once == self.rules.stance_clip:
            torso = pose.get(self.rules.torso)
            if torso is not None:
                stance = min(max(f32(abs(f32(torso.rot[1])) / self.rules.stance_turn), 0.0), 1.0)
                if stance > 0:
                    raised = f32(f32(min(f32(pitch), self.rules.max_stance_raise)) * stance)
                    pose[self.rules.torso] = _turned(torso, raised, 0.0)
        look_clip = self.playable("look" + HOLD_SUFFIX) if holding else "look"
        _add(self, pose, self.sample(look_clip, self.rules.look_time(pitch)), f32(1.0 - stance))

        unheld = base[: -len(HOLD_SUFFIX)] if base.endswith(HOLD_SUFFIX) else base
        if unheld not in ("idle", "walk", "sidestep", "fall"):
            return pose
        arm, forearm = self.rules.arm, self.rules.forearm
        if hands and once_clip is not None and (arm in once_clip.parts or forearm in once_clip.parts):
            return pose
        if self.turns_arm_with_look():
            room = self.whole_room() if once_clip is not None else self.arm_room(base, arm, forearm)
            upper = pose.get(arm) or self.rest(arm)
            lower = pose.get(forearm) or self.rest(forearm)
            to_shoulder, to_forearm = self.aim_arm(pitch, f32(upper.rot[0]), f32(lower.rot[0]), room)
            pose[arm] = _pitched(upper, to_shoulder)
            pose[forearm] = _pitched(lower, to_forearm)
        if turn != (0.0, 0.0):
            pose[arm] = _turned(pose.get(arm) or self.rest(arm), turn[1], turn[0])
        return pose

    def placement(self, poses: Mapping[str, Pose], part: str) -> Optional[Placement]:
        for placed in self.model.placements(poses):
            if placed.name == part:
                return placed
        return None


def _add(body: "Body", pose: Dict[str, Pose], change: Optional[Mapping[str, Pose]], weight: float = 1.0) -> None:
    """`change` added as the game adds the look and the crouch, by `weight`: each Euler angle and
    offset added, each scale multiplied, the visibility left as it was."""
    if weight <= 0:
        return
    w = weight
    for part, c in (change or {}).items():
        p = pose.get(part) or body.rest(part)
        pose[part] = Pose(
            Vec3(p.rot[0] + c.rot[0] * w, p.rot[1] + c.rot[1] * w, p.rot[2] + c.rot[2] * w),
            Vec3(p.pos[0] + c.pos[0] * w, p.pos[1] + c.pos[1] * w, p.pos[2] + c.pos[2] * w),
            Vec3(p.scale[0] * (1.0 + (c.scale[0] - 1.0) * w), p.scale[1] * (1.0 + (c.scale[1] - 1.0) * w),
                 p.scale[2] * (1.0 + (c.scale[2] - 1.0) * w)),
            p.visible)


def _turned(pose: Pose, up: float, left: float) -> Pose:
    """A part turned about its parent's x by `up`, then about its parent's y by `left`, before its
    own turn (FigureAnimator.Pitch and Turn)."""
    q = quat_multiply(quat_from_euler_zxy_deg(Vec3(up, 0.0, 0.0)), quat_from_euler_zxy_deg(pose.rot))
    if left:
        q = quat_multiply(quat_from_euler_zxy_deg(Vec3(0.0, left, 0.0)), q)
    x, y, z, w = q
    m12 = 2 * (x * y - z * w)
    m21, m22 = 2 * (x * y + z * w), 1 - 2 * (x * x + z * z)
    m11 = 1 - 2 * (y * y + z * z)
    m31, m32 = 2 * (x * z - y * w), 2 * (y * z + x * w)
    m33 = 1 - 2 * (x * x + y * y)
    ex = math.asin(min(max(m32, -1.0), 1.0))
    if abs(m32) < 0.9999999:
        ey, ez = math.atan2(-m31, m33), math.atan2(-m12, m22)
    else:
        ey, ez = 0.0, math.atan2(m21, m11)
    return Pose(Vec3(degrees(ex), degrees(ey), degrees(ez)), pose.pos, pose.scale, pose.visible)


_ABSENT = object()


def _step_places(value) -> Optional[List[float]]:
    """Where a part lands in the stride, as its stepAt says it: one number from 0 to 1, or a list
    of one or more of them; None when it is neither."""
    if isinstance(value, list):
        places = [_step_place(v) for v in value]
        return places if places and all(p is not None for p in places) else None
    one = _step_place(value)
    return None if one is None else [one]


def _shade_reads(value, r) -> bool:
    """Whether a part's shade is one the game reads: a style's name, or an object of the style
    and, for cel, its tones and shadow colour, each in range."""
    if isinstance(value, str):
        return value in r.shade_styles
    if not isinstance(value, dict) or "style" not in value:
        return False
    for key, v in value.items():
        if key == "style":
            if not (isinstance(v, str) and v in r.shade_styles):
                return False
        elif key == "tones":
            if not (isinstance(v, int) and not isinstance(v, bool) and r.shade_tones[0] <= v <= r.shade_tones[1]):
                return False
        elif key == "shadow":
            if not (isinstance(v, str) and len(v) == 7 and v[0] == "#"):
                return False
            try:
                rgb = [int(v[i:i + 2], 16) for i in (1, 3, 5)]
            except ValueError:
                return False
            if any(c < r.shade_channel_min for c in rgb):
                return False
        else:
            return False
    return True


def _hang_reads(value, r):
    """What a part's hang says: (always, clear names) for true or an object of "when" and "clear",
    None for false (it does not hang), _ABSENT for anything else, a key in the object included."""
    if value is True:
        return (False, [])
    if value is False:
        return None
    if not isinstance(value, dict):
        return _ABSENT
    always = False
    clear: List[str] = []
    for key, v in value.items():
        if key == "when":
            if not isinstance(v, str) or v not in r.hang_when:
                return _ABSENT
            always = v == "always"
        elif key == "clear":
            if not isinstance(v, list) or not all(isinstance(n, str) for n in v):
                return _ABSENT
            clear = list(v)
        else:
            return _ABSENT
    return (always, clear)


def _cells(part) -> List[Vec3]:
    """The middle of each filled cell of a part, in its own space, y, then z, then x."""
    out: List[Vec3] = []
    w, h, d = part.size.w, part.size.h, part.size.d
    for y in range(min(h, len(part.voxels))):
        layer = part.voxels[y]
        for z in range(min(d, len(layer))):
            row = layer[z]
            for x in range(min(w, len(row))):
                if row[x] != AIR:
                    out.append(Vec3(x + 0.5, y + 0.5, z + 0.5))
    return out


def _inside(placed: Placement, size, point: Vec3, margin: float) -> bool:
    """Whether a point is inside the rounded shape of a part placed at `placed`: the ellipsoid
    filling its box, drawn in by `margin` of its voxels (the game's FigureHang.Inside)."""
    sx, sy, sz = placed.scale
    if abs(sx) < 1e-6 or abs(sy) < 1e-6 or abs(sz) < 1e-6:
        return False
    q = placed.world.quat
    pos = placed.world.pos
    v = quat_rotate_vec3(Quat(-q.x, -q.y, -q.z, q.w), Vec3(point[0] - pos[0], point[1] - pos[1], point[2] - pos[2]))
    lx = v[0] / sx + placed.pivot[0]
    ly = v[1] / sy + placed.pivot[1]
    lz = v[2] / sz + placed.pivot[2]
    hx, hy, hz = size.w / 2.0, size.h / 2.0, size.d / 2.0
    mx = max(0.25, hx - margin / abs(sx))
    my = max(0.25, hy - margin / abs(sy))
    mz = max(0.25, hz - margin / abs(sz))
    a, b, c = (lx - hx) / mx, (ly - hy) / my, (lz - hz) / mz
    return a * a + b * b + c * c < 1.0


def hang_notes(body: Body) -> List[str]:
    """What the body says of its hanging parts that the game cannot do as said (rules 3.3): a part
    that hangs from nothing, a clear naming no other part, and a part starting inside what it keeps
    clear of (the game's SkinCheck.HangNotes)."""
    hangs = body.extensions()[3]
    if not hangs:
        return []
    model = body.model
    at = {p.name: p for p in model.placements(None)}
    parents = dict(body.parts)
    notes: List[str] = []
    for part, _always, clear in hangs:
        w = at.get(part)
        if w is None:
            continue
        if parents.get(part) is None:
            notes.append(f"part {part}: hangs from nothing, being the part everything hangs from, so it does not hang "
                         "(rules 3.3)")
            continue
        cells = _cells(model.project.parts[part].part)
        said = set()
        for name in clear:
            if name in said:
                continue
            said.add(name)
            other = at.get(name)
            if name == part or other is None:
                notes.append(f"part {part}: its clear names {name}, which is no other part of the body, and is left out "
                             "(rules 3.3)")
                continue
            size = model.project.parts[name].part.size
            inside = sum(1 for c in cells if _inside(other, size, w.to_world(c), body.rules.hang_margin))
            if inside > 0:
                notes.append(f"part {part} starts inside {name}, which it keeps clear of: {inside} of its {len(cells)} "
                             f"cells are inside {name}'s rounded shape at rest, and the game never pushes them out of it "
                             "(rules 3.3)")
    return notes


def _step_place(value) -> Optional[float]:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 1:
        return float(value)
    return None


def _raw(value) -> str:
    """A JSON value as the body writes it, near enough: compact, as parsed."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _pitched(pose: Pose, by: float) -> Pose:
    return Pose(Vec3(pose.rot[0] + by, pose.rot[1], pose.rot[2]), pose.pos, pose.scale, pose.visible)


def _along(placed: Placement, way: Vec3) -> Vec3:
    """A way in the world, along the placed part's axes as it is turned: its turn undone and its
    scale left out, so the way keeps its length in the world's voxels."""
    q = placed.world.quat
    return quat_rotate_vec3(Quat(-q.x, -q.y, -q.z, q.w), way)


# --- first person --------------------------------------------------------------------------

class Sight:
    """Where the grip is in the first-person frame at one pitch: degrees right of and above the
    middle, voxels in front of the eye along the view, and voxels from the eye."""

    def __init__(self, rules: Rules, pitch: float, right: float, up: float, front: float, distance: float):
        self.rules = rules
        self.pitch, self.right, self.up, self.front, self.distance = pitch, right, up, front, distance

    @property
    def in_view(self) -> bool:
        r = self.rules
        return self.front > r.view_near and abs(self.up) < r.view_tall / 2 and abs(self.right) < r.half_wide

    def out(self) -> Optional[str]:
        r = self.rules
        if self.front <= r.view_near:
            return "behind the eye"
        ways = []
        half = r.view_tall / 2
        if self.up <= -half:
            ways.append(f"{number(-self.up - half, 0)} below the bottom")
        if self.up >= half:
            ways.append(f"{number(self.up - half, 0)} above the top")
        if self.right >= r.half_wide:
            ways.append(f"{number(self.right - r.half_wide, 0)} right of the edge")
        if self.right <= -r.half_wide:
            ways.append(f"{number(-self.right - r.half_wide, 0)} left of the edge")
        return " and ".join(ways) if ways else None


def sight_of(rules: Rules, point: Vec3, pitch: float) -> Sight:
    x, y, z = point[0], point[1] - rules.eye, -point[2]
    p = pitch * math.pi / 180
    front = z * math.cos(p) + y * math.sin(p)
    up = y * math.cos(p) - z * math.sin(p)
    return Sight(rules, pitch, degrees(math.atan2(x, front)), degrees(math.atan2(up, front)), front,
                 math.sqrt(x * x + y * y + z * z))


def carry_across_the_look(body: Body) -> List[Sight]:
    rules = body.rules
    sights: List[Sight] = []
    if rules.hand not in body.sockets:
        return sights
    clip = body.playable("idle" + HOLD_SUFFIX)
    for pitch in rules.look_pitches:
        grip = body.model.published_socket_frame(rules.hand, body.pose_of(clip, 0.0, None, 0.0, pitch))
        if grip is None:
            return sights
        sights.append(sight_of(rules, grip.pos, pitch))
    return sights


def holder_in_view(body: Body) -> bool:
    rules = body.rules
    holders = body.first_person_of()
    drawn = {n for n, _ in body.parts} - body.hidden_from_inside(holders, "forearms")
    seats = body.hidden_from_inside(holders, "item")
    drawn = {n for n in drawn if n in seats}
    pose = body.pose_of(body.playable("idle" + HOLD_SUFFIX), 0.0, None, 0.0)
    for placed in body.model.placements(pose):
        if placed.name not in drawn:
            continue
        try:
            mesh = body.model.build_mesh(placed.name)
        except KeyError:
            continue
        pos = mesh.positions
        for i in range(0, len(pos) - 2, 3):
            if sight_of(rules, placed.to_world(Vec3(pos[i], pos[i + 1], pos[i + 2])), 0.0).in_view:
                return True
    return False


def first_person_notes(body: Body, sights: List[Sight]) -> List[str]:
    """What first person shows of what holds, told where it is not the standard skin's: the grip
    nearer the eye, and nothing of what holds in the frame (whether what is held is in the frame
    is the held-out-of-view warning, measured on the item itself)."""
    rules = body.rules
    notes: List[str] = []
    if not sights:
        return notes

    nearest = sorted((s for s in sights if s.pitch in rules.standard_in_view), key=lambda s: s.distance)[0]
    if nearest.distance < rules.standard_nearest - 0.05:
        notes.append(f"first person (rules 4): looking {pitch_words(nearest.pitch)} the grip comes "
                     f"{number(nearest.distance, 1)} voxels from the eye, nearer than the standard skin's "
                     f"{number(rules.standard_nearest, 1)}, so what is held fills more of the view")

    if not holder_in_view(body):
        notes.append("first person (rules 4): holding something and looking level, nothing of what holds it ("
                     + ", ".join(body.first_person_of()) + ", and what hangs under it) is in the frame; "
                     "the standard skin's forearm is in its lower right")
    return notes


# --- what is held, as first person draws it (rules 4, 5, 7) ---------------------------------

def _turn(q) -> Tuple[float, ...]:
    """A unit quaternion as the rows of its turn."""
    x, y, z, w = q.x, q.y, q.z, q.w
    return (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
            2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
            2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y))


def _filled(part) -> List[Tuple[float, float, float]]:
    return [(c[0], c[1], c[2]) for c in _cells(part)]


def _mul(m, n) -> Tuple[float, ...]:
    return tuple(sum(m[3 * r + k] * n[3 * k + c] for k in range(3)) for r in range(3) for c in range(3))


def _apply(m, v) -> Tuple[float, float, float]:
    return (m[0] * v[0] + m[1] * v[1] + m[2] * v[2], m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
            m[6] * v[0] + m[7] * v[1] + m[8] * v[2])


def _back(m) -> Tuple[float, ...]:
    return (m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8])


ONE = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)


class Piece(NamedTuple):
    """A grid of cells placed rigidly: a point p of its cells is at turn . (scale * (p - pivot)) + at."""
    turn: Tuple[float, ...]
    at: Tuple[float, float, float]
    scale: Tuple[float, float, float]
    pivot: Tuple[float, float, float]
    size: Tuple[int, int, int]
    cells: List[Tuple[int, int, int]]

    def point(self, p) -> Tuple[float, float, float]:
        v = _apply(self.turn, ((p[0] - self.pivot[0]) * self.scale[0], (p[1] - self.pivot[1]) * self.scale[1],
                               (p[2] - self.pivot[2]) * self.scale[2]))
        return v[0] + self.at[0], v[1] + self.at[1], v[2] + self.at[2]

    def local(self, p) -> Tuple[float, float, float]:
        v = _apply(_back(self.turn), (p[0] - self.at[0], p[1] - self.at[1], p[2] - self.at[2]))
        return (v[0] / self.scale[0] + self.pivot[0], v[1] / self.scale[1] + self.pivot[1],
                v[2] / self.scale[2] + self.pivot[2])

    def hung(self, frame_turn, frame_at) -> "Piece":
        at = _apply(frame_turn, self.at)
        return self._replace(turn=_mul(frame_turn, self.turn),
                             at=(at[0] + frame_at[0], at[1] + frame_at[1], at[2] + frame_at[2]))


def _piece_of(placed: Placement, part) -> Piece:
    return Piece(_turn(placed.world.quat), tuple(placed.world.pos), tuple(placed.scale), tuple(placed.pivot),
                 (part.size.w, part.size.h, part.size.d), [(int(x), int(y), int(z)) for x, y, z in _filled(part)])


class Thing(NamedTuple):
    """What is held, in the frame of what holds it (the socket or the seat), in the body's voxels:
    its cells as pieces, and each cell's middle."""
    item: str
    pieces: List[Piece]
    cells: List[Tuple[float, float, float]]


def load_items(folder: str, keys: Sequence[str]) -> Dict[str, CuboidyModel]:
    """The held items of `keys` a folder has: `<name>.json` (one file, as the kit carries them) or
    `<name>/cuboidy.json` (a package folder, as the game ships them)."""
    out: Dict[str, CuboidyModel] = {}
    for key in keys:
        name = key.split(":", 1)[-1]
        for path in (os.path.join(folder, name + ".json"), os.path.join(folder, name)):
            if os.path.isfile(path) or os.path.isfile(os.path.join(path, "cuboidy.json")):
                try:
                    out[key] = load_body(path)
                except (OSError, ValueError, UnicodeDecodeError):
                    pass
                break
    return out


def thing_of(rules: Rules, key: str, items: Mapping[str, CuboidyModel]) -> Optional[Thing]:
    """The item of `key` as the game hangs it (EntityViews.PutUpHeldModel): its cells at its first
    clip's start, at the held scale, its own grip on the hand where it publishes one; a block, a cube
    of the eye's side standing a voxel up the hand (FirstPersonHeld, Third), in cells. None for an
    item the check does not have."""
    held = rules.held_items[key]
    if held["block"]:
        n, side = rules.eye_block_cells, rules.eye_block_side
        step = side / n
        pieces = [Piece(ONE, (-side / 2, rules.eye_block_raise - side / 2, -side / 2), (step, step, step),
                        (0.0, 0.0, 0.0), (n, n, n), [(x, y, z) for x in range(n) for y in range(n) for z in range(n)])]
    else:
        model = items.get(key)
        if model is None:
            return None
        pose = None
        for clip in model.clips.values():
            pose = sample_animation(clip, 0.0, model.rest_visible)
            break
        k = rules.held_scale
        grip = None if held["palm"] else model.socket_frames(pose).get(rules.grip_socket)
        back = ONE if grip is None else _back(_turn(grip.quat))
        gp = (0.0, 0.0, 0.0) if grip is None else tuple(grip.pos)
        pieces = []
        for placed in model.placements(pose):
            if not placed.visible:
                continue
            p = _piece_of(placed, model.project.parts[placed.name].part)
            at = _apply(back, ((p.at[0] - gp[0]) * k, (p.at[1] - gp[1]) * k, (p.at[2] - gp[2]) * k))
            pieces.append(p._replace(turn=_mul(back, p.turn), at=at, scale=tuple(s * k for s in p.scale)))
    cells = [p.point((c[0] + 0.5, c[1] + 0.5, c[2] + 0.5)) for p in pieces for c in p.cells]
    return Thing(key, pieces, cells)


class Eye:
    """The first-person camera at one pitch (up positive): on the body's axis at the eye, the
    profile's frame, its near plane, and the hotbar over the frame's bottom."""

    def __init__(self, rules: Rules, pitch: float):
        p = pitch * math.pi / 180
        self.pitch, self.eye = pitch, rules.eye
        self.c, self.s = math.cos(p), math.sin(p)
        self.tall = math.tan(rules.view_tall / 2 * math.pi / 180)
        self.wide = self.tall * rules.view_aspect
        self.low = self.tall * (1 - 2 * rules.hotbar_top)
        self.near = rules.view_near

    def view(self, x: float, y: float, z: float) -> Tuple[float, float, float]:
        """A point of the body's voxels as (right, up, in front) of the eye."""
        y, z = y - self.eye, -z
        return x, y * self.c - z * self.s, z * self.c + y * self.s

    def on_screen(self, v) -> bool:
        r, u, f = v
        return f > self.near and abs(r) < f * self.wide and u < f * self.tall and u > f * self.low


class Shown(NamedTuple):
    """What first person draws of the body, by part in the body's order: its cells' middles, its
    filled cells, and its size in cells."""
    parts: List[str]
    cells: Dict[str, List[Tuple[float, float, float]]]
    solid: Dict[str, set]
    size: Dict[str, Tuple[int, int, int]]
    pieces: Dict[str, Piece]


def shown_of(body: Body) -> Shown:
    hidden = body.hidden_from_inside(body.first_person_of(), "forearms")
    parts, cells, solid, size, pieces = [], {}, {}, {}, {}
    for name, _ in body.parts:
        rp = body.model.project.parts.get(name)
        if name in hidden or rp is None:
            continue
        filled = _filled(rp.part)
        if not filled:
            continue
        parts.append(name)
        cells[name] = filled
        solid[name] = {(int(x), int(y), int(z)) for x, y, z in filled}
        size[name] = (rp.part.size.w, rp.part.size.h, rp.part.size.d)
        pieces[name] = Piece(ONE, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.0, 0.0, 0.0), size[name],
                             [(int(x), int(y), int(z)) for x, y, z in filled])
    return Shown(parts, cells, solid, size, pieces)


def _placed(placed: Placement, local) -> Tuple[float, float, float]:
    p = placed.to_world(Vec3(*local))
    return p[0], p[1], p[2]


def _hung(frame, thing: Thing) -> List[Tuple[float, float, float]]:
    m = _turn(frame.quat)
    px, py, pz = frame.pos[0], frame.pos[1], frame.pos[2]
    return [(px + m[0] * x + m[1] * y + m[2] * z, py + m[3] * x + m[4] * y + m[5] * z,
             pz + m[6] * x + m[7] * y + m[8] * z) for x, y, z in thing.cells]


def seat_of(body: Body, key: str, in_use: bool) -> str:
    """The seat the item hangs on instead of the hand, or empty (HeldItemRoute.SeatOf)."""
    seat = body.rules.seat_prefix + key.split(':', 1)[-1]
    parents = dict(body.parts)
    if seat not in parents:
        return ""
    if in_use:
        return seat
    holders = body.holders()
    at, steps = seat, 0
    while at is not None and steps <= len(parents):
        if at in holders:
            return seat
        at = parents.get(at)
        steps += 1
    return ""


class Held(NamedTuple):
    """One pose of the body holding something: where the thing hangs (its cells' middles and its
    pieces, in the body's voxels), or None where nothing of it is drawn, and the parts placed."""
    holder: str
    cells: Optional[List[Tuple[float, float, float]]]
    pieces: Optional[List[Piece]]
    placed: Dict[str, Placement]


def _hold(frame, thing: Thing, holder: str, placed) -> Held:
    if frame is None:
        return Held(holder, None, None, placed)
    return Held(holder, _hung(frame, thing), [p.hung(_turn(frame.quat), tuple(frame.pos)) for p in thing.pieces],
                placed)


def held_in(body: Body, thing: Thing, pose: Mapping[str, Pose], in_use: bool) -> Held:
    rules = body.rules
    placed = {p.name: p for p in body.model.placements(pose)}
    seat = seat_of(body, thing.item, in_use)
    if seat:
        p = placed.get(seat)
        return _hold(p.world if p is not None and p.visible else None, thing, seat, placed)
    palm = rules.held_items[thing.item]["palm"] and not rules.held_items[thing.item]["block"]
    socket = rules.palm if palm and rules.palm in body.sockets else rules.hand
    return _hold(body.model.published_socket_frame(socket, pose), thing, body.sockets[socket].part, placed)


def _local(placed: Placement, p) -> Tuple[float, float, float]:
    """A point of the body's voxels in a placed part's own cells."""
    q = placed.world.quat
    m = _turn(Quat(-q.x, -q.y, -q.z, q.w))
    x, y, z = p[0] - placed.world.pos[0], p[1] - placed.world.pos[1], p[2] - placed.world.pos[2]
    s = placed.scale
    return ((m[0] * x + m[1] * y + m[2] * z) / s[0] + placed.pivot[0],
            (m[3] * x + m[4] * y + m[5] * z) / s[1] + placed.pivot[1],
            (m[6] * x + m[7] * y + m[8] * z) / s[2] + placed.pivot[2])


def _blocked(placed: Placement, size, solid: set, a, b) -> bool:
    """Whether a filled cell of the placed part lies on the line from `a` to `b` (the body's
    voxels): the line walked cell by cell through the part's grid (FigureSight.Blocked)."""
    if any(abs(s) < 1e-9 for s in placed.scale):
        return False
    la, lb = _local(placed, a), _local(placed, b)
    d = (lb[0] - la[0], lb[1] - la[1], lb[2] - la[2])
    t0, t1 = 0.0, 1.0
    for i in range(3):
        if abs(d[i]) < 1e-12:
            if la[i] < 0 or la[i] > size[i]:
                return False
            continue
        u, v = (0 - la[i]) / d[i], (size[i] - la[i]) / d[i]
        if u > v:
            u, v = v, u
        t0, t1 = max(t0, u), min(t1, v)
        if t0 > t1:
            return False
    t = t0
    p = [la[i] + d[i] * t for i in range(3)]
    cell = [min(size[i] - 1, max(0, int(math.floor(p[i])))) for i in range(3)]
    step, next_t, delta = [0, 0, 0], [math.inf] * 3, [math.inf] * 3
    for i in range(3):
        if d[i] > 0:
            step[i], next_t[i], delta[i] = 1, (cell[i] + 1 - la[i]) / d[i], 1 / d[i]
        elif d[i] < 0:
            step[i], next_t[i], delta[i] = -1, (cell[i] - la[i]) / d[i], -1 / d[i]
    while t <= t1:
        if (cell[0], cell[1], cell[2]) in solid:
            return True
        i = 0 if next_t[0] <= next_t[1] and next_t[0] <= next_t[2] else (1 if next_t[1] <= next_t[2] else 2)
        t = next_t[i]
        cell[i] += step[i]
        next_t[i] += delta[i]
        if cell[i] < 0 or cell[i] >= size[i]:
            return False
    return False


def seen_share(eye: Eye, held: Held, shown: Shown, enough: float) -> float:
    """The share of what is held that is seen -- its cells in the frame above the hotbar and not
    behind what first person draws of the body -- counted up to `enough`."""
    if not held.cells:
        return 0.0
    at = (0.0, eye.eye, 0.0)
    total = len(held.cells)
    seen = 0
    for c in held.cells:
        if not eye.on_screen(eye.view(*c)):
            continue
        if not any(_blocked(held.placed[n], shown.size[n], shown.solid[n], at, c)
                   for n in shown.parts if n in held.placed and held.placed[n].visible):
            seen += 1
            if seen >= enough * total:
                return enough
    return seen / total


def _gap(piece: Piece, eye: Eye, reach: float) -> Optional[float]:
    """How near the eye the nearest cell of a piece in front of it comes, if within `reach`: the
    distance from the eye to the nearest point of the cell's box, in the body's voxels."""
    e = piece.local((0.0, eye.eye, 0.0))
    sx, sy, sz = abs(piece.scale[0]), abs(piece.scale[1]), abs(piece.scale[2])
    w, h, d = piece.size

    def off(v: float, lo: float, hi: float) -> float:
        return lo - v if v < lo else v - hi if v > hi else 0.0
    if math.sqrt((off(e[0], 0, w) * sx) ** 2 + (off(e[1], 0, h) * sy) ** 2 + (off(e[2], 0, d) * sz) ** 2) >= reach:
        return None
    best = None
    for x, y, z in piece.cells:
        gap = math.sqrt((off(e[0], x, x + 1) * sx) ** 2 + (off(e[1], y, y + 1) * sy) ** 2
                        + (off(e[2], z, z + 1) * sz) ** 2)
        if gap >= reach or (best is not None and gap >= best):
            continue
        if eye.view(*piece.point((x + 0.5, y + 0.5, z + 0.5)))[2] <= 0:
            continue
        best = gap
    return best


def at_the_eye(eye: Eye, held: Held, thing: Thing, shown: Shown, reach: float) -> Optional[Tuple[str, float]]:
    """The nearest of what is held, or of what first person draws of the body, in front of the eye
    and within `reach` of it: its name (the item's key or the part's) and how far the nearest point
    of its nearest cell is from the eye, or None."""
    best: Optional[Tuple[str, float]] = None
    pieces = [(thing.item, p) for p in held.pieces or []]
    for name in shown.parts:
        placed = held.placed.get(name)
        if placed is not None and placed.visible:
            pieces.append((name, shown.pieces[name]._replace(
                turn=_turn(placed.world.quat), at=tuple(placed.world.pos), scale=tuple(placed.scale),
                pivot=tuple(placed.pivot))))
    for name, piece in pieces:
        gap = _gap(piece, eye, reach)
        if gap is not None and (best is None or gap < best[1]):
            best = (name, gap)
    return best


def _pitch_list(pitches: Sequence[float]) -> str:
    return ", ".join(pitch_words(p) for p in pitches) if pitches else "none"


def held_rules(body: Body, items: Mapping[str, CuboidyModel], findings: List[Dict], notes: List[str]) \
        -> Tuple[List[Dict], List[Dict]]:
    """What is held in first person, per kind the profile names, standing and walking, at every
    pitch of the look: whether any cell of it is in the frame above the hotbar (a warning where the
    standard skin's is and none of this skin's is), and whether it or what first person draws of
    the body comes between the eye and the near plane, there and while eating, drinking, drawing and
    winding up (a warning)."""
    rules = body.rules
    shown = shown_of(body)
    measured: List[Dict] = []
    eyes: List[Dict] = []
    things: Dict[str, Optional[Thing]] = {}
    missing: List[str] = []

    def thing(key: str) -> Optional[Thing]:
        if key not in things:
            things[key] = thing_of(rules, key, items)
            if things[key] is None:
                missing.append(key)
        return things[key]

    idle = body.playable("idle" + HOLD_SUFFIX)
    walk = body.playable("walk" + HOLD_SUFFIX)
    walk_clip = body.model.clips.get(walk)
    phases = [0.0] if walk_clip is None else \
        [walk_clip.duration * i / rules.walk_phases for i in range(rules.walk_phases)]
    for kind in rules.held_kinds:
        t = thing(kind["item"])
        if t is None:
            continue
        carry = rules.carry_prefix + kind["item"].split(":", 1)[-1]
        over = kind["hands"] or (carry if body.has(carry) else None)
        over_at = rules.full_draw if kind["hands"] else 0.0
        in_use = over is not None
        seen: Dict[str, List[float]] = {"standing": [], "walking": []}
        hit = None
        turn = rules.eye_block_turn if rules.held_items[kind["item"]]["block"] else (0.0, 0.0)
        holder = ""
        for pitch in rules.look_pitches:
            eye = Eye(rules, pitch)
            for stance, base, times in (("standing", idle, [0.0]), ("walking", walk, phases)):
                most = 0.0
                for at in times:
                    held = held_in(body, t, body.pose_of(base, at, over, over_at, pitch, hands=in_use, turn=turn),
                                   in_use)
                    holder = held.holder
                    most = max(most, seen_share(eye, held, shown, rules.bar_share))
                    near = at_the_eye(eye, held, t, shown, rules.eye_reach)
                    if near is not None and (hit is None or round4(near[1]) < round4(hit[5][1])):
                        hit = (stance, pitch, at, base, held.holder, near)
                seen[stance].append(most)
        measured.append({"kind": kind["name"], "holder": holder, "standing": [round4(s) for s in seen["standing"]],
                         "walking": [round4(s) for s in seen["walking"]]})
        standard = rules.standard_held[kind["name"]]
        lost = {s: [p for p, share in zip(rules.look_pitches, seen[s]) if p in standard[s] and round4(share) < rules.seen_share]
                for s in seen}
        if lost["standing"] or lost["walking"]:
            where = "; ".join(f"{s} looking {_pitch_list(lost[s])}" for s in ("standing", "walking") if lost[s])
            findings.append(finding(
                "warning", "held-out-of-view", holder, over or idle, None,
                f"holding {kind['name']}, next to none of it is in the first-person frame above the hotbar, the "
                f"rest out of the frame or behind what holds it, {where} (degrees, up positive)",
                f"at least {number(rules.seen_share * 100, 0)} in a hundred of its cells in the frame at every pitch the "
                f"standard skin shows {number(rules.bar_share * 100, 0)} in a hundred or more of its own: standing "
                + _pitch_list(standard["standing"]) + "; walking " + _pitch_list(standard["walking"]),
                f"carry it where the eye sees it as the look turns: the hand ({rules.hand}) or the seat further "
                "out in front, or carried up and down with the look by \"look_hold\""
                + _arm_room_words(body, idle), "4", rules))
        if hit is not None:
            stance, pitch, at, base, holder, (what, gap) = hit
            eyes.append({"clip": over or base, "thing": what, "time": round4(at), "pitch": round4(pitch),
                         "gap": round4(gap)})
            findings.append(_eye_finding(body, what, over or base, at,
                                         f"holding {kind['name']} {stance} and looking {pitch_words(pitch)}", gap,
                                         "4"))
    for clip, key in rules.eye_clips:
        animation = body.model.clips.get(clip)
        t = thing(key)
        if animation is None or t is None:
            continue
        hands = clip in rules.eye_hands_clips
        eye = Eye(rules, 0.0)
        ticks = max(1, int(round(animation.duration * rules.hz)))
        nearest = None
        for k in range(ticks + 1):
            at = min(animation.duration, k / rules.hz)
            held = held_in(body, t, body.pose_of(idle, 0.0, clip, at, 0.0, hands=hands), hands)
            near = at_the_eye(eye, held, t, shown, rules.eye_reach)
            if near is not None and (nearest is None or round4(near[1]) < round4(nearest[1][1])):
                nearest = (at, near)
        if nearest is not None:
            at, (what, gap) = nearest
            eyes.append({"clip": clip, "thing": what, "time": round4(at), "pitch": 0, "gap": round4(gap)})
            findings.append(_eye_finding(body, what, clip, at, "looking level", gap,
                                         "7" if clip in rules.eye_mouth_clips else "4"))
    if missing:
        notes.append("what is held in first person is not checked for " + ", ".join(missing)
                     + ": the check has no model of it (the kit's items/, rules 4)")
    return measured, eyes


def _arm_room_words(body: Body, clip: str) -> str:
    rules = body.rules
    if not body.turns_arm_with_look():
        return ""
    room = body.arm_room(clip, rules.arm, rules.forearm)
    return (f"; the game turns {rules.arm} with the look, and \"{clip}\" leaves it {number(room[1], 0)} "
            f"of the {number(rules.max_shoulder, 0)} degrees up it turns the shoulder by"
            if room[1] < rules.max_shoulder else "")


def _eye_finding(body: Body, what: str, clip: str, at: float, how: str, gap: float, section: str) -> Dict:
    rules = body.rules
    gap = round4(gap)
    held = ":" in what
    thing = "the held " + what.split(":", 1)[-1] if held else what
    change = ("stop the grip 6.5 voxels from the lips, the bottle tipped up and back at the mouth, so its neck "
              "and not its foot meets them" if clip == "drink"
              else f"keep {thing} further from the eye, in front of the face")
    return finding("warning", "in-the-eye", None if held else what, clip, at,
                   f"{how}, {thing} comes {number(gap, 1)} voxels from the first-person eye, at the camera "
                   f"(its near plane {number(rules.view_near, 1)} out): the view is filled by it, seen from inside "
                   "or from its very surface",
                   f"what first person draws, and what it holds, at least {number(rules.eye_reach, 1)} voxels from "
                   "the eye", change, section, rules)


def bed_rule(body: Body, findings: List[Dict]) -> Optional[Dict]:
    """The body lying in a bed (rules 5.5): `lie` whole, at every tick of it, against the bed's
    numbers: its lowest point off the pillow on the mattress or in the bedding (the head is the
    pillow's), and nothing past the boards or the sides; what hangs lying down too (rules 3.3) and the
    seats, which hold nothing in bed, left out."""
    rules = body.rules
    b = rules.bed
    animation = body.model.clips.get(b["clip"])
    if animation is None:
        return None
    # What hangs lying down too is hung by the game onto the bed and no further (rules 3.3), not
    # where the clip leaves it: it and what hangs under it are left out.
    children, _, known = body._index()
    hung = body._subtrees(children, known, [part for part, always, _ in body.extensions()[3] if always])
    corners: Dict[str, List[Tuple[float, float, float]]] = {}
    for name, rp in body.model.project.parts.items():
        if name in hung or name.startswith(rules.seat_prefix):
            continue
        try:
            mesh = body.model.build_mesh(name)
        except KeyError:
            continue
        pos = mesh.positions
        corners[name] = sorted({(pos[i], pos[i + 1], pos[i + 2]) for i in range(0, len(pos) - 2, 3)})
    floating = deepest = None
    ends = {}  # (axis, side) -> (value, part, time): the furthest any corner goes that way

    def further(axis: int, side: int, value: float, part: str, at: float) -> None:
        got = ends.get((axis, side))
        if got is None or side * value > side * got[0]:
            ends[(axis, side)] = (value, part, at)
    ticks = max(1, int(round(animation.duration * rules.hz)))
    for k in range(ticks + 1):
        at = min(animation.duration, k / rules.hz)
        pose = body.sample(b["clip"], at) or {}
        low = None
        for placed in body.model.placements(pose):
            if not placed.visible or placed.name not in corners:
                continue
            for c in corners[placed.name]:
                x, y, z = _placed(placed, c)
                on_the_pillow = -b["pillowSide"] <= x <= b["pillowSide"] and b["pillowFoot"] <= z <= b["pillowHead"]
                if not on_the_pillow and (low is None or y < low[0]):
                    low = (y, placed.name)
                further(0, -1, x, placed.name, at)
                further(0, 1, x, placed.name, at)
                further(2, -1, z, placed.name, at)
                further(2, 1, z, placed.name, at)
        if low is None:
            continue
        if floating is None or low[0] > floating[0]:
            floating = (low[0], low[1], at)
        if deepest is None or low[0] < deepest[0]:
            deepest = (low[0], low[1], at)
    if floating is None:
        return None
    # The numbers as the measures keep them, so the lines read alike wherever they are printed.
    floating, deepest = (round4(floating[0]),) + floating[1:], (round4(deepest[0]),) + deepest[1:]
    ends = {k: (round4(v[0]),) + v[1:] for k, v in ends.items()}
    eps = rules.bed_slack

    def bad(part, at, measured, expected, change):
        findings.append(finding("warning", "bed", part, b["clip"], at, measured, expected, change, "5.5", rules))
    if floating[0] > b["top"] + eps:
        bad(floating[1], floating[2],
            f"lying in a bed, the lowest point off the pillow ({floating[1]}) is at y {number(floating[0], 1)}, "
            f"{number(floating[0] - b['top'], 1)} over the mattress (its top at y {number(b['top'], 0)}): "
            "the body lies in the air",
            f"the lowest point between y {number(b['top'], 0)} and {number(b['into'], 0)}",
            f"lower the body in \"{b['clip']}\" by {number(floating[0] - b['top'], 1)} or more")
    if deepest[0] < b["under"] - eps:
        bad(deepest[1], deepest[2],
            f"lying in a bed, the lowest point off the pillow ({deepest[1]}) is at y {number(deepest[0], 1)}, under the "
            f"mattress (its underside at y {number(b['under'], 0)})",
            f"the lowest point between y {number(b['top'], 0)} and {number(b['into'], 0)}",
            f"raise the body in \"{b['clip']}\" by {number(b['into'] - deepest[0], 1)}")
    head, foot = ends[(2, 1)], ends[(2, -1)]
    if head[0] > b["head"] + eps:
        bad(head[1], head[2], f"lying in a bed, {head[1]} reaches z {number(head[0], 1, sign=True)}, past the "
            f"headboard (its far face at z {number(b['head'], 0, sign=True)})",
            f"the whole body between z {number(b['head'], 0, sign=True)} and {number(b['foot'], 0)}",
            f"move the body in \"{b['clip']}\" toward the feet, or bend it")
    if foot[0] < b["foot"] - eps:
        bad(foot[1], foot[2], f"lying in a bed, {foot[1]} reaches z {number(foot[0], 1)}, past the "
            f"footboard (its far face at z {number(b['foot'], 0)})",
            f"the whole body between z {number(b['head'], 0, sign=True)} and {number(b['foot'], 0)}",
            f"move the body in \"{b['clip']}\" toward the head, or bend it")
    for end, side in ((ends[(0, -1)], -1), (ends[(0, 1)], 1)):
        if side * end[0] > b["side"] + eps:
            bad(end[1], end[2], f"lying in a bed, {end[1]} reaches x {number(end[0], 1, sign=True)}, past the bed's "
                f"side (x {number(-b['side'], 0)} to {number(b['side'], 0)})",
                f"the whole body between x {number(-b['side'], 0)} and {number(b['side'], 0)}",
                f"bring it in, in \"{b['clip']}\"")
    return {"lowest": round4(deepest[0]), "highestLowest": round4(floating[0]),
            "x": [round4(ends[(0, -1)][0]), round4(ends[(0, 1)][0])], "z": [round4(foot[0]), round4(head[0])]}


def hidden_seats(body: Body, findings: List[Dict]) -> List[str]:
    """A seat hidden at rest that no clip shows: what it holds is drawn on no screen (rules 3)."""
    rules = body.rules
    out: List[str] = []
    for name, _ in body.parts:
        if not name.startswith(rules.seat_prefix) or body.model.rest_visible(name):
            continue
        shown = any(key.visible is True for clip in body.model.clips.values() if name in clip.parts
                    for key in clip.parts[name].keys.values())
        if shown:
            continue
        out.append(name)
        item = name[len(rules.seat_prefix):]
        findings.append(finding(
            "warning", "hidden-seat", name, None, None,
            f"the seat is hidden at rest (\"visible\": false) and no clip shows it, so the {item} on it is drawn on "
            "no screen, the wearer's own included",
            "a seat shown, with one empty cell (\"size\": [1, 1, 1], \"voxels\": [[\".\"]])",
            f"take \"visible\": false off {name}", "3", rules))
    return out


def sidestep_note(body: Body, notes: List[str]) -> Optional[Dict]:
    """How far the thighs open walking sideways (rules 5), against the standard skin's: a note where
    they open far less."""
    rules = body.rules
    s = rules.sidestep
    animation = body.model.clips.get(s["clip"])
    names = [n for n, _ in body.parts]
    right, left = s["thighs"]
    if animation is None or right not in names or left not in names:
        return None
    widest = {right: 0.0, left: 0.0}
    lift = 0.0
    for i in range(rules.room_samples + 1):
        pose = body.sample(s["clip"], animation.duration * i / rules.room_samples) or {}
        world = body.model.world_transforms(pose)
        for name, out in ((right, 1.0), (left, -1.0)):
            m = _turn(world[name].quat)
            dx, dy, dz = -m[1], -m[4], -m[7]
            widest[name] = max(widest[name], degrees(math.atan2(out * dx, -dy)))
            lift = max(lift, degrees(math.atan2(-dz, -dy)))
    widest = {k: round4(v) for k, v in widest.items()}
    lift = round4(lift)
    measured = {"right": widest[right], "left": widest[left], "lift": lift}
    if min(widest.values()) < s["noteBelow"]:
        notes.append(f"walking sideways (rules 5): over \"{s['clip']}\" {right} opens at most "
                     f"{number(widest[right], 0)} degrees out to the side and {left} {number(widest[left], 0)}, the "
                     f"knee lifted at most {number(lift, 0)} forward; the standard skin's open "
                     f"{number(s['standardOpen'], 0)} each way, the knee lifted {number(s['standardLift'], 0)}, "
                     "so walking sideways this skin's legs barely part")
    return measured


# --- joints, speed and the throw (rules 5.6) --------------------------------------------------


def _qmul(a, b) -> Tuple[float, float, float, float]:
    """Two turns as quaternions (x, y, z, w), `b` first."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def _qconj(a) -> Tuple[float, float, float, float]:
    return (-a[0], -a[1], -a[2], a[3])


def _q(frame) -> Tuple[float, float, float, float]:
    q = frame.quat
    return (q.x, q.y, q.z, q.w)


def _qturn(q) -> Tuple[float, ...]:
    x, y, z, w = q
    return (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
            2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
            2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y))


def _unit(v) -> Optional[Tuple[float, float, float]]:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return None if n < 1e-9 else (v[0] / n, v[1] / n, v[2] / n)


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b) -> Tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _length_of(body: Body, part: str) -> Optional[Tuple[float, float, float]]:
    """Which way a part runs from its pivot, in its own turned space: to the middle of its cells
    furthest from the pivot (those at four fifths of the furthest's distance or more), each cell
    scaled as the part is drawn; None for a part with no cells there."""
    rp = body.model.project.parts.get(part)
    placed = body.placement({}, part)
    if rp is None or placed is None:
        return None
    pv, sc = placed.pivot, placed.scale
    ds = [((c.x - pv.x) * sc.x, (c.y - pv.y) * sc.y, (c.z - pv.z) * sc.z) for c in _cells(rp.part)]
    if not ds:
        return None
    far = max(math.sqrt(_dot(d, d)) for d in ds)
    ends = [d for d in ds if math.sqrt(_dot(d, d)) >= 0.8 * far]
    return _unit((sum(d[0] for d in ends), sum(d[1] for d in ends), sum(d[2] for d in ends)))


def _bend(rest, world, parent: str, part: str, along) -> Tuple[float, Optional[float]]:
    """How far `part` turns off `along` (its parent's length, in the parent's space) against where it
    hangs at rest, in degrees, and which way, in degrees round `along` from the parent's front (its
    -z), or None where the parent runs along its front."""
    at_rest = _qmul(_qconj(_q(rest[parent])), _q(rest[part]))
    now = _qmul(_qconj(_q(world[parent])), _q(world[part]))
    a = _apply(_qturn(_qmul(now, _qconj(at_rest))), along)
    bend = degrees(math.acos(max(-1.0, min(1.0, _dot(a, along)))))
    front = (0.0, 0.0, -1.0)
    f = _unit(tuple(front[i] - _dot(front, along) * along[i] for i in range(3)))
    if f is None or math.sqrt(1 - min(1.0, _dot(front, along) ** 2)) < 0.5:
        return bend, None
    s = _cross(along, f)
    perp = tuple(a[i] - _dot(a, along) * along[i] for i in range(3))
    return bend, degrees(math.atan2(_dot(perp, s), _dot(perp, f)))


def _off(way: float, toward: float) -> float:
    """How many degrees `way` is from `toward`, round the circle."""
    return abs(((way - toward) % 360.0 + 540.0) % 360.0 - 180.0)


def _joint_clips(body: Body) -> List[Tuple[str, str]]:
    """Every clip the game plays that the skin has, with its layer, but the look and the face."""
    return [(name, c["layer"]) for name, c in body.rules.clips.items()
            if c["layer"] not in ("look", "face") and body.has(name)]


def _joint_pose(body: Body, clip: str, layer: str, at: float) -> Dict[str, Pose]:
    if layer in ("base", "crouch"):
        return body.sample(clip, at) or {}
    return body.pose_of(body.playable("idle" + HOLD_SUFFIX), 0.0, clip, at, 0.0, hands=(layer == "hands"))


def joint_rule(body: Body, findings: List[Dict]) -> List[Dict]:
    """Elbows, knees and wrists (rules 5.6): each forearm-, shin- and hand- part against the part it
    hangs on, at every tick of every clip but the look and the face (a hands clip or a one-shot
    over the carry): an elbow or a knee bent the way the standard skin's never bend, a hand turned
    further off its forearm's line than a hand goes. A warning per part and clip, at its deepest."""
    rules = body.rules
    j = rules.joints
    parents = dict(body.parts)
    joints = []
    for joint in j["joints"]:
        for side in ("r", "l"):
            part = joint["part"] + side
            parent = parents.get(part)
            if part not in parents or parent is None:
                continue
            along = _length_of(body, parent)
            if along is not None:
                joints.append((joint, part, parent, along))
    if not joints:
        return []
    rest = body.model.world_transforms({})
    deepest = {part: 0.0 for _, part, _, _ in joints}
    widest = {part: 0.0 for _, part, _, _ in joints}
    for clip, layer in _joint_clips(body):
        animation = body.model.clips[clip]
        ticks = max(1, int(round(animation.duration * rules.hz)))
        worst: Dict[str, Tuple[float, float, float]] = {}
        for k in range(ticks + 1):
            at = min(animation.duration, k / rules.hz)
            world = body.model.world_transforms(_joint_pose(body, clip, layer, at))
            for joint, part, parent, along in joints:
                if part not in world or parent not in world:
                    continue
                bend, way = _bend(rest, world, parent, part, along)
                bend = round4(bend)
                deepest[part] = max(deepest[part], bend)
                if joint["way"] is None:
                    bad = bend > joint["widest"] + j["margin"]
                    off = 0.0
                else:
                    off = 0.0 if way is None else round4(_off(way, joint["way"]))
                    if bend >= j["minBend"]:
                        widest[part] = max(widest[part], off)
                    bad = way is not None and bend >= j["minBend"] and off > joint["widest"] + j["margin"]
                if bad and (part not in worst or bend > worst[part][0]):
                    worst[part] = (bend, off, at)
        for joint, part, parent, _ in joints:
            if part not in worst:
                continue
            bend, off, at = worst[part]
            bar = number(joint["widest"] + j["margin"], 0)
            if joint["way"] is None:
                findings.append(finding(
                    "warning", "joint-range", part, clip, at,
                    f"{part} turns {number(bend, 0)} degrees off the line of {parent}, the {joint['name']} bent further "
                    "than one bends",
                    f"a {joint['name']} within {bar} degrees of the line of {parent}",
                    f"bend {part} less against {parent} in \"{clip}\"", "5.6", rules))
                continue
            toward = joint["toward"]
            words = "the wrong way" if off >= 135 else "partly the wrong way" if off > 90 else "to the side"
            findings.append(finding(
                "warning", "joint-range", part, clip, at,
                f"{part} is bent {number(bend, 0)} degrees at the {joint['name']}, {number(off, 0)} degrees off the way "
                f"the standard skin's {joint['name']}s bend ({toward}): {words}",
                f"a {joint['name']} bent {number(j['minBend'], 0)} degrees or more bends within {bar} degrees of {toward}",
                f"bend {part} {toward} against {parent} in \"{clip}\"; to point the {joint['name']} out, as a hand on "
                f"the hip does, turn {parent} about its own length", "5.6", rules))
    return [{"part": part, "deepest": round4(deepest[part]), "widest": round4(widest[part])}
            for _, part, _, _ in joints]


def speed_rule(body: Body, findings: List[Dict]) -> List[Dict]:
    """How suddenly a part's turn speeds up or slows (rules 5.6): over every base clip, a loop, at the
    profile's frames a second, the turn of each part against the part it hangs on from one frame to
    the next, and how much that turn's speed changes from one frame to the next, across the loop's
    end too; a warning per clip where a part's change is past the bar, the standard skin's largest
    in that clip times the profile's times, and never under its floor."""
    rules = body.rules
    s = rules.speed
    parents = dict(body.parts)
    children, _, known = body._index()
    hung = body._subtrees(children, known, [part for part, _, _ in body.extensions()[3]])
    out = []
    for clip in s["clips"]:
        animation = body.model.clips.get(clip)
        if animation is None:
            continue
        n = max(1, int(round(animation.duration * s["framesPerSecond"])))
        dt = animation.duration / n
        turns: Dict[str, List[Tuple[float, float, float, float]]] = {}
        for i in range(n):
            world = body.model.world_transforms(body.sample(clip, animation.duration * i / n) or {})
            for part, parent in body.parts:
                if part in hung or part not in world:
                    continue
                q = _q(world[part])
                if parent is not None and parent in world:
                    q = _qmul(_qconj(_q(world[parent])), q)
                turns.setdefault(part, []).append(q)
        worst = None
        over = []
        bar = max(s["times"] * s["standard"].get(clip, 0.0), s["floor"])
        for part, _ in body.parts:
            qs = turns.get(part)
            if not qs or len(qs) < n:
                continue
            spin = []
            for i in range(n):
                d = _qmul(qs[(i + 1) % n], _qconj(qs[i]))
                if d[3] < 0:
                    d = (-d[0], -d[1], -d[2], -d[3])
                v = math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2])
                angle = degrees(2 * math.atan2(v, d[3])) / dt
                spin.append((0.0, 0.0, 0.0) if v < 1e-12 else (d[0] / v * angle, d[1] / v * angle, d[2] / v * angle))
            best = None
            for i in range(n):
                a, b = spin[i], spin[(i + 1) % n]
                jump = round4(math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2))
                if best is None or jump > best[0]:
                    best = (jump, i + 1, math.sqrt(_dot(a, a)), math.sqrt(_dot(b, b)))
            if best is None:
                continue
            if best[0] > bar:
                over.append(part)
            if worst is None or best[0] > worst[1]:
                worst = (part, best[0], best[1], best[2], best[3])
        if worst is None:
            continue
        part, jump, at, before, after = worst
        time = animation.duration * at / n
        out.append({"clip": clip, "part": part, "time": round4(time), "jump": round4(jump)})
        if not over:
            continue
        others = [p for p in over if p != part]
        seam = at == n
        where = ", across the loop's end" if seam else ""
        also = "; also " + ", ".join(others) if others else ""
        findings.append(finding(
            "warning", "speed-jump", part, clip, time,
            f"{part} turns {number(before, 0)} degrees a second, then {number(after, 0)} a frame later "
            f"({number(s['framesPerSecond'], 0)} frames a second){where}: its speed changes by {number(jump, 0)} from "
            f"one frame to the next, a sudden start, stop or snap{also}",
            f"a change of at most {number(bar, 0)} degrees a second from one frame to the next (the standard skin's "
            f"largest in this clip times {number(s['times'], 0)}, and {number(s['floor'], 0)} at the least)",
            (f"make the last key of {part} in \"{clip}\" its first, and ease the keys into and out of it" if seam
             else f"ease the keys of {part} in \"{clip}\" (in and out), or spread its turn over more time"),
            "5.6", rules))
    return out


def throw_rule(body: Body, findings: List[Dict]) -> Optional[Dict]:
    """The throw (rules 5.6), over the carry: how far the hand comes down in the moment after the
    spear leaves (at the loose), against the standard skin's, which goes on up and over; and which
    way the part the throwing arm hangs on is turned at the loose, where the standard skin's turns the
    throwing shoulder back."""
    rules = body.rules
    t = rules.throw
    animation = body.model.clips.get(t["clip"])
    if animation is None:
        return None
    base = body.playable("idle" + HOLD_SUFFIX)
    loose = rules.full_draw
    after = min(animation.duration, loose + t["after"])

    def pose(at: float) -> Dict[str, Pose]:
        return body.pose_of(base, 0.0, t["clip"], at, 0.0, hands=True)
    first = body.model.published_socket_frame(rules.hand, pose(loose))
    then = body.model.published_socket_frame(rules.hand, pose(after))
    drop = None if first is None or then is None else round4(first.pos[1] - then.pos[1])
    parents = dict(body.parts)
    shoulder = parents.get(t["arm"])
    turned = None
    if shoulder is not None:
        world = body.model.world_transforms(pose(loose))
        if shoulder in world:
            m = _qturn(_q(world[shoulder]))
            turned = round4(degrees(math.atan2(m[2], m[8])))
    if drop is not None and drop > t["standardDrop"] + t["dropMargin"]:
        findings.append(finding(
            "warning", "throw-drop", rules.hand, t["clip"], after,
            f"{number(t['after'], 2)} s after the spear leaves (at {number(loose, 2)} s), the hand has come down "
            f"{number(drop, 1)} voxels from where it let go: the arm drops as the spear leaves, and it does not "
            "read as a throw",
            f"at most {number(t['standardDrop'] + t['dropMargin'], 1)} (the standard skin's {number(t['standardDrop'], 1)}, "
            "its hand going on up and over, forward over the shoulder at the height of the head, before it comes down)",
            f"in \"{t['clip']}\", after {number(loose, 2)} s take the arm on back a little, then forward over the "
            "shoulder with the elbow opening, the hand at the height of the head, and only then down past the carry; "
            "ease it in, then out", "5.6", rules))
    if turned is not None and turned * (1 if t["standardShoulder"] > 0 else -1) < -t["shoulderWrongBy"]:
        findings.append(finding(
            "warning", "throw-shoulder", shoulder, t["clip"], loose,
            f"wound up, {shoulder} is turned {number(abs(turned), 0)} degrees to the "
            f"{'left' if turned > 0 else 'right'}: the throwing shoulder comes forward as the arm goes back",
            f"turned toward the throwing side, the throwing shoulder back (the standard skin's "
            f"{number(abs(t['standardShoulder']), 0)} to the {'left' if t['standardShoulder'] > 0 else 'right'})",
            f"in \"{t['clip']}\", turn {shoulder} the other way as the arm winds up, and back as it throws",
            "5.6", rules))
    return {"drop": drop, "shoulder": turned}


# --- the rules, one each -------------------------------------------------------------------

def finding(severity: str, rule: str, part: Optional[str], clip: Optional[str], time: Optional[float],
            measured: str, expected: str, change: str, section: str, rules: Rules) -> Dict:
    line = " | ".join([
        f"{severity}: {rule}",
        "part: " + (part or "-"),
        "clip: " + (clip or "-"),
        "time: " + (number(time, 2) + " s" if time is not None else "-"),
        "measured: " + measured,
        "expected: " + expected,
        "change: " + change + f" ({rules.rules_doc} {section})",
    ])
    return {"severity": severity, "rule": rule, "part": part, "clip": clip,
            "time": round4(time) if time is not None else None, "measured": measured,
            "expected": expected, "change": change, "section": section, "line": line}


def clips_rule(body: Body, hand: bool, into: List[Dict]) -> None:
    """A clip the game plays missing is a warning, every one alike."""
    for name, clip in body.rules.clips_for(hand):
        if body.has(name):
            continue
        into.append(finding("warning", "missing-clip", None, name, None,
                            "missing: " + clip["without"],
                            f"a clip named \"{name}\", {LAYER_WORDS[clip['layer']]}",
                            f"add the clip \"{name}\"", "5", body.rules))


def lengths_rule(body: Body, into: List[Dict]) -> None:
    hz = body.rules.hz
    for name, ticks in body.rules.world_lengths():
        clip = body.model.clips.get(name)
        if clip is None:
            continue
        want = ticks / hz
        if int(round(clip.duration * hz)) == ticks:
            continue
        into.append(finding(
            "warning", "clip-length", None, name, None,
            f"{number(clip.duration, 2)} s, so the clip "
            + ("ends before" if clip.duration < want else "is cut before the end of") + " what the world holds the body in",
            f"{number(want, 2)} s ({ticks} ticks)",
            f"make \"{name}\" {number(want, 2)} s long", "5", body.rules))
    for name, want in body.rules.clock_lengths():
        clip = body.model.clips.get(name)
        if clip is None or round(clip.duration, 3) == round(want, 3):
            continue
        into.append(finding(
            "warning", "clip-length", None, name, None,
            f"{number(clip.duration, 2)} s, so the clip "
            + ("is over before" if clip.duration < want else "is never played to its end, even")
            + " with the mouth open all the way",
            f"{number(want, 2)} s (its clock is how far open the mouth is)",
            f"make \"{name}\" {number(want, 2)} s long", "5", body.rules))


def face_middle(body: Body, part: str) -> Optional[Vec3]:
    try:
        mesh = body.model.build_mesh(part)
    except KeyError:
        return None
    pos = mesh.positions
    if len(pos) < 3:
        return None
    xs, ys, zs = pos[0::3], pos[1::3], pos[2::3]
    return Vec3((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(zs))


def mouth_rule(body: Body, notes: List[str], bites: List[Dict]) -> None:
    rules = body.rules
    socket = rules.mouth_socket in body.sockets
    head = body.sockets[rules.mouth_socket].part if socket else body.head_of()
    face = Vec3(0.0, 0.0, 0.0)
    if not socket:
        middle = face_middle(body, head) if head is not None else None
        if middle is None:
            notes.append(f"the hand at the mouth is not checked: the body has no {rules.mouth_socket} socket, and no "
                         f"look clip and no part named {rules.head} with a shape to find its face on (rules 7)")
            return
        face = middle

    under = body.playable("idle" + HOLD_SUFFIX)
    for clip in rules.mouth_clips:
        animation = body.model.clips.get(clip)
        if animation is None:
            continue
        best, at = float("inf"), 0.0
        off = Vec3(0.0, 0.0, 0.0)
        ticks = max(1, int(round(animation.duration * rules.hz)))
        for k in range(ticks + 1):
            t = min(animation.duration, k / rules.hz)
            pose = body.pose_of(under, 0.0, clip, t)
            grip = body.model.published_socket_frame(rules.hand, pose)
            if grip is None:
                return
            placed = body.placement(pose, head)
            if placed is None:
                return
            if socket:
                frame = body.model.published_socket_frame(rules.mouth_socket, pose)
                if frame is None:
                    return
                m = frame.pos
            else:
                m = placed.to_world(face)
            g = _along(placed, Vec3(grip.pos[0] - m[0], grip.pos[1] - m[1], grip.pos[2] - m[2]))
            d = math.sqrt(g[0] ** 2 + g[1] ** 2 + g[2] ** 2)
            if d < best:
                best, at, off = d, t, g

        sideways = off[0]
        front = -off[2]
        below = -off[1]
        bites.append({"clip": clip, "part": head, "mouth": "socket" if socket else "face", "time": round4(at),
                      "sideways": round4(sideways), "front": round4(front), "below": round4(below),
                      "distance": round4(best)})
        aside = clip in rules.sideways_clips and abs(sideways) > rules.sideways_max
        if not aside and rules.front_min <= front <= rules.front_max:
            continue
        change = []
        if aside:
            change.append(f"{number(abs(sideways) - rules.sideways_max, 1)} or more toward the middle")
        if front < rules.front_min:
            change.append(f"{number(rules.front_min - front, 1)} or more forward, out of the head")
        elif front > rules.front_max:
            change.append(f"{number(front - rules.front_max, 1)} or more back toward the " + ("mouth" if socket else "face"))
        eat = clip in rules.sideways_clips
        measured = (
            f"at the bite (the grip nearest the mouth) the grip is {number(sideways, 1, sign=True)} to the "
            f"right of the {rules.mouth_socket} socket on {head}, {number(front, 1)} in front of it and "
            f"{number(below, 1)} below it"
            if socket else
            f"at the bite (the grip nearest the face) the grip is {number(sideways, 1, sign=True)} to the "
            f"right of the middle of {head}'s front face, {number(front, 1)} in front of it and "
            f"{number(below, 1)} below its middle")
        expected = ((f"within {number(rules.sideways_max, 0)} of the middle sideways, " if eat else "")
                    + f"{number(rules.front_min, 1)} to {number(rules.front_max, 0)} in front of the "
                    + ("mouth" if socket else "face")
                    + (", 3 to 4 below the mouth" if eat else ", a little below the mouth, the bottle tipped to it")
                    + (" (how far below is not judged)" if socket
                       else " (the mouth's height on the face is not known, so not judged)"))
        notes.append(f"the hand at the mouth (rules 7): \"{clip}\" at {number(at, 2)} s, {measured}; "
                     f"the check looks for it {expected}; to bring it there, bring the hand in \"{clip}\" "
                     + " and ".join(change))


# Where a turn in idle is seen, as the game's note says it (SkinCheck.IdleTurnInPlay).
IDLE_TURN_IN_PLAY = "the look is added to it, so in play the turn shows as it does in the preview"


def idle_rule(body: Body, notes: List[str]) -> Optional[Dict]:
    rules = body.rules
    idle = body.model.clips.get("idle")
    if idle is None:
        return None
    head = body.head_of()
    if head is None:
        return None
    ticks = max(1, int(round(idle.duration * rules.hz)))
    first = None
    widest, widest_at = 0.0, 0.0
    for k in range(ticks + 1):
        t = min(idle.duration, k / rules.hz)
        placed = body.placement(sample_animation(idle, t), head)
        if placed is None:
            return None
        q = placed.world.quat
        if first is None:
            first = q
        dot = min(1.0, abs(q.x * first.x + q.y * first.y + q.z * first.z + q.w * first.w))
        turned = 2 * degrees(math.acos(dot))
        if turned > widest:
            widest, widest_at = turned, t
    turn = {"part": head, "degrees": round4(widest), "time": round4(widest_at)}
    if widest <= rules.idle_max_turn:
        return turn
    notes.append(f"idle (rules 6): {head}, the part the body looks with, turns through {number(widest, 0)} degrees "
                 f"over \"idle\", widest at {number(widest_at, 2)} s; {IDLE_TURN_IN_PLAY}; "
                 f"to keep it still, take what turns {head} out of \"idle\"")
    return turn


def drawn_arrow(body: Body) -> Optional[Dict]:
    """Where the arrow on the string points at full draw, in the body's frame looking level: the
    bow on its seat, or else on the hand socket, the body in the carry with its draw laid over it
    (the game's SkinCheck.DrawnArrowOf). None for a skin that holds the bow floating."""
    rules = body.rules
    pose = body.pose_of(body.playable(rules.arrow_base), 0.0, rules.arrow_clip, rules.arrow_at, 0.0)
    if any(name == rules.arrow_seat for name, _ in body.parts):
        frame = body.model.world_transforms(pose).get(rules.arrow_seat)
        holder = rules.arrow_seat
    elif rules.arrow_socket in body.sockets:
        frame = body.model.published_socket_frame(rules.arrow_socket, pose)
        holder = rules.arrow_socket
    else:
        return None
    if frame is None:
        return None
    way = quat_rotate_vec3(frame.quat, rules.arrow_in_the_hold)
    length = math.sqrt(way[0] * way[0] + way[1] * way[1] + way[2] * way[2])
    right, up, forward = way[0] / length, way[1] / length, -way[2] / length
    return {"holder": holder, "time": rules.arrow_at, "right": right, "up": up, "forward": forward,
            "off": degrees(math.acos(max(-1.0, min(1.0, forward))))}


def arrow_toward(arrow: Mapping) -> str:
    if abs(arrow["right"]) >= abs(arrow["up"]):
        return "left" if arrow["right"] < 0 else "right"
    return "down" if arrow["up"] < 0 else "up"


def arrow_note(body: Body, arrow: Mapping) -> str:
    rules = body.rules
    toward = {"left": "to the left of", "right": "to the right of", "up": "above", "down": "below"}[arrow_toward(arrow)]
    clip, seat = rules.arrow_clip, rules.arrow_seat
    if arrow["holder"] == seat:
        turn = f"turn {seat} about the bow's up"
    else:
        turn = (f"give the body a {seat} seat at the grip and turn it about the bow's up, or turn the part "
                f"{arrow['holder']} is on")
    fix = f"forward, in \"{clip}\" {turn}" if body.has(clip) else f"forward, add \"{clip}\" and in it {turn}"
    return (f"the drawn arrow (rules 5): at full draw (\"{clip}\" at {number(arrow['time'], 2)} s, the bow on "
            f"{arrow['holder']}, looking level) the arrow on the string points {number(arrow['off'], 0)} degrees "
            f"{toward} where the body looks, where the standard skin's points where it looks; to bring it " + fix)


# --- the same plane (rules 5.4) --------------------------------------------------------------


def _planes_of(model: CuboidyModel, placed: Placement) -> Dict[Tuple[int, int, int], List[Tuple[float, ...]]]:
    """A part's faces at rest, by the plane each lies on: its axis, which way it faces, and where
    along the axis in ten-thousandths of a voxel; each face the box it covers on the other two axes,
    and its colour and opacity."""
    planes: Dict[Tuple[int, int, int], List[Tuple[float, ...]]] = {}
    try:
        mesh = model.build_mesh(placed.name)
    except KeyError:
        return planes
    p, n, rgb, alpha = mesh.positions, mesh.normals, mesh.colors, mesh.alphas
    for v in range(0, len(p) // 3 - 3, 4):
        way = placed.normal_to_world(Vec3(n[v * 3], n[v * 3 + 1], n[v * 3 + 2]))
        w = (way.x, way.y, way.z)
        axis = -1
        for k in range(3):
            if abs(w[k]) > 1 - 1e-6:
                axis = k
        if axis < 0:
            continue
        corners = []
        for c in range(4):
            at = placed.to_world(Vec3(p[(v + c) * 3], p[(v + c) * 3 + 1], p[(v + c) * 3 + 2]))
            corners.append((at.x, at.y, at.z))
        u, s = (axis + 1) % 3, (axis + 2) % 3
        along = (corners[0][axis] + corners[1][axis] + corners[2][axis] + corners[3][axis]) / 4
        key = (axis, 1 if w[axis] > 0 else -1, int(round(along * 10000)))
        planes.setdefault(key, []).append((min(c[u] for c in corners), max(c[u] for c in corners),
                                           min(c[s] for c in corners), max(c[s] for c in corners),
                                           rgb[v * 3], rgb[v * 3 + 1], rgb[v * 3 + 2], alpha[v]))
    return planes


def _overlap(a, b) -> bool:
    """Whether any face of one list covers some of any face of the other in another colour or
    opacity: where the two are one colour, it looks the same whichever shows."""
    eps = 1e-6
    for f in a:
        for g in b:
            if min(f[1], g[1]) - max(f[0], g[0]) > eps and min(f[3], g[3]) - max(f[2], g[2]) > eps                     and f[4:] != g[4:]:
                return True
    return False


def _key_times(clip) -> List[float]:
    """A clip's start, its end and every instant one of its parts is keyed, in order."""
    keyed = {0.0, float(clip.duration)}
    for track in clip.parts.values():
        for key in track.keys:
            try:
                t = float(key)
            except ValueError:
                continue
            if math.isfinite(t):
                keyed.add(t)
    return sorted(keyed)


def _shared(a, b):
    """The first plane, in order of axis, way and place, on which faces of the two overlap in
    different colours, or None."""
    for plane in sorted(a):
        if plane in b and _overlap(a[plane], b[plane]):
            return plane
    return None


def _keep_places(parent_of: Mapping[str, Optional[str]], moved: set, a: str, b: str) -> bool:
    """Whether no clip turns, moves or scales either part, or a part between it and the part both
    hang from."""
    above = []
    at = a
    while at is not None and at not in above:
        above.append(at)
        at = parent_of.get(at)
    common = None
    at = b
    while at is not None:
        if at in above:
            common = at
            break
        if at in moved:
            return False
        at = parent_of.get(at)
    at = a
    while at is not None and at != common:
        if at in moved:
            return False
        at = parent_of.get(at)
    return True


def same_planes(body: Body) -> List[Dict]:
    """Every pair of parts that keep their places to each other (no clip turns, moves or scales
    either, or a part between it and the part both hang from), can be drawn at once (both shown at
    rest, or at one instant of one clip, each clip alone), and lay faces of different colours (or
    opacities) on one plane, facing one way, where they overlap, read at rest."""
    model = body.model
    order = [name for name, _ in body.parts]
    parent_of: Dict[str, Optional[str]] = {}
    for name, parent in body.parts:
        parent_of.setdefault(name, parent)
    moved = set()
    for clip in model.clips.values():
        for part, track in clip.parts.items():
            if any(k.rot is not None or k.pos is not None or k.scale is not None for k in track.keys.values()):
                moved.add(part)
    rest = {placed.name: _planes_of(model, placed) for placed in model.placements(None)}
    pairs = []
    for i in range(len(order)):
        for j in range(i + 1, len(order)):
            a, b = rest.get(order[i]), rest.get(order[j])
            if a is None or b is None or not _keep_places(parent_of, moved, order[i], order[j]):
                continue
            plane = _shared(a, b)
            if plane is not None:
                pairs.append((order[i], order[j], plane))
    if not pairs:
        return []
    instants = [(None, None, {n for n in order if model.rest_visible(n)})]
    for name, clip in model.clips.items():
        for t in _key_times(clip):
            pose = sample_animation(clip, t, model.rest_visible)
            instants.append((name, t, {n for n in order if (pose[n].visible if n in pose else model.rest_visible(n))}))
    found = []
    for first, second, (axis, sign, at) in pairs:
        for clip, time, shown in instants:
            if first in shown and second in shown:
                found.append({"first": first, "second": second, "clip": clip, "time": time,
                              "axis": "xyz"[axis], "facing": "+" if sign > 0 else "-", "at": at / 10000.0})
                break
    return found


def same_plane_rule(body: Body, into: List[Dict]) -> None:
    rules = body.rules
    for pair in same_planes(body):
        into.append(finding(
            "warning", "same-plane", pair["first"], pair["clip"], pair["time"],
            f"{pair['first']} and {pair['second']} are drawn at once and lay faces facing {pair['facing']}{pair['axis']} "
            f"on the plane {pair['axis']} = {number(pair['at'], 2)} where they overlap, so which of them shows there is "
            "the order the screen draws them in",
            "no two parts drawn at once lay faces on one plane where they overlap",
            f"stand the one that should show a step of 1/{rules.plate_steps} of a voxel (about "
            f"{number(1 / rules.plate_steps / rules.voxels_per_block * 1000, 0)} mm) in front of the other, or hide one "
            "while the other shows", "5.4", rules))


def _key(name: str) -> str:
    return "ui.agents.skin_check." + name


def _distinct(values) -> List[str]:
    out: List[str] = []
    for v in values:
        if v not in out:
            out.append(v)
    return out


def phrases_of(findings: List[Dict], rules: Rules, held: Sequence[Mapping], eyes: Sequence[Mapping],
               bed: Optional[Mapping], seats: Sequence[str]) -> List[Dict]:
    """The card's lines, one per kind of warning, each named from what was measured: the things held
    that go out of view, the clips in which something comes into the eye, the ways the body lies
    wrong in a bed, how many seats are hidden."""
    def clip_keys(rule: str) -> List[str]:
        return [_key("clip." + f["clip"]) for f in findings if f["rule"] == rule]
    out = []
    for rule, name, severity in (("missing-clip", "missing_clips", "warning"), ("clip-length", "clip_length", "warning")):
        args = clip_keys(rule)
        if args:
            out.append({"severity": severity, "key": _key(name), "args": args})
    planes = sum(1 for f in findings if f["rule"] == "same-plane")
    if planes:
        out.append({"severity": "warning", "key": _key("same_plane"), "args": [number(planes, 0)]})
    items = {k["name"]: k["item"] for k in rules.held_kinds}

    def lost(sight: Mapping) -> bool:
        standard = rules.standard_held[sight["kind"]]
        return any(p in standard[s] and share < rules.seen_share
                   for s in ("standing", "walking") for p, share in zip(rules.look_pitches, sight[s]))
    things = _distinct(_key("held." + items[h["kind"]].split(":", 1)[-1]) for h in held if lost(h))
    if things:
        out.append({"severity": "warning", "key": _key("held_out_of_view"), "args": things})
    # A carry of the skin's own for one item (hold_<item>) is no clip the card names: it is the standing carry.
    clips = _distinct(_key("clip." + (e["clip"] if e["clip"] in rules.clips else "idle" + HOLD_SUFFIX)) for e in eyes)
    if clips:
        out.append({"severity": "warning", "key": _key("in_the_eye"), "args": clips})
    if bed is not None:
        b, slack = rules.bed, rules.bed_slack
        ways = []
        if bed["highestLowest"] > b["top"] + slack:
            ways.append(_key("bed.air"))
        if bed["lowest"] < b["under"] - slack:
            ways.append(_key("bed.under"))
        if (bed["z"][1] > b["head"] + slack or bed["z"][0] < b["foot"] - slack
                or bed["x"][1] > b["side"] + slack or -bed["x"][0] > b["side"] + slack):
            ways.append(_key("bed.out"))
        if ways:
            out.append({"severity": "warning", "key": _key("bed"), "args": ways})
    if seats:
        out.append({"severity": "warning", "key": _key("hidden_seat"), "args": [number(len(seats), 0)]})
    for rule, name in (("joint-range", "joint_range"), ("speed-jump", "speed_jump")):
        clips = _distinct(_key("clip." + f["clip"]) for f in findings if f["rule"] == rule)
        if clips:
            out.append({"severity": "warning", "key": _key(name), "args": clips})
    for rule, name in (("throw-drop", "throw_drop"), ("throw-shoulder", "throw_shoulder")):
        if any(f["rule"] == rule for f in findings):
            out.append({"severity": "warning", "key": _key(name), "args": []})
    return out


def sidestep_phrase(rules: Rules, spread: Optional[Mapping]) -> Optional[Dict]:
    """The sidestep's note on the card: how far the narrower thigh opens, in degrees."""
    if spread is None or min(spread["right"], spread["left"]) >= rules.sidestep["noteBelow"]:
        return None
    return {"severity": "note", "key": _key("sidestep"), "args": [number(min(spread["right"], spread["left"]), 0)]}



# --- limits (rules 2.1) -----------------------------------------------------------------------


def limits_of(model: CuboidyModel, rules: Rules) -> Dict:
    """The body's faces, parts, chain and reach (the game's SkinLimits.Of)."""
    depth, parents = _chains(model.manifest.parts)
    faces = sum(_faces_of(r) for r in model.project.parts.values())
    reach = _sampled_reach(model, rules)
    if reach is None:
        reach = _reach_bound(model, parents)
    return {"faces": faces, "parts": len(model.manifest.parts), "depth": depth, "reach": reach}


def limits_over(limits: Mapping, rules: Rules) -> List[Tuple[str, float, float]]:
    """The limits the body is past: (limit, count, most), in the game's order."""
    out = []
    for name, most in (("faces", rules.max_faces), ("parts", rules.max_parts),
                       ("depth", rules.max_depth), ("reach", rules.max_reach)):
        if limits[name] > most:
            out.append((name, limits[name], most))
    return out


def _faces_of(resolved) -> int:
    """The faces the mesher keeps of one part: every face of a filled cell but one against an
    opaque cell or a cell of its own colour."""
    part = resolved.part
    opaque = [e.color.a == 255 for e in resolved.palette]
    n = len(opaque)
    w, h, d = part.size.w, part.size.h, part.size.d
    if w <= 0 or h <= 0 or d <= 0:
        return 0
    cells = [AIR] * (w * h * d)
    for y in range(min(h, len(part.voxels))):
        layer = part.voxels[y]
        for z in range(min(d, len(layer))):
            row = layer[z]
            at = (y * d + z) * w
            for x in range(min(w, len(row))):
                cells[at + x] = row[x]

    def shows(neighbour: int, own: int) -> bool:
        if neighbour == AIR:
            return True
        if neighbour == own:
            return False
        return not (neighbour < 0 or neighbour >= n or opaque[neighbour])

    faces = 0
    for y in range(h):
        for z in range(d):
            at = (y * d + z) * w
            for x in range(w):
                cell = cells[at + x]
                if cell == AIR:
                    continue
                faces += shows(cells[at + x + 1] if x + 1 < w else AIR, cell)
                faces += shows(cells[at + x - 1] if x > 0 else AIR, cell)
                faces += shows(cells[at + d * w + x] if y + 1 < h else AIR, cell)
                faces += shows(cells[at - d * w + x] if y > 0 else AIR, cell)
                faces += shows(cells[at + w + x] if z + 1 < d else AIR, cell)
                faces += shows(cells[at - w + x] if z > 0 else AIR, cell)
    return faces


def _chains(parts) -> Tuple[int, Dict[str, Optional[str]]]:
    """The longest chain, and each part's parent as the rig hangs it (a parent that is absent, is
    the part itself or would close a loop makes the part a top one)."""
    declared: Dict[str, Optional[str]] = {}
    for p in parts:
        if p.name not in declared:
            declared[p.name] = p.parent
    parents: Dict[str, Optional[str]] = {}
    depths: Dict[str, int] = {}
    deepest = 0
    for name in declared:
        if name in depths:
            continue
        walk: List[str] = []
        on_walk = set()
        at: Optional[str] = name
        above = 0
        while at is not None:
            if at in depths:
                above = depths[at]
                break
            walk.append(at)
            on_walk.add(at)
            up = declared[at]
            if up is None or up not in declared or up in on_walk:
                parents[at] = None
                at = None
            else:
                parents[at] = up
                at = up
        for part in reversed(walk):
            above += 1
            depths[part] = above
            deepest = max(deepest, above)
    return deepest, parents


def _instants_of(clip, between: int) -> List[float]:
    keyed = {0.0, float(clip.duration)}
    for track in clip.parts.values():
        for key in track.keys:
            try:
                t = float(key)
            except ValueError:
                continue
            if math.isfinite(t):
                keyed.add(t)
    times: List[float] = []
    before = None
    for t in sorted(keyed):
        if before is not None:
            for k in range(1, between + 1):
                times.append(before + (t - before) * k / (between + 1))
        times.append(t)
        before = t
    return times


def _sample_work(model: CuboidyModel, rules: Rules) -> int:
    drawn = len(model.project.parts)
    work = drawn
    for clip in model.clips.values():
        keys = sum(len(track.keys) for track in clip.parts.values())
        work += len(_instants_of(clip, rules.between)) * (keys + drawn)
        if work > rules.sample_work:
            return work
    return work


def _furthest(model: CuboidyModel, placed) -> float:
    far = 0.0
    for placement in placed:
        size = model.project.parts[placement.name].part.size
        for corner in range(8):
            at = placement.to_world(Vec3(0 if corner & 1 == 0 else size.w, 0 if corner & 2 == 0 else size.h,
                                         0 if corner & 4 == 0 else size.d))
            far = max(far, math.sqrt(at[0] * at[0] + at[1] * at[1] + at[2] * at[2]))
    return far


def _sampled_reach(model: CuboidyModel, rules: Rules) -> Optional[float]:
    """The furthest any corner of any part is from the feet, at rest and in every clip at every
    instant it keys and the profile's `between` instants between each two (the game's
    SkinLimits.SampledReach); None for a skin past the parts limit or too large to sample."""
    if len(model.manifest.parts) > rules.max_parts or _sample_work(model, rules) > rules.sample_work:
        return None
    reach = _furthest(model, model.placements(None))
    for clip in model.clips.values():
        for t in _instants_of(clip, rules.between):
            reach = max(reach, _furthest(model, model.placements(sample_animation(clip, t))))
    return reach


def _ease_range(ease: Optional[str]) -> Tuple[float, float]:
    if ease is not None and ("back" in ease or "elastic" in ease):
        return -0.4, 1.4
    return 0.0, 1.0


def _reach_bound(model: CuboidyModel, parents: Mapping[str, Optional[str]]) -> float:
    """A reach no pose goes past, read off the keys alone (the game's SkinLimits.ReachBound)."""
    def length(v) -> float:
        return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])

    def lerp(a, b, u):
        v = 1 - u
        return (a[0] * v + b[0] * u, a[1] * v + b[1] * u, a[2] * v + b[2] * u)

    manifest = {}
    for p in model.manifest.parts:
        if p.name not in manifest:
            manifest[p.name] = p
    offset = {n: length(p.position or (0.0, 0.0, 0.0)) for n, p in manifest.items()}
    scale = {n: (1.0, 1.0, 1.0) for n in manifest}
    for clip in model.clips.values():
        for name, track in clip.parts.items():
            part = manifest.get(name)
            if part is None:
                continue
            position = part.position or (0.0, 0.0, 0.0)
            timed = []
            for key, frame in track.keys.items():
                try:
                    t = float(key)
                except ValueError:
                    continue
                if math.isfinite(t):
                    timed.append((t, frame))
            timed.sort(key=lambda e: e[0])
            keys = []
            pos, sc = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
            for t, frame in timed:
                pos = frame.pos if frame.pos is not None else pos
                sc = frame.scale if frame.scale is not None else sc
                ease = frame.ease
                keys.append((t, pos, sc, ease.pos if ease else None, ease.scale if ease else None))
            if not keys:
                continue
            far, most = offset[name], scale[name]
            for i, a in enumerate(keys):
                b = keys[i + 1] if i + 1 < len(keys) else (keys[0] if clip.loop and a[0] < clip.duration else a)
                for u in _ease_range(a[3]):
                    q = lerp(a[1], b[1], u)
                    far = max(far, length((position[0] + q[0], position[1] + q[1], position[2] + q[2])))
                for u in _ease_range(a[4]):
                    q = lerp(a[2], b[2], u)
                    most = (max(most[0], abs(q[0])), max(most[1], abs(q[1])), max(most[2], abs(q[2])))
            offset[name], scale[name] = far, most
    pivot: Dict[str, float] = {}
    for name in manifest:
        walk = []
        at = name
        while at is not None and at not in pivot:
            walk.append(at)
            at = parents[at]
        start = pivot[at] if at is not None else 0.0
        for part in reversed(walk):
            start += offset[part]
            pivot[part] = start
    reach = 0.0
    for name, resolved in model.project.parts.items():
        if name not in pivot:
            continue
        shape = resolved.part
        rest = manifest[name].scale or (1.0, 1.0, 1.0)
        anim = scale[name]
        sx, sy, sz = abs(rest[0]) * anim[0], abs(rest[1]) * anim[1], abs(rest[2]) * anim[2]
        px, py, pz = shape.pivot.pos
        dx = max(abs(0 - px), abs(shape.size.w - px)) * sx
        dy = max(abs(0 - py), abs(shape.size.h - py)) * sy
        dz = max(abs(0 - pz), abs(shape.size.d - pz)) * sz
        reach = max(reach, pivot[name] + math.sqrt(dx * dx + dy * dy + dz * dz))
    return reach


def limit_finding(limit: str, count: float, most: float, rules: Rules) -> Dict:
    """A limit the body is past, as the game's line says it (a fault: the body is not drawn)."""
    if limit == "faces":
        return finding("fault", "skin-limit", None, None, None, f"{number(count, 0)} faces shown",
                       f"at most {number(most, 0)}",
                       "show fewer faces: a face counts where a cell meets the air or a see-through cell of another "
                       "colour, so fill hollows, and use fewer, larger runs of cells (a checkerboard shows every face "
                       "of every cell)", "2.1", rules)
    if limit == "parts":
        return finding("fault", "skin-limit", None, None, None, f"{number(count, 0)} parts",
                       f"at most {number(most, 0)}",
                       "use fewer parts: make one part of parts that never move apart", "2.1", rules)
    if limit == "depth":
        return finding("fault", "skin-limit", None, None, None,
                       f"a chain of {number(count, 0)} parts each hung on the one before",
                       f"at most {number(most, 0)}", "hang fewer parts one under another", "2.1", rules)
    return finding("fault", "skin-limit", None, None, None,
                   f"a part reaches {number(count, 1)} voxels from the feet",
                   f"at most {number(most, 0)} ({number(most / rules.voxels_per_block, 0)} blocks), "
                   "at rest and at every instant of every clip",
                   "keep every part nearer the feet: smaller positions, pos keys and scales", "2.1", rules)


# --- the check -----------------------------------------------------------------------------

def check(model: CuboidyModel, rules: Rules, name: str, items: Optional[Mapping[str, CuboidyModel]] = None) -> Dict:
    """One skin's check as the game's `skin check --json` writes it; `items`, the held items' models
    by key (load_items), for what first person shows of them."""
    body = Body(model, rules)
    findings: List[Dict] = []
    notes: List[str] = []
    bites: List[Dict] = []
    limits = limits_of(model, rules)
    over = limits_over(limits, rules)
    limit_measures = {"faces": limits["faces"], "parts": limits["parts"], "depth": limits["depth"],
                      "reach": round4(limits["reach"])}
    if over:
        findings = [limit_finding(name, count, most, rules) for name, count, most in over]
        notes.append("past a limit (rules 2.1): every screen, the wearer's own included, draws the standard skin "
                     "in its place, so nothing else is checked")
        phrases = [{"severity": "fault", "key": "ui.agents.skin_check.over_" + name,
                    "args": [number(count / rules.voxels_per_block, 1) if name == "reach" else number(count, 0)]}
                   for name, count, _ in over]
        return {
            "format": "skin-check",
            "version": CHECK_VERSION,
            "skin": name,
            "faulty": True,
            "findings": findings,
            "phrases": phrases,
            "notes": notes,
            "measures": {
                "turnsArmWithLook": body.turns_arm_with_look(),
                "holders": body.holders(),
                "firstPerson": body.first_person_of(),
                "steps": [{"part": p, "at": round4(at)} for p, at in body.steps_of()],
                "sights": [],
                "bites": [],
                "idleTurn": None,
                "holderInView": None,
                "limits": limit_measures,
                "drawnArrow": None,
                "held": [],
                "inTheEye": [],
                "bed": None,
                "hiddenSeats": [],
                "sidestep": None,
                "joints": [],
                "speedJumps": [],
                "throw": None,
            },
        }
    # The hand as the game holds by it: a published socket whose part declares no such socket is no
    # socket at all, so what the body holds floats.
    resolved = model.socket_frames()
    hand = rules.hand in resolved
    clips_rule(body, hand, findings)
    lengths_rule(body, findings)
    same_plane_rule(body, findings)
    notes.extend("the game's own fields (rules 3.1): " + p for p in body.extensions()[2])
    notes.extend(hang_notes(body))
    for socket, published in body.sockets.items():
        if socket not in resolved:
            notes.append(f"the published socket {socket} names {published.socket} on {published.part}, which declares "
                         "no such socket: nothing hangs on it (rules 4)")
    held: List[Dict] = []
    eyes: List[Dict] = []
    if hand:
        mouth_rule(body, notes, bites)
        notes.extend(first_person_notes(body, carry_across_the_look(body)))
        held, eyes = held_rules(body, items or {}, findings, notes)
    else:
        notes.append(f"no {rules.hand}: what it holds floats in front of it, and the food at the mouth and what first "
                     "person shows of what is held are not checked (rules 4)")
    bed = bed_rule(body, findings)
    seats = hidden_seats(body, findings)
    idle = idle_rule(body, notes)
    sidestep = sidestep_note(body, notes)
    joints = joint_rule(body, findings)
    speeds = speed_rule(body, findings)
    thrown = throw_rule(body, findings) if hand else None
    arrow = drawn_arrow(body)
    arrow_off = arrow is not None and arrow["off"] > rules.arrow_max_off
    if arrow_off:
        notes.append(arrow_note(body, arrow))
    findings.sort(key=lambda f: 0 if f["severity"] == "fault" else 1)
    phrases = phrases_of(findings, rules, held, eyes, bed, seats)
    if arrow_off:
        phrases.append({"severity": "note", "key": "ui.agents.skin_check.drawn_arrow_" + arrow_toward(arrow),
                        "args": [number(arrow["off"], 0)]})
    narrow = sidestep_phrase(rules, sidestep)
    if narrow is not None:
        phrases.append(narrow)
    sights = carry_across_the_look(body)
    return {
        "format": "skin-check",
        "version": CHECK_VERSION,
        "skin": name,
        "faulty": any(f["severity"] == "fault" for f in findings),
        "findings": findings,
        "phrases": phrases,
        "notes": notes,
        "measures": {
            "turnsArmWithLook": body.turns_arm_with_look(),
            "holders": body.holders(),
            "firstPerson": body.first_person_of(),
            "steps": [{"part": p, "at": round4(at)} for p, at in body.steps_of()],
            "sights": [{"pitch": round4(s.pitch), "right": round4(s.right), "up": round4(s.up),
                        "front": round4(s.front), "distance": round4(s.distance), "inView": s.in_view,
                        "out": s.out()} for s in sights],
            "bites": bites,
            "idleTurn": idle,
            "holderInView": holder_in_view(body) if hand else None,
            "limits": limit_measures,
            "drawnArrow": None if arrow is None else {k: (round4(v) if isinstance(v, float) else v)
                                                      for k, v in arrow.items()},
            "held": held,
            "inTheEye": eyes,
            "bed": bed,
            "hiddenSeats": seats,
            "sidestep": sidestep,
            "joints": joints,
            "speedJumps": speeds,
            "throw": thrown,
        },
    }


def lines(report: Mapping, path: str, rules: Rules) -> List[str]:
    """The check as the game's `skin check` prints it: a head line, each finding, each note."""
    faults = sum(1 for f in report["findings"] if f["severity"] == "fault")
    out = [f"[skin] check {path}: {faults} fault(s), {len(report['findings']) - faults} warning(s) ({rules.rules_doc})"]
    out += [f["line"] for f in report["findings"]]
    out += ["note: " + n for n in report["notes"]]
    return out


# --- versions ------------------------------------------------------------------------------

def version_notes(model: CuboidyModel, profile: Mapping) -> List[str]:
    """What the kit says of its own age: the profile it was given against the one it was made with,
    and the Cuboidy version the body is written in against the one this kit reads."""
    out = []
    try:
        with io.open(KIT, encoding="utf-8") as f:
            kit = json.load(f)
    except (OSError, ValueError):
        kit = None
    if kit is not None:
        made = kit.get("profileVersion")
        given = profile.get("version")
        if isinstance(made, int) and isinstance(given, int) and made < given:
            out.append(f"kit: this kit was made for profile version {made} and was given version {given}; "
                       "its check may not know what the newer profile asks: get the kit again from the game "
                       "(Skins, the AI button) or from its repository (README.md)")
    written = model.manifest.version
    reads = kit.get("cuboidyVersion") if kit else None
    if written and reads and _older(reads, written):
        out.append(f"kit: the body is written as Cuboidy {written} and this kit reads {reads}: "
                   "get the kit again, or the check may misread what is newer")
    return out


def _older(a: str, b: str) -> bool:
    def parts(v):
        return [int(x) if x.isdigit() else 0 for x in v.split(".")]
    return parts(a) < parts(b)


# --- JSON as the game writes it --------------------------------------------------------------

def to_json(value, indent: int = 0) -> str:
    """Indented two spaces, numbers as .NET writes a double (no ".0" on a whole one)."""
    pad = "  " * (indent + 1)
    end = "  " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        items = [f"{pad}{json.dumps(k, ensure_ascii=False)}: {to_json(v, indent + 1)}" for k, v in value.items()]
        return "{\n" + ",\n".join(items) + "\n" + end + "}"
    if isinstance(value, list):
        if not value:
            return "[]"
        return "[\n" + ",\n".join(pad + to_json(v, indent + 1) for v in value) + "\n" + end + "]"
    if isinstance(value, bool) or value is None:
        return json.dumps(value)
    if isinstance(value, float):
        if value == int(value) and abs(value) < 1e15:
            return ("-0" if value == 0 and math.copysign(1, value) < 0 else str(int(value)))
        return repr(value)
    if isinstance(value, int):
        return str(value)
    return json.dumps(value, ensure_ascii=False)


def load_rules(path: str = PROFILE) -> Rules:
    with io.open(path, encoding="utf-8") as f:
        return Rules(json.load(f))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="check.py", description="Tropalm's skin check of one skin.")
    parser.add_argument("body", help="the body: one .json file (or a package folder)")
    parser.add_argument("--profile", default=PROFILE, help="the game's skin-profile.json")
    parser.add_argument("--json", action="store_true", help="write the check as one JSON document")
    parser.add_argument("--items", default=ITEMS, help="the held items' models (default: items/ beside the kit)")
    args = parser.parse_args(argv)
    rules = load_rules(args.profile)
    try:
        model = load_body(args.body)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        print(f"[skin] {args.body}: not read: {e}")
        return 1
    report = check(model, rules, name_of(args.body), load_items(args.items, list(rules.held_items)))
    if args.json:
        sys.stdout.write(to_json(report) + "\n")
    else:
        for line in version_notes(model, rules.profile) + lines(report, args.body, rules):
            print(line)
    return 1 if report["faulty"] else 0


if __name__ == "__main__":
    sys.exit(main())
