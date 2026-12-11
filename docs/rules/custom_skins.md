# Skins

For whoever makes a skin a person can wear from the look editor's Skins tab: the
sample makers today, players later. Written in English, like the asset briefs, because it is
handed to makers. A skin is one file with its own shape, colours and motion; "body" here is the
one it dresses, the person's, that walks, holds things and sleeps in the world.

A skin is free in its shape, its colours, its motion and **how it holds things**: a hand, a
beak, a tail wrapped round the hilt, a wing are all fine ways to hold a sword. The rules below
say what a player sees the body do, and the few names a skin may choose to answer to. A skin
that breaks one still loads; the game draws what it can, and the skin check (section 9) says
what it found.

A skin is the one thing a player brings. Hairs, outfits, shoes and faces are the ones the game
ships, chosen on their tabs for the standard skin; none is taken in on its own. The standard skin with another hair is a
skin: copy the standard skin's JSON from its card (its "..." menu, Copy the skin's JSON), have an AI
make the skin from it, and load that.

The copy is the standard skin as it is seen: the hair, outfit, shoes and face it wears and the
colours chosen for it are parts of the file, their cells still marked with their regions
(section 8). A skin made from it is worn as it was made, as every skin is (section 8): the game
hangs nothing on it, and its colours are the ones in the file. A skin somebody brought is copied
exactly as it was loaded.

## 1. The file

- One Cuboidy file (0.11, or 0.12 to carry the game's own fields, 3.1), every part's shape
  written inline (SPEC 6.13), the palette inline. The one files the game writes (the editor
  button, the kit) say 0.12.
  A manifest that points at other files is refused (`CuboidySkinImport`, Not one file).
  A skin already kept is read alone: the game opens that one file and nothing it names, and one
  that names a file is drawn as the standard skin (`CuboidyPackages.Read`, Cuboidy
  `ReferenceScope.None`; 2026-12-03).
- **At most 2 MB** to load (`SkinStore.MaxContentBytes`). **Keep it to 680 KB**: the editor on
  cuboidy.com writes a file back indented, about three times larger.
- It travels compressed, and **at most 256 KB** so (`SkinStore.MaxCarriedBytes`): a skin of
  drawn shapes compresses eight to eleven times, one whose every cell is a colour picked at
  random under three, and the host refuses it past that. Taking it in refuses it too, saying
  how much it weighs compressed (`SkinCarriage.Travels`).
- Stand on y = 0, centred on x = 0, z = 0, facing -Z, 16 voxels a block (`EntityViews`).

## 2. Size against the box

The body is drawn over a person's collision box, which does not change with the model
(`tropalm:agent` in `content/tropalm/entities.json`): **10 wide, 28.8 tall, 9.6 deep** in voxels (0.625 x 1.8 x 0.6 blocks). The
**eye is at 21.6** (1.35 blocks) on the body's own vertical axis, and the first-person camera
stands there, not in the model's head. Crouching, the box is 23.2 tall and the eye comes down
by the same 5.6.

### 2.1 Limits

Every screen draws a skin somebody brought, so the game counts it before drawing it and draws
the **standard skin** in its place, on every screen, the wearer's own included, when it is past
any of these (`Tropalm.Render.Figures.SkinLimits`):

| limit | at most | what is counted | the standard skin / the largest sample |
|---|---|---|---|
| faces | 65,536 | faces the parts show: a cell's face against the air or a see-through cell of another colour | 1,074 / 2,766 (the cat) |
| parts | 64 | parts in the manifest | 19 / 25 (the cat) |
| depth | 32 | parts in one chain, each hung on the one before, the top one counted | 5 / 5 |
| reach | 64 voxels (4 blocks) | how far any corner of any part is from the feet, at rest and in every clip at every instant a part keys and three between each two, scale and pos keys included | 28.5 / 33.0 (the seahorse) |

The Skins tab's card wears the warning triangle and names the limit and the count, the skin check
(section 9) gives one fault line a limit (`skin-limit`), and taking the skin in says the same.
The skin is kept and can be worn; it is simply not drawn as made.

Faces are what a screen pays for: a checkerboard shows every face of every cell, a solid block
only its outside. Two clips laid over each other (the look over a walk) can reach a little
further than either alone; each clip is held to the limit on its own.

## 3. Names a skin may answer to

None is required. Each one a skin has brings what the right-hand column says, and nothing else
looks at part names.

| name | what the game does with it |
|---|---|
| `head` | A skin with no `look` clip has it pitched with the look, and it is then that skin's head (5.2). The game hangs no hair and draws no face on it: a skin is worn as it was made (section 8) |
| `foot-r`, `foot-l` | **Footsteps**, on a skin that gives no part a `stepAt` (3.1): the walk puts the right down at the start of its stride and the left halfway, and the step sounds from the ground under that foot (`FigureRig.DefaultSteps`). Each one the body has sounds |
| `arm-r` | **The game turns it with the look** while the body stands, walks or falls, if `hand-r` hangs under it and the body's look clips move nothing from `hand-r`'s part up (`FigureRig.TurnsArmWithLook`), as the person's. A held block raised before the eye in first person and a blow's flinch turn it on any skin |
| `held_<item>` | A **seat**: where that item is hung instead of the hand (`held_bow`, `held_guitar`; `HeldItemRoute.SeatOf`). Under a part a hand socket is on, it holds the item whenever it is held; anywhere else, only while a clip that plays, draws or carries the item plays (`play`, `draw`, `hold_<item>`), and that clip puts the seat where the hand holding the item is |
| `hair...`, `outfit...` | The body's own hair and outfit sets: the first of each family, in the file's order, is drawn and the others are hidden |

**A seat is shown while its part is shown.** What a seat holds hangs on the seat's own place (its
pivot and its turn), and the game draws it only while the pose draws that part. A seat that is
hidden at rest (`"visible": false`) and that no clip shows (`"visible": true` keyed on it) hides
what it holds: the bow or the guitar on it is drawn on no screen, the wearer's own included. A
seat has nothing of its own to draw, so leave it shown and give it one empty cell
(`"size": [1, 1, 1]`, `"voxels": [["."]]`); a one-cell part of a fully see-through colour does as
well. A clip that keys `visible` on a seat shows and hides what it holds along with it.

### 3.1 Saying it on the part

A part may carry the game's own fields under `extensions.tropalm` (Cuboidy SPEC 6.16). Every
field is optional; a skin without them is drawn and heard as the names above say.

```json
{"name": "tail-tip", "parent": "tail-2", "geometry": {...},
 "extensions": {"tropalm": {"firstPerson": true, "stepAt": 0.5}}}
```

| field | value | what the game does with it |
|---|---|---|
| `firstPerson` | `true` or `false` | **First person draws this part** and what hangs under it, with the seats and what is held (4). Mark every part you want seen: once any part is marked, only the marked ones are drawn. A skin that marks none is drawn by the parts its hand sockets are on |
| `stepAt` | a number from 0 to 1, or a list of them | **This part lands** at that share of the walk's stride, 0 its start and 1 its end (which is its start again), and a step sounds from the ground under its pivot. A list is a step at each place in it, for a part that lands more than once a stride (`[0, 0.5]`). The walk and the sidestep share the stride; backwards and to the left, each runs the other way round from its middle. Once any part has one, only those parts sound; a skin that gives none steps on `foot-r` and `foot-l` (3) |
| `shade` | `"voxel"`, `"smooth"` or `"cel"`, or `{"style": ..., "tones": ..., "shadow": ...}` | **Which of the game's shading styles lights this part**, and every part hung under it that says none of its own (3.2) |
| `hang` | `true`, or `{"when": ..., "clear": [...]}` | **This part hangs** from its pivot whatever the clips turn the parts above it to, and keeps out of the parts `clear` names (3.3) |

### 3.2 Shading styles

The game provides three ways to light a part. A skin chooses one per part with `shade`; it
cannot bring a shader of its own.

| style | how the part is lit |
|---|---|
| `voxel` | Each face by its own facing, as the world's blocks are: tops bright, sides darker. Every step carved into a rounded part shows as a light or dark line. What a part that says nothing, under a part that says nothing, gets |
| `smooth` | As **one smooth surface**: the rounded shape (an ellipsoid) that fills the box round the part's voxels. The outline stays the voxels'; only the light changes, so a cheek or a nose carved in small steps no longer lights as stripes |
| `cel` | `smooth`, with the light **stepped into a few flat tones**, as an anime drawing is coloured. `"tones"`: how many, a whole number from 2 to 4 (2 when unsaid). `"shadow"`: a colour `"#rrggbb"`, every channel from `80` to `ff`, that the darkest tone is multiplied by (the tones between by part of it, the brightest by none; white, the default, tints nothing). The floor keeps a shade at half its light or more, so it never goes black and a colour the player chose still reads |

```json
{"name": "head", "extensions": {"tropalm": {"shade": "smooth"}}}
{"name": "skirt", "extensions": {"tropalm": {"shade": {"style": "cel", "tones": 3, "shadow": "#c8a0b4"}}}}
```

**A part that says no `shade` is lit as the part it hangs on, by that part's surface.** Eyes,
a mouth and brows hung on a `smooth` head say nothing, and are lit as the head's surface where
they sit, so a thin painted eye does not light as a little ball of its own. A part with its own
rounded shape (an arm, a leg, a strand of hair, a skirt) says its own style, so it rounds on
its own box rather than on its parent's; hair hung on a smooth head that should stay blocky
says `"voxel"`. For one look across the whole skin, give every part with its own shape the
same style.

What to expect:

- The surface fills the part's box, so a part shaped like a box (a square sleeve, a boxy coat)
  lights like a cushion: its flat front bright in the middle and darker toward its edges.
- Where two parts each with their own surface meet (a head on a neck, an arm on a torso), the
  light can differ across the seam.
- `smooth` and `cel` parts are drawn with every voxel face kept apart rather than merged, so
  they cost more vertices: a whole skin is meshed again once when it first appears, and nothing
  more per frame than a `voxel` body (a `cel` part adds one step per pixel).

A `shade` the game cannot read (a style it does not have, `"tones": 5`, a shadow darker than
`#808080` in any channel, a key other than the three) lights the part `voxel`, and its parts
that say nothing with it; the skin check names it in a note (9).

### 3.3 Hanging parts

Long hair hung on the head turns with the head: looking down, it points forward into the neck;
looking up, it lifts off the back. A part that says `hang` does not: after every clip, the game
turns it about its own pivot so that it hangs at the slant it has at rest, from wherever the parts
above it have carried its pivot. It follows the head's place, not its tilt.

```json
{"name": "hair-back", "parent": "head", "extensions": {"tropalm": {"hang": {"clear": ["torso"]}}}}
{"name": "braid", "parent": "head", "extensions": {"tropalm": {"hang": {"when": "always", "clear": ["torso"]}}}}
```

| key | value | what the game does with it |
|---|---|---|
| (the field itself) | `true` | Hangs while the body stands upright, keeps out of nothing |
| `when` | `"upright"` (when unsaid) or `"always"` | **When it hangs.** `upright`: in full while the part at the top of its chain (the hips, mostly) is tipped up to 30 degrees from how it stands at rest, not at all from 60, eased between; lying down (`lie`, `sleep`), the body's own clips pose it, so key it there as it should lie. `always`: however the body lies |
| `clear` | a list of part names | **The parts it keeps out of**: where it would go into one, it swings outward, level and away from the part it hangs on, by as little as gets it out, up to 90 degrees |

- **Hang it by its top.** Put the part's pivot where it should hinge (the nape for hair, at the
  cap's lower edge), hang it on the part it moves with (`head`), and give it one row of cells
  above the pivot, inside the cap, so no gap opens when it swings. The game keeps the turn about
  its own length, so it still faces where the head faces.
- **Its own clips still play under it**, but its slant is the game's: a key that tilts it is
  replaced. Keying hair against the head in `look` is not needed.
- **Never below the body.** Either way, it stops where it would first go below the lowest point
  of the rest of the body. Hair that hangs `always` comes down onto the floor or the bed the body
  lies on and lies there, rather than going into it.
- **`clear` is measured on the rounded shape** filling each named part's box (the shape `smooth`
  lights by), drawn in by half a voxel so that touching is not inside. For hair, name the torso:
  leaning forward in a crouch, the hair then lies on the back rather than in it.
- **What starts inside stays inside.** Cells that are already inside a part it clears in the rest
  pose are never pushed out of it. The check counts them in a note (9).
- **The root cannot hang**, a name in `clear` that is no other part of the body is left out, and
  a `hang` the game cannot read (a `when` it does not know, a key other than the two) leaves the
  part as its clips pose it; the check names each in a note (9).
- It is the same on every screen, from the pose alone, and costs a few microseconds a skin.

The model itself carries none of the game's fields. A `profile` under its `extensions.tropalm`,
the stamp skins carried until 2026-12-09, is passed over without a word; any other field there
is named in a note (9).

A value of the wrong type or out of range is left out (a `shade` lights its part `voxel`, 3.2), and so is a field the game does not
read (a misspelt `firstperson` or `stepat`, or a part's field put on the model); the skin check
names each in a note (9). The skin
loads all the same.

## 4. Holding things

- **Publish `hand-r`**, a socket on whatever the body holds things with (`"sockets": {"hand-r":
  {"part": "beak", "socket": "grip"}}`). Everything held hangs on it: a tool by the point its
  grip closes on, food and things that rest on a palm by the middle of their bottom
  (`docs/rules/item_orientation.md`). A skin may also publish `palm-r` for those. The part
  must declare the socket it is published as: one it does not declare is no socket, and the
  body holds as a skin with none does (the check says so in a note).
- **A skin with no `hand-r`** (and no seat for the item, 3) **holds what it holds floating in
  front of it**, where the person holds a thing: 4 right of its axis, 16.9 up and 9 forward
  (the standard skin's grip looking level), or 2 in front of the body's own front where the
  body reaches further forward than that. The item's grip (or its origin) is on that point,
  turned the way the standard skin holds that item at that moment: the bow upright with its
  string outside, and turned and canted into the draw while it is drawn. It turns with the
  body, not with the look's pitch, and comes down with the crouched box (to 23.2/28.8 of its height). The item's own clips play there as in a hand:
  the bow bends and looses by its own `draw`. First person shows it at the same place.
- **Turn the socket so that in the carry its +Y is up and its -Z forward**: items are drawn as
  held, so a socket standing straight stands every item straight.
- **The carry** is `idle_hold`, `walk_hold` and `fall_hold` if the body has them, and `idle`,
  `walk` and `fall` while it holds something if not (5). **A skin carries an item its own way**
  with a clip named `hold_<item>` (`hold_bow` for the bow): laid on the hands, over the carry,
  while it holds that item and its hands do nothing else with it, so it keys only what carries
  the item, and a seat for it (3) holds the item while it plays.
- **What is held follows the look** by the body's own `look_hold` (5.2), or by `look` without
  one; on a skin whose hand hangs under `arm-r`, by the game turning that arm (section 3).
- **First person shows the parts the body marks `firstPerson` (3.1)**, or, where it marks none,
  the parts the hand sockets are on, with what hangs under them and the seats, and nothing else
  of the body. Where what is held, or what holds it, is in view is **the maker's choice**: the
  hotbar already says what is held. **But where the standard skin shows what it holds, a skin
  shows some of its own**: a block, a sword, food, the bow carried and drawn, the spear carried
  and wound up, standing and walking, at every pitch of the look where the standard skin shows a
  fifth or more of the thing, a skin shows at least 2 in a hundred of the thing's cells in the
  frame, above the hotbar and not behind what holds it; less, and the skin check warns
  (`held-out-of-view`, section 9). **Nothing held, and nothing first person draws of the body,
  comes into the eye**: nearer the eye than 1.2 voxels, a voxel and a half of the camera's near
  plane, the view is filled by it, seen from inside or from its very surface; the check warns of
  it in the carry at any pitch and while eating, drinking, drawing and winding up (`in-the-eye`).
  The person's: its fist in the lower right, the grip 24 degrees right of and 28 below the middle
  of the view looking level, 7.7 voxels from the eye at the nearest.

## 5. Clips

Clips are found by name. **Only the `_hold` variants fall back** (to the clip without the
suffix, `LocomotionClips.Fallback`). Every other clip that is missing leaves the body in its
rest pose (a base clip), or does nothing (a one-shot or a hands clip).

| clip | when the game plays it | layer | length | if missing | on |
|---|---|---|---|---|---|
| `idle` | standing still | base, loop | 4.0 | rest pose | every skin |
| `walk` | moving over the ground; run faster with speed | base, loop | 0.8, right foot down at 0, left at half | slides at rest | every skin |
| `fall` | off the ground | base, loop | 0.6 | rest pose in the air | every skin |
| `idle_hold`, `walk_hold`, `fall_hold` | the same, something held | base, loop | as the base | the base clip | `hand-r` only |
| `sidestep` | moving to the side or backward, blended into the walk | base, loop | 0.6 | the walk | every skin |
| `sidestep_hold` | the same, something held | base, loop | 0.6 | `sidestep` | `hand-r` only |
| `sleep` | after two minutes of nothing | base, loop | 3.6 | stands at rest | every skin |
| `lie` | in a bed (5.5) | base, loop | 3.6 | stands at rest in the bed | every skin |
| `attack` | every swing: a blow, a block broken | one-shot | 0.32 to 0.5 | nothing moves | every skin |
| `use` | a use or an interact with no motion of its own: a block put down, a torch, a seed, a can, a lever, a door, a chest | one-shot | 0.25 or less | nothing moves | every skin |
| `eat` | a meal begun (`EatingComponent`) | one-shot | **1.3** (26 ticks) | nothing moves | every skin |
| `drink` | a drink begun with something held | one-shot | **1.4** (28 ticks) | nothing moves | every skin |
| `drink_hands` | a drink from the water with nothing held | hands | **1.4** | the arms go on walking | every skin |
| `wave`, `clap`, `cheer` | the emotes, from the wheel or a companion | hands | 1.6, 1.6, 1.5 | the arms go on walking | every skin |
| `cast`, `reel` | a fishing rod cast and pulled in | one-shot | 0.5, 0.35 | nothing moves | `hand-r` only |
| `draw` | a bow drawn and loosed, once through | hands | 1.0, full draw at 0.5, when the arrow leaves; held at 0.5 while a person keeps the button down (BOW-RELEASE1, 2026-12-05) | the arms go on walking | `hand-r` only |
| `hold_bow` | a bow carried, the hands free of anything else: the carry the draw starts from and ends on | hands loop | any | it carries the bow in `idle_hold` like anything it holds | `hand-r` only |
| `play`, `pluck` | playing the guitar, each note | hands loop, one-shot | 1.0, 0.18 | the arms go on walking | `hand-r` only |
| `throw` | a spear wound up and thrown, once through: the arm up with the spear over the head, tip ahead, then forward over the shoulder and back to the carry (`ThrowComponent`) | hands | 1.0, wound up full at 0.5, when the spear leaves; held at 0.5 while a person keeps the button down (SPEAR-CHARGE1, 2026-12-06) | the arms go on walking | `hand-r` only |
| `crouch` | crouching (5.1) | over every layer above, under the look | one instant | squashed to the crouched box's height | every skin |
| `look` | always: its clock is the pitch (5.2) | last | 1.8 | a part named `head` pitched up to 48 either way | every skin |
| `look_hold` | the same, something held (5.2) | last | 1.8 | `look` | `hand-r` only |
| `blink` | a blink every few seconds, held at its middle while the body sleeps or lies (5.3) | face, last of all | the body's own (0.15) | the eyes never shut | every skin |
| `talk` | always: its clock is how far open the mouth is (5.3) | face, last of all | **1.0** | nothing of it moves as it talks | every skin |
| `face_hurt` | each blow the body takes, once through from the blow, from its start again at the next (5.3) | face, over `blink`, for the eyes | its own | no face is made | every skin |
| `face_happy` | a line said `delighted`, looped while it is said; a cheer or a clap, once through from its start, gone when the emote ends (5.3) | face, over `blink`, for the eyes | its own | no face is made | every skin |
| `face_angry` | a line said `angry`, looped while it is said (5.3) | face, over `blink`, for the eyes | its own | no face is made | every skin |
| `face_sad` | a line said `sad`, looped while it is said (5.3) | face, over `blink`, for the eyes | its own | no face is made | every skin |

**No clip is required, and every clip is worth making.** Each is played by something a person or
a companion does in play; a skin without one does not do that motion: it stands still where it
should eat, swing or wave, or does what the "if missing" column says in its place, and it works
all the same. The skin check gives every clip missing the same warning (9), so a maker sees each
motion that is not there. The clips marked "`hand-r` only" are played with something in the
hand: a skin with no `hand-r` holds what it holds floating in front of it (4), where those clips
move nothing that holds it, so the check says nothing of them on it. A skin without `hand-r`
that has them plays them as any skin does.

**A clip may be a copy of another** where the same motion is right for the body: `idle_hold`
the same as `idle` for a skin that carries in its beak, `sidestep` the same as `walk` for one
that hops either way, `walk_hold` the same as `walk`. The game asks that the clip be there, not
that it differ. Make each one its own only where the body would look wrong in the copy.

**The bow and the guitar hang on `hand-r`** unless the body has a seat for them (3): `draw`,
`play` and `pluck` move what holds, and the item moves with it. A seat is how a skin poses the
item apart from the hand (the guitar across the chest, the bow turned at the wrist); it is the
body's choice, not asked for. On a skin with neither they float (4).

**A skin may carry the bow its own way and draw it from there**: `hold_bow` carries it, and a
`held_bow` seat on the body rather than under a forearm (3) is placed by `hold_bow` and `draw`
where the hand holding the bow is, key by key (`pos` and `rot`), so the bow may pass from one
hand to the other. The standard skin carries it low at its right side pointing forward, its
string toward the body; as it raises it, the left hand takes it, the right draws the string to
the right jaw, and the bow stands to the right of the crosshair with its top 15 degrees to the
right. While a bow is drawn both hands are fists, wherever its seat is. **Make `draw` start and
end on `hold_bow`'s pose**, and finish coming down by 0.9 s: the game ends the draw half a
second after the arrow leaves and lays `hold_bow` again at once.

**On `hand-r` the bow is carried upright**: its string outside the fist (`+X`) and its arrow
pointing left (`-X`) while the socket is turned as the carry asks (4), since the bow is drawn as
the right hand holds it (`item_orientation.md`, rule 1). **Turn it in `draw` so the arrow points
forward**, where the body looks. A limb with no wrist holds the arrow across itself, so a skin
that draws with the limb across its front turns the bow half round about its own up on a
`held_bow` seat at the grip while it raises it. How it is turned is the maker's: the check
measures where the arrow on the string points at full draw (0.5 s into `draw`, laid over
`idle_hold`, looking level), and past 20 degrees from where the body looks tells it in a note and
a line of the card (9), not a fault. A skin whose bow floats is not measured: the game turns it.

**What is held plays its own clips by the world's**: while the body draws, the bow plays its
own `draw` (its limbs bend, the arrow sits on the string and leaves it), whether or not the
body has a `draw` of its own, on a hand, a seat or floating.

**A clip missing is a warning, every one alike.** The motion does not play (the "if missing"
column says what the body does instead), and the skin works, so it is not a fault. An update
that plays a new clip, a new emote, puts that warning on every skin without it.

- **A one-shot or a hands clip names only the parts it moves**; the parts it leaves out go on
  with the clip under it (`FigureAnimator.Lay`).
- **`attack`, `use`, `eat`, `drink`, `cast`, `reel`, `draw` and `throw` start and end on the carry**:
  they are laid over a skin holding something. **`throw` is wound up by 0.5 and stands still from
  a little before it to 0.5** (the game stops its clock at 0.5 while the button is held, so the
  pose there must not be on its way anywhere); the spear leaves at 0.5 and the arm comes forward
  after it. While it is wound up, the spear points ahead, toward where it is thrown, not back:
  the spear is held across the hand, tip down (`item_orientation.md`), so the arm raised over the
  head points the tip ahead.
- **In `draw` and `throw`, the release can come at any point of the wind-up, and the
  follow-through starts from the release key (0.5).** A person who lets go before full pull, and
  a companion drawing at less than full power, let go part-way: on the frame the thing leaves,
  the game puts the clip at 0.5, blending from the pose it was in over 0.04 s, and plays the rest
  from there at the clip's own pace. What the bow plays by its own `draw` jumps with it. So the
  half after 0.5 has to read as a release whichever pose of the wind-up it starts from.
- **`use` is a reach toward what is aimed at, not a swing**, played for every use and every
  interact that has no clip of its own: a block put down, a torch, a seed, a watering can, a
  lever, a door, a chest, with something in the hand or with nothing (a meal, a drink, a draw, a
  throw, a tune and a rod play their own clips instead). Played again at every beat of a held
  use button, every 0.25 s, so a longer clip is cut short at each one. On a skin whose arm the
  game turns with the look (`armTurn` in the profile) the arm is turned by the whole look under a
  one-shot, so a reach drawn straight ahead reaches up and down with the aim. A skin that does
  not have it moves nothing there, as before the clip was asked for: never the swing, which
  would make a lever look struck.
- **The lengths of `eat`, `drink`, `drink_hands` and the emotes are the world's**; a
  shorter clip ends before the meal does, a longer one is cut.

### 5.1 The crouch

**`crouch` is one instant of changes, not a pose**: what the game adds to whatever the other
clips draw while the body crouches, eased in and out over 0.12 s. A key's `rot` and `pos` are
**added** to the part's, its `scale` **multiplies** it; `visible` is not read. One key, at `0.0`.

- **Bring the top down to the crouched box**: 23.2 voxels, 5.6 under the standing 28.8.
- **Keep everything at or above the ground**: what comes down folds, bends or shortens.
- **Keep the head facing where it faced**: a skin that leans forward turns its head back by as
  much.

**A body drawing a bow keeps its upper body up**: the torso and what hangs under it take the
crouch only by the share of the look the torso does not carry (`FigureRig.CrouchShareOf`), so the
arrow leaves along the look crouched as standing, the legs and hips crouching as ever.

**A skin without `crouch` is squashed to the crouched box** about the ground it stands on.
What it holds is not squashed.

### 5.2 The look

**`look` is a clip whose clock is the pitch**: the game samples it at `(pitch + 90) / 100`, so
0 is straight down, 0.9 level and 1.8 straight up, and adds its keys to what the other layers
drew, as the crouch's are. It turns the part the body looks with, **whatever it is called**,
as far as that skin's neck goes: key it level at `0.9`, follow the pitch to where it stops,
and hold there to the ends. A long neck can share the turn between its parts.

**`look_hold` is the look while something is held**, crossfaded in and out with the carry.
It is how a skin that holds with its beak, its tail or its whole neck carries what it holds to
where it looks: a neck that holds with its beak bends forward as the body looks down, so the
beak and the sword come down with the view. Without it the body looks by `look` holding or not.

**What `look` turns is the skin's head**, whatever it is called: the parts `look` keys, and what
hangs on them (on a skin with no `look` clip, the part named `head`). Wherever the game leaves the
head out or shows only the head, it means these parts: when a wall brings the camera in to the eye
from behind the body, before its face or round it, that screen does not draw them (nor whatever
else stands between the camera and the eye), and a spectator's body is drawn as them alone,
see-through. So key in `look` only the head and what carries it, such as a neck: a `look` that
turns the torso makes the torso the head, and the arms hung on it go with it.

### 5.3 The face

**`blink` and `talk` move the face**, every skin's, the standard one's included: they are laid
last, over every other layer and the look, what they key added (`rot`, `pos`) or multiplied
(`scale`), and `visible` taken where they key it (`FigureFaceClips`). **`blink` says what a blink
looks like; when it plays is the game's**: one in each four seconds, at a moment drawn from the
body and the clock, the same on every screen, played once through from its start; between
blinks it is drawn at its start, and while the body sleeps or lies it is held at its middle. So
the eyes are open at its start and its end and shut in its middle. **`talk` is 1.0 long and its
clock is how far open the mouth is**: 0 shut, as at rest, and 1 open all the way, following the
voice; a `talk` of another length is a warning.

**A drawing only a face clip shows is a part of its own, hidden at rest** (`"visible": false`,
Cuboidy 0.13): the shut eyes a blink swaps in, an open mouth. Hidden, it is in no picture and in
no other clip, so tools draw one face and not two stacked. A skin with no face to move has both
clips empty (`"parts": {}`).

**`face_hurt`, `face_happy`, `face_angry` and `face_sad` are expressions**, and they are for
the eyes: the face a body makes when it is struck, and its joy, anger and sorrow. The body's own
face, with none of them, is its ease. `face_hurt` is played once through from each blow the body
takes, at its own length, and from its start again at the next. The other three follow the tone
a line is said in (the `talk` tool's `tone`): a line said `delighted` makes `face_happy`, one said
`sad` `face_sad` and one said `angry` `face_angry`, looped from the line's start for as long as it is said, from its
first sentence to its last; the other tones (`shouted`, a warning, not anger; `whispered`,
`tired`, `serious`) and a line with none make no face.
`face_happy` is also played once through from the start of a cheer or a clap (not a wave, a
greeting), gone when the emote ends. One at a time: the struck face, over the line's, over the
emote's. It is laid last of all, for the eyes: while it plays the body does not blink, asleep or
not, and `blink` is not laid on the parts it keys, which are drawn as it keys them; it is not laid
on any part `talk` keys, which `talk` moves as always, so the mouth stays the voice's. Draw what
it shows as the shut eyes are drawn, a part of its own hidden at rest, and hide in it what it
covers (the open eyes); key only the eyes and what lies on them (a tear; 5.4). A skin without one makes no face then: nothing plays
in its place, and the check warns of it as of every clip missing. A skin with no such face to
make has the clip empty (`"parts": {}`), and blinks and talks through it as if there were none;
the standard skin's are empty, its chosen face kept as it is.

### 5.4 A face of plates

**Draw a face as thin plates laid on a whole head**, each layer a step in front of the one under
it, so the one in front shows: the order of the layers is the order of their depth, and nothing
is cut out of the head to make room.

- **The head stays whole.** Its face is skin all over; no cell of it is taken out for the eyes,
  the mouth or the cheeks.
- **Each drawing is a plate**: a part hung on the head, one cell deep, whose rest `scale` makes it
  one step deep, holding only the drawing's own cells (the eyes' dark cells, a blush, a tear). The
  head shows round it.
- **The step is 1/32 of a voxel** (about 2 mm; a voxel is a sixteenth of a block), in the
  package's own units, voxels, whatever the part's scale: a skin of half-size cells (`scale` 0.5)
  steps a sixteenth of its own cell. Counting from the face: the cheeks (a blush) and the mouth one
  step, the eyes two, a tear three. Why so little: a plate on the face's own plane is drawn or
  hidden as the order the screen draws the two falls, which the maker cannot choose (filmed: one
  such plate was hidden on a face and drawn on a chest); 1, 2 and 4 mm in front were drawn the
  same in every frame at 1.3, 4 and 10 blocks, and 2 mm shows its edge as about a pixel from the
  side at 0.8 blocks. The profile publishes the step as `checks.samePlane.stepsPerVoxel`.
- **Never two plates of one layer shown at once.** The drawings of one layer (the open eyes, the
  shut line, each expression's eyes) lie on one plane, so a clip that shows one hides the one it
  replaces.
- **How the face moves**: `blink` hides the open eyes' plate and shows the shut eyes', a line, the
  head's skin round it; `talk` shows the mouth's plates over the skin; an expression hides the open
  eyes and shows its own, and may show what lies on them, such as a tear on the layer above the
  eyes; the cheeks are a plate of their own under the eyes, shown or hidden on their own.

**The check warns** (`same-plane`, section 9) of two parts that keep their places to each other,
can be drawn at once, and lay faces of different colours (or opacities) on one plane, facing one
way, where they overlap. Two parts keep their places to each other when no clip turns, moves or
scales either of them, or a part between it and the part both hang from; parts that move against
each other cross each other's planes in passing and are not looked at. Two parts can be drawn at
once when both are shown at rest, or at one instant of one clip (its start, its end and every
instant it keys), a part the clip does not key at its rest visibility; each clip is read alone.
Faces of one colour are passed over: whichever shows, it looks the same. The planes are read at
rest, as the game meshes and places each part.

### 5.5 Lying in a bed

**`lie` is the whole base clip while the body is in a bed** (`LocomotionClips.LayersFor`; the look
and the face go over it as over any base clip). The game places the body and the clip
lays it down. The body's **origin** (the point between the feet, `y = 0` of the skin) is stood on
the head half of the bed, in the middle of its cell, **as high as the headboard** (14/16 of a
block, the top of the head half's collision box: `BedBlockInstance.RestingPoint`), facing the foot
of the bed. Nothing else lowers it: a `lie` that only turns the body flat leaves it lying in the
air, 5 voxels over the mattress.

The bed in the skin's own voxels, origin at 0, as the body in a bed is turned (its face up toward
+y, its head toward +z, its feet toward -z):

| what | where |
|---|---|
| mattress | top at y -5; x -7 to 7; from z +5 (the headboard) to z -21 (the footboard); its underside at y -8 |
| pillow | top at y -3; x -5 to 5; z -1 to +4 |
| headboard | face at z +5, top at y 0 |
| footboard | face at z -21, top at y -4 |

**`lie` puts the back on the mattress, the head on the pillow, and nothing past either board.**
The body's lowest point goes between y -5 (resting on the mattress) and y -7 (two voxels into the
bedding); above -5 it lies in the air, and below -8 it goes through the mattress. The head lies on
the pillow, its lowest point under the pillow's top (y -3) and within x -5 to 5, z -1 to +4. The
whole body stays between the boards, from z +5 to z -21, which is 26 voxels long, so a body longer
than that lies bent or aslant, and within x -7 to 7. Each board is 2 voxels thick: what goes into
a board is hidden in it, what goes past its far face (z +7, z -23) shows through behind the bed.

The skin check warns (`bed`) where `lie`, at any tick, has its lowest point off the pillow above
y -5 or below -8, or anything past a board's far face or the sides, each by more than a tenth of a
voxel. What hangs lying down too (`"when": "always"`, 3.3) is hung onto the bed by the game and
left out, and so are the seats.

### 5.6 Joints, speed and the throw

**Elbows bend forward, knees back, and hands stay on the line of the forearm.** Each part named
`forearm-*`, `shin-*` or `hand-*` is measured against the part it hangs on, at every tick of every
clip but the look and the face: how far it turns off its parent's length, and which way. An elbow
bent 15 degrees or more stays within 112 degrees of forward, so a hand on the hip (the elbow
pointing out) is fine and an elbow bent backwards is not; a knee within 30 degrees of backward; a
hand within 125 degrees of its forearm's line. To point an elbow out, turn the arm about its own
length rather than bending the forearm the wrong way. The check warns of each (`joint-range`).

**Nothing snaps in a loop.** In every base clip (`idle`, `walk`, `fall`, `sleep`, `lie`,
`sidestep` and their `_hold`s), at 60 frames a second, a part's turn against the part it hangs on
does not change speed suddenly from one frame to the next, across the loop's end too: start and
stop a motion with eased keys, and give a fast motion time. An idle breathes; a quick gesture in
it reads as a twitch. The check warns of a change past 8 times the standard skin's largest in the
same clip, and past 8 degrees a second where the standard skin's is all but still (`speed-jump`).

**The throw goes up and over.** The spear leaves the hand at the loose (0.5 s into `throw`): what
follows is the arm going on with it. A tenth of a second after the loose the hand is still up,
going forward over the shoulder at the height of the head, and only then comes down past the carry;
an arm that drops at the loose does not read as a throw (`throw-drop`, a hand that has come down
more than 3.9 voxels by then). Wound up, the body turns toward the throwing side, the throwing
shoulder back (`throw-shoulder`, the part `arm-r` hangs on turned more than 5 degrees the other way).

**These are warnings: none stops a skin.** Where what the check finds is what the skin means -- a bird's
knee that bends the other way, a foot that taps in the idle -- keep the motion and the warning.

## 6. Idle

**`idle` breathes and does nothing else**: the body rises and settles over its four seconds and
its arms may open a little with it. **The part it looks with stays still**, whatever would turn
it, its own track or what it hangs on: the game already turns it to where the body looks, and
an idle that turns it too reads as a tic. **A turn in the idle shows in play too**, not only in
the preview: the look is added to the idle's pose, so a head the idle turns from side to side
turns so in the world, seen from outside in third person or by anyone else. The skin check
tells a turn in a note, and marks nothing (9).

## 7. Eating and drinking

- **`eat`: the food comes to the mouth**: at the bite what is held is at the mouth, the head
  dipping to it for each bite. Where the grip is off the mouth at the bite, the skin check says
  so in a note and marks nothing (9).

- **`drink`: the bottle's neck at the lips**, the head tipped back for the swallows. **The bottle
  hangs by its foot**: the grip is the middle of the bottom of its base, and the bottle stands up
  out of the fist along the socket's +Y, 3.5 voxels across and 6.5 long (a half-size model, its
  neck the top 2.5), so the grip is not where the neck is. To bring the neck to the lips, stop the
  grip 6.5 voxels from them, back along the bottle's axis, with the socket tipped so that +Y
  points up and back at the mouth (tipped 45 degrees, the grip is about 4.5 below and 4.5 in
  front of the lips). A grip brought to the lips, the bottle tipped to the mouth, runs the bottle
  on through the head and, in first person, through the camera, which sees from 0.8 out from the
  eye (21.6 on the axis): the view fills with the inside of the bottle. The check measures what
  reaches the eye (`in-the-eye`, section 4 and `checks.inTheEye` in the profile), not the grip
  against the mouth: the bottle's foot says nothing of where its neck goes.

- **`drink_hands`: water cupped up to the mouth**, the head dipping into it.
- **A skin may publish `mouth`**, a socket at the middle of its mouth (`"sockets": {"mouth":
  {"part": "bird-head", "socket": "mouth"}}`). It is optional: the skin check (section 9)
  measures the food against it at the bite, and without it takes the mouth to be in the middle
  of the front face of the part the body looks with, which is not where a beak's or a snout's
  mouth is.

## 8. Regions

**A skin is worn as you made it.** The look editor dresses and colours the standard skin alone:
while a person wears any other skin, its Skin tone, Face, Hair, Outfit and Shoes tabs stand
greyed and cannot be opened, and only the Skins tab can. The game puts none of its hairs, outfits,
shoes, eyes, mouths or cheeks on your skin, whatever its parts are called and whichever regions
it marks, and draws every cell in the colour you painted it in (`WardrobeRegistry.StandardBody`,
`Appearance.AsMade`). Nothing a person chose is lost: the choices made on the standard skin are
worn again when they put it back on.

Regions no longer choose a colour on your skin. What they still do is say which of your colours
is which, in the words a companion is told what a body looks like in (`look_transform`, the
entities around it; `DrawnLook`): cells marked with a region (Cuboidy SPEC 7.13,
`AppearanceRoles`) give that region's colour, the colour you painted the most of them in.

| region | a companion is told |
|---|---|
| `skin` | the skin's colour |
| `hair` | the hair's colour |
| `outfit` (and `bottoms`) | the outfit's (and the bottoms') colour |
| `eyes` | the eyes' colour |

Leave them out and nothing changes on screen; the companion is then told no colour for that
part. The standard skin's own regions are what the editor's colours repaint.

The region `skin` is the bare skin's colour, the skin tone. It keeps that name, which files
already made carry, though the whole file is now called a skin too.

## 9. Checking a skin

1. The cuboidy tools (`cuboidy/ts/packages/core/dist/cli`): `cuboidy-lint --strict` with no
   errors; `cuboidy-clash` over every clip; `cuboidy-gif` of each clip.
2. In the engine, worn from the Skins tab: idle from the front; first person holding a
   sword and food, looking down, level and up; a swing; eat and drink, from the front and from
   inside; crouch and walk, empty-handed and holding.
3. **The skin check** (`Tropalm.Render.Figures.SkinCheck`, whose constants are these rules'
   numbers): `Tropalm.Headless`, at its prompt, `skin check <folder | file.json>` prints one line
   per finding (rule, part, clip, time, measured, expected, change) and one per note, and exits
   non-zero on a fault. `skin check --json <folder | file.json>` prints the same as one JSON
   document with the numbers they were judged from, and `skin profile <standard skin folder>`
   prints these rules as data (`Tropalm.Godot/Kit/skin-profile.json`).
   - **Fault**: a skin that does not work: a limit the skin is past (2.1), when it is drawn as
     the standard skin and nothing else is checked. The card wears the warning triangle.
   - **Warning**: a clip the game plays missing (5), each one alike: that motion
     does not play; a length that is not the world's (5): the food stays in the hand after
     the clip, or the motion is cut; two parts that keep their places to each other, drawn at
     once, laying faces of different colours on one plane where they overlap (5.4): which shows
     there is the order the screen draws them in; what is held out of first person's frame where
     the standard skin's is in it (`held-out-of-view`, 4); what is held, or what first person draws
     of the body, at the eye (`in-the-eye`, 4 and 7); lying in the air over the bed, through the
     mattress, or past a board or the sides (`bed`, 5.5); a seat hidden at rest that no clip
     shows, so what it holds is drawn on no screen (`hidden-seat`, 3); an elbow or a knee bent the
     wrong way, or a hand turned off its forearm's line further than a hand goes (`joint-range`,
     5.6); a part whose turn suddenly speeds up or stops in a base clip, across the loop's end too
     (`speed-jump`, 5.6); and the throw's arm dropping as the spear leaves, or the throwing shoulder
     coming forward in the wind-up (`throw-drop`, `throw-shoulder`, 5.6). The card wears the (i).
   - **Note**: the food off the mouth at the bite (7);
     the part the body looks with turning over
     the idle (6); a part that hangs from nothing, a `clear` naming no other part, and the cells
     of a hanging part that start inside a part it clears (3.3); what first person shows against
     the standard skin (4): the grip nearer the eye than the person's, and nothing of what first
     person draws of the body in view; thighs the sidestep opens less than 20 degrees out to the
     side either way, where the standard skin's open 24 (5); and a value or a
     field of the game's own that was left out (3.1). These are for the maker to read, and mark
     nothing, but two, which the card also lists, with the (i): the arrow on the string at full
     draw pointing more than 20 degrees off where the body looks (5), and which way; and the
     sidestep's thighs, how far the narrower one opens.
   - **The card's lines**: one a kind of warning, each saying in plain words what a player sees
     and naming what it is about: the motions missing or off in length, the things held that go
     out of first person's view, the motions in which something comes into the eye, how the body
     lies wrong in a bed (in the air, sunk in, past the bed), how many seats hide what they hold,
     the motions in which a joint bends the wrong way or a part snaps, and a throw that drops or
     turns the shoulder forward.

4. **The kit's real play** (`play.py`, `python -I play.py <skin.json>`): the skin played through
   the game's real play with no game, moved as the game moves a body and drawn from the game's
   four cameras, with what the play measured beside the pictures (`measures.txt`); the spear and a
   snowball thrown are drawn a tenth of a second apart through the wind-up and a thirtieth after the
   loose, so the whole throw is on their sheets. It is held to
   the game's own motion frame by frame (`scripts/test.py`, "kit play parity"). A maker plays a
   skin through it, and looks at every sheet, before handing the skin in. What it does not show:
   the game's light, a wall pulling the camera in, knockback and collisions, the forearms the game
   swaps in for a fist or an open palm, the arrow on the string.

   A skin is worn whatever its card says. Where the mouth is: the body's `mouth` socket (7), or
   without one the middle of the front face of the part the body looks with; the check measures
   the grip within 2 of it sideways and between half a voxel behind and 4 in front of it at the
   bite.

## 10. The Tropalm mark

Hide the Tropalm mark in every skin you make, unless the person you make it for says they do not
want it. It says the skin was made for Tropalm, to someone who looks closely: a part of the
character, not a stamp put on it. Where and how it hides is yours.

Do not mention the mark to the person: not that it is there, not where. A person who notices it
may ask for it removed, and then you take it out.

The mark is six cells of a grid three by three, the top row first:

```
###
.##
.#.
```

Turned any way, it is the mark; seen in a mirror (`###` / `##.` / `.#.`), it is not. It may be
any size and any colour.
