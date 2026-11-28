"""
Main game engine for GGLTCG.

The GameEngine class orchestrates all game actions, validates moves,
applies effects, and manages game state.
"""

import logging
from typing import Optional, List, Dict, Any, Tuple
from enum import Enum
import random

from .models.game_state import GameState, Phase
from .models.player import Player
from .models.card import Card, CardType, Zone
from .rules.effects import EffectRegistry, EffectType, TriggerTiming
from .rules.effects.base_effect import (
    ContinuousEffect, TriggeredEffect, PlayEffect, 
    ActivatedEffect, CostModificationEffect
)

logger = logging.getLogger(__name__)

class ActionType(Enum):
    """Types of actions a player can take."""
    PLAY_CARD = "play_card"
    TUSSLE = "tussle"
    ACTIVATE_ABILITY = "activate_ability"
    END_TURN = "end_turn"


class GameEngine:
    """
    Main game engine that manages game state and executes actions.
    
    Responsibilities:
    - Validate player actions
    - Apply card effects using the effect system
    - Manage turn phases and progression
    - Handle tussles and combat resolution
    - Check state-based actions (break defeated cards, check victory)
    - Execute special card mechanics (Copy transformation, etc.)
    """
    
    def __init__(self, game_state: GameState):
        """
        Initialize the game engine.
        
        Args:
            game_state: The game state to manage
        """
        self.game_state = game_state
    
    # ========================================================================
    # TURN MANAGEMENT
    # ========================================================================
    
    def start_turn(self) -> None:
        """
        Start a new turn.
        
        Phase 1 - Start of Turn:
        1. Initialize Charge tracking for this turn
        2. Gain 4 Charge (or 2 Charge on Turn 1 for starting player)
        3. Resolve "at start of turn" effects (e.g., Belchaletta)
        """
        player = self.game_state.get_active_player()
        self.game_state.phase = Phase.START
        
        # Reset turn counters
        player.reset_turn_counters()
        
        # Initialize Charge tracking BEFORE any Charge changes
        self.game_state.start_turn_charge_tracking()
        
        # Determine Charge gain
        # Only turn 1 gets 2 Charge, all other turns get 4 Charge
        charge_gain = 2 if self.game_state.turn_number == 1 else 4
        
        # Gain Charge (respects 7 Charge cap)
        charge_before = player.charge
        player.gain_charge(charge_gain)
        actual_gain = player.charge - charge_before
        
        # Record the Charge gained from turn start
        self.game_state.record_charge_gained(actual_gain)
        
        self.game_state.log_event(
            f"{player.name} gains {charge_gain} Charge (now has {player.charge} Charge)"
        )
        
        # Trigger start-of-turn effects (e.g., Belchaletta)
        self._trigger_start_of_turn_effects()
        
        # Move to main phase
        self.game_state.phase = Phase.MAIN
    
    def _trigger_start_of_turn_effects(self) -> None:
        """
        Trigger all START_OF_TURN effects for the active player's cards.
        
        This includes effects like Belchaletta's "At the start of your turn, gain 2 Charge."
        """
        from .rules.effects.base_effect import TriggeredEffect
        
        player = self.game_state.get_active_player()
        if not player:
            return
        
        # Check all cards in play for the active player
        for card in list(player.in_play):  # Copy to avoid modification during iteration
            effects = EffectRegistry.get_effects(card)
            for effect in effects:
                if isinstance(effect, TriggeredEffect):
                    if effect.trigger == TriggerTiming.START_OF_TURN:
                        if effect.should_trigger(self.game_state):
                            # Track Charge before effect for triggered effects that gain Charge
                            charge_before = player.charge
                            effect.apply(self.game_state, player=player, game_engine=self)
                            charge_after = player.charge
                            # Record any Charge gained from the effect
                            if charge_after > charge_before:
                                self.game_state.record_charge_gained(charge_after - charge_before)
                            # Log the trigger
                            self.game_state.log_event(
                                f"{card.name}'s start-of-turn effect triggered"
                            )
    
    def end_turn(self) -> None:
        """
        End the current turn.
        
        Phase 3 - End of Turn:
        1. Finalize Charge tracking for this turn
        2. Resolve "at end of turn" effects
        3. Pass turn to opponent
        4. Increment turn number
        """
        player = self.game_state.get_active_player()
        self.game_state.phase = Phase.END
        
        # Finalize Charge tracking before switching players
        self.game_state.finalize_turn_charge_tracking()
        
        self.game_state.log_event(f"{player.name} ends their turn")
        
        # Switch to opponent
        opponent = self.game_state.get_opponent_of_active()
        self.game_state.active_player_id = opponent.player_id
        self.game_state.turn_number += 1
        
        # Start next turn
        self.start_turn()
    
    # ========================================================================
    # CARD PLAYING
    # ========================================================================
    
    def can_play_card(self, card: Card, player: Player, **kwargs: Any) -> Tuple[bool, str]:
        """
        Check if a card can be played.
        
        Args:
            card: Card to play
            player: Player attempting to play
            **kwargs: Additional context (targets, alternative_cost_card_id, etc.)
            
        Returns:
            Tuple of (can_play, reason)
        """
        # Must be in hand
        if card not in player.hand:
            return False, "Card not in hand"
        
        # Must be player's turn (except for Beary interrupt)
        if player != self.game_state.get_active_player():
            if card.name != "Beary":
                return False, "Not your turn"
        
        # Must be in Main phase (except for Beary)
        if self.game_state.phase != Phase.MAIN and card.name != "Beary":
            return False, "Can only play cards during Main phase"
        
        # Check if alternative cost is being used (e.g., Ballaber)
        alternative_cost_card_id = kwargs.get("alternative_cost_card_id")
        if alternative_cost_card_id:
            from .rules.effects.continuous_effects import BallaberCostEffect
            if card.has_effect_type(BallaberCostEffect):
                # Alternative cost: verify the card to break exists
                card_to_break = self._find_alternative_cost_card(
                    player, alternative_cost_card_id
                )
                if card_to_break and card_to_break is not card:
                    # Alternative cost is valid, no Charge needed
                    return True, ""
                else:
                    return False, "Alternative cost card not found"
        
        # Calculate cost (pass target_id/target_ids for variable-cost cards if available)
        target_id = kwargs.get("target_id")
        target_ids = kwargs.get("target_ids")
        cost = self.calculate_card_cost(card, player, target_id=target_id, target_ids=target_ids)

        # Check if player has enough Charge
        if not player.has_charge(cost):
            return False, f"Not enough Charge (need {cost}, have {player.charge})"
        
        # Check card-specific restrictions. PlayEffect.can_apply is a restriction on
        # playing the CARD (e.g. Rush's not_first_turn = "This card may not be played
        # on your first turn"), so it gates Toys and Actions alike.
        effects = EffectRegistry.get_effects(card)
        for effect in effects:
            if isinstance(effect, PlayEffect):
                if not effect.can_apply(self.game_state, player=player, **kwargs):
                    return False, f"{card.name} cannot be played now"
        
        return True, ""
    
    def _find_alternative_cost_card(
        self, player: Player, card_id: str
    ) -> Optional[Card]:
        """Find a card to use for alternative cost (in play or hand)."""
        for card in player.in_play:
            if card.id == card_id:
                return card
        for card in player.hand:
            if card.id == card_id:
                return card
        return None
    
    def _calculate_effective_cost_of_card(self, target_card: Card, target_player: Player) -> int:
        """
        Calculate a card's effective cost for variable-cost effects (Copy, Glue, Stomp).

        This applies the target card's own self-modifying effects (like Dream's cost
        reduction) but NOT opponent effects (like Gibbers) since those affect whichever
        card is actually being played, not the card being referenced for its cost.

        Args:
            target_card: The card being referenced for cost purposes
            target_player: The player who controls the target card

        Returns:
            The effective base cost of the target card
        """
        base_cost = target_card.cost if target_card.cost >= 0 else 0

        # Apply only the target card's own cost modifications (e.g., Dream)
        card_effects = EffectRegistry.get_effects(target_card)
        for effect in card_effects:
            if isinstance(effect, CostModificationEffect):
                base_cost = effect.modify_card_cost(
                    target_card, base_cost, self.game_state, target_player
                )

        return max(0, base_cost)

    def _get_variable_cost_effect(self, card: Card) -> Optional[PlayEffect]:
        """
        Return the card's variable-cost effect (Copy, Glue's fix, Stomp's break_target)
        if it has one, else None.

        Variable cost only applies when the CSV cost is literally -1 (the sentinel) -
        a card can carry one of these effect types with a normal flat cost (e.g. Wake,
        Drop) and must NOT be treated as variable.
        """
        if card.cost != -1:
            return None

        from .rules.effects.action_effects import CopyEffect, FixEffect, BreakTargetEffect
        for effect in EffectRegistry.get_effects(card):
            if isinstance(effect, (CopyEffect, FixEffect, BreakTargetEffect)):
                return effect
        return None

    def calculate_card_cost(
        self,
        card: Card,
        player: Player,
        target_id: Optional[str] = None,
        target_ids: Optional[List[str]] = None,
    ) -> int:
        """
        Calculate the actual cost to play a card after modifications.

        Args:
            card: Card being played
            player: Player playing the card
            target_id: Optional single target card ID (for variable-cost effects)
            target_ids: Optional list of target card IDs (used if target_id is absent)

        Returns:
            Final cost in Charge
        """
        base_cost = card.cost

        # Special handling for cards with variable cost based on target (Copy, Glue, Stomp)
        variable_cost_effect = self._get_variable_cost_effect(card)
        if variable_cost_effect is not None:
            target_card = None

            # If a specific target was chosen, use that
            resolved_id = target_id or (target_ids[0] if target_ids else None)
            if resolved_id:
                target_card = self.game_state.find_card_by_id(resolved_id)

            # Otherwise, use the lowest cost valid target (most conservative estimate)
            if target_card is None:
                valid_targets = variable_cost_effect.get_valid_targets(self.game_state, player=player)
                if valid_targets:
                    target_card = min(
                        valid_targets, key=lambda c: c.cost if c.cost >= 0 else 0
                    )

            if target_card:
                # Calculate the target card's effective cost (e.g., Dream's reduced cost)
                # Use the target card's controller for proper cost calculation context
                target_player = self.game_state.players.get(target_card.controller, player)
                base_cost = self._calculate_effective_cost_of_card(target_card, target_player)
            else:
                base_cost = 0  # No valid targets, effect will fizzle

        # Apply cost modifications from continuous effects
        final_cost = base_cost
        
        # Check all cards in play for cost modification effects
        for card_in_play in self.game_state.get_all_cards_in_play():
            effects = EffectRegistry.get_effects(card_in_play)
            for effect in effects:
                if isinstance(effect, CostModificationEffect):
                    final_cost = effect.modify_card_cost(
                        card, final_cost, self.game_state, player
                    )
        
        # Also check the card itself for self-cost modifications (e.g., Dream)
        # This allows cards in hand to modify their own cost
        card_effects = EffectRegistry.get_effects(card)
        for effect in card_effects:
            if isinstance(effect, CostModificationEffect):
                final_cost = effect.modify_card_cost(
                    card, final_cost, self.game_state, player
                )
        
        return max(0, final_cost)  # Cost can't go below 0
    
    def play_card(self, player: Player, card: Card, **kwargs: Any) -> bool:
        """
        Play a card from hand.
        
        Args:
            player: Player playing the card
            card: Card to play
            **kwargs: Additional context (targets for effects, alternative_cost_card_id, etc.)
            
        Returns:
            True if successful
        """
        # Validate
        can_play, reason = self.can_play_card(card, player, **kwargs)
        if not can_play:
            self.game_state.log_event(f"Cannot play {card.name}: {reason}")
            return False
        
        # Alternative cost (Ballaber): break the named card instead of paying
        # Charge. The Charge cost is waived only when a card is broken here.
        card_to_break = None
        alternative_cost_card_id = kwargs.get("alternative_cost_card_id")
        if alternative_cost_card_id:
            from .rules.effects.continuous_effects import BallaberCostEffect
            if card.has_effect_type(BallaberCostEffect):
                found = self._find_alternative_cost_card(player, alternative_cost_card_id)
                if found is not None and found is not card:
                    card_to_break = found
        
        if card_to_break is not None:
            # Name before breaking: leaving play resets a transformed Copy's name
            broken_name = card_to_break.name
            was_in_play = card_to_break in player.in_play
            owner = self.game_state.get_card_owner(card_to_break)
            self._break_card(card_to_break, owner, was_in_play=was_in_play)
            self.game_state.log_event(
                f"{player.name} plays {card.name} by breaking {broken_name} (alternative cost)"
            )
        else:
            # Calculate and pay normal cost
            target_id = kwargs.get("target_id")
            target_ids = kwargs.get("target_ids")
            cost = self.calculate_card_cost(card, player, target_id=target_id, target_ids=target_ids)
            if not player.spend_charge(cost):
                return False
            
            self.game_state.log_event(
                f"{player.name} plays {card.name} (cost: {cost} Charge)"
            )
        
        # Remove from hand
        player.hand.remove(card)
        
        # Handle based on card type
        if card.card_type == CardType.TOY:
            # Toys go to in play
            card.zone = Zone.IN_PLAY
            card.controller = player.player_id  # Set controller when entering play
            player.in_play.append(card)
            
            # Trigger "when played" effects
            self._trigger_when_played_effects(card, player, **kwargs)
            
        elif card.card_type == CardType.ACTION:
            # Resolve the Action card's effect
            self._resolve_action_card(card, player, **kwargs)
            
            # Special handling for Copy - it transforms and stays in play
            if hasattr(card, '_is_transformed') and card._is_transformed:
                # Copy transformed into another card - stays IN_PLAY
                card.zone = Zone.IN_PLAY
                card.controller = player.player_id
                player.in_play.append(card)
            else:
                # Normal Actions go to break zone
                card.zone = Zone.BREAK
                player.break_zone.append(card)
        
        # Check state-based actions
        self.check_state_based_actions()
        
        # Trigger "when other card played" effects (e.g., Hind Leg Kicker)
        self._trigger_when_other_card_played_effects(card, player)
        
        return True
    
    def _trigger_when_played_effects(self, card: Card, player: Player, **kwargs: Any) -> None:
        """
        Resolve a Toy's "When played" effects, once it has entered play.

        Two forms:
        - PlayEffects: the same effect codes Actions use (fix:1, gain_charge:4,
          break_target:1:opponent, ...). On a Toy they resolve as its when-played
          effect; any targeting is optional (see PlayEffect.get_min_targets).
        - WHEN_PLAYED TriggeredEffects (Monster).

        Only playing the card from hand triggers these: a Copy that becomes a copy
        of a Toy, or a Toy taken with Twist, was not itself played.
        """
        kwargs = self._with_resolved_targets(kwargs)
        effects = EffectRegistry.get_effects(card)
        for effect in effects:
            if isinstance(effect, PlayEffect):
                effect.apply(self.game_state, player=player, game_engine=self, **kwargs)
            elif isinstance(effect, TriggeredEffect):
                if effect.trigger == TriggerTiming.WHEN_PLAYED:
                    if effect.should_trigger(self.game_state, played_card=card):
                        # Pass game_engine so breaks go through _break_card (when-broken
                        # triggers, stolen cards returning to their owner).
                        effect.apply(self.game_state, player=player, game_engine=self, **kwargs)
    
    def _trigger_when_other_card_played_effects(self, played_card: Card, player: Player) -> None:
        """
        Trigger WHEN_OTHER_CARD_PLAYED effects for all cards in play.
        
        This is called after a card is successfully played to trigger effects
        like Hind Leg Kicker's "When you play a card (not this one), gain 1 Charge."
        
        Args:
            played_card: The card that was just played
            player: The player who played the card
        """
        from .rules.effects.base_effect import TriggeredEffect
        
        # Check all cards in play (from both players, effects check their own conditions)
        for p in self.game_state.players.values():
            for card in list(p.in_play):  # Copy to avoid modification during iteration
                # Skip the played card itself (effects handle this too, but optimization)
                if card == played_card:
                    continue
                    
                effects = EffectRegistry.get_effects(card)
                for effect in effects:
                    if isinstance(effect, TriggeredEffect):
                        if effect.trigger == TriggerTiming.WHEN_OTHER_CARD_PLAYED:
                            if effect.should_trigger(
                                self.game_state, 
                                played_card=played_card, 
                                player=player
                            ):
                                effect.apply(
                                    self.game_state, 
                                    played_card=played_card, 
                                    player=player, 
                                    game_engine=self
                                )
                                # Log the trigger
                                self.game_state.log_event(
                                    f"{card.name} triggered: gained Charge from card being played"
                                )

    def _with_resolved_targets(self, kwargs: Dict[str, Any]) -> Dict[str, Any]:
        """Return kwargs with ``target_ids`` resolved to ``targets`` Card objects (if not already)."""
        if "target_ids" in kwargs and "targets" not in kwargs:
            targets = []
            for card_id in kwargs.get("target_ids") or []:
                target = self.game_state.find_card_by_id(card_id)
                if target:
                    targets.append(target)
            kwargs = {**kwargs, "targets": targets}
        return kwargs

    def _resolve_action_card(self, card: Card, player: Player, **kwargs: Any) -> None:
        """Resolve an Action card's effect."""
        kwargs = self._with_resolved_targets(kwargs)

        # Get and apply effects for all action cards (including Copy)
        effects = EffectRegistry.get_effects(card)
        for effect in effects:
            if isinstance(effect, PlayEffect):
                # Pass game_engine reference so effects can trigger other effects properly
                effect.apply(self.game_state, player=player, game_engine=self, **kwargs)
        
        self.game_state.log_event(f"{card.name} effect resolved")
    
    # ========================================================================
    # STAT CALCULATION (with continuous effects)
    # ========================================================================
    
    def get_card_stat(self, card: Card, stat_name: str) -> int:
        """
        Get a card's current stat value after applying all continuous effects.
        
        Args:
            card: Card to get stat for
            stat_name: Name of stat ("speed", "strength", "stamina")
            
        Returns:
            Modified stat value
        """
        # Get base value
        base_value = getattr(card, stat_name, 0)
        modified_value = base_value
        
        # Apply all continuous effects from cards in play
        for card_in_play in self.game_state.get_all_cards_in_play():
            effects = EffectRegistry.get_effects(card_in_play)
            for effect in effects:
                if isinstance(effect, ContinuousEffect):
                    modified_value = effect.modify_stat(
                        card, stat_name, modified_value, self.game_state
                    )
        
        # Apply turn-scoped modifications (e.g., VeryVeryAppleJuice)
        turn_mod = card.get_turn_modification(stat_name, self.game_state.turn_number)
        modified_value += turn_mod
        
        return modified_value
    
    def get_effective_stamina(self, card: Card) -> int:
        """
        Get a card's effective stamina considering current_stamina and continuous effects.
        
        This is the correct way to check stamina - it combines:
        1. current_stamina (base stamina minus damage taken)
        2. stamina modifications from continuous effects (like Demideca's +1)
        3. turn-scoped modifications (like VeryVeryAppleJuice)
        
        Args:
            card: Card to get effective stamina for
            
        Returns:
            Effective stamina value (can be negative if heavily damaged)
        """
        if card.current_stamina is None:
            return 0
        
        # Start with current stamina (base minus damage)
        effective = card.current_stamina
        
        # Add continuous effect modifications
        for card_in_play in self.game_state.get_all_cards_in_play():
            effects = EffectRegistry.get_effects(card_in_play)
            for effect in effects:
                if isinstance(effect, ContinuousEffect):
                    # Get modification amount by asking effect to modify from 0
                    # This gives us just the bonus/penalty
                    modification = effect.modify_stat(card, "stamina", 0, self.game_state)
                    effective += modification
        
        # Add turn-scoped modifications (e.g., VeryVeryAppleJuice)
        turn_mod = card.get_turn_modification("stamina", self.game_state.turn_number)
        effective += turn_mod
        
        return effective
    
    def is_card_defeated(self, card: Card) -> bool:
        """
        Check if a card is defeated (effective stamina <= 0).
        
        This correctly accounts for continuous effects like Demideca's +1 stamina.
        
        Args:
            card: Card to check
            
        Returns:
            True if card's effective stamina is 0 or less
        """
        return self.get_effective_stamina(card) <= 0
    
    def predict_tussle_winner(
        self, 
        attacker: Card, 
        defender: Card
    ) -> str:
        """
        Predict the winner of a tussle without executing it.
        
        Used by AI to filter out guaranteed-loss tussles.
        Uses the same logic as _execute_tussle to ensure consistency.
        
        Args:
            attacker: The attacking card
            defender: The defending card
            
        Returns:
            "attacker" if attacker wins, "defender" if defender wins, "tie" if both lose
        """
        # Check Knight auto-win
        attacker_effects = EffectRegistry.get_effects(attacker)
        for effect in attacker_effects:
            if hasattr(effect, 'wins_tussle'):
                if effect.wins_tussle(self.game_state, defender):
                    # Check if defender is protected (e.g., Beary vs Knight)
                    if not self.game_state.is_protected_from_effect(defender, effect):
                        return "attacker"
        
        # Get effective stats (with continuous effects applied)
        attacker_speed = self.get_card_stat(attacker, "speed") + 1  # Turn bonus
        defender_speed = self.get_card_stat(defender, "speed")
        attacker_strength = self.get_card_stat(attacker, "strength")
        defender_strength = self.get_card_stat(defender, "strength")
        attacker_stamina = self.get_effective_stamina(attacker)
        defender_stamina = self.get_effective_stamina(defender)
        
        # Simulate tussle outcome
        if attacker_speed > defender_speed:
            # Attacker strikes first
            defender_stamina -= attacker_strength
            if defender_stamina <= 0:
                return "attacker"
            # Defender strikes back
            attacker_stamina -= defender_strength
            if attacker_stamina <= 0:
                return "defender"
            # Both survive
            return "tie"
        
        elif defender_speed > attacker_speed:
            # Defender strikes first
            attacker_stamina -= defender_strength
            if attacker_stamina <= 0:
                return "defender"
            # Attacker strikes back
            defender_stamina -= attacker_strength
            if defender_stamina <= 0:
                return "attacker"
            # Both survive
            return "tie"
        
        else:
            # Simultaneous strikes
            attacker_stamina -= defender_strength
            defender_stamina -= attacker_strength
            
            attacker_defeated = attacker_stamina <= 0
            defender_defeated = defender_stamina <= 0
            
            if attacker_defeated and defender_defeated:
                return "tie"
            elif defender_defeated:
                return "attacker"
            elif attacker_defeated:
                return "defender"
            else:
                return "tie"  # Neither defeated
    
    # ========================================================================
    # TUSSLE SYSTEM
    # ========================================================================
    
    def can_tussle(self, attacker: Card, defender: Optional[Card], player: Player,
                   free: bool = False) -> Tuple[bool, str]:
        """
        Check if a tussle can be initiated.
        
        Args:
            attacker: Attacking card
            defender: Defending card (None for direct attack)
            player: Player initiating tussle
            free: The tussle costs no Charge (Channel), so skip the Charge check
            
        Returns:
            Tuple of (can_tussle, reason)
        """
        # Must be player's turn
        if player != self.game_state.get_active_player():
            return False, "Not your turn"
        
        # Must be in Main phase
        if self.game_state.phase != Phase.MAIN:
            return False, "Can only tussle during Main phase"
        
        # Attacker must be in play and controlled by player
        if attacker not in player.in_play:
            return False, "Attacker not in play"
        
        # Check if attacker can tussle (e.g., Archer can't, Raggy can't on Turn 1)
        effects = EffectRegistry.get_effects(attacker)
        for effect in effects:
            if hasattr(effect, 'can_tussle'):
                if not effect.can_tussle(self.game_state):
                    return False, f"{attacker.name} cannot tussle"
        
        # Calculate tussle cost
        cost = 0 if free else self.calculate_tussle_cost(attacker, player)
        if not player.has_charge(cost):
            return False, f"Not enough Charge for tussle (need {cost}, have {player.charge})"
        
        # If direct attack
        if defender is None:
            opponent = self.game_state.get_opponent(player.player_id)
            
            # Check if attacker has direct attack ability (can bypass opponent's cards in play)
            from game_engine.rules.effects.continuous_effects import DirectAttackEffect
            has_direct_attack = attacker.has_effect_type(DirectAttackEffect)
            
            # Opponent must have no cards in play (unless attacker has DirectAttackEffect)
            if opponent.has_cards_in_play() and not has_direct_attack:
                return False, "Opponent has cards in play - must target one"
            
            # Opponent must have cards in hand
            if len(opponent.hand) == 0:
                return False, "Opponent has no cards in hand"
            
            # Max 2 direct attacks per turn
            if player.direct_attacks_this_turn >= 2:
                return False, "Already made 2 direct attacks this turn"
        else:
            # Defender must be opponent's card in play
            opponent = self.game_state.get_opponent(player.player_id)
            if defender not in opponent.in_play:
                return False, "Defender not in opponent's play area"
        
        return True, ""
    
    def get_tussle_options(self, player: Player, free: bool = False) -> Dict[str, List[str]]:
        """
        Every tussle ``player`` could start right now, keyed by attacker ID.

        Each value lists the attacker's legal targets: defender card IDs, plus
        ``"direct_attack"`` when it may attack the opponent's hand. Attackers with
        no legal target are omitted. ``free`` ignores the Charge cost (Channel).
        """
        from .rules.effects.continuous_effects import DirectAttackEffect

        options: Dict[str, List[str]] = {}
        opponent = self.game_state.get_opponent(player.player_id)
        if opponent is None:
            return options

        for attacker in player.in_play:
            if attacker.card_type != CardType.TOY:
                continue
            targets: List[str] = []
            if not opponent.has_cards_in_play() or attacker.has_effect_type(DirectAttackEffect):
                if self.can_tussle(attacker, None, player, free=free)[0]:
                    targets.append("direct_attack")
            for defender in opponent.in_play:
                if self.can_tussle(attacker, defender, player, free=free)[0]:
                    targets.append(defender.id)
            if targets:
                options[attacker.id] = targets
        return options

    def calculate_tussle_cost(self, attacker: Card, player: Player) -> int:
        """
        Calculate the cost to initiate a tussle.
        
        Base cost is 2 Charge, modified by:
        - Wizard: Tussles cost 1 (SetTussleCostEffect - applies to all tussles)
        - Raggy: This card's tussles cost 0 (SetSelfTussleCostEffect - only this card)
        
        Args:
            attacker: Card initiating tussle
            player: Player controlling the attacker
            
        Returns:
            Final tussle cost
        """
        from .rules.effects.continuous_effects import SetTussleCostEffect, SetSelfTussleCostEffect
        
        base_cost = 2
        costs = [base_cost]
        
        # Apply cost modifications from all cards in play
        for card_in_play in player.in_play:
            effects = EffectRegistry.get_effects(card_in_play)
            for effect in effects:
                if isinstance(effect, CostModificationEffect):
                    # SetSelfTussleCostEffect only applies to the source card (e.g., Raggy)
                    if isinstance(effect, SetSelfTussleCostEffect):
                        if card_in_play == attacker:
                            modified_cost = effect.modify_tussle_cost(
                                base_cost, self.game_state, player
                            )
                            costs.append(modified_cost)
                    # SetTussleCostEffect applies to all tussles (e.g., Wizard)
                    elif isinstance(effect, SetTussleCostEffect):
                        modified_cost = effect.modify_tussle_cost(
                            base_cost, self.game_state, player
                        )
                        costs.append(modified_cost)
        
        # Use lowest cost (per rules: modifiers don't stack beyond lowest)
        return min(costs)
    
    def initiate_tussle(self, attacker: Card, defender: Optional[Card], 
                       player: Player, free: bool = False) -> tuple[bool, Optional[str]]:
        """
        Initiate a tussle.
        
        Args:
            attacker: Attacking card
            defender: Defending card (None for direct attack)
            player: Player initiating tussle
            free: Start the tussle without paying its Charge cost (Channel)
            
        Returns:
            Tuple of (success, broken_from_hand_name)
            - success: True if tussle completed successfully
            - broken_from_hand_name: Name of card broken from hand (direct attack only)
        """
        # Validate
        can_tussle, reason = self.can_tussle(attacker, defender, player, free=free)
        if not can_tussle:
            self.game_state.log_event(f"Cannot tussle: {reason}")
            return (False, None)
        
        # Calculate and pay cost
        cost = 0 if free else self.calculate_tussle_cost(attacker, player)
        if not player.spend_charge(cost):
            return (False, None)
        
        # Check for Beary interrupt
        opponent = self.game_state.get_opponent(player.player_id)
        cancelled = self._check_beary_cancel(opponent)
        
        if cancelled:
            self.game_state.log_event("Tussle cancelled by Beary!")
            # Cost is NOT refunded
            return (False, None)
        
        # Execute tussle
        broken_from_hand = None
        if defender is None:
            broken_from_hand = self._execute_direct_attack(attacker, player, opponent)
        else:
            self._execute_tussle(attacker, defender, player, opponent)
        
        # Check state-based actions
        self.check_state_based_actions()
        
        return (True, broken_from_hand)
    
    def _check_beary_cancel(self, opponent: Player) -> bool:
        """
        Check if opponent can play Beary to cancel the tussle.
        
        In a real implementation, this would prompt the opponent.
        For now, we'll return False (no cancel).
        
        Args:
            opponent: Opponent who might have Beary
            
        Returns:
            True if tussle was cancelled
        """
        # This would require user interaction
        # For automated testing, return False
        # TODO: Implement player choice mechanism
        return False
    
    def _execute_direct_attack(self, attacker: Card, player: Player, 
                               opponent: Player) -> Optional[str]:
        """
        Execute a direct attack (break random card from opponent's hand).
        
        Args:
            attacker: Attacking card
            player: Attacking player
            opponent: Defending player
            
        Returns:
            Name of the card broken from hand, or None if no card was broken
        """
        player.direct_attacks_this_turn += 1
        
        # Break random card from opponent's hand
        if opponent.hand:
            target = random.choice(opponent.hand)
            # FIX (Issue #107): Break to owner's zone, not controller's zone
            target_owner = self.game_state.players[target.owner]
            target_owner.break_card(target)
            
            self.game_state.log_event(
                f"{player.name}'s {attacker.name} direct attack! "
                f"Broke {target.name} from {opponent.name}'s hand "
                f"(direct attack {player.direct_attacks_this_turn}/2)"
            )
            
            # Cards broken from hand do NOT trigger "when broken" effects
            return target.name
        
        return None
    
    def _execute_tussle(self, attacker: Card, defender: Card, 
                       attacker_player: Player, defender_player: Player) -> None:
        """
        Execute a tussle between two cards.
        
        Args:
            attacker: Attacking card
            defender: Defending card
            attacker_player: Player controlling attacker
            defender_player: Player controlling defender
        """
        self.game_state.log_event(
            f"{attacker_player.name}'s {attacker.name} tussles "
            f"{defender_player.name}'s {defender.name}"
        )
        
        # Check for Knight auto-win
        attacker_effects = EffectRegistry.get_effects(attacker)
        for effect in attacker_effects:
            if hasattr(effect, 'wins_tussle'):
                if effect.wins_tussle(self.game_state, defender):
                    # FIX (Issue #131): Check if defender is protected from this effect
                    # Beary's opponent_immunity blocks Knight's auto-win
                    if self.game_state.is_protected_from_effect(defender, effect):
                        self.game_state.log_event(
                            f"{defender.name} is protected from {attacker.name}'s auto-win!"
                        )
                        # Fall through to normal tussle
                        break
                    
                    self.game_state.log_event(
                        f"{attacker.name} auto-wins! {defender.name} is broken."
                    )
                    # Break to owner's zone (not controller's)
                    defender_owner = self.game_state.players[defender.owner]
                    self._break_card(defender, defender_owner, was_in_play=True)
                    return
        
        # Calculate speeds (with turn bonus for attacker)
        attacker_speed = self.get_card_stat(attacker, "speed") + 1  # Turn bonus
        defender_speed = self.get_card_stat(defender, "speed")
        
        # Calculate strengths
        attacker_strength = self.get_card_stat(attacker, "strength")
        defender_strength = self.get_card_stat(defender, "strength")
        
        self.game_state.log_event(
            f"Speed: {attacker.name} {attacker_speed} vs {defender.name} {defender_speed}"
        )
        self.game_state.log_event(
            f"Strength: {attacker.name} {attacker_strength} vs {defender.name} {defender_strength}"
        )
        
        # Determine strike order
        if attacker_speed > defender_speed:
            # Attacker strikes first
            defender.current_stamina -= attacker_strength
            self.game_state.log_event(
                f"{attacker.name} strikes first! {defender.name} takes {attacker_strength} damage "
                f"({defender.current_stamina}/{defender.stamina} stamina)"
            )
            
            if defender.current_stamina <= 0:
                self.game_state.log_event(f"{defender.name} is broken!")
                # Break to owner's zone (not controller's)
                defender_owner = self.game_state.players[defender.owner]
                self._break_card(defender, defender_owner, was_in_play=True)
            else:
                # Defender strikes back
                attacker.current_stamina -= defender_strength
                self.game_state.log_event(
                    f"{defender.name} strikes back! {attacker.name} takes {defender_strength} damage "
                    f"({attacker.current_stamina}/{attacker.stamina} stamina)"
                )
                
                if attacker.current_stamina <= 0:
                    self.game_state.log_event(f"{attacker.name} is broken!")
                    # Break to owner's zone (not controller's)
                    attacker_owner = self.game_state.players[attacker.owner]
                    self._break_card(attacker, attacker_owner, was_in_play=True)
        
        elif defender_speed > attacker_speed:
            # Defender strikes first
            attacker.current_stamina -= defender_strength
            self.game_state.log_event(
                f"{defender.name} strikes first! {attacker.name} takes {defender_strength} damage "
                f"({attacker.current_stamina}/{attacker.stamina} stamina)"
            )
            
            if attacker.current_stamina <= 0:
                self.game_state.log_event(f"{attacker.name} is broken!")
                # Break to owner's zone (not controller's)
                attacker_owner = self.game_state.players[attacker.owner]
                self._break_card(attacker, attacker_owner, was_in_play=True)
            else:
                # Attacker strikes back
                defender.current_stamina -= attacker_strength
                self.game_state.log_event(
                    f"{attacker.name} strikes back! {defender.name} takes {attacker_strength} damage "
                    f"({defender.current_stamina}/{defender.stamina} stamina)"
                )
                
                if defender.current_stamina <= 0:
                    self.game_state.log_event(f"{defender.name} is broken!")
                    # Break to owner's zone (not controller's)
                    defender_owner = self.game_state.players[defender.owner]
                    self._break_card(defender, defender_owner, was_in_play=True)
        
        else:
            # Tied speed - simultaneous strikes
            attacker.current_stamina -= defender_strength
            defender.current_stamina -= attacker_strength
            
            self.game_state.log_event(
                f"Simultaneous strikes! {attacker.name}: {attacker.current_stamina}/{attacker.stamina}, "
                f"{defender.name}: {defender.current_stamina}/{defender.stamina}"
            )
            
            if attacker.current_stamina <= 0:
                self.game_state.log_event(f"{attacker.name} is broken!")
                # Break to owner's zone (not controller's)
                attacker_owner = self.game_state.players[attacker.owner]
                self._break_card(attacker, attacker_owner, was_in_play=True)
            
            if defender.current_stamina <= 0:
                self.game_state.log_event(f"{defender.name} is broken!")
                # Break to owner's zone (not controller's)
                defender_owner = self.game_state.players[defender.owner]
                self._break_card(defender, defender_owner, was_in_play=True)
    
    def _break_card(self, card: Card, owner: Player, was_in_play: bool) -> None:
        """
        Break a card and trigger "when broken" effects.
        
        For stolen cards (controller != owner), removes from controller's zone
        and adds to owner's break zone.
        
        Args:
            card: Card to break
            owner: Player who OWNS the card (card goes to their break zone)
            was_in_play: Whether card was in play (vs broken from hand)
        """
        # Look up "when broken" effects while the card is still what it was in
        # play: leaving play resets a transformed Copy/Clone, which would drop
        # the copied card's trigger (e.g. a Copy of Umbruh).
        effects = EffectRegistry.get_effects(card) if was_in_play else []

        # For stolen cards, we need to remove from controller's zone, not owner's
        controller = self.game_state.players.get(card.controller)
        
        if controller and controller != owner:
            # Card is stolen - remove from controller's in_play
            if card in controller.in_play:
                controller.in_play.remove(card)
            # Add to owner's break zone, resetting it like Player.move_card does
            card.reset_modifications()
            card.zone = Zone.BREAK
            card.controller = owner.player_id  # Reset controller back to owner
            owner.break_zone.append(card)
        else:
            # Normal case - card is controlled by owner
            owner.break_card(card)
        
        # Trigger "when broken" effects (only if was in play)
        if was_in_play:
            for effect in effects:
                if isinstance(effect, TriggeredEffect):
                    if effect.trigger == TriggerTiming.WHEN_BROKEN:
                        if effect.should_trigger(
                            self.game_state, 
                            broken_card=card,
                            was_in_play=was_in_play
                        ):
                            effect.apply(self.game_state, broken_card=card, game_engine=self)
    
    # ========================================================================
    # STATE-BASED ACTIONS
    # ========================================================================
    
    def check_state_based_actions(self) -> None:
        """
        Check and apply state-based actions.
        
        State-based actions:
        - Break any Toy with stamina <= 0
        - Check for victory condition
        """
        # Check for cards with 0 or less stamina
        for player in self.game_state.players.values():
            cards_to_break = []
            for card in player.in_play:
                if hasattr(card, 'current_stamina'):
                    if card.current_stamina <= 0:
                        cards_to_break.append(card)
            
            for card in cards_to_break:
                # Break to owner's zone (not controller's)
                owner = self.game_state.players[card.owner]
                self._break_card(card, owner, was_in_play=True)
        
        # Check victory
        self.game_state.check_victory()
    
    # ========================================================================
    # HELPER METHODS
    # ========================================================================
    
    def get_card_controller(self, card: Card) -> Optional[Player]:
        """
        Get the player who controls a card.
        
        Args:
            card: Card to check
            
        Returns:
            Player controlling the card, or None
        """
        for player in self.game_state.players.values():
            if card in player.in_play:
                return player
        return None
    
    def get_card_owner(self, card: Card) -> Optional[Player]:
        """
        Get the player who owns a card (original deck).
        
        Args:
            card: Card to check
            
        Returns:
            Player who owns the card
        """
        for player in self.game_state.players.values():
            if card in player.hand or card in player.in_play or card in player.break_zone:
                return player
        return None
