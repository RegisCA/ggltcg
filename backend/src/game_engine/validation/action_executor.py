"""
Action execution logic for GGLTCG.

This module provides the ActionExecutor class which consolidates all action
execution logic in a single place, eliminating duplication between human and
AI player paths.
"""

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from game_engine.models.game_state import GameState
from game_engine.models.player import Player
from game_engine.models.card import Card
from game_engine.rules.effects.continuous_effects import BallaberCostEffect
from game_engine.rules.effects.action_effects import (
    ChannelEffect,
    FixEffect, CopyEffect, TwistEffect, BreakTargetEffect, ReturnTargetToHandEffect,
)

logger = logging.getLogger(__name__)


def card_label(card: Card, game_state: GameState) -> str:
    """
    Card name for the play-by-play, annotated with the owner's name when the
    card is under the other player's control (Twist): "Ka (Régis's)".

    Controller diverges from owner only while a card is in play — breaking or
    returning a card resets controller to owner — so capture labels BEFORE
    executing the action, while the pre-action control state is still visible.
    """
    if card.owner and card.controller and card.owner != card.controller:
        owner = game_state.players.get(card.owner)
        if owner:
            return f"{card.name} ({owner.name}'s)"
    return card.name


def build_tussle_description(
    cost: int,
    attacker_label: str,
    defender_label: Optional[str] = None,
    broken_from_hand: Optional[str] = None,
) -> str:
    """
    Build the play-by-play line for a tussle, in the log's subject-verb-object
    voice: "Attacker tussled Defender (N Charge)".

    Shared by the human tussle route and the AI executor so the two copies
    can't drift. Keeps the rules vocabulary ("tussle", "Charge"). Labels are
    pre-captured via card_label so stolen cards read "Ka (Régis's)".
    """
    if defender_label:
        target = f" {defender_label}"
    elif broken_from_hand:
        target = f" {broken_from_hand} from hand"
    else:
        target = " directly"
    return f"{attacker_label} tussled{target} ({cost} Charge)"


class CardNotFoundError(ValueError):
    """A referenced player or card doesn't exist where the action needs it."""


@dataclass
class ExecutionResult:
    """Result of executing an action."""
    success: bool
    message: str
    description: str  # Play-by-play description
    cost: int = 0
    winner: Optional[str] = None
    target_info: str = ""  # Additional target info for response message


class ActionExecutor:
    """
    Executes validated game actions.
    
    This class consolidates execution logic that was previously duplicated
    between the human player (play_card endpoint) and AI player (ai_take_turn
    endpoint) code paths.
    
    All action execution goes through this class to ensure consistent behavior.
    """
    
    def __init__(self, game_engine: Any):
        """
        Initialize the ActionExecutor.
        
        Args:
            game_engine: The GameEngine instance for this game
        """
        self.engine = game_engine
        self.game_state: GameState = game_engine.game_state
    
    def execute_play_card(
        self,
        player_id: str,
        card_id: str,
        target_card_id: Optional[str] = None,
        target_card_ids: Optional[List[str]] = None,
        alternative_cost_card_id: Optional[str] = None
    ) -> ExecutionResult:
        """
        Execute a play card action.
        
        Args:
            player_id: ID of player playing the card
            card_id: ID of card to play
            target_card_id: Optional single target card ID
            target_card_ids: Optional multiple target card IDs
            alternative_cost_card_id: Optional card ID to use for alternative cost
            
        Returns:
            ExecutionResult with success status, message, and description
            
        Raises:
            ValueError: If player/card not found or invalid targets
        """
        # Get player
        player = self.game_state.players.get(player_id)
        if player is None:
            raise ValueError(f"Player {player_id} not found")
        
        # Find card in hand
        card = next((c for c in player.hand if c.id == card_id), None)
        if card is None:
            raise ValueError(f"Card with ID '{card_id}' not found in hand")

        # Handle targets first - cost for variable-cost cards (Copy, Glue, Stomp)
        # depends on the chosen target, so it must be resolved before cost is calculated
        target_kwargs = self._handle_targets(target_card_id, target_card_ids)

        # Validate targets are actually valid for this card's effect
        if target_kwargs.get("target") or target_kwargs.get("targets"):
            validation_error = self._validate_effect_targets(card, player, target_kwargs)
            if validation_error:
                raise ValueError(validation_error)

        # Handle alternative cost and calculate cost
        alt_cost_kwargs, cost = self._handle_alternative_cost(
            card, alternative_cost_card_id, player, target_id=target_kwargs.get("target_id")
        )
        
        # Merge kwargs
        kwargs = {**alt_cost_kwargs, **target_kwargs}
        
        # Log target selection for debugging
        if kwargs.get("target"):
            logger.info(f"Playing {card.name} with target: {kwargs['target'].name} (ID: {target_card_id})")
        
        # Ownership labels must be captured pre-play: breaking a target resets
        # its controller to its owner, hiding that it was a stolen card.
        target_labels = self._capture_target_labels(kwargs)
        opponent = self.game_state.get_opponent(player.player_id)
        opponent_charge_before = opponent.charge
        # A direct attack inside the play (Channel) breaks a card from hand
        opponent_hand_before = {c.id for c in opponent.hand}

        # Execute the play. An alternative cost (Ballaber) is paid inside
        # engine.play_card, so the played Toy gets the same treatment as a
        # normal play: controller set, when-played and when-other-card-played
        # (Hind Leg Kicker) triggers.
        success = self.engine.play_card(player, card, **kwargs)
        
        if not success:
            return ExecutionResult(
                success=False,
                message="Failed to play card (insufficient Charge or invalid target)",
                description="",
                cost=cost
            )
        
        # Check state-based actions
        self.engine.check_state_based_actions()
        
        # Build description
        broken_from_hand = next(
            (c.name for c in opponent.break_zone if c.id in opponent_hand_before), None
        )
        description = self._build_play_card_description(
            card, cost, kwargs, target_labels,
            opponent_charge_lost=(opponent.name, opponent_charge_before - opponent.charge),
            broken_from_hand=broken_from_hand,
        )

        # Build target info for response message
        target_info = self._build_target_info(card, kwargs, target_labels)
        
        # Check for victory
        winner = self.game_state.check_victory()
        
        return ExecutionResult(
            success=True,
            message=f"Successfully played {card.name}{target_info}",
            description=description,
            cost=cost,
            winner=winner,
            target_info=target_info
        )
    
    def execute_tussle(
        self,
        player_id: str,
        attacker_id: str,
        defender_id: Optional[str] = None
    ) -> ExecutionResult:
        """
        Execute a tussle action.
        
        Args:
            player_id: ID of player initiating tussle
            attacker_id: ID of attacking card
            defender_id: Optional ID of defending card (None for direct attack)
            
        Returns:
            ExecutionResult with success status, message, and description
            
        Raises:
            ValueError: If player/cards not found
        """
        # Get player
        player = self.game_state.players.get(player_id)
        if player is None:
            raise ValueError(f"Player {player_id} not found")
        
        # Find attacker in player's in_play zone
        attacker = next((c for c in player.in_play if c.id == attacker_id), None)
        if attacker is None:
            raise ValueError(f"Attacker card with ID '{attacker_id}' not found in play")
        
        # Find defender if specified
        defender = None
        if defender_id:
            defender = self.game_state.find_card_by_id(defender_id)
            if defender is None:
                # Provide detailed diagnostic information
                opponent = self.game_state.get_opponent(player.player_id)
                opponent_card_ids = [c.id for c in (opponent.hand + opponent.in_play + opponent.break_zone)]
                player_card_ids = [c.id for c in (player.hand + player.in_play + player.break_zone)]
                
                logger.error(
                    f"Defender card lookup failed:\n"
                    f"  Requested ID: {defender_id}\n"
                    f"  Opponent's cards ({len(opponent_card_ids)}): {opponent_card_ids}\n"
                    f"  Player's cards ({len(player_card_ids)}): {player_card_ids}\n"
                    f"  Game state: turn={self.game_state.turn_number}, phase={self.game_state.phase.value}"
                )
                
                raise ValueError(
                    f"Defender card with ID '{defender_id}' not found. "
                    f"Card may have been moved or removed from play."
                )
        
        # Calculate cost before tussle
        cost = self.engine.calculate_tussle_cost(attacker, player)

        # Ownership labels must be captured pre-tussle: a broken card's
        # controller is reset to its owner during resolution.
        attacker_label = card_label(attacker, self.game_state)
        defender_label = card_label(defender, self.game_state) if defender else None

        # Execute tussle
        success, broken_from_hand = self.engine.initiate_tussle(attacker, defender, player)
        
        if not success:
            return ExecutionResult(
                success=False,
                message="Failed to initiate tussle",
                description="",
                cost=cost
            )
        
        # Check state-based actions
        self.engine.check_state_based_actions()
        
        # Build description. The response message mirrors it — every caller
        # (routes /tussle, the AI enumerator) reads only `description` and
        # `success` on the happy path, so there's no second target-label
        # branch to keep in sync with the helper.
        description = build_tussle_description(
            cost, attacker_label, defender_label=defender_label, broken_from_hand=broken_from_hand
        )

        # Check for victory
        winner = self.game_state.check_victory()

        return ExecutionResult(
            success=True,
            message=description,
            description=description,
            cost=cost,
            winner=winner
        )
    
    def execute_activate_ability(
        self,
        player_id: str,
        card_id: str,
        target_id: Optional[str] = None,
        amount: int = 1,
    ) -> ExecutionResult:
        """
        Execute an activated ability (e.g. Archer).

        Shared by the human /activate-ability route, the AI /ai-turn dispatch
        and the enumerator, so all three validate the same way: the source
        card must be in the player's play zone, the ability must be usable
        now (ActivatedEffect.can_apply), the Charge must cover cost x amount,
        and a target must be one of the effect's valid targets (which
        excludes protected cards such as Beary).

        Raises:
            CardNotFoundError: If the player, source card or target doesn't exist
            ValueError: If the ability or target is invalid, or the player
                can't afford it
        """
        from ..rules.effects.base_effect import ActivatedEffect
        from ..rules.effects.effect_registry import EffectRegistry

        player = self.game_state.players.get(player_id)
        if player is None:
            raise CardNotFoundError(f"Player {player_id} not found")

        source = next((c for c in player.in_play if c.id == card_id), None)
        if source is None:
            raise CardNotFoundError(f"Card with ID {card_id} not found in play")

        effect = next(
            (e for e in EffectRegistry.get_effects(source) if isinstance(e, ActivatedEffect)),
            None,
        )
        if effect is None:
            raise ValueError(f"Card {source.name} has no activated ability")
        if not effect.can_apply(self.game_state):
            raise ValueError(f"{source.name}'s ability cannot be activated now")

        if amount < 1:
            raise ValueError("Amount must be at least 1")
        cost = effect.cost_charge * amount
        if player.charge < cost:
            raise ValueError(f"Not enough Charge (need {cost}, have {player.charge})")

        target = None
        if target_id:
            if not effect.requires_targets():
                raise ValueError(f"{source.name}'s ability doesn't take a target")
            target = next(
                (c for c in self.game_state.get_all_cards_in_play() if c.id == target_id),
                None,
            )
            if target is None:
                raise CardNotFoundError(f"Target card with ID {target_id} not found in play")
        if effect.requires_targets():
            valid_ids = {t.id for t in effect.get_valid_targets(self.game_state)}
            if target is None or target.id not in valid_ids:
                raise ValueError(
                    f"Invalid target for {source.name}'s ability"
                    + (f": {target.name} (ID: {target.id})" if target else "")
                )

        # Labels before resolution: breaking the target resets its controller.
        source_label = card_label(source, self.game_state)
        target_label = card_label(target, self.game_state) if target else None

        player.spend_charge(cost)
        effect.apply(self.game_state, target=target, amount=amount, game_engine=self.engine)
        self.engine.check_state_based_actions()

        description = f"{source_label} used its ability"
        if target_label:
            description += f" on {target_label}"
        if amount > 1:
            description += f" (amount {amount})"

        return ExecutionResult(
            success=True,
            message=description,
            description=description,
            cost=cost,
            winner=self.game_state.check_victory(),
        )

    # ========================================================================
    # Private Helper Methods
    # ========================================================================
    
    def _handle_alternative_cost(
        self,
        card: Card,
        alternative_cost_card_id: Optional[str],
        player: Player,
        target_id: Optional[str] = None
    ) -> tuple[Dict[str, Any], int]:
        """
        Handle alternative cost for cards like Ballaber.

        Args:
            target_id: The card's already-resolved target (if any), used so
                variable-cost cards (Copy, Glue, Stomp) report the cost of the
                actual chosen target rather than a conservative estimate.

        Returns:
            tuple: (kwargs dict with alternative cost info, effective cost)
        """
        kwargs = {}

        if alternative_cost_card_id and card.has_effect_type(BallaberCostEffect):
            # Find card to break (can be in hand or play)
            card_to_break = next(
                (c for c in (player.in_play + (player.hand or []))
                 if c.id == alternative_cost_card_id),
                None
            )
            if card_to_break is None or card_to_break is card:
                raise ValueError(
                    f"Alternative cost card with ID '{alternative_cost_card_id}' not found"
                )
            # engine.play_card breaks it (via _break_card, so when-broken
            # triggers fire) as part of paying the cost.
            kwargs["alternative_cost_card_id"] = card_to_break.id
            kwargs["alternative_cost_card"] = card_to_break.name
            cost = 0
        else:
            # Calculate normal cost, using the resolved target for variable-cost cards
            cost = self.engine.calculate_card_cost(card, player, target_id=target_id)

        return kwargs, cost
    
    def _handle_targets(
        self,
        target_card_id: Optional[str],
        target_card_ids: Optional[List[str]]
    ) -> Dict[str, Any]:
        """
        Find and validate target cards by their IDs.
        
        Returns:
            dict: kwargs with 'target', 'target_name', and/or 'targets'
        """
        kwargs = {}
        
        # Single target
        if target_card_id:
            target = self.game_state.find_card_by_id(target_card_id)
            if target is None:
                # Provide detailed diagnostic information for card lookup failures
                all_card_ids = []
                for p in self.game_state.players.values():
                    all_card_ids.extend([c.id for c in (p.hand + p.in_play + p.break_zone)])
                
                logger.error(
                    f"Target card lookup failed:\n"
                    f"  Requested ID: {target_card_id}\n"
                    f"  All card IDs in game ({len(all_card_ids)}): {all_card_ids}\n"
                    f"  Game state: turn={self.game_state.turn_number}, phase={self.game_state.phase.value}"
                )
                
                raise ValueError(
                    f"Target card with ID '{target_card_id}' not found. "
                    f"Card may have been moved or removed."
                )
            kwargs["target"] = target
            kwargs["target_id"] = target.id  # For Copy card cost calculation
            kwargs["target_name"] = target.name  # For display purposes
            # Also provide as single-element list for effects that expect 'targets'
            kwargs["targets"] = [target]
        
        # Multiple targets
        if target_card_ids:
            targets = []
            for card_id in target_card_ids:
                target = self.game_state.find_card_by_id(card_id)
                if target is None:
                    # Provide detailed diagnostic information
                    all_card_ids = []
                    for p in self.game_state.players.values():
                        all_card_ids.extend([c.id for c in (p.hand + p.in_play + p.break_zone)])
                    
                    logger.error(
                        f"Multi-target card lookup failed:\n"
                        f"  Requested ID: {card_id}\n"
                        f"  All card IDs in game ({len(all_card_ids)}): {all_card_ids}\n"
                        f"  Game state: turn={self.game_state.turn_number}, phase={self.game_state.phase.value}"
                    )
                    
                    raise ValueError(
                        f"Target card with ID '{card_id}' not found. "
                        f"Card may have been moved or removed."
                    )
                targets.append(target)
            kwargs["targets"] = targets
            
            # Also set singular 'target' for effects that expect it (Twist, Copy, Wake, etc.)
            # This ensures backwards compatibility with single-target effects
            if len(targets) == 1:
                kwargs["target"] = targets[0]
                kwargs["target_id"] = targets[0].id
                kwargs["target_name"] = targets[0].name
        
        return kwargs
    
    def _capture_target_labels(self, kwargs: Dict[str, Any]) -> Dict[str, str]:
        """
        Snapshot ownership-annotated names (card_label) for the play's targets,
        keyed by card ID. Must run before the effect resolves — see card_label.
        """
        targets: List[Card] = []
        if kwargs.get("target"):
            targets.append(kwargs["target"])
        if kwargs.get("targets"):
            targets.extend(kwargs["targets"])
        return {t.id: card_label(t, self.game_state) for t in targets}

    def _build_play_card_description(
        self,
        card: Card,
        cost: int,
        kwargs: Dict[str, Any],
        target_labels: Optional[Dict[str, str]] = None,
        opponent_charge_lost: Optional[Tuple[str, int]] = None,
        broken_from_hand: Optional[str] = None,
    ) -> str:
        """
        Build a concise description of playing a card.

        ``opponent_charge_lost`` is (opponent name, amount) — a play that drains the
        opponent (Laundry Lad) says so, rather than their Charge silently vanishing.
        
        Focuses on the action result rather than repeating effect text.
        Effect descriptions are removed as they're redundant - players can
        see the card's effect on the card itself.
        """
        labels = target_labels or {}

        def name_of(t: Card) -> str:
            return labels.get(t.id, t.name)

        # Effect clause — the meaningful part for Action cards and Toys' targeted
        # "When played" effects, in the log's subject-verb-object voice
        # (", broke Knight"). Appended before the trailing cost so the line reads
        # "Played Drop, broke Knight (2 Charge)".
        effect_clause = ""
        targets = kwargs.get("targets") or ([kwargs["target"]] if kwargs.get("target") else [])
        target_names = ", ".join(name_of(t) for t in targets)
        if targets:
            if card.has_effect_type(BreakTargetEffect):
                effect_clause = f", broke {target_names}"
            elif card.has_effect_type(ReturnTargetToHandEffect):
                effect_clause = f", returned {target_names} to hand"
            elif card.has_effect_type(FixEffect):
                effect_clause = f", fixed {target_names}"
            elif card.has_effect_type(CopyEffect):
                effect_clause = f", copied {target_names}"
            elif card.has_effect_type(TwistEffect):
                effect_clause = f", took control of {target_names}"
            elif card.has_effect_type(ChannelEffect):
                # Same wording as a paid tussle (build_tussle_description), so
                # the log and game stats (count_player_actions) read it the same
                attacker = name_of(targets[0])
                if len(targets) > 1:
                    target = f" {name_of(targets[1])}"
                elif broken_from_hand:
                    target = f" {broken_from_hand} from hand"
                else:
                    target = " directly"
                effect_clause = f", {attacker} tussled{target} for free"
        if opponent_charge_lost and opponent_charge_lost[1] > 0:
            effect_clause += f", {opponent_charge_lost[0]} lost {opponent_charge_lost[1]} Charge"

        # Alternative-cost plays (e.g. Ballaber) pay by breaking a card, not
        # Charge — the cost note goes in the trailing parens instead.
        if kwargs.get("alternative_cost_card"):
            cost_note = f"broke {kwargs['alternative_cost_card']} for cost"
        else:
            cost_note = f"{cost} Charge"

        return f"Played {card.name}{effect_clause} ({cost_note})"
    
    def _build_target_info(
        self,
        card: Card,
        kwargs: Dict[str, Any],
        target_labels: Optional[Dict[str, str]] = None
    ) -> str:
        """
        Build target info string for response message.

        Returns:
            str: Target info like " (fixed Knight)" or ""
        """
        labels = target_labels or {}

        def name_of(t: Card) -> str:
            return labels.get(t.id, t.name)

        if card.has_effect_type(FixEffect) and kwargs.get("target"):
            return f" (fixed {name_of(kwargs['target'])})"
        elif card.has_effect_type(FixEffect) and kwargs.get("targets"):
            target_names = [name_of(t) for t in kwargs["targets"]]
            return f" (fixed {', '.join(target_names)})"
        elif card.has_effect_type(CopyEffect) and kwargs.get("target"):
            return f" (copied {name_of(kwargs['target'])})"
        elif card.has_effect_type(TwistEffect) and kwargs.get("target"):
            return f" (took control of {name_of(kwargs['target'])})"
        return ""
    
    def _validate_effect_targets(
        self,
        card: Card,
        player: Player,
        target_kwargs: Dict[str, Any]
    ) -> Optional[str]:
        """
        Validate that the provided targets are actually valid for this card's effect.
        
        This prevents clients from bypassing target validation by sending arbitrary
        card IDs that weren't in the valid targets list.
        
        Args:
            card: Card being played
            player: Player playing the card
            target_kwargs: Dict containing 'target' and/or 'targets'
            
        Returns:
            Error message if targets are invalid, None if valid
        """
        from ..rules.effects.base_effect import PlayEffect
        from ..rules.effects.effect_registry import EffectRegistry
        
        # Get all effects for this card
        effects = EffectRegistry.get_effects(card)
        
        for effect in effects:
            if isinstance(effect, PlayEffect) and effect.requires_targets():
                # Get valid targets for this effect
                valid_targets = effect.get_valid_targets(self.game_state, player)
                valid_target_ids = {t.id for t in valid_targets}
                
                # Check single target
                if target_kwargs.get("target"):
                    target = target_kwargs["target"]
                    if target.id not in valid_target_ids:
                        return (
                            f"Invalid target: {target.name} (ID: {target.id}) is not a valid target "
                            f"for {card.name}. Valid targets: {[t.name for t in valid_targets]}"
                        )
                
                # Check multiple targets
                if target_kwargs.get("targets"):
                    for target in target_kwargs["targets"]:
                        if target.id not in valid_target_ids:
                            return (
                                f"Invalid target: {target.name} (ID: {target.id}) is not a valid target "
                                f"for {card.name}. Valid targets: {[t.name for t in valid_targets]}"
                            )

                # Check the selection as a whole (e.g. Channel's attacker/defender pair)
                selection_error = effect.validate_target_selection(
                    self.game_state, player, target_kwargs.get("targets") or []
                )
                if selection_error:
                    return f"Invalid targets for {card.name}: {selection_error}"
        
        return None  # All targets are valid

