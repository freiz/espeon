//! Plan-executing players (issue #58, T1, 2026-11-12): the batched search biased toward one long
//! plan, for the opponents our bot loses to on the ladder -- an attrition loop (residual damage,
//! status, protection and recovery), hazard stacking, a setup sweep.
//!
//! Two parts, both for side one (the searching player):
//! - a prior bonus: `bonus` added to the network's logits of the plan's moves (the search
//!   expands them more);
//! - a leaf term: `weight` x (the plan's progress at the leaf - at the root) added to the
//!   value's logit (the search prefers lines that advance the plan). Measured from the root, so
//!   the root's own value is unchanged; won and lost games stay 1 and 0.
//!
//! The search still decides when to leave the plan (HP, threats): no fixed script. Off unless
//! `Config::plan` is set (`BatchSearch(plan=...)`); the CPU search ignores it.

use poke_engine::choices::Choices;
use poke_engine::engine::state::{MoveChoice, PokemonVolatileStatus};
use poke_engine::state::{PokemonStatus, Side, State};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// residual damage and status on them (Toxic, burn -- worth more on a physical attacker --,
    /// Salt Cure, Leech Seed), protection and recovery on us
    Stall,
    /// hazards on their side, none on ours (removal, phazing)
    Hazard,
    /// our active's boosts and Substitute against theirs
    Setup,
}

#[derive(Debug, Clone)]
pub struct Plan {
    pub kind: Kind,
    /// added to the logits of the plan's moves (side one)
    pub bonus: f32,
    /// logit of the leaf value per unit of progress
    pub weight: f32,
}

const STALL: &[Choices] = &[
    Choices::SALTCURE,
    Choices::TOXIC,
    Choices::WILLOWISP,
    Choices::LEECHSEED,
    Choices::THUNDERWAVE,
    Choices::SCALD,
    Choices::LAVAPLUME,
    Choices::PROTECT,
    Choices::BANEFULBUNKER,
    Choices::SPIKYSHIELD,
    Choices::KINGSSHIELD,
    Choices::SILKTRAP,
    Choices::BURNINGBULWARK,
    Choices::DETECT,
    Choices::RECOVER,
    Choices::ROOST,
    Choices::SLACKOFF,
    Choices::SOFTBOILED,
    Choices::MOONLIGHT,
    Choices::SYNTHESIS,
    Choices::MORNINGSUN,
    Choices::SHOREUP,
    Choices::STRENGTHSAP,
    Choices::MILKDRINK,
    Choices::WISH,
    Choices::REST,
];

const HAZARD: &[Choices] = &[
    Choices::STEALTHROCK,
    Choices::SPIKES,
    Choices::TOXICSPIKES,
    Choices::STICKYWEB,
    Choices::CEASELESSEDGE,
    Choices::STONEAXE,
    Choices::RAPIDSPIN,
    Choices::MORTALSPIN,
    Choices::DEFOG,
    Choices::TIDYUP,
    Choices::COURTCHANGE,
    Choices::WHIRLWIND,
    Choices::ROAR,
    Choices::DRAGONTAIL,
    Choices::CIRCLETHROW,
];

const SETUP: &[Choices] = &[
    Choices::SWORDSDANCE,
    Choices::NASTYPLOT,
    Choices::CALMMIND,
    Choices::DRAGONDANCE,
    Choices::BULKUP,
    Choices::IRONDEFENSE,
    Choices::QUIVERDANCE,
    Choices::SHELLSMASH,
    Choices::AGILITY,
    Choices::ROCKPOLISH,
    Choices::VICTORYDANCE,
    Choices::COIL,
    Choices::CURSE,
    Choices::GROWTH,
    Choices::SHIFTGEAR,
    Choices::WORKUP,
    Choices::BELLYDRUM,
    Choices::FILLETAWAY,
    Choices::TAILGLOW,
    Choices::GEOMANCY,
    Choices::COSMICPOWER,
    Choices::AMNESIA,
    Choices::ACIDARMOR,
    Choices::SUBSTITUTE,
];

impl Plan {
    /// "stall", "hazard" or "setup", optionally ":bonus:weight" (default 1.0 and 0.3).
    pub fn parse(spec: &str) -> Result<Plan, String> {
        let mut parts = spec.split(':');
        let kind = match parts.next().unwrap_or("") {
            "stall" => Kind::Stall,
            "hazard" => Kind::Hazard,
            "setup" => Kind::Setup,
            other => return Err(format!("unknown plan {other:?} (stall, hazard, setup)")),
        };
        let num = |p: Option<&str>, d: f32| -> Result<f32, String> {
            p.map_or(Ok(d), |x| {
                x.parse::<f32>().map_err(|e| format!("{x:?}: {e}"))
            })
        };
        let bonus = num(parts.next(), 1.0)?;
        let weight = num(parts.next(), 0.3)?;
        if parts.next().is_some() {
            return Err(format!("{spec:?}: kind[:bonus[:weight]]"));
        }
        Ok(Plan {
            kind,
            bonus,
            weight,
        })
    }

    pub fn moves(&self) -> &'static [Choices] {
        match self.kind {
            Kind::Stall => STALL,
            Kind::Hazard => HAZARD,
            Kind::Setup => SETUP,
        }
    }

    /// ``logits`` with the bonus on the slots of ``avail``'s plan moves (side ``side``'s active).
    pub fn bias(&self, side: &Side, avail: &[(usize, MoveChoice)], logits: &[f32]) -> Vec<f32> {
        let mut out = logits.to_vec();
        let struggle = crate::features::struggle_in(avail);
        let active = side.get_active_immutable();
        for (_, mc) in avail {
            let id = match mc {
                MoveChoice::Move(i) | MoveChoice::MoveTera(i) => active.moves[i].id,
                _ => continue,
            };
            if !self.moves().contains(&id) {
                continue;
            }
            if let Some(k) = crate::features::slot_in(mc, struggle) {
                if out[k].is_finite() {
                    out[k] += self.bonus;
                }
            }
        }
        out
    }

    /// Side one's progress in the plan (side one's minus side two's).
    pub fn progress(&self, s: &State) -> f32 {
        match self.kind {
            Kind::Stall => afflicted(&s.side_two) - afflicted(&s.side_one),
            Kind::Hazard => hazards(&s.side_two) - hazards(&s.side_one),
            Kind::Setup => boosts(&s.side_one) - boosts(&s.side_two),
        }
    }

    /// The leaf value's logit with the plan's term (``root``: the progress at the root).
    pub fn shape(&self, logit: f32, leaf: &State, root: f32) -> f32 {
        logit + self.weight * (self.progress(leaf) - root)
    }
}

/// Status and residual damage on a side: Toxic 1, poison 0.4, burn 0.4 (+0.6 on a physical
/// attacker: its Attack halved), paralysis and sleep 0.5 (the living); Salt Cure 1 and Leech
/// Seed 0.7 on the active.
fn afflicted(side: &Side) -> f32 {
    let mut x = 0.0;
    for p in side.pokemon.into_iter() {
        if p.hp <= 0 {
            continue;
        }
        x += match p.status {
            PokemonStatus::TOXIC => 1.0,
            PokemonStatus::POISON => 0.4,
            PokemonStatus::BURN => {
                if p.attack > p.special_attack {
                    1.0
                } else {
                    0.4
                }
            }
            PokemonStatus::PARALYZE | PokemonStatus::SLEEP => 0.5,
            _ => 0.0,
        };
    }
    let v = &side.volatile_statuses;
    if v.contains(&PokemonVolatileStatus::SALTCURE) {
        x += 1.0;
    }
    if v.contains(&PokemonVolatileStatus::LEECHSEED) {
        x += 0.7;
    }
    x
}

/// Hazards on a side: Stealth Rock 1, each Spikes layer 0.6, Toxic Spikes 0.5, Sticky Web 0.7.
fn hazards(side: &Side) -> f32 {
    let c = &side.side_conditions;
    c.stealth_rock.min(1) as f32
        + 0.6 * c.spikes.min(3) as f32
        + 0.5 * c.toxic_spikes.min(2) as f32
        + 0.7 * c.sticky_web.min(1) as f32
}

/// The active's positive stat stages (Attack, Defense, Special Attack, Special Defense, Speed)
/// at 0.5 each, and Substitute 1.
fn boosts(side: &Side) -> f32 {
    let st = [
        side.attack_boost,
        side.defense_boost,
        side.special_attack_boost,
        side.special_defense_boost,
        side.speed_boost,
    ];
    let mut x: f32 = st.iter().map(|&b| 0.5 * b.clamp(0, 6) as f32).sum();
    if side
        .volatile_statuses
        .contains(&PokemonVolatileStatus::SUBSTITUTE)
    {
        x += 1.0;
    }
    x
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_specs() {
        let p = Plan::parse("stall").unwrap();
        assert_eq!((p.kind, p.bonus, p.weight), (Kind::Stall, 1.0, 0.3));
        let p = Plan::parse("setup:2:0.5").unwrap();
        assert_eq!((p.kind, p.bonus, p.weight), (Kind::Setup, 2.0, 0.5));
        assert!(Plan::parse("sweep").is_err());
        assert!(Plan::parse("hazard:1:2:3").is_err());
        assert!(Plan::parse("hazard:x").is_err());
    }

    #[test]
    fn the_bonus_goes_to_the_plan_s_moves_only() {
        use poke_engine::state::PokemonMoveIndex::{M0, M1};
        let mut s = State::default();
        let a = s.side_one.active_index;
        s.side_one.pokemon[a].moves[&M0].id = Choices::TOXIC;
        s.side_one.pokemon[a].moves[&M1].id = Choices::TACKLE;
        let avail = vec![
            (0, MoveChoice::Move(M0)),
            (1, MoveChoice::Move(M1)),
            (2, MoveChoice::MoveTera(M0)),
        ];
        let logits = vec![0.0f32; crate::features::N_ACTIONS];
        let out = Plan::parse("stall:1.5")
            .unwrap()
            .bias(&s.side_one, &avail, &logits);
        let slot = |mc: &MoveChoice| crate::features::slot_in(mc, false).unwrap();
        assert_eq!(out[slot(&avail[0].1)], 1.5);
        assert_eq!(out[slot(&avail[2].1)], 1.5); // (Toxic with tera too)
        assert_eq!(out[slot(&avail[1].1)], 0.0);
        assert_eq!(out.iter().filter(|&&x| x != 0.0).count(), 2);
        // another plan: no bonus here
        let out = Plan::parse("setup")
            .unwrap()
            .bias(&s.side_one, &avail, &logits);
        assert!(out.iter().all(|&x| x == 0.0));
    }

    #[test]
    fn progress_counts_each_plan() {
        let mut s = State::default();
        let hz = Plan::parse("hazard").unwrap();
        let st = Plan::parse("stall").unwrap();
        let su = Plan::parse("setup").unwrap();
        let (h0, s0, u0) = (hz.progress(&s), st.progress(&s), su.progress(&s));
        s.side_two.side_conditions.stealth_rock = 1;
        s.side_two.side_conditions.spikes = 2;
        assert!((hz.progress(&s) - h0 - 2.2).abs() < 1e-6);
        s.side_one.side_conditions.spikes = 1; // (ours count against)
        assert!((hz.progress(&s) - h0 - 1.6).abs() < 1e-6);
        // a burn on their physical attacker counts more than on a special one
        let a = s.side_two.active_index;
        s.side_two.pokemon[a].attack = 300;
        s.side_two.pokemon[a].special_attack = 100;
        s.side_two.pokemon[a].status = PokemonStatus::BURN;
        let physical = st.progress(&s) - s0;
        s.side_two.pokemon[a].attack = 100;
        s.side_two.pokemon[a].special_attack = 300;
        let special = st.progress(&s) - s0;
        assert!((physical - 1.0).abs() < 1e-6 && (special - 0.4).abs() < 1e-6);
        s.side_one.attack_boost = 2;
        s.side_one.speed_boost = 1;
        s.side_two.defense_boost = 1;
        assert!((su.progress(&s) - u0 - 1.0).abs() < 1e-6);
        // the leaf term is measured from the root
        assert_eq!(su.shape(0.25, &s, su.progress(&s)), 0.25);
    }
}
