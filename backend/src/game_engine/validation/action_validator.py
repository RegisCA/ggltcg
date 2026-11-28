"""
Action validation for GGLTCG.

This module provides the ActionValidator class which serves as the single
source of truth for determining what actions are valid in any game state.

This eliminates the code duplication that previously existed between:
- GET /valid-actions endpoint
- POST /ai-turn endpoint
- Manual action validation in routes

Key responsibilities:
1. Determine which cards can be played
2. Find valid targets for card effects
3. Check alternative cost availability
4. Validate tussle actions
5. Build ValidAction objects with all necessary metadata
"""

import logging
from typing import Dict, List, Optional, Tuple

from game_engine.models.card import CardType
from game_engine.models.game_state import GameState
from game_engine.models.player import Player
from game_engine.rules.effects import EffectRegistry
from game_engine.rules.effects.base_effect import PlayEffect, ActivatedEffect
from game_engine.rules.effects.action_effects import ChannelEffect
from api.schemas import ValidAction

logger = logging.getLogger(__name__)


class ActionValidator:
    """
    Validates game actions and provides lists of valid actions.
    
    This class consolidates all action validation logic that was previously
    duplicated across multiple endpoints. It serves as the single source of
    truth for what actions are valid.
    
    Usage:
        validator = ActionValidator(game_engine)
        valid_actions = validator.get_valid_actions(player_id)
        
        # For AI with defensive filtering
        valid_actions = validator.get_valid_actions(player_id, filter_for_ai=True)
    """
    
    def __init__(self, game_engine):
        """
        Initialize the validator.
        
        Args:
            game_engine: The GameEngine instance to validate against
        """
        self.engine = game_engine
        self.game_state = game_engine.game_state
    
    def get_valid_actions(
        self,
        player_id: str,
        filter_for_ai: bool = False
    ) -> List[ValidAction]:
        """
        Get all valid actions for a player.
        
        Args:
            player_id: The player to get actions for
            filter_for_ai: If True, filter out actions that are strategically
                          bad (e.g., guaranteed-loss tussles). Used for AI.
        
        Returns:
            List of ValidAction objects representing all actions the player
            can currently take
        """
        player = self.game_state.players.get(player_id)
        if player is None:
            return []
        
        valid_actions = []
        
        # Only generate actions if it's the player's turn
        if self.game_state.active_player_id != player_id:
            return []
        
        # Can always end turn
        valid_actions.append(
            ValidAction(
                action_type="end_turn",
                description="End your turn"
            )
        )
        
        # Get valid card plays
        valid_actions.extend(self._get_valid_card_plays(player, filter_for_ai))
        
        # Get valid tussles
        valid_actions.extend(self._get_valid_tussles(player, filter_for_ai))
        
        # Get valid activated abilities
        valid_actions.extend(self._get_valid_activated_abilities(player))
        
        # Sort actions to prioritize certain types
        if filter_for_ai:
            # For AI: prioritize tussles, then by cost (lowest first)
            valid_actions.sort(
                key=lambda a: (
                    a.action_type != "tussle",
                    a.cost_charge if a.cost_charge is not None else 999
                )
            )
        
        return valid_actions
    
    def _get_valid_card_plays(self, player: Player, filter_for_ai: bool = False) -> List[ValidAction]:
        """
        Get all valid card play actions for a player.
        
        Args:
            player: The player to check
            filter_for_ai: If True, drop guaranteed-loss free tussles (Channel),
                          as _get_valid_tussles does for paid ones
        
        Returns:
            List of ValidAction objects for playing cards
        """
        valid_actions = []
        
        for card in player.hand:
            can_play, reason = self.engine.can_play_card(card, player)
            cost = self.engine.calculate_card_cost(card, player)
            
            # Check for alternative cost
            from ..rules.effects.continuous_effects import BallaberCostEffect
            alternative_cost_available = False
            alternative_cost_options = None
            
            if card.has_effect_type(BallaberCostEffect):
                # Can break any other card in hand or in play (not itself)
                alt_cards = [
                    c for c in (player.in_play + (player.hand or []))
                    if c is not card
                ]
                if alt_cards:
                    alternative_cost_available = True
                    alternative_cost_options = [c.id for c in alt_cards]
            
            # Allow card if it can be played normally OR if alternate cost is available
            if not can_play and not alternative_cost_available:
                continue
            
            # Check if card's effect requires targets
            target_info = self._get_target_info(card, player)
            
            # Build description
            desc = f"Play {card.name} (Cost: {cost} Charge"
            if alternative_cost_available:
                desc += " or break a card"
            
            # Channel: pick one of your cards, then what it tussles (for free)
            channel = next(
                (e for e in EffectRegistry.get_effects(card) if isinstance(e, ChannelEffect)),
                None,
            )
            if channel is not None:
                tussle_options = channel.get_tussle_options(
                    self.game_state, player, game_engine=self.engine
                )
                if filter_for_ai:
                    tussle_options = self._drop_losing_tussles(tussle_options)
                if tussle_options:
                    valid_actions.append(
                        ValidAction(
                            action_type="play_card",
                            card_id=card.id,
                            card_name=card.name,
                            cost_charge=cost,
                            target_options=list(tussle_options.keys()),
                            max_targets=2,
                            min_targets=0,
                            tussle_options=tussle_options,
                            alternative_cost_available=alternative_cost_available,
                            alternative_cost_options=alternative_cost_options,
                            description=desc + ", choose a card to tussle for free)",
                        )
                    )
                continue

            # Special handling for cards with variable cost based on target
            # (Copy, Glue, Stomp - cost is the effective cost of the chosen target)
            if self.engine._get_variable_cost_effect(card) and target_info["target_options"]:
                # Filter targets to only include ones the player can afford
                # Use effective cost (considering Dream's cost reduction, etc.)
                affordable_targets = []
                for target_id in target_info["target_options"]:
                    target_card = self.game_state.find_card_by_id(target_id)
                    if target_card:
                        # Get target card's effective cost (e.g., Dream's reduced cost)
                        target_player = self.game_state.players.get(target_card.controller, player)
                        effective_cost = self.engine._calculate_effective_cost_of_card(
                            target_card, target_player
                        )
                        if effective_cost <= player.charge:
                            affordable_targets.append(target_id)

                # Only show the action if there are affordable targets
                if affordable_targets:
                    valid_actions.append(
                        ValidAction(
                            action_type="play_card",
                            card_id=card.id,
                            card_name=card.name,
                            cost_charge=cost,
                            target_options=affordable_targets,
                            max_targets=target_info["max_targets"],
                            min_targets=target_info["min_targets"],
                            description=f"Play {card.name} (select target - cost varies)"
                        )
                    )
            elif target_info["requires_targets"] and target_info["target_options"]:
                # Card requires target selection and targets are available
                target_desc = (
                    f"select up to {target_info['max_targets']} targets"
                    if target_info['max_targets'] > 1
                    else "select target"
                )
                desc += f", {target_desc}"
                valid_actions.append(
                    ValidAction(
                        action_type="play_card",
                        card_id=card.id,
                        card_name=card.name,
                        cost_charge=cost,
                        target_options=target_info["target_options"],
                        max_targets=target_info["max_targets"],
                        min_targets=target_info["min_targets"],
                        alternative_cost_available=alternative_cost_available,
                        alternative_cost_options=alternative_cost_options,
                        description=desc + ")"
                    )
                )
            elif target_info["requires_targets"] and not target_info["target_options"]:
                # Card requires targets but none available
                # For action cards (no stats), don't show if no targets - the card does nothing
                # For toys, they can still be played for their stats even without effect targets
                if target_info["min_targets"] == 0 and card.is_toy():
                    # Toy card can still be played without targets (has stats)
                    desc += ", no targets available)"
                    valid_actions.append(
                        ValidAction(
                            action_type="play_card",
                            card_id=card.id,
                            card_name=card.name,
                            cost_charge=cost,
                            alternative_cost_available=alternative_cost_available,
                            alternative_cost_options=alternative_cost_options,
                            description=desc
                        )
                    )
                # Otherwise skip - can't play action card without targets, it does nothing
            else:
                # No targets required
                desc += ")"
                valid_actions.append(
                    ValidAction(
                        action_type="play_card",
                        card_id=card.id,
                        card_name=card.name,
                        cost_charge=cost,
                        alternative_cost_available=alternative_cost_available,
                        alternative_cost_options=alternative_cost_options,
                        description=desc
                    )
                )
        
        return valid_actions
    
    def _get_target_info(self, card, player: Player) -> dict:
        """
        Get target information for a card's effect.
        
        Args:
            card: The card to check
            player: The player who owns the card
        
        Returns:
            Dictionary with keys:
            - requires_targets: bool
            - target_options: List[str] or None (card IDs)
            - max_targets: int
            - min_targets: int
        """
        target_options = None
        requires_targets = False
        max_targets = 1
        min_targets = 1
        
        # Get all effects for this card
        effects = EffectRegistry.get_effects(card)
        logger.debug(f"Card {card.name}: Found {len(effects)} effects")
        
        for effect in effects:
            logger.debug(f"  Effect: {type(effect).__name__}, is PlayEffect: {isinstance(effect, PlayEffect)}")
            if isinstance(effect, PlayEffect):
                logger.debug(f"  requires_targets: {effect.requires_targets()}")
                
            if isinstance(effect, PlayEffect) and effect.requires_targets():
                max_targets = effect.get_max_targets()
                min_targets = effect.get_min_targets()
                valid_targets = effect.get_valid_targets(self.game_state, player)
                
                logger.debug(
                    f"Card {card.name}: requires_targets={effect.requires_targets()}, "
                    f"valid_targets={[t.name for t in valid_targets] if valid_targets else 'None'}"
                )
                
                if valid_targets:
                    target_options = [t.id for t in valid_targets]
                    logger.debug(f"Card {card.name}: target_options set to {len(target_options)} IDs")
                
                # Card requires targets (effect.requires_targets() returned True)
                requires_targets = True
                break
        
        return {
            "requires_targets": requires_targets,
            "target_options": target_options,
            "max_targets": max_targets,
            "min_targets": min_targets
        }
    
    def _drop_losing_tussles(self, tussle_options: Dict[str, List[str]]) -> Dict[str, List[str]]:
        """Remove tussles predicted to break the attacker; drop attackers left with none."""
        kept: Dict[str, List[str]] = {}
        for attacker_id, targets in tussle_options.items():
            attacker = self.game_state.find_card_by_id(attacker_id)
            winning = [
                t for t in targets
                if t == "direct_attack"
                or attacker is None
                or (defender := self.game_state.find_card_by_id(t)) is None
                or self.engine.predict_tussle_winner(attacker, defender) != "defender"
            ]
            if winning:
                kept[attacker_id] = winning
        return kept

    def _get_valid_tussles(
        self,
        player: Player,
        filter_for_ai: bool = False
    ) -> List[ValidAction]:
        """
        Get all valid tussle actions for a player.
        
        Args:
            player: The player to check
            filter_for_ai: If True, filter out guaranteed-loss tussles
        
        Returns:
            List of ValidAction objects for tussles
        """
        valid_actions = []
        opponent = self.game_state.get_opponent(player.player_id)
        
        for card in player.in_play:
            if card.card_type != CardType.TOY:
                continue
            
            # Check if card has direct attack ability (can attack hand even with opponent cards in play)
            from ..rules.effects.continuous_effects import DirectAttackEffect
            has_direct_attack = card.has_effect_type(DirectAttackEffect)
            
            # Check direct attack (normally only when opponent has no cards in play,
            # but cards with DirectAttackEffect can always do this)
            if not opponent.has_cards_in_play() or has_direct_attack:
                can_attack, _ = self.engine.can_tussle(card, None, player)
                if can_attack:
                    cost = self.engine.calculate_tussle_cost(card, player)
                    valid_actions.append(
                        ValidAction(
                            action_type="tussle",
                            card_id=card.id,
                            card_name=card.name,
                            cost_charge=cost,
                            target_options=["direct_attack"],
                            description=f"{card.name} direct attack (Cost: {cost} Charge)"
                        )
                    )
            
            # Check each potential defender
            if opponent:
                for defender in opponent.in_play:
                    can_tussle, _ = self.engine.can_tussle(card, defender, player)
                    if not can_tussle:
                        continue
                    
                    # For AI, filter out guaranteed losses
                    if filter_for_ai:
                        predicted = self.engine.predict_tussle_winner(card, defender)
                        
                        logger.debug(
                            f"Tussle prediction: {card.name} vs {defender.name} = {predicted} "
                            f"(attacker {card.speed}/{card.strength}/{card.stamina} vs "
                            f"defender {defender.speed}/{defender.strength}/{defender.stamina})"
                        )
                        
                        if predicted == "defender":
                            logger.debug(f"  → Skipping losing tussle for AI")
                            continue
                    
                    cost = self.engine.calculate_tussle_cost(card, player)
                    valid_actions.append(
                        ValidAction(
                            action_type="tussle",
                            card_id=card.id,
                            card_name=card.name,
                            cost_charge=cost,
                            target_options=[defender.id],
                            description=f"{card.name} tussle {defender.name} (Cost: {cost} Charge)"
                        )
                    )
        
        return valid_actions

    def _get_valid_activated_abilities(self, player: Player) -> List[ValidAction]:
        """
        Get all valid activated ability actions for a player.
        
        Args:
            player: The player to check
        
        Returns:
            List of ValidAction objects for activated abilities
        """
        valid_actions = []
        
        # Check each card in play for activated abilities
        for card in player.in_play:
            effects = EffectRegistry.get_effects(card)
            
            for effect in effects:
                if not isinstance(effect, ActivatedEffect):
                    continue
                
                # Check if the ability can be activated
                if not effect.can_apply(self.game_state):
                    continue
                
                # Get target information for the ability
                target_options = None
                max_targets = 1
                min_targets = 1
                
                if effect.requires_targets():
                    valid_targets = effect.get_valid_targets(self.game_state)
                    if valid_targets:
                        target_options = [t.id for t in valid_targets]
                        max_targets = getattr(effect, 'max_targets', 1)
                        min_targets = getattr(effect, 'min_targets', 1)
                    else:
                        # No valid targets available - skip this ability
                        continue
                
                # Standard activated ability (Archer can be used multiple times)
                cost_charge = effect.cost_charge
                
                valid_actions.append(
                    ValidAction(
                        action_type="activate_ability",
                        card_id=card.id,
                        card_name=card.name,
                        ability_name=type(effect).__name__,
                        cost_charge=cost_charge,
                        target_options=target_options,
                        max_targets=max_targets,
                        min_targets=min_targets,
                        description=f"{card.name}: Remove 1 stamina - {cost_charge} Charge"
                    )
                )
        
        return valid_actions
