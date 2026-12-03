"""#21: the same wrong choice each time a new request comes (a state that keeps offering a move
the server refuses) would run down the timer -- after RejectCounter.MAX rejections in a row with
no new turn, the request is answered "/choose default". (The guard for a rejection with no new
request at all is KnowledgePlayer._choice_guard.)"""

import asyncio
import types

from poke_env.player import Player

from alpha_poke.agents.knowledge_player import KnowledgePlayer, RejectCounter

ERR = ["", "error", "[Unavailable choice] Can't move: Iron Valiant's Moonblast is disabled"]


def test_the_counter_resets_on_a_new_turn():
    c = RejectCounter()
    for _ in range(RejectCounter.MAX - 1):
        c.feed("b", [ERR])
    assert not c.take_default("b")
    c.feed("b", [["", "turn", "5"]])  # (the battle moved on)
    c.feed("b", [ERR])
    assert not c.take_default("b")
    for _ in range(RejectCounter.MAX - 1):
        c.feed("b", [ERR])
    assert c.take_default("b") and not c.take_default("b")  # (taken: counted again from 0)
    c.feed("other", [["", "error", "[Invalid choice] There's nothing to choose"]])
    assert c.n == {"other": 1}


def test_the_player_answers_by_default_after_max_rejections(monkeypatch):
    sent, searched = [], []

    async def send(message, room="", message_2=None):
        sent.append((message, room))

    async def base_request(self, battle, maybe_default_order=False):
        searched.append(battle.battle_tag)

    monkeypatch.setattr(Player, "_handle_battle_request", base_request)
    p = KnowledgePlayer.__new__(KnowledgePlayer)
    p._n_requests, p._rejects = {}, RejectCounter()
    p.ps_client = types.SimpleNamespace(send_message=send)
    battle = types.SimpleNamespace(battle_tag="battle-1", turn=7, _wait=False, teampreview=False)

    async def run():
        for i in range(RejectCounter.MAX + 1):
            if i:
                p._rejects.feed("battle-1", [ERR])  # (the server refused the last choice)
            await p._handle_battle_request(battle, maybe_default_order=bool(i))

    asyncio.run(run())
    # (the first MAX requests searched; then the default)
    assert searched == ["battle-1"] * RejectCounter.MAX
    assert sent == [("/choose default", "battle-1")]
