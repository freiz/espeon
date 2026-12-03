"""F1 (design: feature candidates): the opponent's sets from the damage its mons dealt and took.

Like the speed inference (agents/speed.py) this is evidence the belief samples against, at play
time (training positions sample the belief without it): a likelihood over candidate sets
(item, ability, spread), not a hard filter.

  hits(lines, our_side)         the clean hits of the protocol log: one hit, no crit, no
                                Substitute, nothing before it in the turn but switches, their entry
                                hazards and earlier moves' HP changes (the turn-start state holds
                                then, both mons' HP set to theirs at the hit -- issue #54: a later
                                mover's hit too); theirs on ours (our exact HP) and ours on theirs
                                (their percent)
  likelihood(hit, base, cands)  per candidate set of their mon, P(the observed HP | the set): the
                                engine's 16 non-crit rolls (alpha_search.set_damage_rolls) in the
                                turn-start state ``base``; their percent as Showdown shows it
                                (ceil, 99 below full)
  posterior(...)                the candidates' prior x likelihoods, floored at EPS x prior (a
                                set the engine or the parse gets wrong is not excluded), normalized

The evidence is limited: their HP is a percent; a KO shows only that the damage reached the HP
left; attack and bulk investments and items can trade off; a hit before a Terastallization says
nothing of the tera type.
"""

import math
import re
from dataclasses import dataclass

import alpha_search

from alpha_poke.agents.damage import Spread
from alpha_poke.analysis.roles import to_id

EPS = 1e-3  # the likelihood floor (x prior): no candidate is ever excluded outright
# a turn's lines before its first move that keep the turn-start state (others: the hit is skipped)
_QUIET = ("switch", "drag", "-damage", "-heal", "detailschange", "-terastallize", "j", "c", "l",
          "raw", "", "t:", "upkeep", "-hint", "-message", "-ability")  # fmt: skip
# the major actions before a turn's first move that change its state (besides the -effects not in
# _QUIET); the server's other lines -- the battle timer's "inactive" every turn, chat, joins,
# html -- are no battle event (2026-11-10: "|inactive|Time left" before every move of a timed
# ladder game left no clean hit at all in play: the damage evidence never had one)
_BREAKS = ("cant", "faint", "replace", "swap")
# (issue #54) an earlier move's own lines that change no state a later hit's damage depends on:
# its damage and heals are _QUIET's (the later hit reads its HP before; the attacker's HP is set
# too), these its messages -- anything else (a boost, a status, an item, a field) spoils the turn
_MOVE_QUIET = ("-crit", "-supereffective", "-resisted", "-miss", "-immune", "-hitcount")
# (issue #54) moves whose damage depends on the turn's order or on what the mover took this turn:
# no evidence after another move of the turn (the base is the turn's start, the target's choice
# a Splash)
_ORDER_MOVES = {
    "payback",
    "avalanche",
    "revenge",
    "assurance",
    "boltbeak",
    "fishiousrend",
    "comeuppance",
    "metalburst",
    "counter",
    "mirrorcoat",
    "ragefist",
    "lashout",
    "focuspunch",
}
# (issue #54) a mon's volatiles its own next move ends without a line: Glaive Rush's double
# damage taken (onBeforeMove, removed silently) and a two-turn move's charge (Dig, Fly, Dive,
# Phantom Force: semi-invulnerable -- Earthquake / Surf / Gust's double power). A later hit on a
# mon that moved first this turn after one of them: the turn-start base still has it (2026-11-10,
# the belief check -- a Heavy Slam after a Glaive Rush user's next move read double)
_ENDED_BY_OWN_MOVE = {"glaiverush"}

# moves whose damage line is not one roll of one hit (Dragon Darts' two hits show no -hitcount)
_SKIP_MOVES = {
    "dragondarts",
    "beatup",
    "populationbomb",
    "tripleaxel",
    "triplekick",
    "surgingstrikes",
}
# after the move line, these void the hit as evidence
_VOID = ("-crit", "-hitcount", "-immune", "-miss", "-fail", "-activate", "-enditem", "cant")


@dataclass
class Hit:
    turn: int
    by_us: bool  # our active hit theirs (else theirs hit ours)
    move: str  # move id
    attacker: str  # species id of the attacker
    defender: str  # species id of the defender
    before: int  # the defender's HP before (ours exact; theirs percent)
    after: int  # after (0 = fainted)
    tera: str | None = None  # the attacker's tera type if it terastallized this turn or earlier
    defender_tera: str | None = None
    # their mon's item at the hit when the log names it (after its first change: an -enditem's
    # "none", a Trick's / Thief's / Magician's / Harvest's item); None: the one it started with
    # (the candidates' item -- 2026-10-24 review: one item for every hit read a Choice Specs hit
    # before a Knock Off and a Magician Assault Vest as itemless)
    item_then: str | None = None
    # (their mon's forme at the hit: a hit in another forme than its last is left out -- the
    # candidates' stats are the forme's now; 2026-10-24, the belief check: a Palafin-Zero's hit)
    forme: str = ""
    # their mon's ability at the hit when the log changed it (``_Abilities``: a Skill Swap's, a
    # Mummy's, a Gastro Acid's "none"); None: the one it started with (the candidates')
    ability_then: str | None = None
    # every HP in percent: a replay's (a review with the team pasted; 2026-10-30 reviews: its
    # 100/100 -> 76/100 on us was read as 24 HP lost, every candidate's likelihood 0, the full HP
    # set to 100 of 371; a local replay's exact side is put in percent too -- hits(pct))
    pct: bool = False
    # (issue #54) the attacker's HP at the hit, in the defender's units of its side (ours exact,
    # theirs percent; every one percent with ``pct``): a later mover may have taken damage this
    # turn (Eruption, Reversal, Blaze read it); None: the base state's
    att_hp: int | None = None
    # (issue #54) after another move of the turn: the engine's ``first_move`` off (Analytic's power;
    # 2026-11-10, the belief check -- a later Magnezone's hits ruled its true set out)
    later: bool = False


def _tags_ok(tags: list[str]) -> bool:
    """A move line's bracketed tags that keep it a hit of its own: none, an animation's
    ("[anim] Ivy Cudgel Water": Ivy Cudgel, Tera Blast, Raging Bull) or a locked move's
    ("[from] lockedmove": Outrage's next turns, a charged move's hit -- the turn-start state has
    the lock's effects). Not a called / reflected one ("[from] move: ..."), a charge's "[still]",
    a "[miss]", a "[notarget]" (issue #54: "[anim]" read as "[from]" before)."""
    return all(t.startswith("[anim]") or (t.startswith("[from]") and "lockedmove" in t)
               for t in tags if t.startswith("["))  # fmt: skip


def _side(ident: str) -> str:
    return ident[:2]


def _hp(cond: str, pct: bool = False) -> int:
    """'123/300 brn' -> 123; '0 fnt' -> 0. ``pct``: as Showdown shows it in percent ('281/371'
    -> 76; '76/100' -> 76): a replay's HP, whatever its units -- a local replay has its saver's
    side exact, the other in percent (2026-10-30 review: 371/371 -> 281/371 read as percent).
    (No Gen 9 OU mon has 100 max HP: a denominator of 100 is a percent.)"""
    cond = cond.split()[0] if cond else "0"
    # (an older replay's HP bar color after it -- "100/100y", "45/100g": 2026-11-10, the v7.6
    # build's failures since the replay path reads every line through logtrack)
    m = re.match(r"(\d+)/(\d+)", cond)
    if m is None:
        return 0
    cur, den = int(m.group(1)), int(m.group(2))
    return _shown(cur, den) if pct and den != 100 else cur


def _species(details: str) -> str:
    return to_id(details.split(",")[0])


def hits(lines: list[str], our_side: str, pct: bool = False) -> list[Hit]:
    """The clean hits of a battle's log (the player's own view: its HP exact; ``pct``: a
    replay's, every HP in percent -- both sides', whatever the log's units). The field state --
    who is where, HP, tera, forme, Transform, items, abilities, Illusion suspects -- is the shared
    reader's (``logtrack.Track``, issue #49); this is the hits' own logic over it."""
    return hits_and_track(lines, our_side, pct)[0]


def hits_and_track(lines: list[str], our_side: str, pct: bool = False) -> tuple[list[Hit], object]:
    """``hits`` and the field state after the log (``logtrack.Track``, its item swaps settled):
    one pass for the hits, the item / ability changes and the mons' keys."""
    from alpha_poke.agents.logtrack import Track

    out: list[Hit] = []
    track = Track(pct)
    active, hp, tera, forme = track.active, track.hp, track.tera, track.forme
    since: dict[str, int] = {}  # slot -> the hits' count as its active came in (an Illusion's undo)
    turn, quiet, seen_move = 0, True, False
    # (slot -> its last move: (id, a charge's "[still]"); as the turn began -- _ENDED_BY_OWN_MOVE)
    last_mv: dict[str, tuple[str, bool]] = {}
    turn_mv: dict[str, tuple[str, bool]] = {}
    pending: dict | None = None
    recent = False  # the last hit can still be voided (a multi-hit's count, a Sash / Sturdy save)
    for line in lines:
        f = line.split("|")
        if len(f) < 2:
            continue
        tag = f[1]
        fake = track.feed(f)  # (the field state first: items, abilities, Illusion, then the line's)
        if recent:
            if tag in ("move", "turn"):
                recent = False
            elif tag == "-hitcount" or (tag in ("-enditem", "-activate") and len(f) > 3 and any(
                    k in f[3] for k in ("Focus Sash", "Sturdy", "Endure", "Focus Band"))):  # fmt: skip
                out.pop()
                recent = False
        if pending is not None and tag != "-damage":
            if tag in _VOID or tag == "move" or tag == "turn":
                pending = None
            elif tag in ("-supereffective", "-resisted"):
                pass
            else:  # anything else between the move and its damage line: skip (unknown effect)
                pending = None
        if tag == "turn":
            turn, quiet, seen_move = int(f[2]), True, False
            turn_mv = dict(last_mv)
            continue
        if tag in ("switch", "drag", "replace") and len(f) > 2:
            last_mv.pop(f[2][:3], None)
            turn_mv.pop(f[2][:3], None)
        if tag in ("switch", "drag") and len(f) > 4:
            since[f[2][:3]] = len(out)
        elif tag == "replace" and len(f) > 3:
            # (an Illusion broken: the hits since it came in were the disguise's name, not its own --
            # either side's, ours under its name after too; 2026-10-24, the belief check -- a
            # Zoroark's Choice Specs hits read as a Latias's)
            slot = f[2][:3]
            mine = slot[:2] == our_side
            out[since.get(slot, 0) :] = [
                h
                for h in out[since.get(slot, 0) :]
                if (
                    (h.attacker if h.by_us else h.defender)
                    if mine
                    else (h.defender if h.by_us else h.attacker)
                )
                != fake
            ]
            pending = None
        elif tag in ("-damage", "-heal", "-sethp") and len(f) > 3:
            slot = f[2][:3]
            sp = active.get(slot)
            new = _hp(f[3], pct)
            if pending is not None and tag == "-damage" and len(f) == 4 and slot == pending["def"]:
                out.append(Hit(turn, pending["by_us"], pending["move"], pending["att"], sp,
                               pending["before"], new, pending["tera"], pending["dtera"],
                               track.items.now.get(pending["key"]), pending["forme"],
                               track.abilities.now.get(pending["key"]), pct,
                               pending["att_hp"], pending["later"]))  # fmt: skip
                recent = True
                pending = None
        elif tag == "move" and len(f) > 4:
            first = not seen_move
            seen_move = True
            att, dfn = f[2][:3], f[4][:3]
            last_mv[att] = (to_id(f[3]), "[still]" in f[5:])
            # (issue #54: a later mover's hit too, while the turn's earlier moves changed only HP
            # -- a Choice Band Outrage OHKO after our Ivy Cudgel was skipped -- not one whose
            # damage reads the order)
            mv = to_id(f[3])
            if (not quiet or not dfn or _side(att) == _side(dfn) or not _tags_ok(f[5:])
                    or mv in _SKIP_MOVES or (not first and mv in _ORDER_MOVES)):  # fmt: skip
                continue
            ended = turn_mv.get(dfn)
            if not first and ended and (ended[0] in _ENDED_BY_OWN_MOVE or ended[1]):
                continue  # (a called / reflected / still move: "[from] move:", "[still]", ...)
            a_sp, d_sp = active.get(att), active.get(dfn)
            if a_sp is None or d_sp is None or (dfn[:2], d_sp) not in hp:
                continue
            # (not a transformed mon's: its stats are its target's; 2026-10-24, the belief check:
            # an Imposter Ditto's Body Press read with its own Defense)
            if att in track.transformed or dfn in track.transformed:
                continue
            # (nor one that may be an Illusion holder in disguise)
            if track.illusion.ambiguous.get(att) or track.illusion.ambiguous.get(dfn):
                continue
            theirs = (dfn[:2], d_sp) if att[:2] == our_side else (att[:2], a_sp)
            pending = {"by_us": att[:2] == our_side, "move": to_id(f[3]), "att": a_sp,
                       "def": dfn, "before": hp[(dfn[:2], d_sp)],
                       "tera": tera.get((att[:2], a_sp)), "dtera": tera.get((dfn[:2], d_sp)),
                       "key": theirs, "forme": forme.get(theirs, ""),
                       "att_hp": hp.get((att[:2], a_sp)), "later": not first}  # fmt: skip
            continue
        if (tag not in _QUIET and tag not in _MOVE_QUIET
                and (tag.startswith("-") or tag in _BREAKS)):  # fmt: skip
            quiet = False
        # (an ability of ours changed -- "[from]": Simple Beam, Entrainment, Doodle, Skill Swap,
        # Trace; not an announcement: the base keeps ours as the turn began, and ability_then is
        # theirs alone -- 2026-11-10 review of #54: a Huge Power Azumarill's later Waterfall after
        # a Simple Beam read with Huge Power)
        elif (tag == "-ability" and len(f) > 2 and f[2][:2] == our_side
                and any(x.startswith("[from]") for x in f[4:])):  # fmt: skip
            quiet = False
    track.finish()
    # (their mons' formes now: the candidates' -- a hit in another is left out)
    their = "p2" if our_side == "p1" else "p1"
    return [
        h
        for h in out
        if not h.forme
        or h.forme == forme.get((their, h.defender if h.by_us else h.attacker), h.forme)
    ], track


def _shown(hp: int, maxhp: int) -> int:
    """Showdown's percent (HP Percentage Mod): ceil, 99 below full; 0 fainted."""
    if hp <= 0:
        return 0
    p = math.ceil(100 * hp / maxhp)
    return 99 if p == 100 and hp < maxhp else p


def _with_hp(
    base: str, side_one: bool, slot: int, hp: int | None = None, pct: int | None = None
) -> str:
    """``base`` with one mon's HP set: ``hp`` exact, or ``pct`` percent of its max HP (the state
    string's mon fields: HP at index 6, max HP at 7)."""
    parts = base.split("/")
    k = 0 if side_one else 1
    segs = parts[k].split("=")
    f = segs[slot].split(",")
    maxhp = int(f[7])
    if hp is None:
        hp = maxhp if pct >= 100 else max(1, min(maxhp - 1, round(pct * maxhp / 100)))
    f[6] = str(max(1, min(maxhp, hp)))
    segs[slot] = ",".join(f)
    parts[k] = "=".join(segs)
    return "/".join(parts)


def likelihood(
    hit: Hit, base: str, our_slot: int, their_slot: int, cands: list[tuple]
) -> list[float]:
    """P(the observed HP | candidate) per candidate (item, ability, stats [6], tera, on): the
    16 non-crit rolls in the turn-start state ``base`` (side one = us), the defender at its HP
    before the hit (a switch-in after its hazards: Multiscale / Shadow Shield need full HP)."""
    own_tera = bool(hit.tera if hit.by_us else hit.defender_tera)  # our mon terastallized
    # the item it held at the hit, the log's (not the one it started with)
    if hit.item_then is not None:
        cands = [(hit.item_then, *c[1:]) for c in cands]
    if hit.ability_then is not None:  # and the ability it had then, the log's
        cands = [(c[0], hit.ability_then, *c[2:]) for c in cands]
    if hit.before > 0:
        base = (_with_hp(base, False, their_slot, pct=hit.before) if hit.by_us
                else _with_hp(base, True, our_slot, pct=hit.before) if hit.pct
                else _with_hp(base, True, our_slot, hp=hit.before))  # fmt: skip
    # (issue #54) a later mover's HP then: it may have taken damage this turn (Eruption, Reversal,
    # Blaze read it). A percent is a range of HP, each candidate's own (its max HP): every HP
    # Showdown shows as it, the likelihood their mean (2026-11-10 reviews: one rounded HP crossed
    # Blaze's third; the base's range scaled to another max did too). A first mover's too: the
    # base's HP is one rounded from the percent (an audit of 11-10: a 99/297 Charizard's Blaze
    # Overheat as a first move ruled its true set out).
    our_max = int(base.split("/")[0].split("=")[our_slot].split(",")[7])
    if hit.att_hp and not hit.by_us:  # (theirs: per candidate)
        flat, owner = [], []
        for i, c in enumerate(cands):
            mx = c[2][0] if len(c[2]) == 6 else _max_hp(base, False, their_slot)
            for h in _hps_shown(hit.att_hp, mx):
                flat.append((c, h))
                owner.append(i)
        rolls = alpha_search.set_damage_rolls(base, False, hit.move, our_slot, their_slot,
                                              [c for c, _ in flat], own_tera, hit.later,
                                              [h for _, h in flat])  # fmt: skip
        sums, counts = [0.0] * len(cands), [0] * len(cands)
        for i, (c, _), r in zip(owner, flat, rolls, strict=True):
            sums[i] += _roll_like(hit, c, r, our_max)
            counts[i] += 1
        return [s_ / n if n else 0.0 for s_, n in zip(sums, counts, strict=True)]
    bases = [base]
    if hit.att_hp:  # (ours: exact, or every HP its percent shows in a replay)
        hps = _hps_shown(hit.att_hp, our_max) if hit.pct else [hit.att_hp]
        bases = [_with_hp(base, True, our_slot, hp=h) for h in hps] or [base]
    all_rolls = [alpha_search.set_damage_rolls(b, hit.by_us, hit.move, our_slot, their_slot,
                                               cands, own_tera, hit.later) for b in bases]  # fmt: skip
    out = []
    for i, c in enumerate(cands):
        ps = [_roll_like(hit, c, rolls[i], our_max) for rolls in all_rolls]
        out.append(sum(ps) / len(ps))
    return out


def _max_hp(base: str, side_one: bool, slot: int) -> int:
    return int(base.split("/")[0 if side_one else 1].split("=")[slot].split(",")[7])


def _hps_shown(pct: int, maxhp: int) -> list[int]:
    """Every HP Showdown shows as ``pct`` percent of ``maxhp`` (``_shown``: ceil, 99 below full --
    a 99 holds the HP that rounds up to 100 too)."""
    lo = max(1, (pct - 1) * maxhp // 100 - 1)
    hi = min(maxhp, pct * maxhp // 100 + 2) if pct < 99 else maxhp
    return [h for h in range(lo, hi + 1) if _shown(h, maxhp) == pct]


def _roll_like(hit: Hit, c: tuple, r, our_max: int) -> float:
    """P(the observed HP | one candidate ``c``'s 16 rolls ``r``)."""
    if not r:
        return 1.0  # no / fixed damage: no evidence
    if not hit.by_us and not hit.pct:  # theirs on ours: our HP exact
        if hit.after > 0:
            return sum(x == hit.before - hit.after for x in r) / len(r)
        return sum(x >= hit.before for x in r) / len(r)
    # (the defender's HP in percent: theirs, or ours in a replay -- our max HP the state's)
    maxhp = c[2][0] if hit.by_us else our_max
    # their HP before: every value Showdown shows as ``before`` percent
    befores = [maxhp] if hit.before >= 100 else [
        h for h in range(1, maxhp + 1) if _shown(h, maxhp) == hit.before]  # fmt: skip
    if not befores:
        return 0.0
    p = 0.0
    for h in befores:
        p += sum(_shown(max(0, h - x), maxhp) == hit.after if hit.after > 0 else x >= h
                 for x in r) / len(r)  # fmt: skip
    return p / len(befores)


_SLOT = re.compile(r"[^A-Z0-9]")


def our_disguised(state, ours: str, our_team) -> bool:
    """Our mon at a hit may be our Illusion user under another's name: the hit's species is not
    our turn-start active while an Illusion holder of ours is alive (the log shows the disguise;
    2026-10-24, the belief check -- our Zoroark hit as a Latias). ``our_team``: poke-env's."""
    active = state.side_one.pokemon[int(state.side_one.active_index)]
    if _SLOT.sub("", str(active.id).upper()) == _SLOT.sub("", ours.upper()):
        return False
    return any(to_id(m.ability or "") == "illusion" and not m.fainted for m in our_team.values())


def slot_of(state, side_one: bool, species: str) -> int | None:
    """The team index of a species in a poke_engine.State side (engine ids, upper case)."""
    side = state.side_one if side_one else state.side_two
    want = _SLOT.sub("", species.upper())
    for i, p in enumerate(side.pokemon):
        if _SLOT.sub("", str(p.id).upper()) == want:
            return i
    return None


def posterior(prior: list[float], likes: list[list[float]]) -> list[float]:
    """prior x the likelihoods of every hit, each floored at EPS (no exclusion), normalized."""
    w = list(prior)
    for lk in likes:
        w = [x * max(p, EPS) for x, p in zip(w, lk, strict=True)]
    s = sum(w)
    return [x / s for x in w] if s > 0 else list(prior)


TOP_ITEMS = 8  # the belief's most likely items per mon (+ a revealed one)
# (2026-10-31, issue #33; on a belief with ``f1_all``, off by default) beyond TOP_ITEMS, every
# item that changes damage or speed (priors.evidence_items) at F1_EVIDENCE_MIN or more, and OTHER:
# one candidate for the rest, its damage no item's (theirs is none apart), the item drawn among
# them after (engine_state.sample_set) -- else, once a clean hit is seen, an item outside the
# TOP_ITEMS is never drawn again (3-4% of true items: Rocky Helmet, Leftovers, Covert Cloak, ...)
OTHER = "__other__"
F1_EVIDENCE_MIN = 0.002
TOP_SPREADS = 12
# (issue #53) the spreads added when no candidate explains a hit (every likelihood at the floor:
# the posterior was the prior, the evidence lost -- a ladder Ninetales with 252 HP / 252 SpD Calm,
# none of the usage's 12 Timid ones): the bulky and the offensive extremes, each at FALLBACK_W
# of its (item, ability)'s prior
FALLBACK_SPREADS = tuple(
    Spread(n, evs)
    for n, evs in (
        ("bold", (252, 0, 252, 0, 4, 0)), ("impish", (252, 0, 252, 0, 4, 0)),
        ("calm", (252, 0, 4, 0, 252, 0)), ("careful", (252, 0, 4, 0, 252, 0)),
        ("adamant", (4, 252, 0, 0, 0, 252)), ("jolly", (4, 252, 0, 0, 0, 252)),
        ("modest", (4, 0, 0, 252, 0, 252)), ("timid", (4, 0, 0, 252, 0, 252)),
        ("adamant", (252, 252, 0, 0, 4, 0)), ("modest", (252, 0, 0, 252, 4, 0)),
    )
)  # fmt: skip
FALLBACK_W = 0.01
# (2026-11-10) the items that raise damage, added when no candidate explains a hit (the extreme
# spreads too): a Choice Specs Deoxys-Speed's KOs had only Life Orb to explain them among its 8
# usage items -- and no Life Orb recoil was seen (agents/recoil)
STRONG_ITEMS = ("choicespecs", "choiceband", "lifeorb", "expertbelt")
# each at the species' own (raked) prior, at least this share (F1_EVIDENCE_MIN's: f1_all's floor)
STRONG_FLOOR = 0.002


# (the item changes hands: the mover's Trick / Switcheroo swap; a thief takes one only with none)
_SWAPS = ("[from] move: Trick", "[from] move: Switcheroo")
_TAKERS = ("[from] move: Thief", "[from] move: Covet", "[from] ability: Magician",
           "[from] ability: Pickpocket", "[from] move: Bestow")  # fmt: skip


ILLUSION = {"zoroark", "zoroarkhisui", "zorua", "zoruahisui"}


class _Illusion:
    """Which switch-ins may be an Illusion holder in disguise (2026-10-24, the belief check: a
    Zoroark's hits / move order read as its disguise's -- the true set ruled out). Showdown's
    Illusion: the last non-fainted mon after the holder in party order; a switch swaps the two
    mons' places (battle-actions switchIn); the order the team preview's (|poke|), its lead
    first. ``feed`` each line; ``ambiguous[slot]``: the active there may be the holder."""

    def __init__(self):
        self.order: dict[str, list[str]] = {"p1": [], "p2": []}
        self.fainted: set = set()
        self.active: dict[str, str] = {}  # slot -> the species shown
        self.ambiguous: dict[str, bool] = {}
        # (sides whose order is unknown: an entry that may have been the holder left unrevealed --
        # the order then two hypotheses, every later entry suspect while a holder lives; an audit
        # of 2026-11-10: the order kept the shown mon's, the next disguised entry read as sure,
        # Boots ruled out for the disguise)
        self.lost: set = set()
        self._led: set = set()
        self._before: dict[
            str, tuple
        ] = {}  # slot -> (the order before its last switch-in, a lead's)

    def _target(self, side: str, order: list[str], holder: str) -> str | None:
        """The disguise of ``holder`` switching in to the place of order[0]: Showdown swaps the
        two places first (switchIn), then picks it (Illusion's onBeforeSwitchIn) -- the one
        going out may be it."""
        hyp = list(order)
        j = hyp.index(holder)
        hyp[0], hyp[j] = hyp[j], hyp[0]
        for sp in reversed(hyp[1:]):
            if (side, sp) not in self.fainted:
                return sp
        return None

    def feed(self, f: list[str]) -> None:
        tag = f[1] if len(f) > 1 else ""
        if tag == "poke" and len(f) > 3:
            sp = _species(f[3])
            if sp not in self.order[f[2]]:
                self.order[f[2]].append(sp)
        elif tag in ("switch", "drag") and len(f) > 3:
            slot, side, shown = f[2][:3], f[2][:2], _species(f[3])
            if self.ambiguous.get(slot):  # (the one leaving was suspect, never revealed)
                self.lost.add(side)
            order = self.order[side]
            if shown not in order:
                order.append(shown)
            lead = side not in self._led
            holders = [
                h
                for h in order
                if h in ILLUSION and (side, h) not in self.fainted and h != self.active.get(slot)
            ]
            # (if it is the holder: its disguise -- a lead's from the preview's order)
            self.ambiguous[slot] = any(
                h != shown and (side in self.lost or self._target(
                    side, [h] + [x for x in order if x != h] if lead else order, h) == shown)
                for h in holders)  # fmt: skip
            self._before[slot] = (list(order), lead)
            if lead:  # (the lead first, the rest in the preview's order)
                self._led.add(side)
                order.remove(shown)
                order.insert(0, shown)
            i, j = 0, order.index(shown)
            order[i], order[j] = order[j], order[i]
            self.active[slot] = shown
        elif tag == "replace" and len(f) > 3:
            slot, side, real = f[2][:3], f[2][:2], _species(f[3])
            before, lead = self._before.get(slot, (None, False))
            if before is not None and real in before:
                # (the holder came in, not the one shown: its switch redone from the order before --
                # a lead first, else its place swapped with the first's)
                if lead:
                    order = [real] + [h for h in before if h != real]
                else:
                    order, j = list(before), before.index(real)
                    order[0], order[j] = order[j], order[0]
                self.order[side] = order
            self.active[slot], self.ambiguous[slot] = real, False
        elif tag == "faint" and len(f) > 2:
            sp = self.active.get(f[2][:3])
            if sp is not None:
                self.fainted.add((f[2][:2], sp))


class _Items:
    """A battle's items as its log shows them, per (side, species id): the item a mon holds now --
    None while it is the one it started with (unknown unless revealed), else the one the log
    names: an -item change's (Trick, Thief, Magician, Harvest, Bestow, ...), "none" after an
    -enditem -- and the one it started with once revealed: an -enditem of it, a Frisk, a swap
    partner's received one, a taker's none (Thief, Covet, Magician, Pickpocket, Bestow's receiver
    take one only with none), the one a taker's [of] lost. A Frisk / an announcement (Air Balloon)
    is no change."""

    def __init__(self):
        self.now: dict = {}
        self.original: dict = {}
        self.changed: set = set()
        self._swap: list | None = None  # [(key, its item before)...] of the swap going on
        self._got: dict = {}

    def _end_swap(self) -> None:
        if self._swap:
            keys = [k for k, _ in self._swap]
            for k, before in self._swap:
                other = next((x for x in keys if x != k), None)
                if before is None and other is not None:
                    self.original.setdefault(k, self._got.get(other, "none"))
        self._swap, self._got = None, {}

    def feed(self, f: list[str], active: dict) -> None:
        tag = f[1] if len(f) > 1 else ""
        line = "|".join(f)
        if self._swap is not None and not (
            tag in ("-item", "-enditem") and any(x in line for x in _SWAPS)
        ):
            self._end_swap()
        if tag == "-activate" and len(f) > 3 and f[3] in ("move: Trick", "move: Switcheroo"):
            of = next((x[5:] for x in f[4:] if x.startswith("[of] ")), "")
            a, b = active.get(f[2][:3]), active.get(of[:3])
            if a and b:
                ka, kb = (f[2][:2], a), (of[:2], b)
                self._swap = [(ka, self.now.get(ka)), (kb, self.now.get(kb))]
            return
        if tag not in ("-item", "-enditem") or len(f) < 4 or not active.get(f[2][:3]):
            return
        key, item = (f[2][:2], active[f[2][:3]]), to_id(f[3])
        if tag == "-enditem":
            if self.now.get(key) is None:
                self.original.setdefault(key, item)
            self.now[key] = "none"
            self.changed.add(key)
        elif "[from]" not in line or "[from] ability: Frisk" in line:  # (a reveal)
            if self.now.get(key) is None:
                self.original.setdefault(key, item)
        else:
            if any(x in line for x in _SWAPS):
                self._got[key] = item
            elif any(x in line for x in _TAKERS):
                if self.now.get(key) is None:
                    self.original.setdefault(key, "none")
                # (the [of] one lost it: Magician's, Covet's, Bestow's giver's log no -enditem of
                # it -- Showdown's takeItem prints nothing; 2026-10-25 review: a Choice Scarf
                # Latios's turns before a Magician took it read itemless)
                of = next((x[5:] for x in f[4:] if x.startswith("[of] ")), "")
                lost = active.get(of[:3])
                if lost and of[:2] != f[2][:2]:
                    lk = (of[:2], lost)
                    if self.now.get(lk) is None:
                        self.original.setdefault(lk, item)
                    self.now[lk] = "none"
                    self.changed.add(lk)
            self.now[key] = item
            self.changed.add(key)


def item_changes(lines: list[str]) -> dict[tuple[str, str], str | None]:
    """(side, species id) -> the item it started with, for the mons whose item changed (``_Items``,
    on the shared field state ``logtrack.Track``: a mon keyed as its first switch-in named it):
    None if not revealed -- its hits before the change are of that item, the candidates' (not the
    one it holds now: 2026-10-24 review, a Choice Specs Latios's Surf read with the Life Orb a
    Trick gave it)."""
    t = _track(lines)
    return {k: t.items.original.get(k) for k in t.items.changed}


def _track(lines: list[str]):
    from alpha_poke.agents.logtrack import Track

    t = Track()
    for line in lines:
        t.feed(line.split("|"))
    t.finish()
    return t


class _Abilities:
    """A battle's abilities as its log shows them changing, per (side, species id) -- Showdown's
    Pokemon.setAbility / Battle.skillSwap, each till the mon switches out (clearVolatile: its
    baseAbility back): the ability it has now (None: the one it started with) and the one it
    started with once the log names it. The lines: -ability NEW OLD [from] (Trace, Role Play,
    Entrainment, Worry Seed, Simple Beam, Doodle; OLD absent in an older protocol); -activate
    "ability: Mummy" / "ability: Lingering Aroma" with the contact mon and its [ability] OLD;
    -activate Skill Swap A B [of] (Wandering Spirit's too: the user gets A, the [of] one B);
    -endability (Gastro Acid, Core Enforcer: suppressed, "none"). An announcement (-ability
    without [from]) is its ability now: the one it started with if unchanged."""

    def __init__(self):
        self.now: dict = {}
        self.original: dict = {}
        self.changed: set = set()

    def entered(self, key) -> None:
        self.now.pop(key, None)  # (its changes ended as it left)

    def _set(self, key, new: str, old: str = "") -> None:
        if self.now.get(key) is None and old:
            self.original.setdefault(key, to_id(old))
        self.now[key] = to_id(new) or "none"
        self.changed.add(key)

    def feed(self, f: list[str], active: dict) -> None:
        tag = f[1] if len(f) > 1 else ""
        if len(f) < 3 or not active.get(f[2][:3]):  # (-endability has no fourth field)
            return
        key = (f[2][:2], active[f[2][:3]])
        if tag == "-endability":
            self._set(key, "none")
        elif len(f) < 4:
            return
        elif tag == "-ability":
            if any(x.startswith("[from]") for x in f[4:]):
                self._set(key, f[3], f[4] if len(f) > 5 and not f[4].startswith("[") else "")
            elif self.now.get(key) is None:
                self.original.setdefault(key, to_id(f[3]))
        elif (
            tag == "-activate"
            and f[3] in ("ability: Mummy", "ability: Lingering Aroma")
            and len(f) > 4
        ):
            if self.now.get(key) is None:
                self.original.setdefault(key, to_id(f[3][9:]))  # (the holder's)
            mon = active.get(f[4][:3])
            if mon:
                old = next((x[10:] for x in f[5:] if x.startswith("[ability] ")), "")
                self._set((f[4][:2], mon), f[3][9:], old)
        elif tag == "-activate" and f[3].replace("move: ", "") == "Skill Swap" and len(f) > 6:
            of = next((x[5:] for x in f[4:] if x.startswith("[of] ")), "")
            other = active.get(of[:3])
            a, b = f[4].replace("[ability] ", ""), f[5].replace("[ability] ", "")
            if other and a and b and not b.startswith("[of]"):
                self._set(key, a, b)
                self._set((of[:2], other), b, a)


def ability_changes(lines: list[str]) -> dict[tuple[str, str], str | None]:
    """(side, species id) -> the ability it started with, for the mons whose ability changed
    (``_Abilities``, on the shared field state ``logtrack.Track``): None if the log never named it
    -- its hits before the change are of that ability, the candidates' (not the one it has now:
    2026-10-25 review, a Huge Power Azumarill's hit read with the Synchronize a Skill Swap gave it
    after)."""
    t = _track(lines)
    return {k: t.abilities.original.get(k) for k in t.abilities.changed}


def _candidates(
    belief, mon, team_names: tuple[str, ...], then=False, mix=None, ab=False
) -> tuple[list, list[float]]:
    """(item, ability, Spread) candidates of an opposing mon and their prior: the belief's team-
    conditioned item marginal (a revealed item alone), the usage of its possible abilities (a
    revealed one alone), the usage spreads. The item is the one it held when it hit / was hit:
    a gone item counts as unknown here; ``then``, for a mon whose item changed hands since
    (``item_changes``), the one it held before (None: not known -- not the one it holds now).
    The ability likewise the one it started with: ``ab``, for a mon whose ability changed since
    (``ability_changes``), the log's (None: not known -- the species', not poke-env's now)."""
    from alpha_poke.agents.belief_state import _preview_name, ability_probs, species_ability_probs
    from alpha_poke.agents.engine_state import base_marginal, rake_factors, raked, required_item
    from alpha_poke.agents.speed import spread_dist

    # (the sampler's base item marginal: engine_state.base_marginal -- the team prior's sees the
    # revealed items only; 2026-10-25)
    # (raked as the sampler draws: engine_state.rake_factors; sample_set swaps this prior for the
    # archetype's, raked alike: the factors cancel in its ratio)
    species = _preview_name(mon, team_names)
    marg = raked(base_marginal(belief, species, team_names, "item", mix),
                 rake_factors(belief, species, "item", mix))  # fmt: skip
    if then is not False and then is not None:
        items = [(then, 1.0)]
    elif then is None:
        items = _top_items(belief, marg)
    elif mon.item and mon.item != "unknown_item":
        items = [(mon.item, 1.0)]
    # (a forme's item: engine_state.required_item)
    elif required_item(mon) and (mix is None or mix > 0):
        items = [(required_item(mon), 1.0)]
    else:
        items = _top_items(belief, marg)
    if ab is not False and ab is not None:
        abilities = [(ab, 1.0)]
    else:
        abilities = list((ability_probs(mon) if ab is False else species_ability_probs(mon)).items()) \
            or [("none", 1.0)]  # fmt: skip
    spreads, ws = spread_dist(mon.species)
    if not spreads:
        spreads, ws = (belief.spread_for(mon.species),), (1.0,)
    spreads, ws = spreads[:TOP_SPREADS], ws[:TOP_SPREADS]
    cands, prior = [], []
    for it, pi in items:
        for ab, pa in abilities:
            for sp, w in zip(spreads, ws, strict=True):
                cands.append((it if it == OTHER else to_id(it), to_id(ab), sp))
                prior.append(pi * pa * (w if sum(ws) > 0 else 1.0))
    return cands, prior


def _top_items(belief, marg: dict) -> list[tuple[str, float]]:
    """F1's candidate items of a mon whose item is unknown: the TOP_ITEMS likeliest; with the
    belief's ``f1_all`` also the evidence items at F1_EVIDENCE_MIN and OTHER for the rest."""
    ranked = sorted(marg.items(), key=lambda kv: -kv[1])
    items = ranked[:TOP_ITEMS]
    if getattr(belief, "f1_all", False):
        from alpha_poke.belief.priors import evidence_items

        ev = evidence_items()
        more = [(i, p) for i, p in ranked[TOP_ITEMS:] if i in ev and p >= F1_EVIDENCE_MIN]
        listed = {i for i, _ in items + more}
        rest = sum(p for i, p in ranked if i not in listed)
        items = items + more + ([(OTHER, rest)] if rest > 0 else [])
    return items or [("none", 1.0)]


def damage_posteriors(battle, belief, theirs: list, team_names: tuple[str, ...], mix=None,
                      pct: bool = False, excluded: dict | None = None) -> dict:  # fmt: skip
    """Per opposing species id with clean hits: [(item, ability, Spread, posterior weight)] over
    its candidates (``_candidates``), from the turn-start states the search recorded
    (``record_base``). Cached per mon and evidence. ``pct``: our HP in percent too (a replay's
    side, its team pasted). ``excluded``: {poke-env species id: items the log rules out}
    (engine_state.excluded_items) -- never candidates."""
    import poke_engine as pe

    from alpha_poke.agents.damage import calc_stats
    from alpha_poke.agents.net_context import battle_log
    from alpha_poke.agents.pokeview import own_base_stats

    bases = getattr(battle, "_alpha_bases", None)
    if not bases:
        return {}
    role = battle.player_role or "p1"
    # (poke-env's messages, split at "|")
    lines = [m if isinstance(m, str) else "|".join(m) for m in battle_log(battle)]
    # (lines seen, hits, item changes, ability changes, the field state): once per new message
    parsed_log = getattr(battle, "_alpha_hits", None)
    if parsed_log is None or parsed_log[0] != len(lines):
        hs_all, track = hits_and_track(lines, role, pct)
        parsed_log = (
            len(lines),
            hs_all,
            {k: track.items.original.get(k) for k in track.items.changed},
            {k: track.abilities.original.get(k) for k in track.abilities.changed},
            track,
        )
        battle._alpha_hits = parsed_log
    them = "p2" if role == "p1" else "p1"
    changes = parsed_log[2]
    # (a mon's key in the log: by its nickname, not poke-env's species now -- issue #49)
    nick = {id(m): k for k, m in battle.opponent_team.items()}
    hs = [h for h in parsed_log[1] if h.turn in bases]
    if not hs:
        return {}
    cache = getattr(battle, "_alpha_dmg_post", None)
    if cache is None:
        cache = {}
        battle._alpha_dmg_post = cache
    parsed: dict[int, object] = {}
    out = {}
    for m in theirs:
        sp = parsed_log[4].key(them, nick.get(id(m), ""), m.species)
        mh = [h for h in hs if (h.defender if h.by_us else h.attacker) == sp]
        if not mh:
            continue
        then = changes.get((them, sp), False)  # (its item changed hands: the one it held then)
        ab = parsed_log[3].get((them, sp), False)  # (its ability changed: the one it started with)
        ex = tuple((excluded or {}).get(to_id(m.species), ()))
        key = (sp, len(mh), m.item, m.ability, then, ab, mix, ex)
        if key not in cache:
            cands, prior = _candidates(belief, m, team_names, then=then, mix=mix, ab=ab)
            # (its item unknown -- not a known one, the one it held then, a forme's own: the
            # candidates' items are the belief's guesses, the log's exclusions apply)
            from alpha_poke.agents.engine_state import required_item

            free = (
                (then is False or then is None)
                and m.item in (None, "unknown_item")
                and not (required_item(m) and (mix is None or mix > 0))
            )
            if free and ex:
                keep = [i for i, c in enumerate(cands) if c[0] not in ex]
                cands, prior = [cands[i] for i in keep], [prior[i] for i in keep]
            level = m.level or 100

            def hit_likes(cs: list, m=m, sp=sp, mh=mh, level=level) -> list:
                """Each hit's likelihoods of the candidates ``cs`` (a hit not readable: None)."""
                # (its own base stats: a transformed one's poke-env has its target's)
                stats = [calc_stats(own_base_stats(m), c[2], level=level) for c in cs]
                vec = [[s["hp"], s["atk"], s["def"], s["spa"], s["spd"], s["spe"]] for s in stats]
                out_ = []
                for h in mh:
                    base = bases[h.turn]
                    st = parsed.get(h.turn)
                    if st is None:
                        st = parsed[h.turn] = pe.State.from_string(base)
                    ours = h.attacker if h.by_us else h.defender
                    os_, ts = slot_of(st, True, ours), slot_of(st, False, sp)
                    if os_ is None or ts is None or our_disguised(st, ours, battle.team):
                        out_.append(None)
                        continue
                    on = h.defender_tera if h.by_us else h.tera  # their mon terastallized then
                    tera = on or (m.tera_type.name.lower() if m.tera_type else "typeless")
                    try:
                        # (OTHER: the items its candidates do not list, their damage no item's)
                        out_.append(likelihood(h, base, os_, ts, [("none" if c[0] == OTHER else c[0], c[1], v, tera, bool(on))
                                                                  for c, v in zip(cs, vec, strict=True)]))  # fmt: skip
                    except BaseException:  # noqa: BLE001 - an engine panic: no evidence from it
                        out_.append(None)
                return out_

            likes = hit_likes(cands) if cands else [[] for _ in mh]

            def unexplained(ls) -> bool:
                return any(lk is not None and max(lk, default=0.0) <= EPS for lk in ls)

            if cands and unexplained(likes):
                # (a hit no candidate explains: the extremes too -- issue #53)
                mass: dict = {}
                for c, p in zip(cands, prior, strict=True):
                    mass[c[:2]] = mass.get(c[:2], 0.0) + p
                have = {(c[2].nature, tuple(c[2].evs)) for c in cands}
                extra = [(*ia, f) for ia in mass for f in FALLBACK_SPREADS
                         if (f.nature, f.evs) not in have]  # fmt: skip
                if extra:
                    cands = cands + extra
                    prior = prior + [mass[c[:2]] * FALLBACK_W for c in extra]
                    # (a hit readable for both: an engine panic on one is no evidence)
                    likes = [a + b if a is not None and b is not None else None
                             for a, b in zip(likes, hit_likes(extra), strict=True)]  # fmt: skip
            if free and unexplained(likes):
                # (still none -- or every candidate ruled out: the damage items too, each at the
                # species' own prior -- at least STRONG_FLOOR: one never seen can still explain
                # it -- x its abilities' x the spreads' usage, the extremes at FALLBACK_W)
                from alpha_poke.agents.belief_state import _preview_name, ability_probs
                from alpha_poke.agents.engine_state import base_marginal, rake_factors, raked
                from alpha_poke.agents.speed import spread_dist

                species = _preview_name(m, team_names)
                marg = raked(base_marginal(belief, species, team_names, "item", mix),
                             rake_factors(belief, species, "item", mix))  # fmt: skip
                tot = sum(marg.values()) or 1.0
                have_items = {c[0] for c in cands}
                items = {it: max(marg.get(it, 0.0) / tot, STRONG_FLOOR) for it in STRONG_ITEMS
                         if it not in have_items and it not in ex}  # fmt: skip
                if ab is not False and ab is not None:
                    abs_ = {to_id(ab): 1.0}
                else:
                    abs_ = {to_id(a): p for a, p in ability_probs(m).items()} or {"none": 1.0}
                at = sum(abs_.values()) or 1.0
                us, uw = spread_dist(m.species)
                us, uw = list(us[:TOP_SPREADS]), list(uw[:TOP_SPREADS])
                if not us:
                    us, uw = [belief.spread_for(m.species)], [1.0]
                sw = sum(uw) or 1.0
                spreads = [(sp_, w / sw) for sp_, w in zip(us, uw, strict=True)]
                spreads += [(f, FALLBACK_W) for f in FALLBACK_SPREADS]
                extra, eprior = [], []
                for it, pi in items.items():
                    for a, pa in abs_.items():
                        for f, w in spreads:
                            extra.append((it, a, f))
                            eprior.append(pi * pa / at * w)
                if extra:
                    # (on the candidates' scale: their prior sums to the listed items' share)
                    scale = (
                        sum(prior) / max(sum(marg.get(c, 0.0) for c in have_items) / tot, 1e-9)
                        if cands
                        else 1.0
                    )
                    cands = cands + extra
                    prior = prior + [p * scale for p in eprior]
                    more = hit_likes(extra)
                    likes = [a + b if a is not None and b is not None else None
                             for a, b in zip(likes, more, strict=True)]  # fmt: skip
            if not cands:
                continue
            post = posterior(prior, [lk for lk in likes if lk is not None])
            cache[key] = [(c[0], c[1], c[2], p) for c, p in zip(cands, post, strict=True)]
        out[to_id(m.species)] = cache[key]  # (poke-env's species now: the callers' key)
    return out


def record_base(battle, state_string: str) -> None:
    """Keep the turn's first built world (side one = us) as its turn-start state: the base of the
    damage likelihood for the hits of that turn."""
    bases = getattr(battle, "_alpha_bases", None)
    if bases is None:
        bases = {}
        battle._alpha_bases = bases
    bases.setdefault(battle.turn, state_string)
