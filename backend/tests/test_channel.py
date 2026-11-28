"""
Tests for Channel (Action, cost 0):
"You may have 1 of your in-play cards start a tussle for free."

Targets are an ordered pair: [attacker, defender], or [attacker] for a direct
attack. No targets = decline. The tussle is a normal tussle except no Charge is paid.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from game_engine.rules.effects.effect_registry import EffectFactory
from game_engine.rules.effects.action_effects import ChannelEffect
from game_engine.models.card import Zone
from game_engine.validation.action_validator import ActionValidator
from game_engine.validation.action_executor import ActionExecutor
from game_engine.ai.enumerator import _expand_action
from conftest import create_game_with_cards, create_card


def _channel_action(setup, player_id="player1"):
    actions = ActionValidator(setup.engine).get_valid_actions(player_id)
    return next(
        (a for a in actions if a.action_type == "play_card" and a.card_name == "Channel"),
        None,
    )


class TestChannelParsing:
    def test_parses_to_channel_effect(self):
        card = create_card("Channel", owner="player1")
        effects = EffectFactory.parse_effects(card.effect_definitions, card)
        assert len(effects) == 1
        assert isinstance(effects[0], ChannelEffect)
        assert card.cost == 0
        assert card.is_action()

    def test_rejects_parameters(self):
        card = create_card("Channel", owner="player1")
        with pytest.raises(ValueError):
            EffectFactory.parse_effects("channel_free_tussle:1", card)


class TestChannelResolution:
    def test_free_tussle_breaks_defender_and_costs_nothing(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Dino"],  # 3/7/1
            player2_in_play=["Car"],   # 7/2/2
            player1_charge=0,
            turn_number=3,
            active_player="player1",
        )
        dino, car = cards["p1_inplay_Dino"], cards["p2_inplay_Car"]

        result = ActionExecutor(setup.engine).execute_play_card(
            "player1", cards["p1_hand_Channel"].id, target_card_ids=[dino.id, car.id]
        )

        assert result.success
        assert setup.player1.charge == 0
        # Car is faster (7 vs 3+1) and hits first: 2 dmg breaks Dino (1 STA).
        assert dino.zone == Zone.BREAK
        assert car.zone == Zone.IN_PLAY
        assert "Dino tussled Car for free" in result.description
        assert cards["p1_hand_Channel"] in setup.player1.break_zone

    def test_free_direct_attack_with_single_target(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Dino"],
            player2_hand=["Block"],
            player1_charge=0,
            turn_number=3,
            active_player="player1",
        )
        dino = cards["p1_inplay_Dino"]

        result = ActionExecutor(setup.engine).execute_play_card(
            "player1", cards["p1_hand_Channel"].id, target_card_ids=[dino.id]
        )

        assert result.success
        assert setup.player2.hand == []
        assert cards["p2_hand_Block"] in setup.player2.break_zone
        assert setup.player1.direct_attacks_this_turn == 1
        assert "Dino tussled Block from hand for free" in result.description

    def test_no_targets_declines_tussle(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Dino"],
            player2_in_play=["Car"],
            turn_number=3,
            active_player="player1",
        )
        assert setup.engine.play_card(setup.player1, cards["p1_hand_Channel"])
        assert cards["p1_inplay_Dino"].zone == Zone.IN_PLAY
        assert cards["p2_inplay_Car"].zone == Zone.IN_PLAY
        assert cards["p1_hand_Channel"] in setup.player1.break_zone

    def test_direct_attack_rejected_when_opponent_has_toys(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Dino"],
            player2_in_play=["Car"],
            player2_hand=["Block"],
            turn_number=3,
            active_player="player1",
        )
        with pytest.raises(ValueError):
            ActionExecutor(setup.engine).execute_play_card(
                "player1", cards["p1_hand_Channel"].id,
                target_card_ids=[cards["p1_inplay_Dino"].id],
            )

    def test_opponent_card_cannot_be_attacker(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Dino"],
            player2_in_play=["Car"],
            turn_number=3,
            active_player="player1",
        )
        with pytest.raises(ValueError):
            ActionExecutor(setup.engine).execute_play_card(
                "player1", cards["p1_hand_Channel"].id,
                target_card_ids=[cards["p2_inplay_Car"].id, cards["p1_inplay_Dino"].id],
            )

    def test_archer_cannot_be_channeled(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Archer"],
            player2_in_play=["Car"],
            turn_number=3,
            active_player="player1",
        )
        assert _channel_action(setup) is None
        with pytest.raises(ValueError):
            ActionExecutor(setup.engine).execute_play_card(
                "player1", cards["p1_hand_Channel"].id,
                target_card_ids=[cards["p1_inplay_Archer"].id, cards["p2_inplay_Car"].id],
            )

    def test_direct_attack_cap_still_applies(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Dino"],
            player2_hand=["Block", "Car"],
            turn_number=3,
            active_player="player1",
        )
        setup.player1.direct_attacks_this_turn = 2
        assert _channel_action(setup) is None


class TestChannelValidActions:
    def test_exposes_attacker_to_target_options(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Dino", "Paper Plane"],
            player2_in_play=["Car"],
            player2_hand=["Block"],
            player1_charge=0,  # Free: no Charge needed to tussle
            turn_number=3,
            active_player="player1",
        )
        action = _channel_action(setup)
        assert action is not None
        dino, plane = cards["p1_inplay_Dino"], cards["p1_inplay_Paper Plane"]
        car = cards["p2_inplay_Car"]

        assert action.cost_charge == 0
        assert action.min_targets == 0 and action.max_targets == 2
        assert set(action.target_options) == {dino.id, plane.id}
        assert action.tussle_options[dino.id] == [car.id]
        assert set(action.tussle_options[plane.id]) == {"direct_attack", car.id}

    def test_hidden_without_a_toy_that_can_tussle(self):
        setup, _ = create_game_with_cards(
            player1_hand=["Channel"],
            player2_in_play=["Car"],
            turn_number=3,
            active_player="player1",
        )
        assert _channel_action(setup) is None

    def test_enumerator_expands_to_pairs(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Paper Plane"],
            player2_in_play=["Car"],
            player2_hand=["Block"],
            turn_number=3,
            active_player="player1",
        )
        plane, car = cards["p1_inplay_Paper Plane"], cards["p2_inplay_Car"]
        steps = _expand_action(_channel_action(setup), setup.game_state)
        assert {s["target_ids"] for s in steps} == {(plane.id,), (plane.id, car.id)}


def _three_vs_three():
    """Three toys each side, opponent has a hand: 3 x 3 defenders + 1 Paper Plane direct attack."""
    return create_game_with_cards(
        player1_hand=["Channel"],
        player1_in_play=["Paper Plane", "Knight", "Dino"],
        player2_in_play=["Car", "Ka", "Umbruh"],
        player2_hand=["Block"],
        turn_number=3,
        active_player="player1",
    )


class TestChannelAI:
    def test_enumerator_searches_every_free_tussle(self):
        """No combo cap: all 10 attacker/target pairs are expanded (review #450)."""
        setup, cards = _three_vs_three()
        action = _channel_action(setup)
        expected = sum(len(t) for t in action.tussle_options.values())
        assert expected == 10
        steps = _expand_action(action, setup.game_state)
        assert len(steps) == expected
        assert {s["free_tussle"] for s in steps} == {"tussle", "direct_attack"}

    def test_ai_filter_drops_guaranteed_losses(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Dino"],   # 3/7/1: Car (7/2/2) is faster and breaks it
            player2_in_play=["Car"],
            turn_number=3,
            active_player="player1",
        )
        actions = ActionValidator(setup.engine).get_valid_actions("player1", filter_for_ai=True)
        assert not any(a.card_name == "Channel" for a in actions)
        # A human is still offered it
        assert _channel_action(setup) is not None

    def test_ai_filter_keeps_winning_and_direct_attacks(self):
        setup, cards = _three_vs_three()
        actions = ActionValidator(setup.engine).get_valid_actions("player1", filter_for_ai=True)
        channel = next(a for a in actions if a.card_name == "Channel")
        plane = cards["p1_inplay_Paper Plane"]
        assert "direct_attack" in channel.tussle_options[plane.id]
        for attacker_id, targets in channel.tussle_options.items():
            attacker = setup.game_state.find_card_by_id(attacker_id)
            for t in targets:
                if t != "direct_attack":
                    defender = setup.game_state.find_card_by_id(t)
                    assert setup.engine.predict_tussle_winner(attacker, defender) != "defender"

    def _details(self, action, target_ids):
        from game_engine.ai.llm_player import LLMPlayer
        player = LLMPlayer.__new__(LLMPlayer)
        player._last_target_ids = target_ids
        player._last_alternative_cost_id = None
        return player.get_action_details(action)

    def test_get_action_details_keeps_defender(self):
        """The planned defender reaches the API instead of being dropped (review #450)."""
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Paper Plane", "Knight"],
            player2_in_play=["Car"],
            player2_hand=["Block"],
            turn_number=3,
            active_player="player1",
        )
        plane, knight, car = (cards["p1_inplay_Paper Plane"], cards["p1_inplay_Knight"],
                              cards["p2_inplay_Car"])
        action = _channel_action(setup)
        assert self._details(action, [plane.id, car.id])["target_ids"] == [plane.id, car.id]
        assert self._details(action, [knight.id, car.id])["target_ids"] == [knight.id, car.id]
        assert self._details(action, [plane.id])["target_ids"] == [plane.id]

        # And it resolves as planned: Knight wins on its own turn
        result = ActionExecutor(setup.engine).execute_play_card(
            "player1", cards["p1_hand_Channel"].id, target_card_ids=[knight.id, car.id]
        )
        assert result.success and car.zone == Zone.BREAK

    def test_get_action_details_illegal_pair_falls_back_to_legal_tussle(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Knight"],
            player2_in_play=["Car"],
            turn_number=3,
            active_player="player1",
        )
        knight, car = cards["p1_inplay_Knight"], cards["p2_inplay_Car"]
        action = _channel_action(setup)
        # Knight can't direct attack while the opponent has toys
        assert self._details(action, [knight.id])["target_ids"] == [knight.id, car.id]
        assert self._details(action, None)["target_ids"] == [knight.id, car.id]

    def test_sequence_counts_free_tussle_as_attack(self):
        from game_engine.ai.prompts.sequence_format import add_tactical_labels
        seq = {"actions": [
            {"action_type": "play_card", "card_name": "Surge"},
            {"action_type": "play_card", "card_name": "Channel", "free_tussle": "tussle"},
            {"action_type": "end_turn"},
        ], "cards_broken": 1, "total_charge_spent": 0}
        assert add_tactical_labels([seq])[0]["tactical_label"] != "[Resource Building]"

    def test_fallback_menu_lists_free_tussles(self):
        from game_engine.ai.prompts import format_valid_actions_for_ai
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Paper Plane"],
            player2_in_play=["Car"],
            player2_hand=["Block"],
            turn_number=3,
            active_player="player1",
        )
        plane, car = cards["p1_inplay_Paper Plane"], cards["p2_inplay_Car"]
        text = format_valid_actions_for_ai(
            [_channel_action(setup)], setup.game_state, "player1", setup.engine
        )
        assert f"target_ids [{plane.id}, {car.id}]" in text
        assert f"target_ids [{plane.id}]" in text
        assert "Select up to 2 targets" not in text


class TestChannelLogAndStats:
    def test_direct_attack_names_card_broken_from_hand(self):
        setup, cards = create_game_with_cards(
            player1_hand=["Channel"],
            player1_in_play=["Dino"],
            player2_hand=["Block"],
            turn_number=3,
            active_player="player1",
        )
        result = ActionExecutor(setup.engine).execute_play_card(
            "player1", cards["p1_hand_Channel"].id, target_card_ids=[cards["p1_inplay_Dino"].id]
        )
        assert result.description == "Played Channel, Dino tussled Block from hand for free (0 Charge)"

    def test_stats_count_free_tussles_and_direct_attacks(self):
        from api.game_service import count_player_actions
        setup, _ = create_game_with_cards(turn_number=3, active_player="player1")
        gs = setup.game_state
        name = setup.player1.name
        for desc in [
            "Played Channel, Dino tussled Car for free (0 Charge)",
            "Played Channel, Dino tussled Block from hand for free (0 Charge)",
            "Played Channel, Dino tussled directly for free (0 Charge)",
            "Played Channel (0 Charge)",
        ]:
            gs.add_play_by_play(player_name=name, action_type="play_card", description=desc)
        assert count_player_actions(gs)["player1"] == {
            "cards_played": 4, "tussles": 1, "direct_attacks": 2,
        }
