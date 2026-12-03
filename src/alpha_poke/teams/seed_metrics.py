"""Cheap team metrics of the #59 seed teams (2026-11-12; no simulation; scripts/team_selection/
seeds.py, the threats from its load_threats).

Per team (a Showdown export), each a plain number:

  unanswered   threats (the recent metagame's top N species, each in its main builds) none of our
               six answers (scripts/threat_check.py / teams.threats.answers: check or revenge in
               every main build; our Air Balloons counted popped); the most predictive cheap
               measure in the 10-28 validation
  single       threats exactly one of ours answers
  roles_lacking  role slots with nobody: hazards, removal, pivot, speed (threat_check.roles)
  stall_break  sum over members (each capped at 1.5) of: a setup move 1 (Iron Defense / Agility /
               Rock Polish 0.5), Choice Band / Specs 1, Life Orb 0.5, Taunt 1, Trick / Switcheroo
               with a Choice item 0.5, Knock Off 0.5, Toxic / Salt Cure / Toxic Chain 0.5,
               Will-O-Wisp / Leech Seed / Toxic Spikes 0.25, Encore 0.25, phazing (Roar,
               Whirlwind, Dragon Tail, Circle Throw) 0.25
  status_exp   mean over burn, poison (Toxic), paralysis of sum over members of
               cost(member, status) x (1 - protection(member, status)); 0 = nothing to lose
                 cost   burn: 0.25 + 0.75 x its share of physical attacks (Guts 0)
                        poison: 0.4 + 0.4 if it is meant to last (recovery move, Regenerator,
                                Leftovers / Black Sludge, a wall species)
                        paralysis: 0.25 + 0.75 x speed dependence (Scarf / speed setup 1; else by
                                its Speed stat, 0.2 at <= 200 up to 1 at >= 320; no attacks 0.2)
                 protection  typing 1 (Fire / Poison, Steel / Electric; Ground vs paralysis 0.7),
                        an immunity ability 0.75 (Neutralizing Gas, Mold Breaker turn it off;
                        Good as Gold / Magic Bounce 0.6: they stop the status move only), Guts /
                        Poison Heal / Quick Feet / Flare Boost / Toxic Boost 1 (it wants it), a
                        status orb 1; soft: Lum Berry +0.5, Natural Cure +0.6, Shed Skin +0.3,
                        Rest +0.3, Substitute +0.2, Regenerator +0.15, a team cleric (Heal Bell,
                        Aromatherapy, Jungle Healing, Lunar Blessing) +0.3, a tera of the immune
                        type +0.3 (one time); capped at 1
  status_holes statuses (of the three) with no member protected >= 0.75 (no safe switch-in)
  n_phys, n_spec  attackers by their damaging moves' category (bp >= 50 or variable; members with
               >= 2 such moves; a mixed one split by share)
  ps_balance   min(n_phys, n_spec)
  cheap        composite penalty (lower is better; used only to choose among a seed's variants and
               to order seeds within a source):
               3 unanswered + 1 single + 1.5 roles_lacking + 1.5 max(0, 2 - stall_break)
               + 2 status_exp + 1 status_holes + 2 max(0, 1 - ps_balance)
"""

import re

from alpha_poke.agents.damage import priority
from alpha_poke.analysis.roles import to_id
from alpha_poke.teams.threats import answers, own_views

HAZARDS = {"stealthrock", "spikes", "toxicspikes", "stickyweb", "stoneaxe", "ceaselessedge"}
REMOVAL = {"rapidspin", "defog", "mortalspin", "tidyup", "courtchange"}
PIVOT = {
    "uturn",
    "voltswitch",
    "flipturn",
    "partingshot",
    "teleport",
    "chillyreception",
    "shedtail",
}
SPEED = {
    "thunderwave",
    "icywind",
    "trickroom",
    "tailwind",
    "electroweb",
    "stickyweb",
    "nuzzle",
    "glare",
    "dragondance",
    "quiverdance",
    "shellsmash",
    "agility",
    "rockpolish",
    "bulkup",
}

SETUP_FULL = {
    "swordsdance",
    "dragondance",
    "nastyplot",
    "calmmind",
    "bulkup",
    "quiverdance",
    "shellsmash",
    "bellydrum",
    "victorydance",
    "tidyup",
    "coil",
    "filletaway",
    "geomancy",
    "tailglow",
    "shiftgear",
    "curse",
}
SETUP_HALF = {"irondefense", "agility", "rockpolish", "autotomize"}
SPEED_SETUP = {
    "dragondance",
    "quiverdance",
    "shellsmash",
    "agility",
    "rockpolish",
    "autotomize",
    "shiftgear",
    "tidyup",
    "victorydance",
    "filletaway",
}
PHAZE = {"roar", "whirlwind", "dragontail", "circlethrow"}
RECOVERY = {
    "recover",
    "roost",
    "softboiled",
    "slackoff",
    "moonlight",
    "synthesis",
    "morningsun",
    "shoreup",
    "strengthsap",
    "wish",
    "rest",
    "milkdrink",
    "junglehealing",
    "lifedew",
}
CLERIC = {"healbell", "aromatherapy", "junglehealing", "lunarblessing"}
WALLS = {
    "blissey",
    "chansey",
    "toxapex",
    "dondozo",
    "clodsire",
    "gliscor",
    "corviknight",
    "skarmory",
    "garganacl",
    "tinglu",
    "alomomola",
    "hippowdon",
    "quagsire",
    "slowbro",
    "slowking",
    "slowkinggalar",
    "mandibuzz",
    "pecharunt",
    "cresselia",
    "umbreon",
    "skeledirge",
    "toedscruel",
    "gastrodon",
    "weezinggalar",
    "clefable",
}
VARIABLE_BP = {
    "bodypress",
    "foulplay",
    "heavyslam",
    "heatcrash",
    "lowkick",
    "grassknot",
    "gyroball",
    "electroball",
    "eruption",
    "waterspout",
    "storedpower",
    "lastrespects",
    "ragefist",
    "acrobatics",
    "hardpress",
    "terablast",
}
STATUSES = ("brn", "psn", "par")
TYPE_IMMUNE = {
    "brn": {"fire": 1.0},
    "psn": {"poison": 1.0, "steel": 1.0},
    "par": {"electric": 1.0, "ground": 0.7},
}
TERA_IMMUNE = {"brn": {"fire"}, "psn": {"poison", "steel"}, "par": {"electric"}}
ABILITY_IMMUNE = {
    "brn": {
        "waterveil": 0.75,
        "waterbubble": 0.75,
        "thermalexchange": 0.75,
        "comatose": 0.75,
        "purifyingsalt": 0.75,
        "goodasgold": 0.6,
        "magicbounce": 0.6,
        "guts": 1.0,
        "flareboost": 1.0,
    },
    "psn": {
        "immunity": 0.75,
        "pastelveil": 0.75,
        "comatose": 0.75,
        "purifyingsalt": 0.75,
        "goodasgold": 0.6,
        "magicbounce": 0.6,
        "poisonheal": 1.0,
        "toxicboost": 1.0,
        "guts": 1.0,
    },
    "par": {
        "limber": 0.75,
        "comatose": 0.75,
        "purifyingsalt": 0.75,
        "goodasgold": 0.6,
        "magicbounce": 0.6,
        "quickfeet": 1.0,
        "guts": 1.0,
    },
}
SAFE = 0.75


def attacking(moves) -> list:
    return [
        m
        for m in moves
        if m.category.name in ("PHYSICAL", "SPECIAL")
        and (m.base_power >= 50 or m.id in VARIABLE_BP)
    ]


def tera_of(text: str) -> list[str]:
    """Tera type per set (lower case, "" if none), export order."""
    out = []
    for block in text.strip().split("\n\n"):
        m = re.search(r"^Tera Type:\s*(\S+)", block, re.M)
        out.append(m.group(1).lower() if m else "")
    return out


def roles(ours) -> dict[str, list[str]]:
    out = {"hazards": [], "removal": [], "pivot": [], "speed": []}
    for v, moves in ours:
        ids = {m.id for m in moves}
        name = v.mon.species
        if ids & HAZARDS:
            out["hazards"].append(name)
        if ids & REMOVAL:
            out["removal"].append(name)
        if ids & PIVOT or v.mon.ability == "regenerator":
            out["pivot"].append(name)
        if (
            v.mon.item == "choicescarf"
            or ids & SPEED
            or any(priority(m) > 0 and m.base_power for m in moves)
        ):
            out["speed"].append(name)
    return out


def stall_break_member(v, moves) -> float:
    ids = {m.id for m in moves}
    item, ability = v.mon.item or "", v.mon.ability or ""
    s = 0.0
    if ids & SETUP_FULL:
        s += 1.0
    elif ids & SETUP_HALF:
        s += 0.5
    if item in ("choiceband", "choicespecs"):
        s += 1.0
    elif item == "lifeorb":
        s += 0.5
    if "taunt" in ids:
        s += 1.0
    if ids & {"trick", "switcheroo"} and item.startswith("choice"):
        s += 0.5
    if "knockoff" in ids:
        s += 0.5
    if ids & {"toxic", "saltcure"} or ability == "toxicchain":
        s += 0.5
    if ids & {"willowisp", "leechseed", "toxicspikes"}:
        s += 0.25
    if "encore" in ids:
        s += 0.25
    if ids & PHAZE:
        s += 0.25
    return min(s, 1.5)


def status_member(v, moves, tera: str, cleric: bool) -> tuple[dict, dict]:
    """(cost, protection) per status of one member."""
    ids = {m.id for m in moves}
    item, ability = v.mon.item or "", v.mon.ability or ""
    types = {t.name.lower() for t in v.mon.types}
    att = attacking(moves)
    phys = sum(m.category.name == "PHYSICAL" for m in att) / len(att) if att else 0.0
    lasting = (
        bool(ids & RECOVERY)
        or ability == "regenerator"
        or item in ("leftovers", "blacksludge")
        or to_id(v.mon.species) in WALLS
    )
    if item == "choicescarf" or ids & SPEED_SETUP:
        sdep = 1.0
    elif len(att) < 2:
        sdep = 0.2
    else:
        sdep = min(1.0, max(0.2, 0.2 + 0.8 * (v.stats["spe"] - 200) / 120))
    if "trickroom" in ids:
        sdep = 0.0
    cost = {
        "brn": 0.0 if ability == "guts" else 0.25 + 0.75 * phys,
        "psn": 0.4 + (0.4 if lasting else 0.0),
        "par": 0.25 + 0.75 * sdep,
    }
    prot = {}
    for s in STATUSES:
        p = max([TYPE_IMMUNE[s].get(t, 0.0) for t in types] + [ABILITY_IMMUNE[s].get(ability, 0.0)])
        if item in ("flameorb", "toxicorb"):
            p = 1.0
        soft = 0.0
        soft += 0.5 if item == "lumberry" else 0.0
        soft += {"naturalcure": 0.6, "shedskin": 0.3, "regenerator": 0.15}.get(ability, 0.0)
        soft += 0.3 if "rest" in ids else 0.0
        soft += 0.2 if "substitute" in ids else 0.0
        soft += 0.3 if cleric else 0.0
        soft += 0.3 if tera in TERA_IMMUNE[s] else 0.0
        prot[s] = min(1.0, p + soft * (1 - p))
    return cost, prot


def ps_counts(ours) -> tuple[float, float]:
    n_phys = n_spec = 0.0
    for _, moves in ours:
        att = attacking(moves)
        if len(att) < 2:
            continue
        ph = sum(m.category.name == "PHYSICAL" for m in att) / len(att)
        n_phys += ph
        n_spec += 1 - ph
    return n_phys, n_spec


def team_metrics(text: str, threats: dict, ours=None) -> dict:
    """The metrics of one export (``threats``: threat_check.threat_views' output)."""
    ours = ours if ours is not None else own_views(text)
    teras = tera_of(text)
    if len(teras) != len(ours):
        teras = [""] * len(ours)
    # (Air Balloon counted popped for the answers: the damage model keeps it for good, which made
    # a balloon look like a Ground immunity for every check)
    import dataclasses

    plain = [
        (dataclasses.replace(v, item_probs={}) if v.mon.item == "airballoon" else v, m)
        for v, m in ours
    ]
    cover = {n: answers(plain, t) for n, t in threats.items()}
    unanswered = [n for n, x in cover.items() if not x]
    single = [n for n, x in cover.items() if len(x) == 1]
    rl = roles(ours)
    lacking = [r for r, x in rl.items() if not x]
    sb = sum(stall_break_member(v, m) for v, m in ours)
    cleric = any({m.id for m in mv} & CLERIC for _, mv in ours)
    exp = {s: 0.0 for s in STATUSES}
    safe = {s: [] for s in STATUSES}
    for (v, mv), tera in zip(ours, teras, strict=True):
        cost, prot = status_member(v, mv, tera, cleric)
        for s in STATUSES:
            exp[s] += cost[s] * (1 - prot[s])
            if prot[s] >= SAFE:
                safe[s].append(v.mon.species)
    status_exp = sum(exp.values()) / len(STATUSES)
    holes = [s for s in STATUSES if not safe[s]]
    n_phys, n_spec = ps_counts(ours)
    ps = min(n_phys, n_spec)
    cheap = (
        3 * len(unanswered)
        + len(single)
        + 1.5 * len(lacking)
        + 1.5 * max(0.0, 2 - sb)
        + 2 * status_exp
        + len(holes)
        + 2 * max(0.0, 1 - ps)
    )
    return {
        "unanswered": len(unanswered),
        "single": len(single),
        "roles_lacking": len(lacking),
        "stall_break": round(sb, 2),
        "status_exp": round(status_exp, 3),
        "status_holes": len(holes),
        "n_phys": round(n_phys, 2),
        "n_spec": round(n_spec, 2),
        "ps_balance": round(ps, 2),
        "cheap": round(cheap, 3),
        "detail": {
            "unanswered": unanswered,
            "single": single,
            "lacking": lacking,
            "status_by": {s: round(x, 2) for s, x in exp.items()},
            "safe": safe,
            "holes": holes,
        },
    }
