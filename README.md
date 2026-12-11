# Tropalm skin kit

**Generated. Do not edit here.** Everything in this repository is written by the game Tropalm
from its own source (Tropalm.Headless `kit publish`), one way; a change made here is lost at the
next publish.

The kit lets an AI make a new skin a player wears in Tropalm, check it the way the game
does, and look at it the way the game will show it. Start with [SKILL.md](SKILL.md).

    python -I run.py skin.json

| | |
|---|---|
| `SKILL.md` | the instructions, for an AI (it is also a claude.ai Skill) |
| `run.py`, `check.py` | the game's skin check in Python, and the pictures of every scene the game shows a skin in |
| `play.py`, `play.json` | real play with no game: the skin moved and framed as the game does it, segment by segment, drawn from the game's four cameras; and what it puts in the hand |
| `skin-profile.json` | what the game asks of a skin, written by the game from its code |
| `kit.json` | the profile version and the game build this kit was made with |
| `items/` | what the scenes and the real play put in the hand |
| `docs/rules/custom_skins.md` | the rules the check's lines name |
| `vendor/` | Cuboidy's Python reader (MIT, https://github.com/cuboidy/cuboidy), a pinned copy |
| `LICENSE` | the licences: the programs MIT, the rest CC BY 4.0 |

Python 3.10 or later, standard library only; nothing is downloaded.

## Licence

Copyright (c) 2026 Marble. The programs (`check.py`, `run.py`, `play.py`) are under the MIT License. The
rules, the instructions, the profile and the items are under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode): share and change them as you
like, giving credit, for example "Tropalm skin kit by Marble, CC BY 4.0". `vendor/` is Cuboidy's,
under its own MIT License. The Tropalm mark (section 10 of the rules) is under none of these: it may
be hidden in skins made for Tropalm, as that section says. The whole of it is in [LICENSE](LICENSE).
