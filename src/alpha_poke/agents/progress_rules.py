"""A tie-break toward progress among near-equal root options (issue #57; #58's cases).

The search's horizon is a few turns; a slow cost (hazards stacked over many switch-ins, a foe
boosting to +6 behind a Substitute, a loop the opponent planned) is left to the leaf value, which
may not price it (#58: g4 gen9ou-<id>, g6 gen9ou-<id>). Where the search itself sees
no difference -- options within ``margin`` of its own choice -- this module prefers the option
that makes progress: never a no-op, a KO over a heal, hazard removal under a heavy hazard load,
an answer to a boosting foe, a break out of a flat loop.

Principles:

* Only near ties: the candidates are the root options with at least MIN_SHARE of the visits (and
  MIN_VISITS) whose mean is within ``margin`` of the search's choice's (the winning KO's: within
  WIN_MARGIN_SCALE x ``margin``). The search's clear preferences are never overridden; with no
  candidate scoring better by MIN_GAIN, its choice stands.
* General rules, checked with the engine (poke_engine.generate_instructions) on the root's belief
  worlds against the opponent's likely replies (the search's opponent visits): an option's effect
  is the difference between the outcomes after it and after doing nothing ("none") against the
  same reply in the same world -- what is attributable to our action, whatever the move.
* Default off; each rule can be switched on alone (``parse_rules``), for a search A/B per rule.
* Never in a decided position (the choice's mean within DECIDED of 0 or 1), never into or out of
  a tera (a "-tera" option is compared with "-tera" ones only).

The rules (features per candidate, combined as a weighted score; the weights set the priority:
futility > winning KO > KO > anti-setup > hazard removal > loop breaking > switch chip; item
removal and hazard setting never change a choice alone):

* futile (strict): the option's outcome distribution equals doing nothing's (but PP, last move,
  choice lock, fail markers, Protect's counter, turn counters, our own tera) in >= FUTILE_MIN of
  the worlds against EVERY reply of the opponent's and against its doing nothing -- counted only
  where our move is carried out (not when we are KO'd first, or held by their U-turn): Recover
  at full HP when faster, Stealth Rock up, Spikes at 3, Substitute up, status into a statused /
  immune target, a boost at +6, Taunt into a taunted foe, Trick into a Substitute.
* near_futile: only our active's HP differs, by at most NEAR_HEAL of its max (a 6% Recover); or
  futile on the replies' weighted average (an attack into a likely Protect: a guess of the
  reply's, a small negative in proportion).
* win / ko: the opposing active faints because of our option (minus doing nothing's) in >= KO_MIN
  of the worlds x replies (their switches among the replies): speed, priority, their move, our
  survival in the simulation. win: their last mon, with a wider margin.
* hazard_control: our hazard load (the mean entry chip of our benched mons: Stealth Rock by Rock
  effectiveness, Spikes layers on grounded mons, Toxic Spikes, Sticky Web; Boots / Magic Guard
  exempt) >= HAZ_MIN -> an option that lowers it (the engine's: Rapid Spin into a Ghost does
  nothing; Defog's removal of their own hazards counted against it), or a switch to a mon that
  can (half). Also a mild score for setting hazards the foe's worlds show no remover for.
* anti_setup: the opposing active is boosted (Attack / Sp. Atk >= +2, Speed +2 with an attacking
  boost, Defense >= +2 with Body Press in most worlds, a Substitute with an attacking boost) -> an
  option that answers it: its boosts gone (Haze, Clear Smog, phazing, a KO), a Choice item
  tricked onto it, Encore / Taunt applied, its Substitute broken, a status; against a Defense
  booster the damage it takes too (a special attack into Iron Defense); a switch to an Unaware
  mon.
* loop_breaker: LOOP_TURNS decisions with the opponent's active the same, ours one or two mons,
  the opponent repeating at most LOOP_THEIRS known actions, and our root value flat (risen less
  than LOOP_RISE) inside LOOP_VALUES (#57: low-value loops are often comebacks) -> an option
  outside the loop's actions with a lasting effect (a status, an item knocked off, hazards,
  Taunt / Encore, boosts dropped).
* item_removal: the foe's item removed (Knock Off on a holder) -- a tie's extra only.
* switch_chip: a switch whose entry chip (hazards) is >= CHIP_MIN, against a near tie.

The players' hook (``Hook``): after the search's own final choice (most visited / lcb / by_value,
then a mixed draw), on that choice and its near ties; every firing is logged (rule, margin, both
options) to the player's log and trace.
"""

from __future__ import annotations

import logging
import os
from dataclasses import asdict, dataclass, field

import poke_engine as pe

log = logging.getLogger("alpha_poke.progress")

RULES = ("futile", "near_futile", "win", "ko", "hazard_control", "anti_setup", "loop_breaker",
         "item_removal", "switch_chip")  # fmt: skip
# (2026-11-12: all of them at once lost 35 Elo in a search A/B -- split into the conservative ones
# that rest on no guess of the opponent's reply -- futile: a strict no-op; win: a KO of their last
# mon -- and the rest: near_futile (a small heal, an attack into a likely Protect / switch), ko)
CONSERVATIVE = ("futile", "win")

# ---- the candidates
# the value margin (#57's user's choice: a 0.02 difference in the search's mean is within its
# noise at a few seconds, and below what it can tell apart between near-equal plans)
DEFAULT_MARGIN = 0.02
# an option's mean is trusted only with enough visits: at the ladder's ~60k iterations 5% is
# ~3,000 visits (SE of a mean ~0.35 / sqrt(3000) = 0.006, well under the margin); at the A/B bots'
# 3,000 iterations 150 visits (SE ~0.03, about the margin: options below it are noise)
MIN_SHARE = 0.05
MIN_VISITS = 50
# the winning KO (their last mon) may override a search preference this many margins wide: the
# game ends now, any later plan of the search's is a risk
WIN_MARGIN_SCALE = 2.5
# the best progress score must beat the search's choice's by this much (below it: a toss-up
# between progress features of the same size -- the search's choice stands)
MIN_GAIN = 0.5
# a decided position (the search's choice's mean at most DECIDED or at least 1 - DECIDED): nothing
# to break ties for -- every option's mean is ~0 or ~1, the margin takes in all of them (2026-11-12
# A/B log: 158 of 666 changes were there, Haze / Aura Sphere at a 0.002-0.03 winning chance)
DECIDED = 0.03

# ---- the simulation
# worlds simulated (the first ones: they are independent belief draws; 8 x 4 replies x ~4 options
# keeps a decision's rule check near 0.1 s)
MAX_WORLDS = 8
# the opponent's replies: the most visited ones up to this many, covering REPLY_MASS of the visits
MAX_REPLIES = 4
REPLY_MASS = 0.9

# ---- the features
# futility: an option whose outcomes equal doing nothing's in this share of the worlds x replies
# -- counted only where our move is carried out (a PP spent: 2026-11-12, the A/B log's "futile"
# Earthquake / Make It Rain / Surf were KO'd first, or held by the foe's U-turn: the engine ends
# the turn at the pivot's switch, our move saved for later); strict (rule futile): in this share of
# the worlds for EVERY reply of the opponent's (and for its doing nothing), not on average -- no
# guess of its reply in it
FUTILE_MIN = 0.9
# a (world, reply) counts when our move is carried out in at least this share of its outcomes; a
# verdict needs this share of the replies' weight (and of the worlds against doing nothing)
ACTED_MIN = 0.5
INFORMATIVE_MIN = 0.5
# near-futile: only our active's HP differs from doing nothing's, by at most this share of its max
NEAR_HEAL = 0.10
HEAL_MIN = 0.01  # (and at least this: 2026-11-12, a 0.001 "heal" made Sucker Punch near-futile)
# the score's units (see WEIGHTS): futile -1, near-futile NEAR_SCORE, partly futile
# PARTIAL_SCORE x the futile share (alone never a change, < MIN_GAIN: an attack into a likely
# Protect or Ghost switch-in is a guess of the reply's the search priced, not a no-op)
NEAR_SCORE = -0.3
PARTIAL_SCORE = -0.04
# a KO counts when our option makes the foe's active faint in this share of the worlds x replies
KO_MIN = 0.9
# anti-setup trigger: Attack or Sp. Atk at this many stages; Speed at it with an attacking stat
# at +1 (Dragon Dance); Defense at it with Body Press; a Substitute with an attacking boost
BOOST_MIN = 2
BODY_PRESS_SHARE = 0.5  # (Defense counts when this share of the worlds give it Body Press)
# hazards: our load (mean entry chip of the benched mons, a share of max HP) that triggers removal
HAZ_MIN = 0.15
# the chip-equivalents of the non-damaging hazards (a poisoning / a Speed drop on entry)
TSPIKES_EQ = (0.0, 0.08, 0.12)  # (by layers: poison, toxic)
WEB_EQ = 0.04
SPIKES_FRAC = (0.0, 1 / 8, 1 / 6, 1 / 4)
# setting hazards: one Stealth Rock on neutral mons (1/8) = a full point
HAZ_SET_UNIT = 0.125
# a switch whose entry chip is at least this is penalized (switch_chip), a full point at
# CHIP_UNIT (2026-11-12: 0.10 hit every switch under a neutral Stealth Rock -- 130 changes in the
# A/B log, against switching as such; then 0.25 still hit rocks on any Rock-weak mon -- a cost the
# search sees at once; now heavy hazards only: rocks + three Spikes, rocks on a 4x weak mon)
CHIP_MIN = 0.3
CHIP_UNIT = 0.6
# loops (#57's: the same two actives for >= 5 consecutive turns): this many consecutive decisions
# (with the current one); the opponent repeating at most LOOP_THEIRS distinct known actions, we at
# most LOOP_ACTIONS; broken only if our value rose less than LOOP_RISE over the window and lies in
# LOOP_VALUES (#57: low-value loops are comebacks -- 0-0.2 won 33% vs 7% predicted; a won loop
# needs no help). 2026-11-12: 5 turns / 3 actions each found "loops" in ordinary pivoting
LOOP_TURNS = 6
LOOP_ACTIONS = 3
LOOP_THEIRS = 2
LOOP_RISE = 0.02
LOOP_VALUES = (0.2, 0.9)
# the foe's known hazard removal (the opponent's worlds: a set's moves; ours are checked with
# the engine): with it, setting hazards is worth less
REMOVAL_MOVES = frozenset({"rapidspin", "mortalspin", "defog", "tidyup", "courtchange"})

# the weights: one point of a feature = this many score points (the priority order)
WEIGHTS = {
    "futile": 10.0,  # a no-op loses to anything near: it hands the foe a free turn
    "win": 6.0,  # (ko's: the game won now)
    "ko": 4.0,  # a KO simplifies: one threat less, a free switch-in for us
    "anti_setup": 3.0,  # a boosting foe is a long-horizon threat the value underprices (#58 case 4)
    "hazard_control": 2.0,  # hazard chip is paid on every later switch-in (#58 case 3)
    "hazard_set": 0.4,  # (hazard_control's mild part, never a change alone: < MIN_GAIN)
    "loop_breaker": 1.5,  # a flat loop is the opponent's plan; progress beats waiting
    "item_removal": 0.3,  # Knock Off's lasting edge: a tie's extra, never a change alone
    "switch_chip": 1.0,  # a switch into heavy hazards when staying is as good
}

# signature parts left out (not a lasting effect of our action)
_IGNORE_VOL = frozenset({"MOVEFAILED", "LASTMOVEFAILED", "PROTECT", "FLINCH", "ROOST"})
_BOOSTS = ("attack", "defense", "special_attack", "special_defense", "speed", "accuracy",
           "evasion")  # fmt: skip
_DURATIONS = ("confusion", "encore", "lockedmove", "slowstart", "taunt", "yawn", "healblock",
              "magnetrise", "throatchop")  # fmt: skip
_CONDITIONS = (
    "aurora_veil",
    "crafty_shield",
    "healing_wish",
    "light_screen",
    "lucky_chant",
    "lunar_dance",
    "mat_block",
    "mist",
    "quick_guard",
    "reflect",
    "safeguard",
    "spikes",
    "stealth_rock",
    "sticky_web",
    "tailwind",
    "toxic_count",
    "toxic_spikes",
    "wide_guard",
)  # fmt: skip (protect left out: a counter)


def parse_rules(text) -> frozenset[str]:
    """``ALPHA_PROGRESS``'s value: comma-separated rule names, "all", or "conservative" (futile,
    win); "" / None: off."""
    if not text:
        return frozenset()
    if isinstance(text, (set, frozenset, list, tuple)):
        names = {str(t).strip() for t in text}
    else:
        names = {t.strip() for t in str(text).split(",") if t.strip()}
    if "all" in names:
        return frozenset(RULES)
    if "conservative" in names:
        names = (names - {"conservative"}) | set(CONSERVATIVE)
    unknown = names - set(RULES)
    if unknown:
        raise ValueError(
            f"unknown progress rules {sorted(unknown)} (known: {', '.join(RULES)}, all)"
        )
    return frozenset(names)


@dataclass
class RootOption:
    name: str  # the search's option name: "earthquake", "earthquake-tera", "switch greattusk"
    visits: float
    mean: float


@dataclass
class TurnRecord:
    """One past decision of the game: the actives, our option played, the opponent's choice that
    turn (a move id or "switch <species>"; None: unknown), our root value."""

    turn: int
    me: str
    opp: str
    ours: str
    theirs: str | None
    value: float | None


@dataclass
class Result:
    chosen: str  # the option to play
    original: str  # the search's choice
    changed: bool = False
    margin: float = DEFAULT_MARGIN
    fired: list = field(default_factory=list)  # [{rule, gain, ...}] of the change
    scores: dict = field(default_factory=dict)  # option -> {feature: score points}
    notes: dict = field(default_factory=dict)  # the triggers (load, boosts, loop)

    def trace(self) -> dict:
        """The firing as a trace row's field."""
        return {"from": self.original, "to": self.chosen, "margin": self.margin,
                "fired": self.fired, "notes": self.notes}  # fmt: skip


# ---- the engine side


def _choice(name: str) -> str:
    if name in ("No Move", "struggle"):
        return "none"
    return name.removeprefix("switch ")


def _alive(m) -> bool:
    return m.hp > 0 and str(m.id).lower() not in ("", "none")


def _side_sig(sd, mons, skip_hp: int | None = None, own: bool = False) -> tuple:
    """A side's state but the parts no lasting effect of our action (PP, last move, choice lock,
    fail markers, Protect's counter, turn counters); ``own`` (our side): its types and tera left
    out too -- a "-tera" option's tera is not the move's effect (2026-11-12: Recover-tera "did
    something" at full HP)."""
    out = [str(sd.active_index), sd.substitute_health, sd.force_switch, sd.force_trapped,
           sd.baton_passing, sd.shed_tailing, tuple(sd.wish), tuple(sd.future_sight),
           frozenset(v for v in sd.volatile_statuses if v not in _IGNORE_VOL)]  # fmt: skip
    out += [getattr(sd, f"{b}_boost") for b in _BOOSTS]
    d = sd.volatile_status_durations
    out += [getattr(d, k) for k in _DURATIONS]
    sc = sd.side_conditions
    out += [getattr(sc, k) for k in _CONDITIONS]
    for i, m in enumerate(mons):
        out.append(
            (
                str(m.id),
                None if i == skip_hp else m.hp,
                str(m.status),
                str(m.item),
                str(m.ability),
                None if own else tuple(m.types),
                None if own else m.terastallized,
                m.rest_turns,
            )  # fmt: skip
        )
    return tuple(out)


def _hazards(sc) -> tuple[int, int, int, int]:
    return sc.stealth_rock, sc.spikes, sc.toxic_spikes, sc.sticky_web


_CHART = None


def _effectiveness(attack: str, types) -> float:
    global _CHART
    if _CHART is None:
        from poke_env.data import GenData

        _CHART = GenData.from_gen(9).type_chart
    m = 1.0
    for t in types:
        t = str(t).upper()
        if t in ("TYPELESS", "NONE", ""):
            continue
        m *= _CHART.get(t, {}).get(attack.upper(), 1)
    return m


def _entry(m) -> tuple[float, bool, bool]:
    """(Stealth Rock's chip, grounded and hit by Spikes / Sticky Web, poisoned by Toxic Spikes)
    of a mon switching in (Showdown's onSwitchIn: Boots, Magic Guard, isGrounded)."""
    item, ability = str(m.item).lower(), str(m.ability).lower()
    if item == "heavydutyboots":
        return 0.0, False, False
    types = (m.tera_type,) if m.terastallized else tuple(m.types)
    tl = {str(t).lower() for t in types}
    grounded = "flying" not in tl and ability != "levitate" and item != "airballoon"
    guard = ability == "magicguard"
    sr = 0.0 if guard else _effectiveness("rock", types) / 8
    tsp = grounded and not tl & {"poison", "steel"} and str(m.status).lower() == "none"
    return sr, grounded and not guard, tsp


def _load_fn(sd, mons):
    """A side's hazard load as a function of its hazards (sr, spikes, tspikes, web): the mean
    entry chip of its alive benched mons (their entry multipliers from this state)."""
    act = int(sd.active_index)
    bench = [_entry(m) for i, m in enumerate(mons) if i != act and _alive(m)]

    def load(h) -> float:
        if not bench:
            return 0.0
        sr, spk, tsp, web = h
        tot = 0.0
        for srm, grounded, tsp_ok in bench:
            tot += sr * srm
            if grounded:
                tot += SPIKES_FRAC[min(spk, 3)] + (WEB_EQ if web else 0.0)
            if tsp_ok and tsp:
                tot += TSPIKES_EQ[min(tsp, 2)]
        return tot / len(bench)

    return load


@dataclass
class _Ctx:
    our_idx: int
    foe_idx: int
    foe_boost0: int
    foe_sub0: int
    foe_item0: str
    foe_status0: str
    our_load: object
    their_load: object


def _relevant_boost(sd) -> int:
    return sum(
        max(0, getattr(sd, f"{b}_boost"))
        for b in ("attack", "defense", "special_attack", "special_defense", "speed")
    )


def _summary(st, ctx: _Ctx) -> dict:
    sd1, sd2 = st.side_one, st.side_two
    m1, m2 = sd1.pokemon, sd2.pokemon
    foe = m2[ctx.foe_idx]
    same = int(sd2.active_index) == ctx.foe_idx
    vol = set(sd2.volatile_statuses) if same else set()
    item = str(foe.item).lower()
    return {
        "sig": (
            _side_sig(sd1, m1, own=True),
            _side_sig(sd2, m2),
            str(st.weather),
            str(st.terrain),
            st.trick_room,
        ),  # fmt: skip
        "sig_nohp": (
            _side_sig(sd1, m1, ctx.our_idx, own=True),
            _side_sig(sd2, m2),
            str(st.weather),
            str(st.terrain),
            st.trick_room,
        ),  # fmt: skip
        "our_hp": m1[ctx.our_idx].hp / max(1, m1[ctx.our_idx].maxhp),
        "foe_hp": max(0, foe.hp) / max(1, foe.maxhp),
        "ko": foe.hp <= 0,
        "win": all(m.hp <= 0 for m in m2 if str(m.id).lower() not in ("", "none")),
        "status": str(foe.status).lower() != "none" and ctx.foe_status0 == "none",
        "item_lost": ctx.foe_item0 not in ("none", "") and item in ("none", ""),
        "choice": item.startswith("choice") and not ctx.foe_item0.startswith("choice"),
        "out": not same and foe.hp > 0,
        "boost": _relevant_boost(sd2) if same else 0,
        "encore": "ENCORE" in vol,
        "taunt": "TAUNT" in vol,
        "sub_broken": ctx.foe_sub0 > 0 and (not same or sd2.substitute_health <= 0),
        "our_load": ctx.our_load(_hazards(sd1.side_conditions)),
        "their_load": ctx.their_load(_hazards(sd2.side_conditions)),
    }


def _outcomes(text: str, ours: str, theirs: str, ctx: _Ctx) -> list | None:
    """[(probability, summary)] of one turn, or None: an option this world lacks. Each summary's
    ``acted``: our move was carried out (side one spent its PP) -- not when our active fainted or
    could not move first, nor when the foe's pivot (U-turn) ended the turn before it (the engine
    saves our move for after their switch-in)."""
    try:
        branches = pe.generate_instructions(pe.State.from_string(text), ours, theirs)
    except BaseException:  # noqa: BLE001 - this world has no such option (or the engine refuses)
        return None
    tot = sum(b.percentage for b in branches) or 1.0
    out = []
    for b in branches:
        st = pe.State.from_string(text).apply_instructions(b)
        summ = _summary(st, ctx)
        reprs = [repr(i) for i in b.instruction_list]
        summ["acted"] = any(r.startswith("DecrementPP SideOne") for r in reprs)
        # (a pivot -- ours or theirs -- ends the engine's turn at its switch, the other side's
        # move saved for after it: the turn is not complete, its outcome not comparable)
        summ["complete"] = not any(
            "MoveSecondSwitchOutMove" in r and not r.endswith("-> NONE") for r in reprs
        )
        out.append((b.percentage / tot, summ))
    return out


def _tv(a: list, b: list, key: str) -> float:
    """Total variation distance between two outcome distributions by ``key``."""
    pa, pb = {}, {}
    for p, s in a:
        pa[s[key]] = pa.get(s[key], 0.0) + p
    for p, s in b:
        pb[s[key]] = pb.get(s[key], 0.0) + p
    return 0.5 * sum(abs(pa.get(k, 0.0) - pb.get(k, 0.0)) for k in set(pa) | set(pb))


def _mean(outs: list, key: str) -> float:
    return sum(p * float(s[key]) for p, s in outs)


_NUMERIC = ("our_hp", "foe_hp", "ko", "win", "status", "item_lost", "choice", "out", "boost",
            "encore", "taunt", "sub_broken", "our_load", "their_load")  # fmt: skip


def _futility(opt: list, base: list) -> tuple[float, float] | None:
    """(futile share, near-futile share) of one (world, reply): 1 - the outcome distributions'
    distance over the mass where our move was carried out; None: not carried out enough to tell
    (every move is "doing nothing" when we are KO'd first)."""
    acted = sum(p for p, s in opt if s["acted"] and s["complete"])
    if acted < ACTED_MIN:
        return None
    return (1.0 - min(1.0, _tv(opt, base, "sig") / acted),
            1.0 - min(1.0, _tv(opt, base, "sig_nohp") / acted))  # fmt: skip


def _effects(texts: list, option: str, replies: list, ctx: _Ctx, base_cache: dict) -> dict | None:
    """The option's effects against the replies over the worlds: each a weighted mean of
    (after the option) - (after doing nothing). ``futile`` / ``near``: the weighted futile shares
    over the informative (world, reply)s (0 without a verdict: under INFORMATIVE_MIN of the
    weight); ``strict``: the least futile share among the replies and the opponent's doing
    nothing, each over its informative worlds (0 when doing nothing's are too few)."""
    acc = {k: 0.0 for k in _NUMERIC}
    acc["win_abs"] = 0.0
    wsum = inf_w = fut_w = near_w = 0.0
    per: dict = {}  # reply -> [futile shares of its informative worlds, worlds tried]
    for wi, text in enumerate(texts):
        # (the strict check's replies: every move of their active in this world and doing
        # nothing -- weight 0, not in the averages: 2026-11-12, Mirror Coat "futile" against the
        # one reply the search expected, Slack Off)
        known = {r for r, _ in replies}
        sd2 = pe.State.from_string(text).side_two
        extra = [str(m.id).lower() for m in sd2.pokemon[int(sd2.active_index)].moves
                 if not m.disabled and str(m.id).lower() not in known | {"none"}]  # fmt: skip
        checks = list(replies) + [(m, 0.0) for m in extra]
        checks += [("none", 0.0)] if "none" not in known else []
        for rname, w in checks:
            key = (wi, rname)
            if key not in base_cache:
                base_cache[key] = _outcomes(text, "none", rname, ctx)
            base = base_cache[key]
            opt = _outcomes(text, _choice(option), rname, ctx)
            if base is None or opt is None:
                continue
            fut = _futility(opt, base)
            rec = per.setdefault(rname, [[], 0])
            rec[1] += 1
            if fut is not None:
                rec[0].append(fut[0])
            if w <= 0:  # (the strict check's only)
                continue
            if sum(p for p, s in opt if s["complete"]) < ACTED_MIN:
                continue  # (a pivot's unfinished turn: no effect to compare)
            wsum += w
            if fut is not None:
                inf_w += w
                fut_w += w * fut[0]
                near_w += w * fut[1]
            acc["win_abs"] += w * _mean(opt, "win")
            for k in _NUMERIC:
                acc[k] += w * (_mean(opt, k) - _mean(base, k))
    if wsum <= 0:
        return None
    out = {k: v / wsum for k, v in acc.items()}
    verdict = inf_w >= INFORMATIVE_MIN * wsum
    out["futile"] = fut_w / inf_w if verdict else 0.0
    out["near"] = near_w / inf_w if verdict else 0.0
    out["informative"] = inf_w / wsum
    shares = [sum(f) / len(f) for f, n in per.values() if n and len(f) >= INFORMATIVE_MIN * n]
    none_ok = "none" in per and len(per["none"][0]) >= INFORMATIVE_MIN * max(1, per["none"][1])
    out["strict"] = min(shares) if verdict and none_ok and shares else 0.0
    out["heal"] = out["our_hp"]
    out["dmg"] = -out["foe_hp"]
    out["our_reduction"] = -out["our_load"]
    out["their_increase"] = out["their_load"]
    # (the share of the foe's boosts gone because of us: Haze, phazing, a KO)
    out["boost_drop"] = (min(1.0, max(0.0, -out["boost"]) / ctx.foe_boost0)
                         if ctx.foe_boost0 else 0.0)  # fmt: skip
    return out


def _replies(texts: list, theirs) -> list:
    """The opponent's replies [(engine choice, weight)]: the search's most visited ones, else
    the moves of their active in world 0 (uniform)."""
    if theirs:
        tot = sum(w for _, w in theirs) or 1.0
        ranked = sorted(((n, w / tot) for n, w in theirs if w > 0), key=lambda x: -x[1])
        out, mass = [], 0.0
        for n, w in ranked[:MAX_REPLIES]:
            out.append((_choice(n), w))
            mass += w
            if mass >= REPLY_MASS:
                break
        if out:
            return out
    sd = pe.State.from_string(texts[0]).side_two
    act = sd.pokemon[int(sd.active_index)]
    moves = [str(m.id).lower() for m in act.moves if str(m.id).lower() != "none" and not m.disabled]
    return [(m, 1.0 / len(moves)) for m in moves] or [("none", 1.0)]


def _switch_effects(texts: list, option: str, ctx: _Ctx, want_removal: bool) -> dict:
    """A switch's features: its entry chip, Unaware, and (one step on, against a foe doing
    nothing) the most of our hazard load one of the incoming mon's moves removes. (2026-11-12: no
    one-step "answer" to a boosted foe any more -- its move against a foe doing nothing was a KO
    or a forced switch far too often: a free turn the foe never gives.)"""
    out = {"chip": 0.0, "unaware": False, "removal": 0.0}
    st = pe.State.from_string(texts[0])
    sd1 = st.side_one
    name = _choice(option)
    mon = next((m for m in sd1.pokemon if str(m.id).lower() == name), None)
    if mon is None:
        return out
    srm, grounded, tsp_ok = _entry(mon)
    sr, spk, tsp, web = _hazards(sd1.side_conditions)
    chip = sr * srm + (SPIKES_FRAC[min(spk, 3)] + (WEB_EQ if web else 0.0) if grounded else 0.0)
    chip += TSPIKES_EQ[min(tsp, 2)] if tsp and tsp_ok else 0.0
    out["chip"] = chip
    out["unaware"] = str(mon.ability).lower() == "unaware"
    if not want_removal:
        return out
    for text in texts[:2]:
        try:
            br = pe.generate_instructions(pe.State.from_string(text), name, "none")
        except BaseException:  # noqa: BLE001
            continue
        if not br:
            continue
        after = pe.State.from_string(text).apply_instructions(max(br, key=lambda b: b.percentage))
        atext = after.to_string()
        sub = _Ctx(int(after.side_one.active_index), ctx.foe_idx, ctx.foe_boost0, ctx.foe_sub0,
                   ctx.foe_item0, ctx.foe_status0, ctx.our_load, ctx.their_load)  # fmt: skip
        now = ctx.our_load(_hazards(after.side_one.side_conditions))
        if now <= 0:
            continue
        cache: dict = {}
        for m in after.side_one.pokemon[sub.our_idx].moves:
            mid = str(m.id).lower()
            if mid == "none" or m.disabled:
                continue
            eff = _effects([atext], mid, [("none", 1.0)], sub, cache)
            if eff is not None:
                net = (eff["our_reduction"] - max(0.0, -eff["their_increase"])) / now
                out["removal"] = max(out["removal"], min(1.0, max(0.0, net)))
    return out


# ---- the rules


def _anti_value(e: dict, damage: bool) -> float:
    """How much an option answers a boosted foe (0-1), from its effects; ``damage``: the damage
    it takes counts too (a Defense booster: a special attack ignores its +6; 2026-11-12: for an
    attacking booster damage made every strong attack an "answer" -- it is not one)."""
    v = max(
        e["boost_drop"],
        e["out"],
        e["ko"],
        0.7 * e["choice"],
        0.7 * e["encore"],
        0.5 * e["taunt"],
        0.4 * e["status"],
        0.3 * e["sub_broken"],
    )
    extra = 0.6 * min(1.0, max(0.0, e["dmg"]) / 0.5) if damage else 0.0
    return min(1.0, max(0.0, v) + extra)


def _loop(history: list, me: str, opp: str, value: float | None) -> dict | None:
    """The loop the current decision is in, or None: the LOOP_TURNS - 1 decisions before it on
    consecutive turns with the opponent's active the same as now, ours one or two mons (a wall
    and its pivot partner: #58 case 4's Garganacl / Moltres vs Zamazenta), the opponent's choices
    all known and at most LOOP_THEIRS distinct, ours at most LOOP_ACTIONS. Its window: our mons,
    our / their actions, our value's rise, and ``flat``: the rise under LOOP_RISE with the value
    within LOOP_VALUES (the loops broken)."""
    from alpha_poke.analysis.roles import to_id

    hist = [h for h in history if h is not None][-(LOOP_TURNS - 1) :]
    if len(hist) < LOOP_TURNS - 1:
        return None
    turns = [h.turn for h in hist]
    if any(b != a + 1 for a, b in zip(turns, turns[1:], strict=False)):
        return None
    mons = {to_id(h.me) for h in hist} | {to_id(me)}
    if len(mons) > 2 or any(to_id(h.opp) != to_id(opp) for h in hist):
        return None
    if any(h.theirs is None for h in hist):
        return None
    ours = {h.ours.removesuffix("-tera") for h in hist}
    theirs = {h.theirs.removesuffix("-tera") for h in hist}
    if len(ours) > LOOP_ACTIONS or len(theirs) > LOOP_THEIRS:
        return None
    vals = [h.value for h in hist if h.value is not None]
    rise = (value - vals[0]) if (value is not None and vals) else 0.0
    inside = value is not None and LOOP_VALUES[0] <= value <= LOOP_VALUES[1]
    return {"turns": len(hist) + 1, "mons": sorted(mons), "ours": sorted(ours),
            "theirs": sorted(theirs), "rise": round(rise, 3),
            "flat": rise < LOOP_RISE and inside}  # fmt: skip


def decide(options: list, chosen: str, worlds: list, *, rules, margin: float = DEFAULT_MARGIN,
           theirs: list | None = None, history: list = (), value: float | None = None,
           max_worlds: int = MAX_WORLDS) -> Result:  # fmt: skip
    """The option to play among the search's ``options`` [RootOption] given its ``chosen`` one,
    the root's belief ``worlds`` (engine states or their strings, side one = us), the opponent's
    root ``theirs`` [(option name, visits)] (None: their active's moves, uniform), the game's
    ``history`` [TurnRecord] before this decision and our root ``value``."""
    rules = parse_rules(rules) if not isinstance(rules, frozenset) else rules
    res = Result(chosen=chosen, original=chosen, margin=margin)
    by = {o.name: o for o in options}
    if not rules or chosen not in by or not worlds:
        return res
    total = sum(o.visits for o in options) or 1.0
    ch = by[chosen]
    if not DECIDED < ch.mean < 1 - DECIDED:
        return res
    wide = margin * (WIN_MARGIN_SCALE if "win" in rules else 1.0)
    # (like with like: never into or out of a tera by progress -- 2026-11-12, 50 of 666 changes
    # in the A/B log spent the tera for an "effect" that was the tera's own)
    tera = chosen.endswith("-tera")
    cands = [o for o in options if o.name != chosen and o.visits / total >= MIN_SHARE
             and o.visits >= MIN_VISITS and o.mean >= ch.mean - wide
             and o.name.endswith("-tera") == tera]  # fmt: skip
    if not cands:
        return res
    texts = [w if isinstance(w, str) else w.to_string() for w in worlds[:max_worlds]]
    st0 = pe.State.from_string(texts[0])
    sd1, sd2 = st0.side_one, st0.side_two
    our_idx, foe_idx = int(sd1.active_index), int(sd2.active_index)
    foe = sd2.pokemon[foe_idx]
    ctx = _Ctx(our_idx, foe_idx, _relevant_boost(sd2), sd2.substitute_health,
               str(foe.item).lower(), str(foe.status).lower(), _load_fn(sd1, sd1.pokemon),
               _load_fn(sd2, sd2.pokemon))  # fmt: skip
    replies = _replies(texts, theirs)

    # the triggers
    notes: dict = {}
    load_now = ctx.our_load(_hazards(sd1.side_conditions))
    haz = "hazard_control" in rules and load_now >= HAZ_MIN
    notes["our_hazard_load"] = round(load_now, 3)
    boosts = {b: getattr(sd2, f"{b}_boost") for b in _BOOSTS[:5]}
    press = 0.0
    for t in texts:
        s2 = pe.State.from_string(t).side_two
        mv = {str(m.id).lower() for m in s2.pokemon[int(s2.active_index)].moves}
        press += "bodypress" in mv
    press /= len(texts)
    off = max(boosts["attack"], boosts["special_attack"])
    press_def = boosts["defense"] if press >= BODY_PRESS_SHARE else 0
    defensive = press_def >= BOOST_MIN
    boosted = (off >= BOOST_MIN or (boosts["speed"] >= BOOST_MIN and off >= 1) or defensive
               or (sd2.substitute_health > 0 and max(off, press_def) >= 1))  # fmt: skip
    anti = "anti_setup" in rules and boosted
    if boosted:
        notes["foe_boosts"] = {k: v for k, v in boosts.items() if v}
        notes["foe_sub"] = sd2.substitute_health > 0
    loop = None
    if "loop_breaker" in rules:
        loop = _loop(list(history), str(sd1.pokemon[our_idx].id), str(foe.id), value)
        if loop:
            notes["loop"] = loop
    breaking = bool(loop and loop["flat"])
    p_removal = 0.0
    if "hazard_control" in rules:
        for t in texts:
            s2 = pe.State.from_string(t).side_two
            p_removal += any(str(m.id).lower() in REMOVAL_MOVES for p in s2.pokemon if _alive(p)
                             for m in p.moves)  # fmt: skip
        p_removal /= len(texts)

    base_cache: dict = {}
    scores: dict = {}
    feats: dict = {}
    for o in [ch, *cands]:
        within = o.mean >= ch.mean - margin
        sc: dict = {}
        f: dict = {}
        if o.name.startswith("switch "):
            sw = _switch_effects(texts, o.name, ctx, haz)
            f.update(sw)
            if not within:  # (a switch never wins the game at once)
                continue
            if anti and sw["unaware"]:
                sc["anti_setup"] = WEIGHTS["anti_setup"] * 0.8
            if haz and sw["removal"] > 0:
                sc["hazard_control"] = WEIGHTS["hazard_control"] * 0.5 * sw["removal"]
            if "switch_chip" in rules and sw["chip"] >= CHIP_MIN:
                sc["switch_chip"] = -WEIGHTS["switch_chip"] * min(1.0, sw["chip"] / CHIP_UNIT)
        else:
            e = _effects(texts, o.name, replies, ctx, base_cache)
            if e is None:
                scores[o.name], feats[o.name] = {}, {}
                continue
            f.update({k: round(v, 3) for k, v in e.items()})
            if "win" in rules and e["win_abs"] >= KO_MIN and e["ko"] >= KO_MIN:
                sc["win"] = WEIGHTS["win"]
            if not within:  # (between the margin and the win's wider one: the win alone counts)
                if sc:
                    scores[o.name], feats[o.name] = sc, f
                continue
            f["near_only"] = round(e["near"] - e["futile"], 3)
            futile = e["strict"] >= FUTILE_MIN
            if "futile" in rules and futile:
                sc["futile"] = -WEIGHTS["futile"]
            elif "near_futile" in rules:
                if e["near"] >= FUTILE_MIN and HEAL_MIN <= e["heal"] <= NEAR_HEAL + 1e-9:
                    sc["near_futile"] = WEIGHTS["futile"] * NEAR_SCORE
                elif e["futile"] > 0.05:
                    sc["near_futile"] = WEIGHTS["futile"] * PARTIAL_SCORE * e["futile"]
            if "ko" in rules and "win" not in sc and e["ko"] >= KO_MIN:
                sc["ko"] = WEIGHTS["ko"]
            if anti and not futile:
                sc["anti_setup"] = WEIGHTS["anti_setup"] * _anti_value(e, defensive)
            if "hazard_control" in rules and not futile:
                if haz and load_now > 0:
                    net = (e["our_reduction"] - max(0.0, -e["their_increase"])) / load_now
                    if net > 0.05:
                        sc["hazard_control"] = WEIGHTS["hazard_control"] * min(1.0, net)
                if e["their_increase"] > 0.01:
                    sc["hazard_set"] = (WEIGHTS["hazard_set"] * (1 - p_removal)
                                        * min(1.0, e["their_increase"] / HAZ_SET_UNIT))  # fmt: skip
            if breaking and not futile:
                used = {a.removesuffix("-tera") for a in loop["ours"]}
                if o.name.removesuffix("-tera") not in used:
                    # (lasting effects only -- 2026-11-12: damage and "a different action" made
                    # any attack a loop breaker; the foe heals damage back in a loop)
                    prog = max(e["status"], e["item_lost"],
                               0.8 * min(1.0, max(0.0, e["their_increase"]) / HAZ_SET_UNIT),
                               0.8 * min(1.0, max(0.0, e["our_reduction"]) / max(load_now, HAZ_SET_UNIT)),
                               0.7 * max(e["encore"], e["taunt"]), 0.7 * e["boost_drop"])  # fmt: skip
                    if prog > 0.05:
                        sc["loop_breaker"] = WEIGHTS["loop_breaker"] * prog
            if "item_removal" in rules and not futile and e["item_lost"] >= 0.5:
                sc["item_removal"] = WEIGHTS["item_removal"] * e["item_lost"]
        scores[o.name], feats[o.name] = sc, f

    total_score = {n: sum(v.values()) for n, v in scores.items()}
    res.scores = {n: {k: round(v, 3) for k, v in s.items()} for n, s in scores.items()}
    res.notes = notes | {"features": feats, "replies": [(n, round(w, 3)) for n, w in replies]}
    base = total_score.get(chosen, 0.0)
    best = max(total_score, key=lambda n: (total_score[n], by[n].mean))
    if best == chosen or total_score[best] - base < MIN_GAIN:
        return res
    res.chosen, res.changed = best, True
    diffs = {k: scores[best].get(k, 0.0) - scores[chosen].get(k, 0.0)
             for k in set(scores[best]) | set(scores[chosen])}  # fmt: skip
    for k, d in sorted(diffs.items(), key=lambda kv: -kv[1]):
        if d >= 0.05:
            res.fired.append({
                "rule": {"hazard_set": "hazard_control"}.get(k, k),
                "feature": k, "gain": round(d, 3),
                "from": [chosen, round(ch.mean, 3), round(ch.visits / total, 3)],
                "to": [best, round(by[best].mean, 3), round(by[best].visits / total, 3)],
            })  # fmt: skip
    return res


# ---- the players' hook


def opponent_root_options(state, opp_visits) -> list:
    """The opponent's root options [(option name, visits)] from a batched search's record
    (``opp_visits``: world 0's action slots of side two -- features::slot: moves 0-3, their tera
    4-7, a switch 8 + its team index), switches included (2026-11-12: selfplay.player's
    foe_move_weights leaves them out -- a KO or a no-op was then judged against a stay-in when
    the opponent mostly switched)."""
    st = state if not isinstance(state, str) else pe.State.from_string(state)
    sd = st.side_two
    mons = sd.pokemon
    act = mons[int(sd.active_index)]
    moves = [str(m.id).lower() for m in act.moves]
    out = []
    for i, v in enumerate(opp_visits or []):
        if v <= 0:
            continue
        if i < 8:
            mid = moves[i % 4] if i % 4 < len(moves) else "none"
            if mid == "none":
                continue
            out.append((mid + ("-tera" if i >= 4 else ""), float(v)))
        elif i - 8 < len(mons) and str(mons[i - 8].id).lower() not in ("", "none"):
            out.append(("switch " + str(mons[i - 8].id).lower(), float(v)))
    return out


def opponent_choices(battle) -> dict[int, str]:
    """Turn -> the opponent's first choice that turn from the battle's log (a move id, or
    "switch <species id>")."""
    from alpha_poke.analysis.roles import to_id

    me = getattr(battle, "player_role", None) or "p1"
    opp = "p2" if me == "p1" else "p1"
    out: dict[int, str] = {}
    turn = 0
    for m in getattr(battle, "_replay_data", None) or []:
        if len(m) < 3:
            continue
        if m[1] == "turn":
            turn = int(m[2])
        elif turn >= 1 and turn not in out and m[2].startswith(opp):
            if m[1] == "move" and len(m) > 3:
                out[turn] = to_id(m[3])
            elif m[1] == "switch" and len(m) > 3:
                out[turn] = "switch " + to_id(m[3].split(",")[0])
    return out


class Hook:
    """The players' thin hook: ``apply`` at the final choice, ``record`` after it (the history
    for loop_breaker), ``forget`` at a battle's end."""

    def __init__(self, rules, margin: float | None = None, log_path: str | None = None):
        self.rules = parse_rules(rules)
        self.margin = DEFAULT_MARGIN if margin is None else float(margin)
        self.history: dict[str, list[TurnRecord]] = {}
        self.fired = 0
        # (2026-11-12) every decision the rules looked at (near ties present) as a JSON line --
        # ALPHA_PROGRESS_LOG, one file per process (<path>.<pid>): the A/B's audit
        path = os.environ.get("ALPHA_PROGRESS_LOG") if log_path is None else log_path
        self.log_path = f"{path}.{os.getpid()}" if path else None

    @classmethod
    def make(cls, rules=None, margin=None) -> Hook | None:
        """The hook of ``rules`` (None: ALPHA_PROGRESS) and ``margin`` (None:
        ALPHA_PROGRESS_MARGIN, else DEFAULT_MARGIN); None when off."""
        rules = os.environ.get("ALPHA_PROGRESS", "") if rules is None else rules
        if margin in (None, ""):
            margin = os.environ.get("ALPHA_PROGRESS_MARGIN") or None
        parsed = parse_rules(rules)
        return cls(parsed, margin) if parsed else None

    def apply(self, battle, options: list, chosen: str, worlds: list, theirs=None,
              value: float | None = None) -> Result:  # fmt: skip
        tag = battle.battle_tag
        hist = list(self.history.get(tag, []))
        if hist:
            did = opponent_choices(battle)
            hist = [TurnRecord(h.turn, h.me, h.opp, h.ours, did.get(h.turn), h.value) for h in hist]
        try:
            res = decide(options, chosen, worlds, rules=self.rules, margin=self.margin,
                         theirs=theirs, history=hist, value=value)  # fmt: skip
        except Exception:  # noqa: BLE001 - never lose a game to a tie-break bug: the search's choice
            log.exception("progress rules failed; the search's choice")
            return Result(chosen=chosen, original=chosen, margin=self.margin)
        if res.changed:
            self.fired += 1
            log.info("progress (%s turn %d): %s -> %s (margin %.3f) %s", tag, battle.turn,
                     res.original, res.chosen, res.margin, res.fired)  # fmt: skip
        if self.log_path and res.scores:
            self._write(battle, options, res)
        return res

    def _write(self, battle, options: list, res: Result) -> None:
        """One JSON line: the decision, the near ties' scores, what fired (never raises)."""
        import json

        try:
            total = sum(o.visits for o in options) or 1.0
            top = sorted(options, key=lambda o: -o.visits)[:6]
            feats = res.notes.get("features", {})
            row = {
                "tag": battle.battle_tag, "turn": battle.turn, "player": getattr(battle, "player_username", None),
                "rules": sorted(self.rules), "margin": res.margin, "original": res.original,
                "chosen": res.chosen, "changed": res.changed, "fired": res.fired,
                "options": [[o.name, round(o.visits / total, 3), round(o.mean, 3)] for o in top],
                "scores": res.scores,
                "features": {k: feats.get(k) for k in {res.original, res.chosen} if k in feats},
                "notes": {k: v for k, v in res.notes.items() if k not in ("features",)},
            }  # fmt: skip
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, default=str) + "\n")
        except Exception:  # noqa: BLE001 - the log never costs a decision
            log.exception("progress log failed")

    def record(self, battle, played: str, value: float | None) -> None:
        if (
            battle.force_switch
            or battle.active_pokemon is None
            or battle.opponent_active_pokemon is None
        ):
            return
        h = self.history.setdefault(battle.battle_tag, [])
        rec = TurnRecord(battle.turn, battle.active_pokemon.species,
                         battle.opponent_active_pokemon.species, played, None, value)  # fmt: skip
        if h and h[-1].turn == battle.turn:
            h[-1] = rec
        else:
            h.append(rec)
        del h[: -LOOP_TURNS * 2]

    def forget(self, tag: str) -> None:
        self.history.pop(tag, None)


__all__ = ["RULES", "Hook", "Result", "RootOption", "TurnRecord", "asdict", "decide",
           "parse_rules", "opponent_choices"]  # fmt: skip
