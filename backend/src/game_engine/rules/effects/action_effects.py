"""
Action card effects and activated abilities.

Action cards resolve their effect when played, then move to Break Zone.
Activated abilities can be used by paying a cost during the Main Phase.
"""

from typing import TYPE_CHECKING, Any, List, Optional
from .base_effect import PlayEffect, ActivatedEffect, TriggeredEffect, TriggerTiming
from .effect_registry import EffectRegistry

if TYPE_CHECKING:
    from ...models.game_state import GameState
    from ...models.card import Card
    from ...models.player import Player


# ============================================================================
# GENERIC ACTION EFFECTS (Data-Driven)
# ============================================================================

class GainChargeEffect(PlayEffect):
    """
    Generic Charge gain effect for data-driven cards.

    Can optionally restrict when the effect can be played (e.g., not on first turn).

    Examples:
    - Rush: GainChargeEffect(source_card, amount=2, not_first_turn=True)
    """

    def __init__(self, source_card: "Card", amount: int, not_first_turn: bool = False):
        """
        Initialize Charge gain effect.

        Args:
            source_card: The card providing this effect
            amount: How much Charge to gain
            not_first_turn: If True, cannot be played on player's first turn
        """
        super().__init__(source_card)
        self.amount = amount
        self.not_first_turn = not_first_turn
    
    def can_apply(self, game_state: "GameState", **kwargs: Any) -> bool:
        """Check if effect can be applied (e.g., not on first turn restriction)."""
        if not self.not_first_turn:
            return True
        
        player: Optional["Player"] = kwargs.get("player")
        if not player:
            return False
        
        # Determine if this is the player's first turn
        player_id = None
        for pid, p in game_state.players.items():
            if p == player:
                player_id = pid
                break
        
        if not player_id:
            return False
        
        # First player's first turn is Turn 1
        # Second player's first turn is Turn 2
        is_first_player = (player_id == game_state.first_player_id)
        is_first_turn = (is_first_player and game_state.turn_number == 1) or \
                       (not is_first_player and game_state.turn_number == 2)
        
        return not is_first_turn
    
    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Grant Charge to the player who played this card."""
        player: Optional["Player"] = kwargs.get("player")
        if player:
            player.gain_charge(self.amount)


class TurnStatBoostEffect(PlayEffect):
    """
    VeryVeryAppleJuice: "This turn, your cards have 1 more of each stat."
    
    Turn-scoped stat boost effect - boosts stats only for the current turn.
    The boost is applied to all of the player's toys currently in play.
    
    Unlike continuous effects (Ka, Demideca), this:
    - Is applied once when the action is played
    - Only lasts until end of turn
    - Does NOT affect cards played later in the turn
    
    Examples:
    - VeryVeryAppleJuice: TurnStatBoostEffect(source_card, "all", 1)
    """
    
    def __init__(self, source_card: "Card", stat_name: str = "all", amount: int = 1):
        """
        Initialize turn-scoped stat boost effect.
        
        Args:
            source_card: The card providing this effect
            stat_name: Stat to boost ("speed", "strength", "stamina", or "all")
            amount: Amount to boost (default 1)
        """
        super().__init__(source_card)
        self.stat_name = stat_name
        self.amount = amount
    
    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Apply turn-scoped stat boost to all player's toys in play."""
        player: Optional["Player"] = kwargs.get("player")
        if not player:
            return
        
        current_turn = game_state.turn_number
        
        # Apply to all toys currently in play for this player
        for card in player.in_play:
            if card.is_toy():
                card.add_turn_modification(current_turn, self.stat_name, self.amount)


class FixEffect(PlayEffect):
    """
    Generic fix effect for data-driven cards.

    Returns N cards from player's Break Zone to their hand.
    Player chooses which cards to fix.
    Can optionally filter by card type (actions or toys only).

    Examples:
    - Wake: FixEffect(source_card, count=1)
    - Sun: FixEffect(source_card, count=2)
    - That was fun: FixEffect(source_card, count=1, card_type_filter="actions")
    """

    def __init__(self, source_card: "Card", count: int, card_type_filter: Optional[str] = None):
        """
        Initialize fix effect.

        Args:
            source_card: The card providing this effect
            count: How many cards to fix
            card_type_filter: Optional filter - "actions" or "toys" (None = all cards)
        """
        super().__init__(source_card)
        self.count = count
        self.card_type_filter = card_type_filter

    def requires_targets(self) -> bool:
        """Fix effect requires choosing cards to fix."""
        return True

    def get_max_targets(self) -> int:
        """Return the maximum number of cards that can be fixed."""
        return self.count

    def get_min_targets(self) -> int:
        """Fix requires at least 0 targets (optional if no broken cards)."""
        return 0

    def get_valid_targets(self, game_state: "GameState", player: Optional["Player"] = None) -> List["Card"]:
        """Get cards in player's Break Zone, optionally filtered by card type."""
        if player is None:
            player = game_state.get_active_player()
        if not player:
            return []

        cards = list(player.break_zone)

        # Apply card type filter if specified
        if self.card_type_filter == "actions":
            cards = [c for c in cards if c.is_action()]
        elif self.card_type_filter == "toys":
            cards = [c for c in cards if c.is_toy()]

        return cards

    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Return target cards from Break Zone to hand."""
        targets: Optional[List["Card"]] = kwargs.get("targets")
        player: Optional["Player"] = kwargs.get("player")

        if not targets or not player:
            return

        # Fix each target (up to count)
        for target in targets[:self.count]:
            if target in player.break_zone:
                game_state.fix_card(target, player)


class BreakAllEffect(PlayEffect):
    """
    Generic break all cards effect for data-driven cards.

    Breaks ALL toys in play from both players.
    All broken cards trigger their "when broken" abilities if they have them.

    Examples:
    - Clean: BreakAllEffect(source_card)
    """

    def __init__(self, source_card: "Card"):
        """
        Initialize break all effect.

        Args:
            source_card: The card providing this effect
        """
        super().__init__(source_card)

    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Break all cards currently in play (except protected ones)."""
        # Get game_engine reference to properly trigger effects
        game_engine = kwargs.get("game_engine")
        if not game_engine:
            # Fallback: just move cards without triggering effects
            # This shouldn't happen in normal play but allows for testing
            all_cards_in_play = game_state.get_all_cards_in_play()
            for card in all_cards_in_play:
                # FIX (Issue #70): Check if card is protected from this effect
                if not game_state.is_protected_from_effect(card, self):
                    game_state.break_card(card, was_in_play=True)
            return

        # Get all cards in play from both players
        all_cards_in_play = game_state.get_all_cards_in_play()

        # Break each card through game engine (triggers effects)
        for card in all_cards_in_play:
            # FIX (Issue #70): Check if card is protected from this effect
            if game_state.is_protected_from_effect(card, self):
                continue  # Skip protected cards

            owner = game_state.get_card_owner(card)
            if owner:
                game_engine._break_card(card, owner, was_in_play=True)


TARGET_SCOPES = ("any", "opponent")


class InPlayTargetEffect(PlayEffect):
    """
    Base for effects that pick up to ``count`` cards in play (break, bounce).

    scope "any": every card in play, both sides. scope "opponent": only cards the
    caster's opponent currently *controls* — so a card they took with Twist counts.
    Protected cards (Beary, Sock Sorcerer, Bubble Blocker) are never valid.
    """

    def __init__(self, source_card: "Card", count: int = 1, scope: str = "any"):
        """
        Args:
            source_card: The card providing this effect
            count: Maximum number of targets (default 1)
            scope: "any" (both sides) or "opponent" (cards the opponent controls)
        """
        super().__init__(source_card)
        self.count = count
        self.scope = scope

    def requires_targets(self) -> bool:
        return True

    def get_max_targets(self) -> int:
        return self.count

    def get_valid_targets(self, game_state: "GameState", player: Optional["Player"] = None) -> List["Card"]:
        """Cards in play within scope, except protected ones."""
        if self.scope == "opponent":
            caster = player or game_state.get_card_controller(self.source_card)
            opponent = game_state.get_opponent(caster.player_id) if caster else None
            cards = list(opponent.in_play) if opponent else []
        else:
            cards = game_state.get_all_cards_in_play()
        return [c for c in cards if not game_state.is_protected_from_effect(c, self)]

    def _resolvable_targets(self, game_state: "GameState", **kwargs: Any) -> List["Card"]:
        """The chosen targets that are still valid now.

        Re-runs get_valid_targets at resolution, so a target that became protected,
        changed control, or left play since it was chosen is skipped — even when the
        caller bypassed ActionExecutor's validation.
        """
        valid = self.get_valid_targets(game_state, kwargs.get("player"))
        return [t for t in (kwargs.get("targets") or [])[:self.count] if t in valid]


class BreakTargetEffect(InPlayTargetEffect):
    """
    Drop: "Break a card that is in play."
    Sock Serpent: "When played, you may break a card your opponent has in play."

    Breaks the chosen card(s); triggers "when broken" effects.
    """

    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Break target cards."""
        game_engine = kwargs.get("game_engine")

        for target in self._resolvable_targets(game_state, **kwargs):
            owner = game_state.get_card_owner(target)
            if owner:
                if game_engine:
                    game_engine._break_card(target, owner, was_in_play=True)
                else:
                    game_state.break_card(target, was_in_play=True)
                game_state.log_event(f"{target.name} is broken by {self.source_card.name}!")


class ReturnTargetToHandEffect(InPlayTargetEffect):
    """
    Jumpscare: "Put a card that is in play into their owner's hand."
    Sir Scares a lot: "When played, you may put a card your opponent has in play
    into their owner's hand."

    Returns the chosen card(s) to their OWNER's hand (not controller's).
    Does NOT trigger "when broken" effects (card is bounced, not broken).
    """

    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Return target cards to their owners' hands."""
        for target in self._resolvable_targets(game_state, **kwargs):
            owner = game_state.get_card_owner(target)
            if not owner:
                continue

            # Remove from current controller's in_play
            for p in game_state.players.values():
                if target in p.in_play:
                    p.in_play.remove(target)
                    break

            # Return to owner's hand (not controller's)
            game_state.return_card_to_hand(target, owner)


class OpponentLosesAllChargeEffect(PlayEffect):
    """
    Laundry Lad: "When played, your opponent loses all their Charge."

    Sets the opponent's Charge to 0, wiping anything carried over from their
    last turn. Charge is not a card, so card immunities (Beary, Sock Sorcerer,
    Bubble Blocker) do not stop it.
    """

    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Drain the opponent of the player who played this card."""
        player: Optional["Player"] = kwargs.get("player")
        if not player:
            return
        opponent = game_state.get_opponent(player.player_id)
        if not opponent:
            return
        lost = opponent.lose_all_charge()
        if lost:
            game_state.log_event(
                f"{opponent.name} loses all their Charge ({lost}) to {self.source_card.name}"
            )


# ============================================================================
# CUSTOM CARD-SPECIFIC ACTION EFFECTS
# These cards have complex mechanics that cannot be easily parameterized
# in the data-driven system, so they remain as custom effect classes.
# ============================================================================

class ToynadoEffect(PlayEffect):
    """
    Toynado: "Put all cards that are in play into their owner's hands."
    
    Returns ALL Toys in play to their owners' hands (not controllers').
    No "when broken" triggers occur (cards aren't broken, they're returned).
    """
    
    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Return all cards in play to their owners' hands (except protected ones)."""
        # Collect all cards from in-play zones first
        all_cards_in_play = []
        for player in game_state.players.values():
            all_cards_in_play.extend(player.in_play[:])  # Create a copy to avoid modification during iteration
        
        # Now process each card and add to owner's hand
        for card in all_cards_in_play:
            # Check if card is protected from this effect
            if game_state.is_protected_from_effect(card, self):
                continue  # Skip protected cards - they stay in play
            
            owner = game_state.get_card_owner(card)
            if owner:
                # Remove from current player's in_play
                for player in game_state.players.values():
                    if card in player.in_play:
                        player.in_play.remove(card)
                        break
                # Add to owner's hand
                game_state.return_card_to_hand(card, owner)


class TwistEffect(PlayEffect):
    """
    Twist: "Put a card your opponent has in play in play, but under your control."
    
    Takes control of an opponent's Toy. The card switches to your side.
    Ownership doesn't change - if it leaves play, it goes to owner's zones.
    """
    
    def requires_targets(self) -> bool:
        """Twist requires choosing an opponent's card."""
        return True
    
    def get_valid_targets(self, game_state: "GameState", player: Optional["Player"] = None) -> List["Card"]:
        """Get all opponent's cards in play that aren't protected from this effect."""
        if player is None:
            player = game_state.get_active_player()
        
        if not player:
            return []
        
        opponent = game_state.get_opponent(player.player_id)
        if not opponent:
            return []
        
        # Filter out cards protected from this effect (e.g., Beary with opponent_immunity)
        all_cards = game_state.get_cards_in_play(opponent)
        return [card for card in all_cards if not game_state.is_protected_from_effect(card, self)]
    
    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Take control of target opponent's card (unless protected)."""
        target: Optional["Card"] = kwargs.get("target")
        player: Optional["Player"] = kwargs.get("player")
        
        if not target or not player:
            return
        
        # Check if target is protected from this effect
        if game_state.is_protected_from_effect(target, self):
            return  # Cannot twist protected cards
        
        # Verify target is opponent's card
        opponent = game_state.get_opponent(player.player_id)
        if not opponent:
            return
        
        target_controller = game_state.get_card_controller(target)
        if target_controller != opponent:
            return
        
        # Transfer control to player
        game_state.change_control(target, player)


class ChannelEffect(PlayEffect):
    """
    Channel: "You may have 1 of your in-play cards start a tussle for free."

    Targets are an ordered pair: ``[attacker]`` for a direct attack, or
    ``[attacker, defender]``. No targets = decline the tussle. The tussle is a
    normal tussle (same restrictions, e.g. Archer can't, 2 direct attacks per
    turn) except that its Charge cost is not paid.
    """

    def requires_targets(self) -> bool:
        return True

    def get_max_targets(self) -> int:
        return 2

    def get_min_targets(self) -> int:
        return 0  # "You may"

    @staticmethod
    def _engine(game_state: "GameState", game_engine: Any = None) -> Any:
        if game_engine is not None:
            return game_engine
        from ...game_engine import GameEngine
        return GameEngine(game_state)

    def get_tussle_options(self, game_state: "GameState", player: Optional["Player"] = None,
                           game_engine: Any = None) -> dict:
        """Free tussles available: {attacker_id: [defender_id | "direct_attack", ...]}."""
        player = player or game_state.get_active_player()
        if player is None:
            return {}
        return self._engine(game_state, game_engine).get_tussle_options(player, free=True)

    def get_valid_targets(self, game_state: "GameState", player: Optional["Player"] = None) -> List["Card"]:
        """Every card that may appear in a selection: attackers and their defenders.

        Which defender goes with which attacker is checked by
        validate_target_selection.
        """
        options = self.get_tussle_options(game_state, player)
        ids = list(options.keys())
        for targets in options.values():
            ids.extend(t for t in targets if t != "direct_attack" and t not in ids)
        cards = [game_state.find_card_by_id(i) for i in ids]
        return [c for c in cards if c is not None]

    def validate_target_selection(self, game_state: "GameState", player: "Player",
                                  targets: list) -> Optional[str]:
        if not targets:
            return None
        if len(targets) > 2:
            return f"{self.source_card.name} takes an attacker and at most one defender"
        options = self.get_tussle_options(game_state, player)
        attacker = targets[0]
        if attacker.id not in options:
            return f"{attacker.name} can't start a tussle right now"
        wanted = targets[1].id if len(targets) == 2 else "direct_attack"
        if wanted not in options[attacker.id]:
            what = targets[1].name if len(targets) == 2 else "a direct attack"
            return f"{attacker.name} can't tussle {what} right now"
        return None

    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Start the chosen tussle without paying its cost."""
        player: Optional["Player"] = kwargs.get("player")
        targets = kwargs.get("targets") or []
        if not player or not targets:
            return
        if self.validate_target_selection(game_state, player, targets):
            return  # Selection no longer legal (e.g. attacker left play)
        attacker = targets[0]
        defender = targets[1] if len(targets) > 1 else None
        engine = self._engine(game_state, kwargs.get("game_engine"))
        engine.initiate_tussle(attacker, defender, player, free=True)


class CopyEffect(PlayEffect):
    """
    Copy: "This card acts as an exact copy of a card you have in play."
    
    Copy's cost equals the printed cost of the chosen card.
    Copy transforms into a copy of the chosen card while in play.
    If Copy leaves play, it reverts to being "Copy" with cost "?".
    """
    
    def requires_targets(self) -> bool:
        """Copy requires choosing a card to copy."""
        return True
    
    def get_valid_targets(self, game_state: "GameState", player: Optional["Player"] = None) -> List["Card"]:
        """Get all cards the player controls in play (any type)."""
        if player is None:
            player = game_state.get_active_player()
        if not player:
            return []
        
        # Can copy any card in play, not just Toys
        return game_state.get_cards_in_play(player)
    
    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """
        Transform the Copy card into a copy of the target.
        
        The Copy card itself is transformed (not a new card created):
        - name becomes "Copy of [Target]"
        - card_type, stats, effects copied from target
        - owner and controller remain unchanged
        - zone remains IN_PLAY
        - Original Copy card is preserved (no new cards created)
        """
        target: Optional["Card"] = kwargs.get("target")
        copy_card = self.source_card
        
        if not target or not copy_card:
            return
        
        # Remember the printed card (Copy or Clone) so leaving play reverts to it
        if not getattr(copy_card, '_is_transformed', False):
            copy_card._original_name = copy_card.name

        # Mark card as transformed (used by reset_modifications to know to reset)
        copy_card._is_transformed = True
        
        # Transform Copy card properties to match target
        copy_card.name = f"Copy of {target.name}"
        copy_card.card_type = target.card_type
        copy_card.cost = target.cost
        copy_card.effect_text = target.effect_text
        copy_card.effect_definitions = target.effect_definitions
        
        # Copy stats if target has them (Toys)
        if hasattr(target, 'speed'):
            copy_card.speed = target.speed
        if hasattr(target, 'strength'):
            copy_card.strength = target.strength
        if hasattr(target, 'stamina'):
            copy_card.stamina = target.stamina
            copy_card.current_stamina = target.stamina  # Full health
        
        # Copy visual properties
        if hasattr(target, 'primary_color'):
            copy_card.primary_color = target.primary_color
        if hasattr(target, 'accent_color'):
            copy_card.accent_color = target.accent_color
        
        # CRITICAL: Re-parse and attach the target's effects to the Copy card
        # This makes Copy's effects actually work (e.g., Ka's +2 strength)
        from .effect_registry import EffectFactory
        if (copy_card.effect_definitions and 
            isinstance(copy_card.effect_definitions, str) and 
            copy_card.effect_definitions.strip()):
            copy_card._copied_effects = EffectFactory.parse_effects(
                copy_card.effect_definitions, 
                copy_card
            )
        
        game_state.log_event(f"Copy transformed into {copy_card.name}")


# ============================================================================
# ACTIVATED ABILITIES
# ============================================================================

class ArcherActivatedAbility(ActivatedEffect):
    """
    Archer: "You may spend Charge to remove Stamina from cards."
    
    Costs 1 Charge per 1 Stamina removed.
    Can only target opponent's Toys in play.
    Stamina removal is direct (not damage), so it doesn't trigger combat effects.
    If a Toy reaches 0 or fewer Stamina, it's broken immediately.
    """
    
    def __init__(self, source_card: "Card"):
        super().__init__(source_card, cost_charge=1)  # 1 Charge per activation
    
    def requires_targets(self) -> bool:
        """Archer's ability requires choosing a card to affect."""
        return True
    
    def get_valid_targets(self, game_state: "GameState") -> List["Card"]:
        """Get all opponent's Toys in play (except protected ones like Beary)."""
        active_player = game_state.get_active_player()
        opponent = game_state.get_opponent(active_player.player_id)
        # Filter out cards protected from this effect (e.g., Beary with opponent_immunity)
        return [card for card in opponent.in_play if not game_state.is_protected_from_effect(card, self)]
    
    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """
        Remove 1 Stamina from target card.
        
        Requires 'target' and 'amount' in kwargs.
        Amount defaults to 1 but can be higher if player pays more Charge.
        """
        target: Optional["Card"] = kwargs.get("target")
        amount: int = kwargs.get("amount", 1)
        game_engine = kwargs.get("game_engine")
        
        if not target:
            return
        
        # Verify target is a Toy with stamina
        if not hasattr(target, "current_stamina"):
            return
        
        # Apply damage (updates current_stamina, not base stamina)
        target.apply_damage(amount)
        
        # Check if card should be broken using proper effective stamina calculation
        # Use game_engine.is_card_defeated() for consistency with tussle resolution
        if game_engine and game_engine.is_card_defeated(target):
            # Break via game engine to trigger when-broken effects
            owner = game_state.get_card_owner(target)
            game_engine._break_card(target, owner, was_in_play=True)
        elif not game_engine and target.current_stamina <= 0:
            # Fallback for tests without game_engine - simple check
            game_state.break_card(target, was_in_play=True)


class DamageAllOpponentCardsEffect(TriggeredEffect):
    """
    Monster: "When played, set all cards' stamina to 1, if they naturally have 1 stamina, they are broken instead."
    
    One-time triggered effect that sets ALL cards' stamina to 1 (both players).
    Cards with base stamina of 1 are broken instead.
    Respects protection effects (e.g., Beary, Sock Sorcerer).
    
    Note: The class name is a misnomer from initial implementation - it affects ALL cards, not just opponent's.
    """
    
    def __init__(self, source_card: "Card", damage: int = 1):
        """
        Initialize the effect.
        
        Args:
            source_card: The card providing this effect (Monster)
            damage: Unused parameter, kept for compatibility with effect registry
        """
        super().__init__(source_card, trigger=TriggerTiming.WHEN_PLAYED, is_optional=False)
        self.damage = damage
    
    def should_trigger(self, game_state: "GameState", **kwargs: Any) -> bool:
        """Always trigger when played."""
        return True
    
    def apply(self, game_state: "GameState", **kwargs: Any) -> None:
        """Set all cards' stamina to 1. Cards with base stamina of 1 are broken instead."""
        player: Optional["Player"] = kwargs.get("player")
        game_engine = kwargs.get("game_engine")
        
        if not player:
            return
        
        # Get opponent
        opponent = game_state.get_opponent(player.player_id)
        
        # Collect ALL cards in play from both players (excluding Monster itself)
        all_cards_in_play = []
        
        # Add player's own cards (excluding the Monster card being played)
        for card in list(player.in_play):
            if card.id != self.source_card.id:
                all_cards_in_play.append((card, player))
        
        # Add opponent's cards
        if opponent:
            for card in list(opponent.in_play):
                all_cards_in_play.append((card, opponent))
        
        for card, card_controller in all_cards_in_play:
            # Skip protected cards
            if game_state.is_protected_from_effect(card, self):
                continue
            
            # Skip cards without stamina (action cards)
            if not hasattr(card, "stamina") or card.stamina is None:
                continue
            
            # Check BASE stamina (natural stamina), not current_stamina
            if card.stamina == 1:
                # Cards with natural 1 stamina are broken
                if game_engine:
                    # Broken cards go to their OWNER's break zone (differs from
                    # the controller for a card stolen with Twist).
                    owner = game_state.get_card_owner(card) or card_controller
                    game_engine._break_card(card, owner, was_in_play=True)
                else:
                    game_state.break_card(card, was_in_play=True)
            else:
                # Set current stamina to 1
                if card.current_stamina is not None and card.current_stamina > 1:
                    card.current_stamina = 1


# Register legacy effects (cards not yet migrated to data-driven system)
# Note: All action cards now use data-driven effect_definitions from CSV!
