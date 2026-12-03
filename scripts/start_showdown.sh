#!/usr/bin/env bash
# Start a local Pokémon Showdown server (no auth) for training/testing.
#   scripts/start_showdown.sh [port]    # default 8000
#   scripts/start_showdown.sh --setup   # only clone and build (the tests need the built simulator)
# Clones into ./vendor/pokemon-showdown (git-ignored) on first run, at the commit the engine's
# differential tests were run against (SHOWDOWN_COMMIT; newer commits may change mechanics).
# Several servers: start them one after another (each start builds dist/; four at once broke one
# build, 2026-11-08), or build once with --setup first.
set -euo pipefail

cd "$(dirname "$0")/.."
DIR=vendor/pokemon-showdown
# 2026-11-11 (#42): upstream as of 2026-11-10, the official server's mechanics and tiers (the pin
# before, 9fb3a5b9 of 2026-10-03, took only the tiers of 0e2f7f93 for #41's Roaring Moon)
SHOWDOWN_COMMIT="${SHOWDOWN_COMMIT:-965a535ef892d13cd68cf75c076db26f9f32842a}"  # 2026-11-10

if [ ! -d "$DIR" ]; then
  mkdir -p vendor
  git clone https://github.com/smogon/pokemon-showdown.git "$DIR"
  (cd "$DIR" && git checkout -q "$SHOWDOWN_COMMIT" && npm install)
  cp "$DIR/config/config-example.js" "$DIR/config/config.js"
fi

if [ "${1:-}" = "--setup" ]; then
  (cd "$DIR" && node build)
  exit 0
fi

# (2026-11-19, E14) SHOWDOWN_LOGGED=1: a copy of the built checkout, same commit, with
# logchallenges on, so that it saves every battle's log (players, winner, turns, both teams) under
# its logs/: the result source of two outside agents playing each other (eval.outside_pair). Its
# own directory, so the other servers' config is untouched.
if [ "${SHOWDOWN_LOGGED:-}" = "1" ]; then
  LOGGED=vendor/pokemon-showdown-logged
  rsync -a --delete --exclude /logs --exclude /config/config.js "$DIR/" "$LOGGED/"
  mkdir -p "$LOGGED/logs/repl" "$LOGGED/logs/chat" "$LOGGED/logs/modlog"  # (its own logs: empty)
  sed -E 's/^exports\.logchallenges = false;/exports.logchallenges = true;/' "$DIR/config/config.js" \
    > "$LOGGED/config/config.js"
  grep -q '^exports.logchallenges = true;' "$LOGGED/config/config.js" || {
    echo "logchallenges not set in $LOGGED/config/config.js" >&2; exit 1; }
  DIR=$LOGGED
fi

cd "$DIR"
node pokemon-showdown start --no-security "${1:-8000}"
