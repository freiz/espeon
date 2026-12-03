"""poke-env's methods we replace (agents/poke_env_fixes.py) take what poke-env passes them: the
player calls ``battle.parse_request(request, strict_battle_tracking)`` -- S115's replacement took
the request alone, and from 2026-10-23 every live game stalled on its first request (the state
checks call it with the request alone; found 2026-10-25 by the search A/B)."""

import inspect

from poke_env.battle import Battle
from poke_env.battle.abstract_battle import AbstractBattle

import alpha_poke.agents.poke_env_fixes  # noqa: F401 - installs the replacements


def test_the_replaced_methods_take_poke_envs_arguments():
    for cls, name, args in (
        (Battle, "parse_request", ({}, False)),
        (AbstractBattle, "parse_message", ([],)),
    ):
        inspect.signature(getattr(cls, name)).bind(object(), *args)  # (raises TypeError if not)


def test_a_battle_rooms_user_messages_are_ignored():
    """A spectator's rename (|N|, seen live 2026-11-11), a punished user's hidden lines, chat with
    a time: no NotImplementedError -- the player's loop would drop the batch's later lines. An
    unknown battle event still raises."""
    import logging

    import pytest

    from alpha_poke.agents.poke_env_fixes import ROOM_MESSAGES

    b = Battle("battle-gen9ou-1", "us", logging.getLogger("t"), gen=9)
    b.parse_message(["", "N", "‽lowladderubersnoob", "lowladderubersnoob"])
    for kind in ROOM_MESSAGES:
        b.parse_message(["", kind, "x", "y"])
    with pytest.raises(NotImplementedError):
        b.parse_message(["", "-somenewbattleevent", "p1a: Garchomp"])


def test_the_player_calls_parse_request_with_the_strict_flag():
    import poke_env.player.player as player

    assert "parse_request(request, self._strict_battle_tracking)" in inspect.getsource(player)
