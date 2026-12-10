"""Tropalm's real play, with no game: a skin worn by a person, moved and framed as the game does it.

    python -I play.py <skin.json> [--out DIR] [--only SEGMENT,...] [--profile skin-profile.json]
    python -I play.py <skin.json> --dump <script>

Plays the skin through a fixed timeline of real play (the segments below: standing, walking every
way, running, turning, looking up and down, crouching, jumping, falling, stepping up, every one-shot
and hands clip the game lays on a person, a blow taken, the emotes, lying in a bed) and a sweep of
the first-person look from straight up to straight down with each kind of thing a person holds. It
moves the body as the game's view of a body moves it -- the base, hands and once layers and their
fades, the walk drawn from the walk and the sidestep by the way the body goes, its pace by its speed,
the crouch eased in and out, the look and the arm turned with it, what hangs settled after every
clip, the face -- and draws it from the game's four cameras: the first-person eye, the third-person
camera behind and in front of the eye (3.5 blocks along the look, nothing in the way), and one at
that distance on the body's right. Writes into DIR (default: `out/play` beside the body):

    NN-<segment>.png   a contact sheet per segment: a row per camera (first person, behind, in
                       front, the side), a column per moment, each tile labelled with the time into
                       the segment, the timeline's clock and the look's pitch
    sweep-standing.png the first-person look from straight up to straight down, a row for each
    sweep-walking.png  thing held, standing and walking forward
    play.txt           which clips each moment played
    measures.txt       the check's lines, and what the play measures: per segment the clips the game
                       asked for that the skin lacks, the highest point against a ceiling two blocks
                       up, the parts through each other, how near the first-person eye what is held
                       comes, how high the body lies in the bed; per sweep the share of what is held
                       first person shows at each pitch

Every page carries a code of four letters in its corner, new on every run and written nowhere
else: say it when you say you looked.

With --dump it reads a script in the game's own words (Tropalm.Headless `dump play`, whose lines it
takes: rate, phase, at, velocity, look, grounded, holding, crouch, lie, hands, once, struck, run)
and prints every frame as the game's dump prints it. The game's tests hold the two to each other
(scripts/test.py), so a change to how the game moves a body fails there until this file follows.

What it does not draw: the game's light (fog, block light, night), a wall pulling the third-person
camera in, knockback, collisions with the world, network timing, particles, the HUD and sound; the
forearms the game swaps in for a fist or an open palm round what is held; the arrow on the string.
Held items are read from items/ beside the kit (or --items: a folder of one-file items or package
folders).
What is held is drawn on the seat, the palm or the grip the game hangs it on, at the game's scale,
posed by the body's clips; a block as a plain cube; a skin with no hand holds it floating where the
game floats it, not turned.

Standard library only, Python 3.10 or later; works under `python -I`.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import random
import struct
import sys
import time as clock
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "vendor"))

import check  # noqa: E402
from cuboidy.animation import DEFAULT_POSE, Pose, _resolve_track, _sample_keys  # noqa: E402
from cuboidy.geometry.types import Vec3  # noqa: E402
from cuboidy.geometry.voxel_row import AIR  # noqa: E402
from cuboidy.mesh import build_mesh  # noqa: E402
from cuboidy.mesh_merge import merge_faces  # noqa: E402
from cuboidy.model import CuboidyModel  # noqa: E402
from cuboidy.render.font import draw_text, text_width  # noqa: E402
from cuboidy.render.framebuffer import Framebuffer  # noqa: E402
from cuboidy.render.png import encode_png  # noqa: E402
from cuboidy.rig_transform import (  # noqa: E402
    Frame,
    Quat,
    compose_part_rotation,
    quat_from_euler_zxy_deg,
    quat_multiply,
    quat_rotate_vec3,
)

PLAY = os.path.join(HERE, "play.json")
ITEMS = os.path.join(HERE, "items")

# --- numbers as the game keeps them ----------------------------------------------------------

_F32 = struct.Struct("<f")


def f32(x: float) -> float:
    """`x` as a 32-bit float holds it: the game keeps its clocks, weights and angles in them."""
    return _F32.unpack(_F32.pack(x))[0]


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def fexp(x: float) -> float:
    return f32(math.exp(f32(x)))


DEG2RAD = f32(0.017453292)


class Game:
    """The game's numbers the play reads: from the profile where it says them, and the rest as the
    game's code has them (each named by where it lives there). The parity in the game's tests runs
    the game and this side by side, so a number changed there fails until it is changed here."""

    def __init__(self, profile):
        vpb = profile["units"]["voxelsPerBlock"]
        self.voxels_per_block = vpb
        self.hz = profile["units"]["ticksPerSecond"]
        box = profile["box"]
        self.box_bottom = 0.0
        self.box_top = f32(box["height"] / vpb)
        self.crouched_height = f32(box["crouched"]["height"] / vpb)  # CrouchComponent.Height
        self.eye = f32(box["eye"] / vpb)
        cam = profile["cameras"]["first-person"]
        self.fov = cam["verticalFov"]
        self.aspect = 16.0 / 9.0 if abs(cam["aspect"] - 16.0 / 9.0) < 1e-4 else cam["aspect"]
        self.near = cam["near"] / vpb
        arm = profile["armTurn"]
        self.arm, self.forearm = arm["arm"], arm["forearm"]
        self.max_shoulder = f32(arm["maxShoulder"])
        self.max_forearm = f32(arm["maxForearm"])
        layers = {layer["layer"]: layer for layer in profile["layers"]}
        look = layers["look"]["clock"]
        self.look_min, self.look_max = look["pitchMin"], look["pitchMax"]
        self.blink_span = layers["face"]["blink"]["spanSeconds"]
        hang = profile["extensions"]["fields"]["hang"]
        self.upright_full = hang["upright"]["fullTo"]
        self.upright_none = hang["upright"]["noneFrom"]
        self.hang_margin = hang["clearMargin"]
        self.max_swing = hang["maxSwing"]
        held = profile["heldItem"]
        self.package_scale = held["packageScale"] * held["clearOfTheHand"]
        self.block_scale = held["blockScale"]
        self.float_at = held["float"]["at"]
        self.float_clear = held["float"]["clearOfTheFront"]
        self.seat_prefix = profile["seats"]["prefix"]

    # FigureAnimator
    FADE = f32(0.15)
    ACTION_FADE = f32(0.04)
    CROUCH_FADE = f32(0.12)
    # HandsClock.JumpSec
    JUMP = f32(0.04)
    # LocomotionClips
    STILL_BEFORE_IDLE = f32(0.25)
    STILL_BEFORE_SLEEP = f32(120.0)
    MOVED_SQ = f32(1e-4)
    SPEED_SMOOTHING = f32(0.2)
    MIN_PACE = f32(0.5)
    MAX_PACE = f32(f32(1.6) * f32(1.25))  # MovementComponent.SprintSpeedFactor * 1.25
    WAY_SMOOTHING = f32(0.15)
    EMOTES = ("wave", "clap", "cheer")  # EmoteMotions.All
    HIDES_HELD = ("clap", "cheer")
    JOYFUL = ("cheer", "clap")  # FigureFaceClips.Joyful
    # FigureRig
    LOOK_FOLLOW_RATE = f32(12.0)
    MAX_HEAD_PITCH = f32(48.0)
    STANCE_TURN = f32(60.0)
    MAX_STANCE_RAISE = f32(50.0)
    ROOM_SAMPLES = 32
    # FigureHang
    SAMPLE_EVERY = 2
    HALVINGS = 8
    # FigureFace
    BLINK_SEC = 0.15
    BLINK_MARGIN = 0.5
    # FirstPersonHeld (the shipped treatment of a block in the eye: Third)
    ARM_TURN_CHANGE = f32(0.15)
    HAND_IN_VIEW = (f32(4.0), f32(5.0))
    EYE_BLOCK_SHARE = 0.5
    EYE_BLOCK_RAISE = 1.0 / 16.0
    # DrawComponent, SkinCheck.FullDraw
    LOOSE_AFTER_TICKS = 10
    MIN_POWER = f32(0.3)
    MAX_POWER = f32(1.0)
    # CameraModule
    THIRD_PERSON = f32(3.5)
    EYE_DROP_RATE = f32(3.5)
    # The person (content/tropalm/entities.json, tropalm:agent; MovementComponent, CrouchComponent,
    # VerticalMotion): what the timeline moves the body by. Not read by the dump, only by the timeline.
    WALK_SPEED = f32(3.25)
    SPRINT_FACTOR = 1.6
    CROUCH_FACTOR = 0.3
    JUMP_SPEED = 8.0
    GRAVITY = 20.0
    # A body lying in a bed stands its origin on the head half's collision top, 14/16 over the cell's
    # floor (BedBlockInstance.RestingPoint), and faces the foot; the bed round it, in the body's own
    # voxels from that origin (tropalm:bed, docs/rules/custom_skins.md 5.5): the mattress, x -7..7, its
    # top at y -5, from the headboard's face at z +5 to the footboard's at z -21; the pillow, x -5..5,
    # z -1..4, its top at -3; the footboard's top at -4.
    BED_REST = 14.0 / 16.0
    BED_MATTRESS = ((-7.0, -14.0, -21.0), (7.0, -5.0, 5.0))
    BED_PILLOW = ((-5.0, -5.0, -1.0), (5.0, -3.0, 4.0))
    BED_FOOTBOARD = ((-7.0, -14.0, -23.0), (7.0, -4.0, -21.0))

    def full_draw(self) -> float:
        return self.LOOSE_AFTER_TICKS / float(self.hz)

    def loose_time_scale(self, power: float) -> float:
        p = clamp(f32(power), self.MIN_POWER, self.MAX_POWER)
        ticks = max(1, int(round_half_even(f32(p * self.LOOSE_AFTER_TICKS))))
        return f32(self.LOOSE_AFTER_TICKS / f32(ticks))


def round_half_even(x: float) -> float:
    return float(round(x))


# --- the clips the game asks for (LocomotionClips) ---------------------------------------------

HOLD = "_hold"
IDLE, WALK, FALL, SIDESTEP, SLEEP, LIE = "idle", "walk", "fall", "sidestep", "sleep", "lie"
DRAW, THROW, PLAY_CLIP, DRINK_HANDS = "draw", "throw", "play", "drink_hands"
CROUCH, LOOK, BLINK, TALK = "crouch", "look", "blink", "talk"
FACE_HURT, FACE_HAPPY = "face_hurt", "face_happy"
TORSO, HEAD = "torso", "head"
ARM_R, ARM_L, FOREARM_R, FOREARM_L = "arm-r", "arm-l", "forearm-r", "forearm-l"
HAND, PALM = "hand-r", "palm-r"


def unheld(clip: str) -> str:
    return clip[: -len(HOLD)] if clip.endswith(HOLD) else clip


def carry_clip(item: str) -> str:
    """The clip a body carries `item` by: hold_<name>, or empty for empty hands."""
    if not item:
        return ""
    name = item.split(":", 1)[1] if ":" in item else item
    return "hold_" + name if name else ""


def base_clip(game: Game, grounded: bool, still: float, idle: float, holding: bool) -> str:
    def held(c: str) -> str:
        return c + HOLD if holding else c
    if not grounded:
        return held(FALL)
    if still < game.STILL_BEFORE_IDLE:
        return held(WALK)
    if idle >= game.STILL_BEFORE_SLEEP:
        return SLEEP
    return held(IDLE)


def layers_for(game: Game, drawn: str, playing: bool, abed: bool, grounded: bool, still: float, idle: float,
               holding: bool, emote: str) -> Tuple[str, Optional[str]]:
    emoting, drawing = bool(emote), bool(drawn)
    if abed and not playing and not drawing and not emoting:
        return LIE, None
    base = base_clip(game, grounded, still, idle, holding)
    return base, (drawn if drawing else PLAY_CLIP if playing else emote if emoting else None)


def draws_held(game: Game, base: str, hands: Optional[str]) -> bool:
    return base != LIE and base != SLEEP and (hands or "") not in game.HIDES_HELD


class Ways(NamedTuple):
    forward: float
    backward: float
    right: float
    left: float

    @property
    def sideways(self) -> float:
        return f32(self.right + self.left)


AHEAD = Ways(1.0, 0.0, 0.0, 0.0)


def ways_of(own: Tuple[float, float], otherwise: Ways) -> Ways:
    length = f32(math.sqrt(f32(f32(own[0] * own[0]) + f32(own[1] * own[1]))))
    if not length > f32(1e-4):
        return otherwise
    ahead, right = f32(-own[1] / length), f32(own[0] / length)

    def share(along: float) -> float:
        return f32(along * along) if along > 0 else 0.0
    return Ways(share(ahead), share(-ahead), share(right), share(-right))


def ways_after(game: Game, ways: Ways, own, delta: float, setting_off: bool) -> Ways:
    target = ways_of(own, ways)
    if setting_off:
        return target
    k = f32(1.0 - fexp(f32(-delta / game.WAY_SMOOTHING))) if delta > 0 else 0.0
    return Ways(*(f32(w + f32(f32(t - w) * k)) for w, t in zip(ways, target)))


def stride_rate(ways: Ways, walk_sec: float, side_sec: float) -> float:
    if not walk_sec > 0 or not side_sec > 0:
        return 1.0
    return f32(f32(ways.forward + ways.backward) + f32(ways.sideways * f32(walk_sec / side_sec)))


def velocity_after(game: Game, velocity, travelled, delta: float):
    kept = fexp(f32(-delta / game.SPEED_SMOOTHING))
    weight = f32(f32(1.0 - kept) / delta) if delta > 0 else f32(1.0 / game.SPEED_SMOOTHING)
    return tuple(f32(f32(v * kept) + f32(t * weight)) for v, t in zip(velocity, travelled))


def pace_of(game: Game, clip: str, speed: float, walk_speed: float) -> float:
    if unheld(clip) != WALK or not walk_speed > 0:
        return 1.0
    return clamp(f32(speed / walk_speed), game.MIN_PACE, game.MAX_PACE)


def against(phase: float) -> float:
    t = 0.5 - phase
    return t - math.floor(t)


# --- the rig's rules (FigureRig) ----------------------------------------------------------------

class Carry(NamedTuple):
    arms: Optional[Tuple[str, ...]]
    turned_for_eye: bool
    torso: bool


NO_CARRY = Carry(None, False, False)


def carry_of(clip: str, from_inside: bool) -> Carry:
    u = unheld(clip)
    if u in (IDLE, WALK, SIDESTEP, FALL):
        return Carry((ARM_R,), from_inside, False)
    return Carry(None, False, u == DRAW)


class Room(NamedTuple):
    shoulder_down: float
    shoulder_up: float
    hand_down: float
    hand_up: float


def room_lerp(a: Room, b: Room, t: float) -> Room:
    return Room(*(f32(x + f32(f32(y - x) * t)) for x, y in zip(a, b)))


def stance_share(game: Game, torso_turn: float) -> float:
    return clamp(f32(abs(torso_turn) / game.STANCE_TURN), 0.0, 1.0)


def forearm_of(arm: str) -> Optional[str]:
    return FOREARM_R if arm == ARM_R else FOREARM_L if arm == ARM_L else None


def euler_zxy_deg(q: Quat) -> Vec3:
    """A unit quaternion back to ZXY Euler degrees (three.js 'ZXY'), as the game turns it back."""
    x, y, z, w = q
    m11, m12 = 1 - 2 * (y * y + z * z), 2 * (x * y - z * w)
    m21, m22 = 2 * (x * y + z * w), 1 - 2 * (x * x + z * z)
    m31, m32 = 2 * (x * z - y * w), 2 * (y * z + x * w)
    m33 = 1 - 2 * (x * x + y * y)
    ex = math.asin(clamp(m32, -1.0, 1.0))
    if abs(m32) < 0.9999999:
        ey, ez = math.atan2(-m31, m33), math.atan2(-m12, m22)
    else:
        ey, ez = 0.0, math.atan2(m21, m11)
    d = 180.0 / math.pi
    return Vec3(ex * d, ey * d, ez * d)


# --- the skin, sampled as the game samples it --------------------------------------------------

class Skin:
    """A body and what the game reads off it once: its clips sampled (a clip's keys resolved once),
    each part's rest visibility, what is upper body, whether the look turns the arm."""

    def __init__(self, model: CuboidyModel, rules: check.Rules):
        self.model = model
        self.body = check.Body(model, rules)
        self.clips = model.clips
        self.rest_vis: Dict[str, bool] = {}
        for mp in model.manifest.parts:
            self.rest_vis.setdefault(mp.name, mp.rest_visible)
        self._keys: Dict[Tuple[str, str], list] = {}
        self._keyed: Dict[Tuple[str, str], Tuple[bool, bool, bool, bool]] = {}
        parents = {}
        for mp in model.manifest.parts:
            parents[mp.name] = mp.parent
        self.upper = set()
        for mp in model.manifest.parts:
            at, steps = mp.name, 0
            while at is not None and steps <= len(parents):
                if at == TORSO:
                    self.upper.add(mp.name)
                    break
                at = parents.get(at)
                steps += 1
        self.rest_heights = [(mp.name, mp.position[1] if mp.position is not None else 0.0)
                             for mp in model.manifest.parts]
        self.look_turns_arm = self.body.turns_arm_with_look()

    def rest_visible(self, part: str) -> bool:
        return self.rest_vis.get(part, True)

    def rest(self, part: str) -> Pose:
        return DEFAULT_POSE._replace(visible=self.rest_visible(part))

    def has(self, clip: str) -> bool:
        return clip in self.clips

    def duration(self, clip: str) -> float:
        return self.clips[clip].duration

    def playable(self, wanted: str) -> str:
        clip = wanted
        while clip and clip not in self.clips:
            nxt = unheld(clip)
            if nxt == clip:
                break
            clip = nxt
        return clip

    def try_pose(self, clip: str, time: float) -> Optional[Dict[str, Pose]]:
        """The clip at `time` (no phase), or None for a clip the body does not have."""
        animation = self.clips.get(clip)
        if animation is None:
            return None
        out = {}
        for part, track in animation.parts.items():
            keys = self._keys.get((clip, part))
            if keys is None:
                keys = self._keys[(clip, part)] = _resolve_track(track, self.rest_visible(part))
            out[part] = _sample_keys(keys, time, animation.duration, animation.loop, self.rest_visible(part))
        return out

    def keyed_in(self, clip: str, part: str) -> Tuple[bool, bool, bool, bool]:
        """Which of rot, pos, scale and visible the clip's keys write for the part."""
        got = self._keyed.get((clip, part))
        if got is not None:
            return got
        animation = self.clips.get(clip)
        track = animation.parts.get(part) if animation is not None else None
        if track is None:
            got = (False, False, False, False)
        else:
            keys = list(track.keys.values())
            got = (any(k.rot is not None for k in keys), any(k.pos is not None for k in keys),
                   any(k.scale is not None for k in keys), any(k.visible is not None for k in keys))
        self._keyed[(clip, part)] = got
        return got

    def sideways(self, clip: str) -> Optional[str]:
        """The sideways step drawn into the walk `clip`, or None."""
        u = unheld(clip)
        if u != WALK or clip not in self.clips:
            return None
        side = self.playable(SIDESTEP if len(clip) == len(u) else SIDESTEP + HOLD)
        return side if side in self.clips else None

    def room_of(self, clip: str, arm: str, forearm: Optional[str]) -> Room:
        """How far a look may move the arm under the clip (FigureRig.ArmRoom.Of)."""
        instants = []
        animation = self.clips.get(clip) if clip else None
        if animation is not None:
            for i in range(Game.ROOM_SAMPLES + 1):
                poses = self.try_pose(clip, animation.duration * i / Game.ROOM_SAMPLES)
                a = poses.get(arm)
                f = poses.get(forearm) if forearm is not None else None
                instants.append((a.rot[0] if a is not None else 0.0, f.rot[0] if f is not None else 0.0))
        low_arm = high_arm = low_hand = high_hand = 0.0
        for i, (s, f) in enumerate(instants):
            h = s + f
            low_arm = s if i == 0 else min(low_arm, s)
            high_arm = s if i == 0 else max(high_arm, s)
            low_hand = h if i == 0 else min(low_hand, h)
            high_hand = h if i == 0 else max(high_hand, h)

        def room(d: float) -> float:
            return f32(max(0.0, d))
        return Room(room(low_arm), room(180.0 - high_arm), room(low_hand), room(180.0 - high_hand))


def pose_of(skin: Skin, poses: Optional[Dict[str, Pose]], part: str) -> Pose:
    if poses is not None:
        p = poses.get(part)
        if p is not None:
            return p
    return skin.rest(part)


def lerp3(a, b, t: float) -> Vec3:
    u = f32(1.0 - t)
    return Vec3(a[0] * u + b[0] * t, a[1] * u + b[1] * t, a[2] * u + b[2] * t)


def lerp_pose(a: Pose, b: Pose, t: float) -> Pose:
    return Pose(lerp3(a.rot, b.rot, t), lerp3(a.pos, b.pos, t), lerp3(a.scale, b.scale, t),
                b.visible if t > 0.5 else a.visible)


def lay(under: Pose, over: Pose, w: float, keyed) -> Pose:
    return Pose(lerp3(under.rot, over.rot, w) if keyed[0] else under.rot,
                lerp3(under.pos, over.pos, w) if keyed[1] else under.pos,
                lerp3(under.scale, over.scale, w) if keyed[2] else under.scale,
                over.visible if keyed[3] and w > 0.5 else under.visible)


# --- what hangs (FigureHang) ---------------------------------------------------------------------

def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _scale(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _length(a):
    return math.sqrt(_dot(a, a))


def _norm(a):
    n = _length(a)
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-9 else (0.0, -1.0, 0.0)


def _conj(q) -> Quat:
    return Quat(-q[0], -q[1], -q[2], q[3])


def _axis(a, radians: float) -> Quat:
    s = math.sin(radians / 2)
    return Quat(a[0] * s, a[1] * s, a[2] * s, math.cos(radians / 2))


def _largest(scale) -> float:
    return max(abs(scale[0]), abs(scale[1]), abs(scale[2]))


def _m3(q):
    x, y, z, w = q
    return (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
            2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
            2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y))


def _m3_rows(m, x, y, z):
    return (m[0] * x, m[1] * x, m[2] * x, m[3] * y, m[4] * y, m[5] * y, m[6] * z, m[7] * z, m[8] * z)


def _m3_times(m, v):
    return (m[0] * v[0] + m[1] * v[1] + m[2] * v[2], m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
            m[6] * v[0] + m[7] * v[1] + m[8] * v[2])


def _part_cells(part):
    """Each filled cell, and whether a face of it shows, y then z then x (FigureHang.ForEachCell)."""
    w, h, d = part.size.w, part.size.h, part.size.d
    vox = part.voxels

    def solid(x, y, z):
        return (0 <= x < w and 0 <= y < h and 0 <= z < d and y < len(vox) and z < len(vox[y])
                and x < len(vox[y][z]) and vox[y][z][x] != AIR)
    for y in range(h):
        for z in range(d):
            for x in range(w):
                if not solid(x, y, z):
                    continue
                shown = (not solid(x + 1, y, z) or not solid(x - 1, y, z) or not solid(x, y + 1, z)
                         or not solid(x, y - 1, z) or not solid(x, y, z + 1) or not solid(x, y, z - 1))
                yield x, y, z, shown


def _cells(part):
    lx = ly = lz = 1 << 30
    hx = hy = hz = 0
    seen = set()
    samples = []
    for x, y, z, shown in _part_cells(part):
        lx, ly, lz = min(lx, x), min(ly, y), min(lz, z)
        hx, hy, hz = max(hx, x + 1), max(hy, y + 1), max(hz, z + 1)
        e = Game.SAMPLE_EVERY
        if shown and (x // e, y // e, z // e) not in seen:
            seen.add((x // e, y // e, z // e))
            samples.append((x + 0.5, y + 0.5, z + 0.5))
    mid = (0.0, 0.0, 0.0) if not samples else ((lx + hx) / 2.0, (ly + hy) / 2.0, (lz + hz) / 2.0)
    return mid, samples


def _at(w, q, local):
    v = ((local[0] - w.pivot[0]) * w.scale[0], (local[1] - w.pivot[1]) * w.scale[1],
         (local[2] - w.pivot[2]) * w.scale[2])
    r = quat_rotate_vec3(q, v)
    return (w.world.pos[0] + r[0], w.world.pos[1] + r[1], w.world.pos[2] + r[2])


def _inside(game: Game, placed, size, point) -> bool:
    sx, sy, sz = placed.scale
    if abs(sx) < 1e-6 or abs(sy) < 1e-6 or abs(sz) < 1e-6:
        return False
    v = quat_rotate_vec3(_conj(placed.world.quat), _sub(point, placed.world.pos))
    lx, ly, lz = v[0] / sx + placed.pivot[0], v[1] / sy + placed.pivot[1], v[2] / sz + placed.pivot[2]
    hx, hy, hz = size.w / 2.0, size.h / 2.0, size.d / 2.0
    m = game.hang_margin
    mx, my, mz = max(0.25, hx - m / abs(sx)), max(0.25, hy - m / abs(sy)), max(0.25, hz - m / abs(sz))
    a, b, d = (lx - hx) / mx, (ly - hy) / my, (lz - hz) / mz
    return a * a + b * b + d * d < 1.0


class _Hung:
    pass


class Hang:
    """The parts the body says hang, settled after every clip (FigureHang)."""

    def __init__(self, game: Game, skin: Skin, hung, size, shown, spans):
        self.game, self.skin, self.hung, self.size, self.shown, self.spans = game, skin, hung, size, shown, spans

    @staticmethod
    def of(game: Game, skin: Skin) -> Optional["Hang"]:
        said = skin.body.extensions()[3]
        if not said:
            return None
        model = skin.model
        placed = model.placements(None)
        at = {p.name: i for i, p in enumerate(placed)}
        parent_of, manifest_of = {}, {}
        for mp in model.manifest.parts:
            parent_of.setdefault(mp.name, mp.parent)
            manifest_of.setdefault(mp.name, mp)
        hung = []
        for name, always, clear in said:
            i = at.get(name)
            if i is None:
                continue
            mp = manifest_of[name]
            if mp.parent is None or mp.parent not in at:
                continue
            p = at[mp.parent]
            root, guard = name, 0
            while parent_of.get(root) is not None and guard < len(parent_of):
                root = parent_of[root]
                guard += 1
            if root not in at:
                continue
            part = model.project.parts[name].part
            h = _Hung()
            h.name, h.at, h.parent_at, h.root_at, h.always = name, i, p, at[root], always
            h.rest_turn = compose_part_rotation(mp.rotation, part.pivot.rot)
            h.mid, h.samples = _cells(part)
            if not h.samples:
                continue
            h.reach = max(_length(_sub(s, h.mid)) for s in h.samples)
            h.span = max(_length(_sub(s, part.pivot.pos)) for s in h.samples)
            h.clear = []
            for c in clear:
                k = at.get(c)
                if k is not None and k != i and k not in h.clear:
                    h.clear.append(k)
            h.under_hung = h.over_hung = False
            hung.append(h)
        if not hung:
            return None
        hung.sort(key=lambda h: h.at)
        names = {h.name for h in hung}

        def under(part):
            guard, up = 0, parent_of.get(part)
            while up is not None and guard < len(parent_of):
                guard += 1
                if up in names:
                    return up
                up = parent_of.get(up)
            return None
        for h in hung:
            above = under(h.name)
            if above is not None:
                h.under_hung = True
                for o in hung:
                    if o.name == above:
                        o.over_hung = True
        size, shown, spans = [], [], []
        for p in placed:
            part = model.project.parts[p.name].part
            size.append(part.size)
            corners, span = None, 0.0
            if p.name not in names and under(p.name) is None:
                _, cells = _cells(part)
                if cells:
                    corners = cells
                    span = max(_length(_sub(c, part.pivot.pos)) + 0.5 for c in cells)
            shown.append(corners)
            spans.append(span)
        self = Hang(game, skin, hung, size, shown, spans)
        for h in hung:
            w = placed[h.at]
            h.rest_dir = _norm(_sub(w.to_world(Vec3(*h.mid)), w.world.pos))
            h.rest_root_up = quat_rotate_vec3(placed[h.root_at].world.quat, Vec3(0.0, 1.0, 0.0))
            h.exempt = [[_inside(game, placed[c], size[c], w.to_world(Vec3(*s))) for s in h.samples]
                        for c in h.clear]
        return self

    def settle(self, poses: Dict[str, Pose]) -> None:
        model = self.skin.model
        placed = model.placements(poses)
        turned_above = False
        floor = floor_at_most = math.nan
        for h in self.hung:
            if h.under_hung and turned_above:
                placed = model.placements(poses)
            parent, w = placed[h.parent_at], placed[h.at]
            share = 1.0 if h.always else self._upright(placed[h.root_at], h.rest_root_up)
            if share <= 0.0:
                continue
            now = _norm(_sub(w.to_world(Vec3(*h.mid)), w.world.pos))
            axis, angle = self._arc(now, h.rest_dir)
            angle *= share
            if angle > 0.0:
                if math.isnan(floor_at_most):
                    floor_at_most = self._floor_at_most(placed)
                if w.world.pos[1] - h.span * _largest(w.scale) < floor_at_most:
                    if math.isnan(floor):
                        floor = self._floor(placed)
                    angle = min(angle, self._floor_stop(h, w, axis, floor + 0.5 * _largest(w.scale)))
            q = quat_multiply(_axis(axis, angle), w.world.quat)
            if h.clear:
                mid = _sub(_at(w, q, h.mid), parent.world.pos)
                outward = (mid[0], 0.0, mid[2])
                if _length(outward) > 1e-6:
                    swing = _norm(_cross((0.0, -1.0, 0.0), _norm(outward)))
                    by = self._swing(h, w, q, swing, placed)
                    if by > 0.0:
                        q = quat_multiply(_axis(swing, by * math.pi / 180.0), q)
            own = quat_multiply(_conj(h.rest_turn), quat_multiply(_conj(parent.world.quat), q))
            mine = poses.get(h.name)
            poses[h.name] = Pose(euler_zxy_deg(own),
                                 mine.pos if mine is not None else Vec3(0.0, 0.0, 0.0),
                                 mine.scale if mine is not None else Vec3(1.0, 1.0, 1.0),
                                 mine.visible if mine is not None else self.skin.rest_visible(h.name))
            if h.over_hung:
                turned_above = True

    def _upright(self, root, rest_up) -> float:
        up = quat_rotate_vec3(root.world.quat, Vec3(0.0, 1.0, 0.0))
        cos = clamp(_dot(up, rest_up), -1.0, 1.0)
        full = math.cos(self.game.upright_full * math.pi / 180.0)
        none = math.cos(self.game.upright_none * math.pi / 180.0)
        t = clamp((cos - none) / (full - none), 0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)

    def _floor(self, placed) -> float:
        low = math.inf
        for i, p in enumerate(placed):
            if self.shown[i] is None or not p.visible:
                continue
            half = 0.5 * _largest(p.scale)
            for c in self.shown[i]:
                low = min(low, p.to_world(Vec3(*c))[1] - half)
        return low

    def _floor_at_most(self, placed) -> float:
        low = math.inf
        for i, p in enumerate(placed):
            if self.shown[i] is None or not p.visible:
                continue
            low = min(low, p.world.pos[1] + self.spans[i] * _largest(p.scale))
        return low

    @staticmethod
    def _floor_stop(h, w, axis, floor: float) -> float:
        stop = math.inf
        if math.isinf(floor):
            return stop
        for s in h.samples:
            r = _sub(w.to_world(Vec3(*s)), w.world.pos)
            along = _dot(axis, r)
            u = _sub(r, _scale(axis, along))
            v = _cross(axis, r)
            a, b, c = w.world.pos[1] + axis[1] * along, u[1], v[1]
            if a + b < floor:
                continue
            radius = math.sqrt(b * b + c * c)
            if radius < 1e-9:
                continue
            k = (floor - a) / radius
            if k <= -1.0:
                continue
            if k >= 1.0:
                return 0.0
            t = math.acos(k) - (-math.atan2(c, b))
            stop = min(stop, max(t, 0.0))
        return stop

    def _swing(self, h, w, q, axis, placed) -> float:
        pivot = w.world.pos
        turn = _m3(q)
        offsets = [_m3_times(turn, ((c[0] - w.pivot[0]) * w.scale[0], (c[1] - w.pivot[1]) * w.scale[1],
                                    (c[2] - w.pivot[2]) * w.scale[2])) for c in h.samples]
        reach = _length(_sub(_at(w, q, h.mid), pivot)) + h.reach * _largest(w.scale)
        spaces = []
        inside = False
        margin = self.game.hang_margin
        for k, ci in enumerate(h.clear):
            spaces.append(None)
            c, size = placed[ci], self.size[ci]
            sx, sy, sz = c.scale
            if abs(sx) < 1e-6 or abs(sy) < 1e-6 or abs(sz) < 1e-6:
                continue
            centre = c.to_world(Vec3(size.w / 2.0, size.h / 2.0, size.d / 2.0))
            round_ = 0.5 * max(size.w * abs(sx), size.h * abs(sy), size.d * abs(sz))
            apart = _sub(pivot, centre)
            if _dot(apart, apart) > (reach + round_) * (reach + round_):
                continue
            hx, hy, hz = size.w / 2.0, size.h / 2.0, size.d / 2.0
            mx = max(0.25, hx - margin / abs(sx))
            my = max(0.25, hy - margin / abs(sy))
            mz = max(0.25, hz - margin / abs(sz))
            space = _m3_rows(_m3(_conj(c.world.quat)), 1.0 / (sx * mx), 1.0 / (sy * my), 1.0 / (sz * mz))
            fr = _m3_times(space, _sub(pivot, c.world.pos))
            origin = (fr[0] + (c.pivot[0] - hx) / mx, fr[1] + (c.pivot[1] - hy) / my, fr[2] + (c.pivot[2] - hz) / mz)
            spaces[k] = (space, origin)
            if inside:
                continue
            exempt = h.exempt[k]
            for s, off in enumerate(offsets):
                if exempt[s]:
                    continue
                p = _m3_times(space, off)
                x, y, z = p[0] + origin[0], p[1] + origin[1], p[2] + origin[2]
                if x * x + y * y + z * z < 1.0:
                    inside = True
                    break
        if not inside:
            return 0.0
        terms = []
        for k in range(len(h.clear)):
            if spaces[k] is None or all(v == 0 for v in spaces[k][0]):
                continue
            space, origin = spaces[k]
            exempt = h.exempt[k]
            for s, r in enumerate(offsets):
                if exempt[s]:
                    continue
                along = _dot(axis, r)
                cr = _scale(axis, along)
                e = _m3_times(space, cr)
                e = (e[0] + origin[0], e[1] + origin[1], e[2] + origin[2])
                f = _m3_times(space, _sub(r, cr))
                g = _m3_times(space, _cross(axis, r))
                ff, gg = _dot(f, f), _dot(g, g)
                terms.append((_dot(e, e) + (ff + gg) / 2, 2 * _dot(e, f), 2 * _dot(e, g), (ff - gg) / 2, _dot(f, g)))

        def inside_at(degrees: float) -> bool:
            t = degrees * math.pi / 180.0
            c1, s1 = math.cos(t), math.sin(t)
            c2, s2 = c1 * c1 - s1 * s1, 2 * s1 * c1
            return any(a + b * c1 + c * s1 + d * c2 + e * s2 < 1.0 for a, b, c, d, e in terms)
        top = float(self.game.max_swing)
        if inside_at(top):
            return top
        lo, hi = 0.0, top
        for _ in range(Game.HALVINGS):
            m = (lo + hi) / 2
            if inside_at(m):
                lo = m
            else:
                hi = m
        return hi

    @staticmethod
    def _arc(a, b):
        c = _cross(a, b)
        d, n = clamp(_dot(a, b), -1.0, 1.0), _length(c)
        angle = math.atan2(n, d)
        if n > 1e-9:
            return (c[0] / n, c[1] / n, c[2] / n), angle
        across = (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 0.0, 1.0)
        return _norm(_cross(a, across)), angle


# --- the face (FigureFaceClips, FigureFace) ---------------------------------------------------

def _unit(seed: int, span: int, salt: int) -> float:
    m = (1 << 64) - 1
    h = (((seed & 0xFFFFFFFF) * 0x9E3779B97F4A7C15) & m) ^ (((span & m) * 0xBF58476D1CE4E5B9) & m) \
        ^ (((salt & 0xFFFFFFFF) * 0x94D049BB133111EB) & m)
    h ^= h >> 30
    h = (h * 0xBF58476D1CE4E5B9) & m
    h ^= h >> 27
    h = (h * 0x94D049BB133111EB) & m
    h ^= h >> 31
    return (h >> 11) * (1.0 / (1 << 53))


def blink_time(game: Game, seed: int, seconds: float, asleep: bool, length: float) -> float:
    if length <= 0:
        return 0.0
    if asleep:
        return length / 2
    span = math.floor(seconds / game.blink_span)
    into = seconds - span * game.blink_span
    at = game.BLINK_MARGIN + (game.blink_span - 2 * game.BLINK_MARGIN - game.BLINK_SEC) * _unit(seed, int(span), 0x5EED)
    return into - at if at <= into < at + length else 0.0


def expression_of(game: Game, skin: Skin, since_blow: float, emote: str, since_emote: float):
    def within(clip, seconds):
        a = skin.clips.get(clip)
        return seconds >= 0 and a is not None and len(a.parts) > 0 and seconds < a.duration
    if within(FACE_HURT, since_blow):
        return FACE_HURT, since_blow
    if emote in game.JOYFUL and within(FACE_HAPPY, since_emote):
        return FACE_HAPPY, since_emote
    return None


def lay_face(skin: Skin, pose: Dict[str, Pose], blink: float, talk: float, expression) -> None:
    over = None
    if expression is not None:
        over = skin.clips.get(expression[0])
        if over is not None and len(over.parts) == 0:
            over = None
    _lay_one(skin, pose, BLINK, 0.0 if over is not None else blink, over)
    _lay_one(skin, pose, TALK, clamp(talk, 0.0, 1.0) * 1.0, None)
    if over is not None:
        _lay_one(skin, pose, expression[0], expression[1], skin.clips.get(TALK))


def _lay_one(skin: Skin, pose, clip, time, over) -> None:
    sampled = skin.try_pose(clip, time)
    if sampled is None:
        return
    for part, c in sampled.items():
        if over is not None and part in over.parts:
            continue
        u = pose.get(part) or skin.rest(part)
        pose[part] = Pose(Vec3(u.rot[0] + c.rot[0], u.rot[1] + c.rot[1], u.rot[2] + c.rot[2]),
                          Vec3(u.pos[0] + c.pos[0], u.pos[1] + c.pos[1], u.pos[2] + c.pos[2]),
                          Vec3(u.scale[0] * c.scale[0], u.scale[1] * c.scale[1], u.scale[2] * c.scale[2]),
                          c.visible if skin.keyed_in(clip, part)[3] else u.visible)


# --- one figure on one screen (FigureAnimator) ----------------------------------------------------

class Clock:
    """The hands layer's clock (HandsClock)."""

    def __init__(self):
        self.time = 0.0
        self.jumped_from = 0.0
        self.jump_left = 0.0

    def share(self) -> float:
        return f32(self.jump_left / Game.JUMP) if self.jump_left > 0 else 0.0

    def begin(self) -> None:
        self.time = self.jumped_from = 0.0
        self.jump_left = 0.0

    def step(self, advanced: float, delta: float, stop_at: float, frm: float) -> None:
        before = self.time
        self.time = advanced
        if before <= stop_at and self.time > stop_at:
            self.time = stop_at
        self.jump_left = max(0.0, f32(self.jump_left - delta))
        if self.time < frm:
            self.jumped_from = self.time
            self.time = frm
            self.jump_left = max(0.0, f32(Game.JUMP - delta))


class Figure:
    """What one figure is doing on one screen: the game's FigureAnimator, line for line."""

    def __init__(self, game: Game, skin: Skin, seed: int):
        self.game, self.skin = game, skin
        self.phase = math.fmod(seed * 0.6180339887498949, 1.0)
        self.hang = Hang.of(game, skin)
        self.clip, self.time, self.scale, self.ways = "", 0.0, 1.0, None
        self.fading, self.fading_time, self.fading_scale, self.fading_ways, self.fade_left = "", 0.0, 1.0, None, 0.0
        self.hands, self.clock, self.hands_scale, self.hands_asked, self.hands_take = "", Clock(), 1.0, False, 0
        self.hands_carry, self.hands_weight = NO_CARRY, 0.0
        self.once, self.once_left, self.once_time, self.action_weight, self.overlaid = "", 0.0, 0.0, 0.0, False
        self.clip_carry = self.fading_carry = NO_CARRY
        self.crouch, self.look_held, self.crouch_height = 0.0, 0.0, 1.0
        self.hands_parts = set()
        self.blend: Dict[str, Pose] = {}
        self.rooms: Dict[Tuple[str, str], Room] = {}

    @property
    def acting(self) -> str:
        return self.once if self.once_left > 0 else ""

    def drawn_height_share(self) -> float:
        return f32(1.0 - f32(f32(1.0 - self.crouch_height) * self.crouch))

    def play_once(self, clip: str) -> None:
        a = self.skin.clips.get(clip)
        if a is None:
            return
        self.once, self.once_left, self.once_time = clip, f32(a.duration), 0.0

    def phase_of(self, clip: str) -> float:
        a = self.skin.clips.get(clip)
        return self.phase * a.duration if a is not None and a.loop else 0.0

    def sample(self, skin: Skin, clip: str, time: float):
        if not clip:
            return None
        a = skin.clips.get(clip)
        phase = self.phase * a.duration if a is not None and a.loop else 0.0
        return skin.try_pose(clip, time + phase)

    def advance(self, clip: str, time: float, delta: float) -> float:
        time += delta
        a = self.skin.clips.get(clip) if clip else None
        if a is None or a.duration <= 0:
            return time
        if a.loop:
            return time - math.floor(time / a.duration) * a.duration
        return clamp(time, 0.0, a.duration)

    def stride(self, clip: str, time: float) -> float:
        a = self.skin.clips.get(clip) if clip else None
        if a is None or not a.loop or a.duration <= 0:
            return 0.0
        t = (time + self.phase_of(clip)) / a.duration
        return t - math.floor(t)

    def base_of(self, part: str) -> Pose:
        return pose_of(self.skin, self.blend, part)

    def frame(self, delta: float, wanted: str, pitch: float, time_scale: float = 1.0, aimed_arms=None,
              arm_turn=(0.0, 0.0), hands=None, ways: Optional[Ways] = None, hands_scale: float = 1.0,
              hands_take: int = 0, crouched: Optional[float] = None, blink: float = 0.0, talk: float = 0.0,
              stop_at: float = math.inf, hands_from: float = 0.0, expression=None) -> Dict[str, Pose]:
        g, s = self.game, self.skin
        holding = unheld(wanted) != wanted
        look_step = 1.0 if not self.clip else f32(delta / g.FADE)
        self.look_held = min(1.0, f32(self.look_held + look_step)) if holding \
            else max(0.0, f32(self.look_held - look_step))
        wanted = s.playable(wanted)
        if wanted != self.clip:
            self.fading, self.fading_time, self.fading_scale, self.fading_ways = self.clip, self.time, self.scale, self.ways
            self.fade_left = 0.0 if not self.clip else g.FADE
            self.clip, self.time = wanted, 0.0
            self.fading_carry, self.clip_carry = self.clip_carry, carry_of(self.clip, False)
        side = s.sideways(self.clip) if ways is not None else None
        self.ways = ways if side is not None else None
        self.scale = f32(time_scale * stride_rate(ways, s.duration(self.clip), s.duration(side))) \
            if side is not None else time_scale
        self.time = self.advance(self.clip, self.time, f32(delta * self.scale))
        if self.fade_left > 0:
            self.fade_left = f32(self.fade_left - delta)
            self.fading_time = self.advance(self.fading, self.fading_time, f32(delta * self.fading_scale))
        current = self.sample_base(self.clip, self.time, self.ways)
        leaving = self.sample_base(self.fading, self.fading_time, self.fading_ways) if self.fade_left > 0 else None
        if leaving is None:
            self.fading = ""
        back = f32(self.fade_left / g.FADE) if self.fade_left > 0 else 0.0
        parts = list(current.keys()) if current is not None else []
        if leaving is not None:
            parts += [p for p in leaving if current is None or p not in current]
        self.blend = {p: lerp_pose(pose_of(s, current, p), pose_of(s, leaving, p), back) for p in parts}
        self.hands_layer(hands, delta, hands_scale, hands_take, stop_at, hands_from)
        self.overlay(delta)
        self.crouch_layer(crouched, delta)
        self.look(pitch, aimed_arms, arm_turn, back if leaving is not None else 0.0)
        if self.hang is not None:
            self.hang.settle(self.blend)
        lay_face(s, self.blend, blink, talk, expression)
        return self.blend

    def sample_base(self, clip: str, time: float, ways: Optional[Ways]):
        side = self.skin.sideways(clip) if ways is not None else None
        if side is None:
            return self.sample(self.skin, clip, time)
        stride = self.stride(clip, time)
        back = against(stride)
        into: Dict[str, Pose] = {}
        sofar = [0.0]
        self.mix(clip, stride, ways.forward, into, sofar)
        self.mix(clip, back, ways.backward, into, sofar)
        self.mix(side, stride, ways.right, into, sofar)
        self.mix(side, back, ways.left, into, sofar)
        return into if sofar[0] > 0 else self.sample(self.skin, clip, time)

    def mix(self, clip: str, stride: float, weight: float, into: Dict[str, Pose], sofar) -> None:
        a = self.skin.clips.get(clip)
        if not weight > 0 or a is None:
            return
        way = self.skin.try_pose(clip, stride * a.duration)
        share = f32(weight / f32(sofar[0] + weight))
        sofar[0] = f32(sofar[0] + weight)
        if share >= 1:
            into.update(way)
            return
        parts = list(into.keys()) + [p for p in way if p not in into]
        for p in parts:
            into[p] = lerp_pose(pose_of(self.skin, into, p), pose_of(self.skin, way, p), share)

    def hands_layer(self, wanted, delta, scale, take, stop_at, frm) -> None:
        g, s = self.game, self.skin
        asked = bool(wanted)
        animation = s.clips.get(wanted) if asked else None
        own = animation is not None
        if asked and (wanted != self.hands or take != self.hands_take
                      or (not self.hands_asked and not (animation.loop if animation is not None else False))):
            self.hands, self.hands_take = wanted, take
            self.clock.begin()
            self.hands_carry = carry_of(self.hands, False) if own else NO_CARRY
        self.hands_asked = asked
        if asked:
            self.hands_scale = scale
        step = f32(delta / g.FADE)
        self.hands_weight = min(1.0, f32(self.hands_weight + step)) if asked else max(0.0, f32(self.hands_weight - step))
        self.hands_parts = set()
        if self.hands_weight <= 0:
            self.hands, self.hands_carry = "", NO_CARRY
            return
        playing = s.clips.get(self.hands)
        if playing is not None and playing.duration > 0:
            frm = min(frm, playing.duration)
        self.clock.step(self.advance(self.hands, self.clock.time, f32(delta * self.hands_scale)), delta, stop_at, frm)
        pose = self.sample_hands(s)
        if pose is None:
            return
        for part, over in pose.items():
            self.blend[part] = lay(self.base_of(part), over, self.hands_weight, s.keyed_in(self.hands, part))
            self.hands_parts.add(part)

    def sample_hands(self, skin: Skin):
        pose = self.sample(skin, self.hands, self.clock.time)
        share = self.clock.share()
        if pose is None or share <= 0:
            return pose
        was = self.sample(skin, self.hands, self.clock.jumped_from)
        if was is None:
            return pose
        for part, then in was.items():
            at = pose.get(part)
            if at is None:
                continue
            t = lerp_pose(at, then, share)
            pose[part] = Pose(t.rot, t.pos, t.scale, at.visible)
        return pose

    def hands_on(self, part: Optional[str]) -> float:
        return self.hands_weight if part is not None and part in self.hands_parts else 0.0

    def overlay(self, delta: float) -> None:
        g, s = self.game, self.skin
        self.overlaid = False
        if self.once_left <= 0:
            return
        self.once_left = f32(self.once_left - delta)
        self.once_time += delta
        action = self.sample(s, self.once, self.once_time)
        if action is None:
            return
        w = min(1.0, 0.0 if self.once_time <= 0 else f32(f32(self.once_time) / g.ACTION_FADE))
        if self.once_left < g.FADE:
            w = min(w, f32(max(0.0, self.once_left) / g.FADE))
        self.action_weight, self.overlaid = w, True
        for part, over in action.items():
            self.blend[part] = lay(self.base_of(part), over, w, s.keyed_in(self.once, part))

    def crouch_layer(self, crouched: Optional[float], delta: float) -> None:
        g, s = self.game, self.skin
        if crouched is not None:
            self.crouch_height = crouched
        step = f32(delta / g.CROUCH_FADE)
        self.crouch = min(1.0, f32(self.crouch + step)) if crouched is not None else max(0.0, f32(self.crouch - step))
        w = self.crouch
        if w <= 0:
            return
        changes = s.try_pose(CROUCH, 0.0)
        if changes is not None:
            stance = stance_share(g, f32(self.base_of(TORSO).rot[1])) if self.hands_carry.torso else 0.0
            for part, change in changes.items():
                share = f32(1.0 - clamp(stance, 0.0, 1.0)) if part in s.upper else 1.0
                self.add(part, change, f32(w * share))
            return
        k = self.crouch_height
        for part, rest_y in s.rest_heights:
            self.add(part, Pose(Vec3(0.0, 0.0, 0.0), Vec3(0.0, (k - 1.0) * rest_y, 0.0), Vec3(1.0, k, 1.0), True), w)

    def add(self, part: str, c: Pose, w: float) -> None:
        p = self.base_of(part)
        self.blend[part] = Pose(
            Vec3(p.rot[0] + c.rot[0] * w, p.rot[1] + c.rot[1] * w, p.rot[2] + c.rot[2] * w),
            Vec3(p.pos[0] + c.pos[0] * w, p.pos[1] + c.pos[1] * w, p.pos[2] + c.pos[2] * w),
            Vec3(p.scale[0] * (1.0 + (c.scale[0] - 1.0) * w), p.scale[1] * (1.0 + (c.scale[1] - 1.0) * w),
                 p.scale[2] * (1.0 + (c.scale[2] - 1.0) * w)),
            p.visible)

    def look(self, pitch: float, aimed_arms, turn, back: float) -> None:
        g, s = self.game, self.skin
        stance = stance_share(g, f32(self.base_of(TORSO).rot[1])) if self.hands_carry.torso else 0.0
        if stance > 0:
            self.pitch_part(TORSO, f32(min(pitch, g.MAX_STANCE_RAISE) * stance))
        held_look = s.playable(LOOK + HOLD)
        held = 0.0 if held_look == LOOK else self.look_held
        if held < 1:
            self.look_by(LOOK, pitch, f32(f32(1.0 - stance) * f32(1.0 - held)))
        if held > 0:
            self.look_by(held_look, pitch, f32(f32(1.0 - stance) * held))
        fading_arms = self.fading_carry.arms if back > 0 else None
        arms = aimed_arms if aimed_arms is not None else fading_arms
        if arms is None:
            return
        share = f32((f32(1.0 - back) if aimed_arms is not None else 0.0) + (back if fading_arms is not None else 0.0))
        turned = turn[0] != 0 or turn[1] != 0
        for arm in arms:
            forearm = forearm_of(arm)
            free = f32(1.0 - max(self.hands_on(arm), self.hands_on(forearm)))
            if not s.look_turns_arm:
                if aimed_arms is not None and turned and free > 0:
                    self.turn_part(arm, (f32(turn[0] * free), f32(turn[1] * free)))
                continue
            room = self.room_under(self.clip, self.ways, arm, forearm)
            if back > 0:
                room = room_lerp(room, self.room_under(self.fading, self.fading_ways, arm, forearm), back)
            if self.overlaid:
                whole = Room(g.max_shoulder, g.max_shoulder, f32(g.max_shoulder + g.max_forearm),
                             f32(g.max_shoulder + g.max_forearm))
                room = room_lerp(room, whole, self.action_weight)
            to_shoulder, to_forearm = self.aim_arm(
                pitch, f32(self.base_of(arm).rot[0]),
                0.0 if forearm is None else f32(self.base_of(forearm).rot[0]), room)
            self.aim(arm, f32(f32(to_shoulder * share) * free))
            if aimed_arms is not None and turned and free > 0:
                self.turn_part(arm, (f32(turn[0] * free), f32(turn[1] * free)))
            if forearm is not None:
                self.aim(forearm, f32(f32(to_forearm * share) * free))

    def aim_arm(self, aim: float, shoulder: float, forearm: float, room: Room) -> Tuple[float, float]:
        g = self.game
        total_max = f32(g.max_shoulder + g.max_forearm)
        arm_pitch = clamp(aim, -g.max_shoulder, g.max_shoulder)
        total = clamp(aim, -total_max, total_max)
        forearm_pitch = f32(total - clamp(total, -g.max_shoulder, g.max_shoulder))
        to_shoulder = clamp(arm_pitch, -room.shoulder_down, room.shoulder_up)
        to_hand = clamp(f32(to_shoulder + forearm_pitch), -room.hand_down, room.hand_up)

        def bounded(p, by):
            return clamp(f32(p + by), min(p, 0.0), max(p, 180.0))
        s = bounded(shoulder, to_shoulder)
        h = bounded(f32(shoulder + forearm), to_hand)
        return f32(s - shoulder), f32(f32(h - s) - forearm)

    def look_by(self, clip: str, pitch: float, weight: float) -> None:
        g = self.game
        sampled = self.skin.try_pose(clip, (clamp(pitch, g.look_min, g.look_max) - g.look_min) / 100.0)
        if sampled is not None:
            for part, change in sampled.items():
                self.add(part, change, weight)
        else:
            self.aim(HEAD, f32(clamp(pitch, -g.MAX_HEAD_PITCH, g.MAX_HEAD_PITCH) * weight))

    def room_under(self, clip: str, ways: Optional[Ways], arm: str, forearm: Optional[str]) -> Room:
        room = self.room_of(clip, arm, forearm)
        if ways is not None and ways.sideways > 0:
            side = self.skin.sideways(clip)
            if side is not None:
                room = room_lerp(room, self.room_of(side, arm, forearm), ways.sideways)
        return room

    def room_of(self, clip: str, arm: str, forearm: Optional[str]) -> Room:
        key = (clip, arm)
        room = self.rooms.get(key)
        if room is None:
            room = self.rooms[key] = self.skin.room_of(clip, arm, forearm)
        return room

    def aim(self, part: str, degrees: float) -> None:
        p = self.base_of(part)
        self.blend[part] = Pose(Vec3(p.rot[0] + degrees, p.rot[1], p.rot[2]), p.pos, p.scale, p.visible)

    def turn_part(self, part: str, turn) -> None:
        p = self.base_of(part)
        q = quat_from_euler_zxy_deg(p.rot)
        q = quat_multiply(quat_from_euler_zxy_deg(Vec3(turn[1], 0.0, 0.0)), q)
        q = quat_multiply(quat_from_euler_zxy_deg(Vec3(0.0, turn[0], 0.0)), q)
        self.blend[part] = Pose(euler_zxy_deg(q), p.pos, p.scale, p.visible)

    def pitch_part(self, part: str, degrees: float) -> None:
        p = self.base_of(part)
        q = quat_multiply(quat_from_euler_zxy_deg(Vec3(degrees, 0.0, 0.0)), quat_from_euler_zxy_deg(p.rot))
        self.blend[part] = Pose(euler_zxy_deg(q), p.pos, p.scale, p.visible)

    def lead(self, led: Skin) -> Optional[Dict[str, Pose]]:
        """A package hung on this figure -- the bow in its hand -- posed by this figure's clips at the
        same moments (FigureAnimator.Lead), or None for one with no clips."""
        if not led.clips:
            return None

        def following(clip, time):
            if clip and clip in led.clips:
                return self.sample(led, clip, time)
            return led.try_pose(next(iter(led.clips)), 0.0)
        current = following(self.clip, self.time)
        leaving = following(self.fading, self.fading_time) if self.fade_left > 0 else None
        back = f32(self.fade_left / self.game.FADE) if self.fade_left > 0 else 0.0
        parts = list(current or {}) + [p for p in (leaving or {}) if current is None or p not in current]
        out = {p: lerp_pose(pose_of(led, current, p), pose_of(led, leaving, p), back) for p in parts}
        if self.hands_weight > 0 and self.hands and self.hands in led.clips:
            busy = self.sample_hands(led)
            for part, over in (busy or {}).items():
                out[part] = lay(pose_of(led, out, part), over, self.hands_weight, led.keyed_in(self.hands, part))
        if self.overlaid and self.once in led.clips:
            action = self.sample(led, self.once, self.once_time)
            for part, over in (action or {}).items():
                out[part] = lay(pose_of(led, out, part), over, self.action_weight, led.keyed_in(self.once, part))
        return out

    def describe(self) -> str:
        """What the figure plays, as the game's Describe begins: the base, the hands and the one-shot."""
        out = f"base={self.clip or '-'}@{self.time:.3f}"
        if self.hands_weight > 0:
            out += f" hands={self.hands}@{self.clock.time:.3f} w={self.hands_weight:.2f}"
        if self.once_left > 0:
            out += f" act={self.once}@{self.once_time:.3f} w={self.action_weight:.2f}"
        return out


# --- the body played through a script (Headless `dump play`) ------------------------------------

def direction(yaw: float, pitch: float) -> Tuple[float, float, float]:
    """YawPitch.Direction: yaw 0 north (-z), 90 east (+x); pitch down positive."""
    y, p = f32(yaw * DEG2RAD), f32(pitch * DEG2RAD)
    cp = f32(math.cos(p))
    return (f32(f32(math.sin(y)) * cp), f32(-f32(math.sin(p))), f32(-f32(f32(math.cos(y)) * cp)))


class Screen:
    """One screen's drawing of the body: `eye` from inside, `seen` from every other."""

    def __init__(self, name: str, from_inside: bool, game: Game, skin: Skin):
        self.name, self.from_inside, self.game, self.skin = name, from_inside, game, skin
        self.figure = Figure(game, skin, 0)
        self.yaw = self.look_pitch = 0.0
        self.ways = AHEAD
        self.arm_turn = None  # (from, to, elapsed)
        self.pose: Dict[str, Pose] = {}

    def seed(self, seed: int) -> None:
        self.figure = Figure(self.game, self.skin, seed)

    def follow(self, yaw: float, raise_: float, share: float) -> None:
        if self.from_inside:
            self.yaw, self.look_pitch = yaw, raise_
            return
        turn = f32(f32(math.fmod(f32(math.fmod(f32(yaw - self.yaw), 360.0) + 540.0), 360.0)) - 180.0)
        self.yaw = f32(self.yaw + f32(turn * share))
        self.look_pitch = f32(self.look_pitch + f32(f32(raise_ - self.look_pitch) * share))

    def own(self, velocity) -> Tuple[float, float]:
        h = f32(self.yaw * DEG2RAD)
        c, s = f32(math.cos(h)), f32(math.sin(h))
        return (f32(f32(velocity[0] * c) + f32(velocity[1] * s)), f32(f32(velocity[0] * -s) + f32(velocity[1] * c)))

    def arm_turn_now(self):
        if self.arm_turn is None:
            return (0.0, 0.0)
        frm, to, elapsed = self.arm_turn
        if elapsed >= Game.ARM_TURN_CHANGE:
            return to
        k = f32(max(0.0, elapsed) / Game.ARM_TURN_CHANGE)
        return (f32(frm[0] + f32(f32(to[0] - frm[0]) * k)), f32(frm[1] + f32(f32(to[1] - frm[1]) * k)))

    def arm_turn_after(self, target, delta: float):
        if self.arm_turn is None:
            return (target, target, Game.ARM_TURN_CHANGE)
        frm, to, elapsed = self.arm_turn
        if target != to:
            frm, to, elapsed = self.arm_turn_now(), target, 0.0
        return (frm, to, min(Game.ARM_TURN_CHANGE, f32(elapsed + max(0.0, delta))))


class Moment(NamedTuple):
    """One frame of the play, as both screens drew it."""
    frame: int
    seconds: float
    feet: Tuple[float, float, float]
    yaw: float
    pitch: float
    eye: Tuple[float, float, float]
    facing: Tuple[float, float, float]
    held: str
    hands: str
    abed: bool
    crouched: bool
    clips: Dict[str, str]


class Player:
    """The script's state, held until a line changes it, and each frame as the game's view of a
    body reads it (EntityViews.PoseFigure); the same lines as Headless `dump play`."""

    def __init__(self, game: Game, skin: Skin, items: Dict[str, Dict]):
        self.game, self.skin, self.items = game, skin, items
        self.rate, self.phase = 60.0, 0
        self.feet = (0.0, 0.0, 0.0)
        self.velocity = (0.0, 0.0, 0.0)
        self.yaw = self.pitch = 0.0
        self.grounded, self.crouched, self.abed = True, False, False
        self.held = self.hands = self.drawn_held = ""
        self.power, self.loosed, self.take = 1.0, False, 0
        self.once: List[str] = []
        self.struck = False
        self.last_feet = (0.0, 0.0, 0.0)
        self.still_for, self.idle_for = game.STILL_BEFORE_IDLE, 0.0
        self.seen_velocity = (0.0, 0.0)
        self.eye_drop = 0.0
        self.since_blow, self.since_emote, self.emote_begun = math.inf, 0.0, -1
        self.frame, self.seconds = 0, 0.0
        self.eye = Screen("eye", True, game, skin)
        self.seen = Screen("seen", False, game, skin)
        self.settled = False
        self.asked: set = set()

    def take_line(self, w: List[str]) -> Optional[str]:
        """One line of the script; None, or why it was not read."""
        def numbers(count):
            if len(w) != count + 1:
                return None
            try:
                return [f32(float(x)) for x in w[1:]]
            except ValueError:
                return None

        def yes():
            return None if len(w) != 2 else True if w[1] == "yes" else False if w[1] == "no" else None
        k = w[0]
        if k == "rate" and not self.settled and numbers(1) is not None and numbers(1)[0] > 0:
            self.rate = numbers(1)[0]
        elif k == "phase" and not self.settled and len(w) == 2 and w[1].lstrip("-").isdigit():
            self.phase = int(w[1])
            self.eye.seed(self.phase)
            self.seen.seed(self.phase)
        elif k == "at" and numbers(3) is not None:
            self.feet = self.last_feet = tuple(numbers(3))
        elif k == "velocity" and numbers(2) is not None:
            v = numbers(2)
            self.velocity = (v[0], 0.0, v[1])
        elif k == "velocity" and numbers(3) is not None:
            v = numbers(3)
            self.velocity = (v[0], v[2], v[1])
        elif k == "look" and numbers(2) is not None:
            v = numbers(2)
            self.yaw, self.pitch = v[0], clamp(v[1], f32(-89.99), f32(89.99))
        elif k == "grounded" and yes() is not None:
            self.grounded = yes()
        elif k == "holding" and len(w) == 2:
            self.held = "" if w[1] == "none" else w[1]
        elif k == "crouch" and yes() is not None:
            self.crouched = yes()
        elif k == "lie" and yes() is not None:
            self.abed = yes()
        elif k == "hands" and len(w) >= 2:
            return self.hands_line(w)
        elif k == "once" and len(w) == 2:
            self.once.append(w[1])
        elif k == "struck" and len(w) == 1:
            self.struck = True
        elif k == "run" and len(w) == 2 and w[1].isdigit():
            return "run"
        else:
            return "not a play line: " + " ".join(w)
        return None

    def hands_line(self, w: List[str]) -> Optional[str]:
        clip = "" if w[1] == "none" else w[1]
        if clip and clip not in (DRAW, THROW, PLAY_CLIP, DRINK_HANDS) and clip not in self.game.EMOTES:
            return f"hands takes draw, throw, play, drink_hands, an emote or none: {clip}"
        power, loosed, i = 1.0, False, 2
        while i < len(w):
            if w[i] == "loosed":
                loosed = True
            elif w[i] == "power" and i + 1 < len(w):
                try:
                    power = f32(float(w[i + 1]))
                except ValueError:
                    return "hands takes [power P] [loosed] after its clip: " + " ".join(w)
                i += 1
            else:
                return "hands takes [power P] [loosed] after its clip: " + " ".join(w)
            i += 1
        self.hands, self.power, self.loosed = clip, power, loosed
        self.take += 1
        return None

    def is_block(self, item: str) -> bool:
        return self.items.get(item, {}).get("kind") == "block"

    def step(self) -> Moment:
        g, s = self.game, self.skin
        delta = f32(1.0 / self.rate)
        if not self.settled:
            for screen in (self.eye, self.seen):
                screen.yaw, screen.look_pitch = self.yaw, -self.pitch
            self.settled = True
        self.feet = tuple(f32(f + f32(v * delta)) for f, v in zip(self.feet, self.velocity))
        self.seconds += delta
        st = tuple(f32(a - b) for a, b in zip(self.feet, self.last_feet))
        moved = f32(f32(f32(st[0] * st[0]) + f32(st[1] * st[1])) + f32(st[2] * st[2])) > g.MOVED_SQ
        travelled = (st[0], st[2]) if moved else (0.0, 0.0)
        if moved:
            self.last_feet = self.feet
        acted = bool(self.once)
        self.asked.update(self.once)
        for once in self.once:
            self.eye.figure.play_once(once)
            self.seen.figure.play_once(once)
        self.once = []
        drawn = self.hands if self.hands in (DRAW, THROW) else ""
        playing = self.hands == PLAY_CLIP
        emote = self.hands if self.hands in g.EMOTES else ""
        cupped = self.hands if self.hands == DRINK_HANDS else None
        setting_off = moved and self.still_for >= g.STILL_BEFORE_IDLE
        self.still_for = 0.0 if moved else f32(self.still_for + delta)
        self.idle_for = 0.0 if moved or acted or playing or drawn or emote else f32(self.idle_for + delta)
        self.seen_velocity = velocity_after(g, self.seen_velocity, travelled, delta)
        base, hands_clip = layers_for(g, drawn, playing, self.abed, self.grounded, self.still_for, self.idle_for,
                                      bool(self.held), emote)
        drawn_held = self.held if draws_held(g, base, hands_clip) else ""
        self.drawn_held = drawn_held
        carry = carry_clip(drawn_held)
        carried = carry if carry and s.has(carry) else None
        hands = hands_clip or cupped or carried
        self.asked.update(c for c in (base, hands_clip, cupped) if c)
        take = self.take if (emote and hands_clip == emote) or (hands_clip is None and cupped is not None) else 0
        if drawn:
            nocked = not self.loosed
            draw_scale = g.loose_time_scale(self.power) if nocked else 1.0
            stop_at = g.full_draw() if nocked else math.inf
            hands_from = 0.0 if nocked else g.full_draw()
        else:
            draw_scale, stop_at, hands_from = 1.0, math.inf, 0.0
        speed = f32(math.sqrt(f32(f32(self.seen_velocity[0] ** 2) + f32(self.seen_velocity[1] ** 2))))
        time_scale = pace_of(g, base, speed, g.WALK_SPEED)
        crouched = f32(f32(min(f32(g.box_bottom + g.crouched_height), g.box_top) - g.box_bottom)
                       / f32(g.box_top - g.box_bottom)) if self.crouched else None
        blink_clip = s.clips.get(BLINK)
        blink = blink_time(g, self.phase, self.seconds, base in (SLEEP, LIE), blink_clip.duration) \
            if blink_clip is not None else 0.0
        if self.struck:
            self.since_blow = 0.0
        self.struck = False
        self.since_blow += delta
        begun = self.take if emote else -1
        if begun != self.emote_begun:
            self.emote_begun, self.since_emote = begun, 0.0
        else:
            self.since_emote += delta
        expression = expression_of(g, s, self.since_blow, emote, self.since_emote)
        target = g.HAND_IN_VIEW if drawn_held and self.is_block(drawn_held) else (0.0, 0.0)
        follow = min(1.0, f32(g.LOOK_FOLLOW_RATE * delta))
        for screen in (self.eye, self.seen):
            screen.follow(self.yaw, -self.pitch, follow)
            screen.ways = ways_after(g, screen.ways, screen.own(self.seen_velocity), delta, setting_off)
            c = carry_of(base, screen.from_inside)
            screen.arm_turn = screen.arm_turn_after(target, delta) if c.turned_for_eye else None
            screen.pose = screen.figure.frame(
                delta, base, screen.look_pitch, time_scale, aimed_arms=c.arms, arm_turn=screen.arm_turn_now(),
                hands=hands, ways=screen.ways, hands_scale=draw_scale, hands_take=take, crouched=crouched,
                blink=blink, stop_at=stop_at, hands_from=hands_from, expression=expression)
        drop = f32(g.box_top - min(f32(g.box_bottom + g.crouched_height), g.box_top)) if self.crouched else 0.0
        self.eye_drop = min(drop, f32(self.eye_drop + f32(g.EYE_DROP_RATE * delta))) if drop > self.eye_drop \
            else max(drop, f32(self.eye_drop - f32(g.EYE_DROP_RATE * delta)))
        facing = direction(self.yaw, self.pitch)
        eye = (self.feet[0], f32(f32(self.feet[1] + g.eye) - self.eye_drop), self.feet[2])
        moment = Moment(self.frame, self.seconds, self.feet, self.yaw, self.pitch, eye, facing, drawn_held,
                        hands or "", self.abed, self.crouched,
                        {sc.name: sc.figure.describe() for sc in (self.eye, self.seen)})
        self.frame += 1
        return moment

    def cameras(self, m: Moment):
        """Where each camera stands and the way it looks: the eye; behind and in front of it along
        the look at the third-person distance, nothing in the way; at that distance on the body's
        right, level, looking back at the eye."""
        boom = self.game.THIRD_PERSON
        y = f32(m.yaw * DEG2RAD)
        right = (f32(math.cos(y)), 0.0, f32(math.sin(y)))
        e, f = m.eye, m.facing
        return {
            "fp": (e, f),
            "rear": (tuple(f32(a - f32(b * boom)) for a, b in zip(e, f)), f),
            "front": (tuple(f32(a + f32(b * boom)) for a, b in zip(e, f)), tuple(-b for b in f)),
            "side": (tuple(f32(a + f32(b * boom)) for a, b in zip(e, right)), tuple(-b for b in right)),
        }


def world_frame(feet, yaw: float, frame):
    """A part's frame in the model (voxels) as a frame in the world (blocks): turned by the heading
    about the feet, a voxel a sixteenth of a block."""
    half = -yaw * DEG2RAD / 2.0
    turn = Quat(0.0, math.sin(half), 0.0, math.cos(half))
    p = quat_rotate_vec3(turn, Vec3(frame.pos[0] / 16.0, frame.pos[1] / 16.0, frame.pos[2] / 16.0))
    return (feet[0] + p[0], feet[1] + p[1], feet[2] + p[2]), quat_multiply(turn, frame.quat)


def script_lines(path: str):
    with io.open(path, encoding="utf-8") as f:
        for line in f:
            words = line.split("#", 1)[0].split()
            if words:
                yield words


def dump(skin_path: str, script: str, rules: check.Rules) -> int:
    """The script played and every frame printed as Headless `dump play` prints it."""
    try:
        model = check.load_body(skin_path)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        print(f"[dump] {skin_path}: not read: {e}")
        return 2
    game = Game(rules.profile)
    skin = Skin(model, rules)
    player = Player(game, skin, load_items())
    out = sys.stdout

    def n(v):
        return f"{v:.6f}"
    headed = False
    for words in script_lines(script):
        said = player.take_line(words)
        if said is None:
            continue
        if said != "run":
            print(f"[dump] {said}")
            return 1
        for _ in range(int(words[1])):
            if not headed:
                out.write(f"[play] skin {model.name} rate {n(player.rate)} fov {n(game.fov)} aspect {n(game.aspect)} "
                          f"near {n(game.near)} eye 0.000000 {n(game.eye)} 0.000000\n")
                headed = True
            m = player.step()
            out.write(f"[play] frame {m.frame} {n(m.seconds)}\n")
            for screen in (player.eye, player.seen):
                out.write(f"[play] state {screen.name} {m.clips[screen.name]}\n")
                out.write(f"[play] body {screen.name} {n(m.feet[0])} {n(m.feet[1])} {n(m.feet[2])} {n(screen.yaw)}\n")
                for p in model.placements(screen.pose):
                    at, q = world_frame(m.feet, screen.yaw, p.world)
                    out.write(f"[play] part {screen.name} {p.name} {n(at[0])} {n(at[1])} {n(at[2])} "
                              f"{n(q[0])} {n(q[1])} {n(q[2])} {n(q[3])} {n(p.scale[0])} {n(p.scale[1])} "
                              f"{n(p.scale[2])} {1 if p.visible else 0}\n")
                for name, frame in model.socket_frames(screen.pose).items():
                    at, q = world_frame(m.feet, screen.yaw, frame)
                    out.write(f"[play] socket {screen.name} {name} {n(at[0])} {n(at[1])} {n(at[2])} "
                              f"{n(q[0])} {n(q[1])} {n(q[2])} {n(q[3])}\n")
            for name, (at, look) in player.cameras(m).items():
                out.write(f"[play] camera {name} {n(at[0])} {n(at[1])} {n(at[2])} "
                          f"{n(look[0])} {n(look[1])} {n(look[2])}\n")
    return 0


def load_items() -> Dict[str, Dict]:
    with io.open(PLAY, encoding="utf-8") as f:
        return json.load(f)["items"]


# --- the fixed real-play timeline ----------------------------------------------------------------

class Segment(NamedTuple):
    name: str
    what: str
    lines: List[str]
    frames: int
    # The moments its sheet shows, in seconds after the settle, or None for --moments evenly.
    moments: Optional[Tuple[float, ...]] = None


class Timeline:
    """The real play, written in the dump's own lines: a body put somewhere, moved, turned and told
    what it does, segment after segment, each starting from the body standing settled. Speeds and
    the jump are the person's (Game: the walk, the sprint, the crouch, the jump and gravity)."""

    RATE = 60

    def __init__(self, game: Game):
        self.g = game
        self.segments: List[Segment] = []
        self.lines: List[str] = []
        self.frames = 0

    def run(self, seconds: float) -> None:
        n = max(1, int(round(seconds * self.RATE)))
        self.lines.append(f"run {n}")
        self.frames += n

    def say(self, *lines: str) -> None:
        self.lines.extend(lines)

    def segment(self, name: str, what: str, build, moments: Optional[Tuple[float, ...]] = None) -> None:
        self.lines, self.frames = [], 0
        self.say("at 0 0 0", "velocity 0 0", "look 0 0", "grounded yes", "holding none", "crouch no",
                 "lie no", "hands none")
        self.run(0.6)
        build(self)
        self.segments.append(Segment(name, what, self.lines, self.frames, moments))

    def ballistic(self, vx: float, vz: float, rise: float, land: float, ground: float = 0.0) -> None:
        """A leap by the person's numbers: up at `rise` blocks a second, pulled down by gravity, until
        the feet come back to `land` (blocks above `ground`); frame by frame, off the ground."""
        g, dt = self.g.GRAVITY, 1.0 / self.RATE
        vy, y = rise, ground
        self.say("grounded no")
        while True:
            down = vy < 0 and y + vy * dt <= land
            step = (land - y) / dt if down else vy
            self.say(f"velocity {vx:.4f} {vz:.4f} {step:.4f}")
            self.run(dt)
            if down:
                break
            y += vy * dt
            vy -= g * dt
        self.say("grounded yes", f"velocity {vx:.4f} {vz:.4f} 0")


def timeline(game: Game) -> List[Segment]:
    walk = float(game.WALK_SPEED)
    run_speed = walk * game.SPRINT_FACTOR
    crouch_walk = walk * game.CROUCH_FACTOR
    t = Timeline(game)

    def stand(x):
        x.run(2.0)

    def walk_way(vx, vz):
        def build(x):
            x.say(f"velocity {vx:.4f} {vz:.4f}")
            x.run(1.6)
            x.say("velocity 0 0")
            x.run(0.5)
        return build

    def turn_walking(x):
        x.say(f"velocity 0 {-walk:.4f}")
        for i in range(1, 31):
            yaw = 90.0 * i / 30
            rad = math.radians(yaw)
            x.say(f"look {yaw:.2f} 0", f"velocity {math.sin(rad) * walk:.4f} {-math.cos(rad) * walk:.4f}")
            x.run(0.05)
        x.run(0.5)
        x.say("velocity 0 0")
        x.run(0.4)

    def sweep_look(x, moving: bool):
        if moving:
            x.say(f"velocity 0 {-walk:.4f}")
        for pitch in list(range(0, -90, -6)) + list(range(-90, 91, 6)) + list(range(90, -1, -6)):
            x.say(f"look 0 {max(-89.99, min(89.99, pitch))}")
            x.run(0.05)
        x.say("velocity 0 0")
        x.run(0.3)

    def crouch(x):
        x.say("crouch yes")
        x.run(1.4)
        x.say("crouch no")
        x.run(0.6)

    def crouch_walking(x):
        x.say("crouch yes")
        x.run(0.3)
        x.say(f"velocity 0 {-crouch_walk:.4f}")
        x.run(1.6)
        x.say("velocity 0 0", "crouch no")
        x.run(0.5)

    def jump(vz):
        def build(x):
            if vz:
                x.say(f"velocity 0 {-vz:.4f}")
                x.run(0.5)
            x.ballistic(0.0, -vz, game.JUMP_SPEED, 0.0)
            x.run(0.4)
            x.say("velocity 0 0")
            x.run(0.5)
        return build

    def holding(item, walk_too=True):
        def build(x):
            x.say(f"holding {item}")
            x.run(0.8)
            if walk_too:
                x.say(f"velocity 0 {-walk:.4f}")
                x.run(1.2)
                x.say("velocity 0 0")
                x.run(0.4)
        return build

    def fall(x):
        x.say("at 0 4 0", f"velocity 0 {-walk:.4f}")
        x.run(0.4)
        x.ballistic(0.0, -walk, 0.0, 0.0, 4.0)
        x.say("velocity 0 0")
        x.run(0.8)

    def step_up(x):
        x.say(f"velocity 0 {-walk:.4f}")
        x.run(0.4)
        x.ballistic(0.0, -walk, game.JUMP_SPEED, 1.0)
        x.run(0.3)
        x.say("velocity 0 0")
        x.run(0.5)

    def drink_water(x):
        x.say("look 0 60", "hands drink_hands")
        x.run(1.8)
        x.say("hands none", "look 0 0")
        x.run(0.6)

    def once_with(item, clips, gap, pitch=0, hands=None):
        def build(x):
            x.say(f"holding {item}" if item else "holding none", f"look 0 {pitch}")
            x.run(0.4)
            for clip in clips:
                if hands is not None:
                    x.say(f"hands {hands}")
                x.say(f"once {clip}")
                x.run(gap)
            x.run(0.6)
        return build

    def struck(x):
        x.say("struck")
        x.run(1.2)

    def bow(x):
        x.say("holding tropalm:bow")
        x.run(0.6)
        x.say("hands draw power 1")
        x.run(1.2)
        x.say("hands draw power 1 loosed")
        x.run(0.6)
        x.say("hands none")
        x.run(0.6)

    def throw(item):
        def build(x):
            x.say(f"holding {item}")
            x.run(THROW_HELD)
            x.say("hands throw power 1")
            x.run(THROW_LOOSE - THROW_HELD)
            x.say("hands throw power 1 loosed")
            x.run(0.6)
            x.say("hands none")
            x.run(0.4)
        return build

    def guitar(x):
        x.say("holding tropalm:guitar")
        x.run(0.5)
        x.say("hands play")
        for _ in range(4):
            x.say("once pluck")
            x.run(0.4)
        x.say("hands none")
        x.run(0.6)

    def emotes(x):
        for emote in game.EMOTES:
            x.say(f"hands {emote}")
            x.run(1.6)
        x.say("hands none")
        x.run(0.4)

    def bed(x):
        x.say(f"at 0 {game.BED_REST:.4f} 0", "look 180 0", "lie yes")
        x.run(2.0)

    t.segment("stand", "standing, empty-handed", stand)
    t.segment("walk-forward", "walking ahead (north) at the walk's speed", walk_way(0.0, -walk))
    t.segment("walk-back", "walking backward, facing north", walk_way(0.0, walk))
    t.segment("strafe-left", "walking to the left, facing north (sidestep)", walk_way(-walk, 0.0))
    t.segment("strafe-right", "walking to the right, facing north (sidestep)", walk_way(walk, 0.0))
    t.segment("run", "running ahead at the sprint's speed", walk_way(0.0, -run_speed))
    t.segment("turn-walking", "walking while turning from north to east", turn_walking)
    t.segment("look-standing", "looking up and down standing", lambda x: sweep_look(x, False))
    t.segment("look-walking", "looking up and down walking ahead", lambda x: sweep_look(x, True))
    t.segment("crouch", "crouching and standing up", crouch)
    t.segment("crouch-walk", "walking crouched", crouch_walking)
    t.segment("jump", "a jump standing", jump(0.0))
    t.segment("jump-running", "a jump running", jump(run_speed))
    t.segment("walk-holding", "holding a sword, then walking with it", holding("tropalm:iron_sword"))
    t.segment("fall", "walking off a ledge four blocks high", fall)
    t.segment("step-up", "jumping up onto a block while walking", step_up)
    t.segment("drink-water", "drinking water from the hands, looking down", drink_water)
    t.segment("fishing", "casting the rod and reeling it in", once_with("tropalm:fishing_rod", ["cast", "reel"], 1.4))
    t.segment("place-block", "placing blocks, looking down 30", once_with("tropalm:oak_plank", ["use", "use"], 0.6, 30))
    t.segment("break-block", "swinging a pickaxe at a block", once_with("tropalm:iron_pickaxe", ["attack"] * 3, 0.35, 30))
    t.segment("attack", "swinging a sword", once_with("tropalm:iron_sword", ["attack", "attack"], 0.5))
    t.segment("get-hit", "a blow taken: the struck face", struck)
    t.segment("eat", "eating", once_with("tropalm:cooked_meat", ["eat"], 1.7))
    t.segment("drink", "drinking from a bottle", once_with("tropalm:water_bottle_clean", ["drink"], 1.7))
    t.segment("bow", "the bow carried, drawn to full, loosed", bow)
    t.segment("spear", "the spear carried, wound up and thrown: the wind-up a tenth of a second apart, the throw a "
              "thirtieth after the loose", throw("tropalm:stone_spear"), THROW_MOMENTS)
    t.segment("snowball", "a snowball wound up and thrown, as the spear", throw("tropalm:snowball"), THROW_MOMENTS)
    t.segment("guitar", "the guitar played, four notes", guitar)
    t.segment("emotes", "wave, clap, cheer", emotes)
    t.segment("bed", "lying in a bed, where the game lays a body", bed)
    return t.segments


SWEEP_PITCHES = [-89.99, -75, -60, -45, -30, -15, 0, 15, 30, 45, 60, 75, 89.99]

# The throw's segments (the owner, 2026-12-10: the throw looked wrong on every new skin, and the
# makers should be made to look at it): carried, then wound up from THROW_HELD, loosed at THROW_LOOSE
# (seconds after the settle), and drawn at every tenth of a second of the wind-up and at the frames
# after the loose where the arm goes over and down, so the whole motion is on the sheet.
THROW_HELD, THROW_LOOSE = 0.6, 1.2
THROW_MOMENTS = (0.3,) + tuple(round(THROW_HELD + 0.1 * i, 4) for i in range(6)) \
    + tuple(round(THROW_LOOSE + f / 60.0, 4) for f in (2, 4, 6, 8, 10, 12, 15, 18, 24, 30))

SWEEP_HELD = [
    ("nothing", None, None),
    ("a block", "tropalm:oak_plank", None),
    ("a sword", "tropalm:iron_sword", None),
    ("food", "tropalm:cooked_meat", None),
    ("the bow carried", "tropalm:bow", None),
    ("the bow drawn", "tropalm:bow", "hands draw power 1"),
    ("the spear carried", "tropalm:stone_spear", None),
    ("the spear wound up", "tropalm:stone_spear", "hands throw power 1"),
]


# --- drawing --------------------------------------------------------------------------------------

BG = (0.08, 0.09, 0.11)
INK = (0.92, 0.93, 0.95)
CODE_INK = (1.0, 0.82, 0.25)
SKY = (0.55, 0.70, 0.88)
GROUND_A = (0.36, 0.62, 0.30)
GROUND_B = (0.32, 0.56, 0.27)
STONE = (0.55, 0.55, 0.58)
BED = (0.70, 0.22, 0.22)
PILLOW = (0.92, 0.92, 0.88)
WOOD = (0.55, 0.38, 0.22)
TILE = (256, 144)
SS = 2
CAMERAS = ("fp", "rear", "front", "side")
CAMERA_WORDS = {"fp": "first person", "rear": "behind", "front": "in front", "side": "the side"}
_KEY_DIR = (-0.4472, 0.6708, -0.5872)
_FILL_DIR = (0.9234, 0.3078, 0.3078)


class Face(NamedTuple):
    corners: Tuple
    normal: Tuple
    color: Tuple
    alpha: float


class Painter:
    """The body, what it holds and the ground it stands on, as faces in the world, in blocks."""

    def __init__(self, game: Game, skin: Skin, folder: str = ITEMS):
        self.game, self.skin, self.folder = game, skin, folder
        self.meshes: Dict[str, list] = {}
        self.items: Dict[str, Optional[Skin]] = {}
        self.rules = skin.body.rules
        holders = skin.body.first_person_of()
        self.first_person = {n for n, _ in skin.body.parts} - skin.body.hidden_from_inside(holders, "forearms")
        self.holders = skin.body.holders()
        self.parents = dict(skin.body.parts)

    def mesh(self, model: CuboidyModel, name: str):
        key = (id(model), name)
        got = self.meshes.get(key)
        if got is None:
            rp = model.project.parts[name]
            m = merge_faces(build_mesh(rp.part, rp.palette))
            quads = len(m.positions) // 12
            got = []
            for f in range(quads):
                o = f * 12
                got.append((tuple((m.positions[o + 3 * c], m.positions[o + 3 * c + 1], m.positions[o + 3 * c + 2])
                                  for c in range(4)),
                            (m.normals[o], m.normals[o + 1], m.normals[o + 2]),
                            (m.colors[o], m.colors[o + 1], m.colors[o + 2]), m.alphas[f * 4]))
            self.meshes[key] = got
        return got

    def model_faces(self, model: CuboidyModel, poses, to_world, only=None) -> List[Face]:
        out = []
        for p in model.placements(poses):
            if not p.visible or (only is not None and p.name not in only):
                continue
            order = (0, 3, 2, 1) if p.mirrored else (0, 1, 2, 3)
            for corners, normal, color, alpha in self.mesh(model, p.name):
                world = [to_world(p.to_world(Vec3(*corners[c]))) for c in order]
                nw = p.normal_to_world(Vec3(*normal))
                out.append(Face(world, to_world(nw, direction=True), color, alpha))
        return out

    def item(self, key: str) -> Optional[Skin]:
        if key not in self.items:
            model = check.load_items(self.folder, [key]).get(key)
            self.items[key] = Skin(model, self.rules) if model is not None else None
        return self.items[key]

    def held_faces(self, player: Player, figure: Figure, pose, feet, yaw, from_inside: bool) -> List[Face]:
        """What is in the hand, where the game hangs it (EntityViews.RebuildHeld): on the seat named
        for it, on the palm or the grip, or floating before a body with neither."""
        m = player
        key = m.drawn_held
        if not key:
            return []
        info = player.items.get(key, {"kind": "model", "hold": "grip"})
        model = self.skin.model
        in_use = m.hands in (PLAY_CLIP, DRAW)
        carried = carry_clip(key)
        carried_now = bool(carried) and self.skin.has(carried) and not in_use
        seat = self.seat_of(key, in_use or carried_now)
        socket = PALM if info.get("hold") == "palm" and info.get("kind") == "model" and PALM in model.manifest.sockets \
            else HAND
        if seat:
            placed = next((p for p in model.placements(pose) if p.name == seat), None)
            if placed is None or not placed.visible:
                return []
            frame = placed.world
        elif socket in model.manifest.sockets:
            frame = model.socket_frames(pose).get(socket)
        else:
            frame = None
            fx, fy, fz = self.game.float_at
            rest = model.world_bounds(None)
            fz = min(fz, rest.min[2] - self.game.float_clear)
            frame = Frame(Vec3(fx, fy * figure.drawn_height_share(), fz), Quat(0.0, 0.0, 0.0, 1.0))
        if frame is None:
            return []
        to = self.to_world(feet, yaw)
        if info.get("kind") == "block":
            side = 16.0 * self.game.block_scale * (self.game.EYE_BLOCK_SHARE if from_inside else 1.0)
            lift = 16.0 * self.game.EYE_BLOCK_RAISE if from_inside else 0.0
            return self.cube(frame, side, lift, info.get("colour", "#b48a52"), to)
        led = self.item(key)
        if led is None:
            return []
        poses = figure.lead(led)
        k = self.game.package_scale
        # The item's own grip on the hand where it publishes one (EntityViews.PutUpHeldModel); the
        # palm holds by the origin.
        grip = None if info.get("hold") == "palm" else led.model.socket_frames(None).get(self.rules.grip_socket)
        back = Quat(0.0, 0.0, 0.0, 1.0) if grip is None else Quat(-grip.quat.x, -grip.quat.y, -grip.quat.z, grip.quat.w)
        gp = (0.0, 0.0, 0.0) if grip is None else (grip.pos[0] * k, grip.pos[1] * k, grip.pos[2] * k)

        def on_socket(p, direction=False):
            if direction:
                v = quat_rotate_vec3(back, Vec3(*p))
            else:
                v = quat_rotate_vec3(back, Vec3(p[0] * k - gp[0], p[1] * k - gp[1], p[2] * k - gp[2]))
            r = quat_rotate_vec3(frame.quat, v)
            return to(r, direction=True) if direction else to(Vec3(frame.pos[0] + r[0], frame.pos[1] + r[1],
                                                                   frame.pos[2] + r[2]))
        return self.model_faces(led.model, poses, on_socket)

    def seat_of(self, key: str, in_use: bool) -> str:
        name = key.split(":", 1)[-1]
        seat = self.game.seat_prefix + name if name else ""
        if seat not in self.parents:
            return ""
        if in_use:
            return seat
        at, steps = seat, 0
        while at is not None and steps <= len(self.parents):
            if at in self.holders:
                return seat
            at = self.parents.get(at)
            steps += 1
        return ""

    @staticmethod
    def to_world(feet, yaw):
        half = -yaw * DEG2RAD / 2.0
        turn = Quat(0.0, math.sin(half), 0.0, math.cos(half))

        def to(p, direction=False):
            r = quat_rotate_vec3(turn, Vec3(*p))
            if direction:
                return r
            return (feet[0] + r[0] / 16.0, feet[1] + r[1] / 16.0, feet[2] + r[2] / 16.0)
        return to

    def cube(self, frame, side, lift, colour, to) -> List[Face]:
        c = tuple(int(colour[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        h = side / 2
        out = []
        for axis in range(3):
            for sign in (-1, 1):
                n = [0.0, 0.0, 0.0]
                n[axis] = float(sign)
                u, v = [(1, 2), (2, 0), (0, 1)][axis]
                corners = []
                for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)) if sign > 0 else ((-1, -1), (-1, 1), (1, 1), (1, -1)):
                    p = [0.0, 0.0, 0.0]
                    p[axis], p[u], p[v] = sign * h, a * h, b * h
                    p[1] += lift
                    r = quat_rotate_vec3(frame.quat, Vec3(*p))
                    corners.append(to((frame.pos[0] + r[0], frame.pos[1] + r[1], frame.pos[2] + r[2])))
                out.append(Face(corners, to(quat_rotate_vec3(frame.quat, Vec3(*n)), direction=True), c, 1.0))
        return out


def ground_faces(feet, yaw: float, ledge: bool, step: bool, bed: bool) -> List[Face]:
    """The flat ground round the feet, a block to a tile; the ledge, the block stepped onto, and the
    bed under a body lying in it, in the body's frame."""
    out = []
    cx, cz = math.floor(feet[0]), math.floor(feet[2])
    for x in range(cx - 7, cx + 8):
        for z in range(cz - 7, cz + 8):
            colour = GROUND_A if (x + z) % 2 == 0 else GROUND_B
            out.append(Face([(x, 0.0, z), (x, 0.0, z + 1), (x + 1, 0.0, z + 1), (x + 1, 0.0, z)], (0.0, 1.0, 0.0),
                            colour, 1.0))
    if ledge:
        out += box_faces((-1.0, 0.0, -1.0), (1.0, 4.0, 1.0), STONE)
    if step:
        out += box_faces((-1.0, 0.0, -6.0), (1.0, 1.0, -1.8), STONE)
    if bed:
        to = Painter.to_world(feet, yaw)
        for (lo, hi), colour in ((Game.BED_MATTRESS, BED), (Game.BED_PILLOW, PILLOW), (Game.BED_FOOTBOARD, WOOD)):
            for face in box_faces(lo, hi, colour):
                out.append(Face([to(c) for c in face.corners], to(face.normal, direction=True), colour, 1.0))
    return out


def box_faces(lo, hi, colour) -> List[Face]:
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    return [
        Face([(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)], (0.0, 1.0, 0.0), colour, 1.0),
        Face([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], (0.0, -1.0, 0.0), colour, 1.0),
        Face([(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)], (0.0, 0.0, -1.0), colour, 1.0),
        Face([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (0.0, 0.0, 1.0), colour, 1.0),
        Face([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], (-1.0, 0.0, 0.0), colour, 1.0),
        Face([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], (1.0, 0.0, 0.0), colour, 1.0),
    ]


def shade(n) -> float:
    key = max(0.0, n[0] * _KEY_DIR[0] + n[1] * _KEY_DIR[1] + n[2] * _KEY_DIR[2])
    fill = max(0.0, n[0] * _FILL_DIR[0] + n[1] * _FILL_DIR[1] + n[2] * _FILL_DIR[2])
    return min(1.0, 0.42 + 0.42 * key + 0.22 * fill)


class Lens:
    """A camera as the game's: perspective, the profile's field of view, 16:9, its near plane; and
    the window of its frame a tile shows (all of it, or the part round the body)."""

    def __init__(self, game: Game, at, look, window=(0.0, 0.0, 1.0, 1.0)):
        self.at = at
        f = _norm(look)
        right = _cross(f, (0.0, 1.0, 0.0))
        if _length(right) < 1e-6:
            right = (1.0, 0.0, 0.0)
        self.right = _norm(right)
        self.up = _cross(self.right, f)
        self.forward = f
        self.near = game.near
        self.tall = math.tan(math.radians(game.fov) / 2)
        self.wide = self.tall * game.aspect
        self.window = window

    def view(self, p):
        d = (p[0] - self.at[0], p[1] - self.at[1], p[2] - self.at[2])
        return (_dot(d, self.right), _dot(d, self.up), _dot(d, self.forward))

    def frame_xy(self, v):
        """A point in view space to the whole frame, 0..1 from the left and from the top."""
        return (0.5 + v[0] / (v[2] * self.wide) / 2, 0.5 - v[1] / (v[2] * self.tall) / 2)


def draw(lens: Lens, faces: Sequence[Face], width: int, height: int) -> Framebuffer:
    fb = Framebuffer(width * SS, height * SS, SKY)
    w, h = fb.width, fb.height
    x0, y0, x1, y1 = lens.window

    def project(v):
        fx, fy = lens.frame_xy(v)
        return ((fx - x0) / (x1 - x0) * w, (fy - y0) / (y1 - y0) * h, -1.0 / v[2])
    at = lens.at
    translucent = []
    for face in faces:
        c0 = face.corners[0]
        if face.normal[0] * (c0[0] - at[0]) + face.normal[1] * (c0[1] - at[1]) + face.normal[2] * (c0[2] - at[2]) >= 0:
            continue
        poly = _clip_near([lens.view(c) for c in face.corners], lens.near)
        if len(poly) < 3:
            continue
        if face.alpha < 1:
            translucent.append((face, poly))
            continue
        _fill(fb, face, [project(v) for v in poly])
    for face, poly in sorted(translucent, key=lambda d: sum(v[2] for v in d[1]), reverse=True):
        _fill(fb, face, [project(v) for v in poly])
    return fb.downsample(SS)


def _fill(fb: Framebuffer, face: Face, verts) -> None:
    k = shade(face.normal)
    rgb = (face.color[0] * k, face.color[1] * k, face.color[2] * k)
    for i in range(1, len(verts) - 1):
        fb.fill_triangle(verts[0], verts[i], verts[i + 1], rgb, face.alpha)


def _clip_near(poly, near: float):
    out = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        a_in, b_in = a[2] >= near, b[2] >= near
        if a_in:
            out.append(a)
        if a_in != b_in:
            t = (near - a[2]) / (b[2] - a[2])
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, near))
    return out


def body_points(skin: Skin, pose, feet, yaw) -> List[Tuple[float, float, float]]:
    to = Painter.to_world(feet, yaw)
    out = []
    for p in skin.model.placements(pose):
        if not p.visible:
            continue
        size = skin.model.project.parts[p.name].part.size
        for x in (0, size.w):
            for y in (0, size.h):
                for z in (0, size.d):
                    out.append(to(p.to_world(Vec3(x, y, z))))
    return out


def pitch_words(pitch: float) -> str:
    whole = round(pitch)
    return "level" if whole == 0 else (f"up {-whole}" if whole < 0 else f"down {whole}")


def label(fb: Framebuffer, text: str, x: int, y: int) -> None:
    draw_text(fb, x, y, text, 1, INK)


def stamp(fb: Framebuffer, code: str, scale: int = 2) -> None:
    w = text_width(code, scale)
    x, y = fb.width - w - 6, 4
    fb.fill_rect(x - 3, y - 2, w + 6, 7 * scale + 4, (0.0, 0.0, 0.0))
    draw_text(fb, x, y, code, scale, CODE_INK)


def save(fb: Framebuffer, path: str) -> None:
    with open(path, "wb") as f:
        f.write(encode_png(fb.width, fb.height, bytes(fb.color)))


class Shot(NamedTuple):
    moment: Moment
    into: float
    eye_pose: Dict[str, Pose]
    seen_pose: Dict[str, Pose]
    eye_yaw: float
    seen_yaw: float
    eye_figure_held: List[Face]
    seen_figure_held: List[Face]
    cameras: Dict


def capture(player: Player, painter: Painter, m: Moment, start: float) -> Shot:
    eye, seen = player.eye, player.seen
    return Shot(m, m.seconds - start, dict(eye.pose), dict(seen.pose), eye.yaw, seen.yaw,
                painter.held_faces(player, eye.figure, eye.pose, m.feet, eye.yaw, True),
                painter.held_faces(player, seen.figure, seen.pose, m.feet, seen.yaw, False),
                player.cameras(m))


def tile_of(painter: Painter, shot: Shot, camera: str, window, scene) -> Framebuffer:
    m = shot.moment
    at, look = shot.cameras[camera]
    lens = Lens(painter.game, at, look, window)
    if camera == "fp":
        body = painter.model_faces(painter.skin.model, shot.eye_pose, Painter.to_world(m.feet, shot.eye_yaw),
                                   painter.first_person)
        faces = body + shot.eye_figure_held
    else:
        body = painter.model_faces(painter.skin.model, shot.seen_pose, Painter.to_world(m.feet, shot.seen_yaw))
        faces = body + shot.seen_figure_held
    return draw(lens, ground_faces(m.feet, m.yaw, *scene) + faces, TILE[0], TILE[1])


def sheet(painter: Painter, title: str, rows: List[Tuple[str, List[Tuple[str, Framebuffer]]]], code: str) -> Framebuffer:
    gap, head, side, lab = 6, 30, 92, 12
    cols = max(len(r[1]) for r in rows)
    width = side + cols * (TILE[0] + gap) + gap
    height = head + len(rows) * (TILE[1] + lab + gap) + gap
    fb = Framebuffer(width, height, BG)
    draw_text(fb, gap, 8, title, 2, INK)
    stamp(fb, code, 2)
    y = head
    for name, tiles in rows:
        label(fb, name, gap, y + lab + TILE[1] // 2)
        for i, (text, tile) in enumerate(tiles):
            x = side + i * (TILE[0] + gap)
            label(fb, text, x, y + 2)
            fb.blit(tile, x, y + lab)
        y += TILE[1] + lab + gap
    return fb


# --- what the play measures (measures.txt) ---------------------------------------------------------

class Measures:
    """The numbers beside the pictures, in the body's own voxels: per segment the clips the game asked
    for that the skin lacks, the highest point against a two-block ceiling, the parts through each
    other, and, where something is held to the face or the body lies down, how near the eye what is
    held comes and how high the body lies; per sweep the share of what is held first person shows."""

    CEILING = 32.0  # two blocks
    EYE_SEGMENTS = ("eat", "drink", "bow", "spear", "snowball", "place-block", "attack", "walk-holding")

    def __init__(self, game: Game, skin: Skin, items_folder: str):
        self.game, self.skin = game, skin
        self.rules = skin.body.rules
        self.body = check.Body(skin.model, self.rules)
        self.shown = check.shown_of(self.body)
        models = check.load_items(items_folder, list(self.rules.held_items))
        self.things = {key: check.thing_of(self.rules, key, models) for key in self.rules.held_items}
        self.parents = dict(self.body.parts)
        self.pieces: Dict[str, check.Piece] = {}
        self.solid: Dict[str, set] = {}
        for name, _ in self.body.parts:
            rp = skin.model.project.parts.get(name)
            if rp is None or name.startswith(self.rules.seat_prefix):
                continue
            cells = [(int(x), int(y), int(z)) for x, y, z in check._filled(rp.part)]
            if cells:
                self.pieces[name] = check.Piece(check.ONE, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.0, 0.0, 0.0),
                                                (rp.part.size.w, rp.part.size.h, rp.part.size.d), cells)
                self.solid[name] = set(cells)
        self.lines: List[str] = []
        self.eye_near: Dict[str, Tuple[float, str, float]] = {}

    def placed(self, pose):
        return {p.name: p for p in self.skin.model.placements(pose)}

    def joined(self, a: str, b: str) -> bool:
        return self.parents.get(a) == b or self.parents.get(b) == a

    def at(self, piece: check.Piece, placed) -> check.Piece:
        return piece._replace(turn=check._turn(placed.world.quat), at=tuple(placed.world.pos), scale=tuple(placed.scale),
                              pivot=tuple(placed.pivot))

    def through(self, pose) -> List[Tuple[int, str, str]]:
        """Pairs of parts not hung one on the other whose cells lie in each other: how many cells of
        the smaller lie in the larger, most first."""
        placed = self.placed(pose)
        boxes = {}
        for name, piece in self.pieces.items():
            p = placed.get(name)
            if p is None or not p.visible:
                continue
            w, h, d = piece.size
            pts = [check._placed(p, (x, y, z)) for x in (0, w) for y in (0, h) for z in (0, d)]
            boxes[name] = (self.at(piece, p), [min(c[i] for c in pts) for i in range(3)],
                           [max(c[i] for c in pts) for i in range(3)])
        names = list(boxes)
        out = []
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if self.joined(a, b):
                    continue
                (pa, la, ha), (pb, lb, hb) = boxes[a], boxes[b]
                if any(ha[k] <= lb[k] or hb[k] <= la[k] for k in range(3)):
                    continue
                small, big = (a, b) if len(pa.cells) <= len(pb.cells) else (b, a)
                ps, pg = boxes[small][0], boxes[big][0]
                solid = self.solid[big]
                n = 0
                for x, y, z in ps.cells:
                    lx, ly, lz = pg.local(ps.point((x + 0.5, y + 0.5, z + 0.5)))
                    if (math.floor(lx), math.floor(ly), math.floor(lz)) in solid:
                        n += 1
                if n:
                    out.append((n, small, big))
        return sorted(out, reverse=True)

    def top(self, pose) -> Tuple[float, str]:
        best = (-math.inf, "")
        for name, p in self.placed(pose).items():
            piece = self.pieces.get(name)
            if piece is None or not p.visible:
                continue
            w, h, d = piece.size
            for c in ((x, y, z) for x in (0, w) for y in (0, h) for z in (0, d)):
                y_ = check._placed(p, c)[1]
                if y_ > best[0]:
                    best = (y_, name)
        return best

    def eye_frame(self, segment: str, player: "Player", m: "Moment") -> None:
        """How near the eye what is held, or what first person draws of the body, comes this frame."""
        key = m.held
        thing = self.things.get(key) if key else None
        if thing is None or segment not in self.EYE_SEGMENTS:
            return
        in_use = m.hands in (PLAY_CLIP, DRAW) or m.hands == carry_clip(key)
        held = check.held_in(self.body, thing, player.eye.pose, in_use)
        eye = check.Eye(self.rules, -m.pitch)
        near = check.at_the_eye(eye, held, thing, self.shown, 4.0)
        if near is not None and (segment not in self.eye_near or near[1] < self.eye_near[segment][2]):
            self.eye_near[segment] = (m.seconds, near[0], near[1])

    def segment(self, seg: "Segment", player: "Player", shots: List["Shot"], start: float) -> None:
        s = self.skin
        missing = sorted(c for c in player.asked if not s.has(c) and not s.has(s.playable(c)))
        tops = [(self.top(sh.seen_pose), sh.into) for sh in shots]
        (high, part), into = max(tops) if tops else ((0.0, ""), 0.0)
        worst = (0, "", "", 0.0)
        for sh in shots:
            pairs = self.through(sh.seen_pose)
            if pairs and pairs[0][0] > worst[0]:
                worst = pairs[0] + (sh.into,)
        out = [f"{seg.name}: clips the game asked for and the skin lacks: {', '.join(missing) if missing else 'none'}",
               f"  highest point {high:.1f} ({part}, +{into:.2f} s), "
               + (f"{high - self.CEILING:.1f} over" if high > self.CEILING else f"{self.CEILING - high:.1f} under")
               + f" a ceiling two blocks up ({self.CEILING:.0f})"]
        out.append(f"  parts through each other: {worst[1]} and {worst[2]}, {worst[0]} cells of {worst[1]} inside "
                   f"{worst[2]} (+{worst[3]:.2f} s)" if worst[0] else "  parts through each other: none at the moments drawn")
        if seg.name in self.eye_near:
            t, what, gap = self.eye_near[seg.name]
            out.append(f"  nearest the first-person eye: {what}, {gap:.1f} voxels (+{t - start:.2f} s); the check warns "
                       f"under {self.rules.eye_reach:.1f}")
        if seg.name == "bed":
            out += self.bed_lines(shots)
        self.lines += out

    def bed_lines(self, shots) -> List[str]:
        b = self.rules.bed
        low = None
        for sh in shots:
            for name, p in self.placed(sh.seen_pose).items():
                piece = self.pieces.get(name)
                if piece is None or not p.visible:
                    continue
                w, h, d = piece.size
                for c in ((x, y, z) for x in (0, w) for y in (0, h) for z in (0, d)):
                    x, y, z = check._placed(p, c)
                    if -b["pillowSide"] <= x <= b["pillowSide"] and b["pillowFoot"] <= z <= b["pillowHead"]:
                        continue
                    if low is None or y < low[0]:
                        low = (y, name)
        if low is None:
            return []
        return [f"  lying, as the game hangs what hangs: the lowest corner off the pillow {low[0]:.1f} ({low[1]}), the "
                f"mattress's top at {b['top']:.0f}: " + ("in the air" if low[0] > b["top"] + b["slack"] else
                                                         "through the mattress" if low[0] < b["under"] - b["slack"]
                                                         else "on the mattress")]

    def sweep(self, title: str, rows: List[Tuple[str, List[float]]]) -> None:
        self.lines.append(f"{title}: the share of what is held first person shows, above the hotbar and not behind "
                          "what holds it, by pitch (" + ", ".join(pitch_words(p) for p in SWEEP_PITCHES) + ")")
        for words, shares in rows:
            self.lines.append(f"  {words}: " + " ".join(f"{share * 100:.0f}" for share in shares))

    def share(self, player: "Player", m: "Moment") -> float:
        key = m.held
        thing = self.things.get(key) if key else None
        if thing is None:
            return 0.0
        in_use = m.hands in (PLAY_CLIP, DRAW) or m.hands == carry_clip(key)
        held = check.held_in(self.body, thing, player.eye.pose, in_use)
        return check.seen_share(check.Eye(self.rules, -m.pitch), held, self.shown, 1.0)


def play(skin_path: str, out_dir: str, rules: check.Rules, only: Optional[List[str]], moments: int,
         code: Optional[str], items_folder: str = ITEMS) -> int:
    try:
        model = check.load_body(skin_path)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        print(f"[play] {skin_path}: not read: {e}")
        return 2
    started = clock.time()
    game = Game(rules.profile)
    skin = Skin(model, rules)
    items = load_items()
    painter = Painter(game, skin, items_folder)
    measures = Measures(game, skin, items_folder)
    report = check.check(model, rules, check.name_of(skin_path), check.load_items(items_folder, list(rules.held_items)))
    measures.lines += ["the check, as check.py prints it:"] + ["  " + line for line in check.lines(report, skin_path, rules)[1:]] + [""]
    code = code or "".join(random.SystemRandom().choice(run_letters()) for _ in range(4))
    os.makedirs(out_dir, exist_ok=True)
    played: List[str] = []
    missing = sorted({k for k, v in items.items() if v["kind"] == "model" and painter.item(k) is None})
    if missing:
        print("[play] not drawn, not in items/ beside the kit: " + ", ".join(missing))
    pages = 0
    segments = timeline(game)
    for index, seg in enumerate(segments, 1):
        if only and seg.name not in only:
            continue
        player = Player(game, skin, items)
        lines = [line.split() for line in ["rate 60"] + seg.lines]
        settle_frames = int(round(0.6 * Timeline.RATE))
        total = seg.frames - settle_frames
        wanted = ({settle_frames - 1 + max(1, round(at * Timeline.RATE)) for at in seg.moments} if seg.moments
                  else {settle_frames - 1 + max(1, round(total * (i + 1) / moments)) for i in range(moments)})
        shots: List[Shot] = []
        start = settle_frames / Timeline.RATE
        scene = (seg.name == "fall", seg.name == "step-up", seg.name == "bed")
        for words in lines:
            said = player.take_line(words)
            if said is None:
                continue
            for _ in range(int(words[1])):
                m = player.step()
                measures.eye_frame(seg.name, player, m)
                if m.frame in wanted:
                    shots.append(capture(player, painter, m, start))
                    played.append(f"{seg.name} +{m.seconds - start:.2f} s: eye {m.clips['eye']} | seen {m.clips['seen']}")
        measures.segment(seg, player, shots, start)
        rows = []
        for camera in CAMERAS:
            window = (0.0, 0.0, 1.0, 1.0)
            if camera != "fp":
                points = []
                for shot in shots:
                    lens = Lens(game, *shot.cameras[camera])
                    points += [(lens, p) for p in body_points(skin, shot.seen_pose, shot.moment.feet, shot.seen_yaw)]
                window = union_window(points, game)
            tiles = []
            for shot in shots:
                text = f"+{shot.into:.2f} s / {shot.moment.seconds:.2f} s / {pitch_words(shot.moment.pitch)}"
                tiles.append((text, tile_of(painter, shot, camera, window, scene)))
            rows.append((CAMERA_WORDS[camera], tiles))
        fb = sheet(painter, f"{index:02d}-{seg.name} -- {seg.what}", rows, code)
        save(fb, os.path.join(out_dir, f"{index:02d}-{seg.name}.png"))
        pages += 1
    for moving in (False, True):
        name = "sweep-walking" if moving else "sweep-standing"
        if only and name not in only:
            continue
        save(sweep(game, skin, items, painter, moving, code, measures), os.path.join(out_dir, name + ".png"))
        pages += 1
    with io.open(os.path.join(out_dir, "play.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(played) + "\n")
    with io.open(os.path.join(out_dir, "measures.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(measures.lines) + "\n")
    print(f"play: {pages} page(s) in {out_dir} ({clock.time() - started:.0f} s); look at each: its corner carries "
          "a code of four letters, new each run and written nowhere else")
    return 0


def union_window(points, game: Game):
    xs, ys = [], []
    for lens, p in points:
        v = lens.view(p)
        if v[2] < lens.near:
            continue
        fx, fy = lens.frame_xy(v)
        xs.append(fx)
        ys.append(fy)
    if not xs:
        return (0.0, 0.0, 1.0, 1.0)
    lo_x, hi_x, lo_y, hi_y = min(xs), max(xs), min(ys), max(ys)
    tall = min(1.0, max(1.0 / 3.0, max(hi_y - lo_y, hi_x - lo_x) + 0.08))
    cx, cy = (lo_x + hi_x) / 2, (lo_y + hi_y) / 2
    x0 = clamp(cx - tall / 2, 0.0, 1.0 - tall)
    y0 = clamp(cy - tall / 2, 0.0, 1.0 - tall)
    return (x0, y0, x0 + tall, y0 + tall)


def sweep(game: Game, skin: Skin, items, painter: Painter, moving: bool, code: str,
          measures: Optional[Measures] = None) -> Framebuffer:
    """The first-person look from straight up to straight down, a row for each thing held."""
    walk = float(game.WALK_SPEED)
    rows = []
    shared: List[Tuple[str, List[float]]] = []
    for words, item, hands in SWEEP_HELD:
        player = Player(game, skin, items)
        lines = ["rate 60", "look 0 -89.99", f"holding {item}" if item else "holding none"]
        if hands:
            lines.append(hands)
        if moving:
            lines.append(f"velocity 0 {-walk:.4f}")
        for line in lines:
            player.take_line(line.split())
        for _ in range(60):
            player.step()
        tiles = []
        shares = []
        for pitch in SWEEP_PITCHES:
            player.take_line(["look", "0", f"{pitch}"])
            for _ in range(15):
                m = player.step()
            if measures is not None and item:
                shares.append(measures.share(player, m))
            shot = capture(player, painter, m, 0.0)
            text = f"{pitch_words(pitch)} / {m.seconds:.2f} s"
            tiles.append((text, tile_of(painter, shot, "fp", (0.0, 0.0, 1.0, 1.0), (False, False, False))))
        rows.append((words, tiles))
        if shares:
            shared.append((words, shares))
    title = ("sweep-walking -- walking ahead" if moving else "sweep-standing -- standing") \
        + ", first person, the look from straight up to straight down (degrees)"
    if measures is not None:
        measures.sweep(title.split(",")[0], shared)
    return sheet(painter, title, rows, code)


def run_letters() -> str:
    return "ACDEFHJKLMNPRTUVWXY"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="play.py", description="Play a skin through Tropalm's real play, and draw it.")
    parser.add_argument("body", help="the body, one .json file")
    parser.add_argument("--out", help="where the sheets go (default: out/play beside the body)")
    parser.add_argument("--only", help="draw only these segments (names, comma-separated; sweep-standing, "
                                       "sweep-walking for the sweeps)")
    parser.add_argument("--moments", type=int, default=8, help="moments a segment's sheet shows (default 8)")
    parser.add_argument("--dump", metavar="SCRIPT", help="play the script and print every frame, as the game's dump")
    parser.add_argument("--profile", default=check.PROFILE, help="the game's skin-profile.json")
    parser.add_argument("--items", default=ITEMS, help="the held items' models (default: items/ beside the kit)")
    args = parser.parse_args(argv)
    rules = check.load_rules(args.profile)
    if args.dump:
        return dump(args.body, args.dump, rules)
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.body)), "out", "play")
    only = [s.strip() for s in args.only.split(",")] if args.only else None
    return play(args.body, out, rules, only, max(1, args.moments), None, args.items)


if __name__ == "__main__":
    sys.exit(main())
