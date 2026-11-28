"""
Pydantic schemas for API request/response validation.

These schemas define the structure of data exchanged between client and server.
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


# ============================================================================
# GAME CREATION
# ============================================================================

class PlayerCreate(BaseModel):
    """Schema for creating a player."""
    player_id: str = Field(..., description="Unique identifier for the player")
    name: str = Field(..., description="Display name for the player")
    deck: List[str] = Field(..., description="List of card names in player's deck")


class GameCreate(BaseModel):
    """Schema for creating a new game."""
    player1: PlayerCreate
    player2: PlayerCreate
    first_player_id: Optional[str] = Field(None, description="ID of player who goes first (random if not specified)")


class GameCreated(BaseModel):
    """Response after creating a game."""
    game_id: str
    message: str = "Game created successfully"


class RandomDeckRequest(BaseModel):
    """Request to generate a random deck."""
    num_toys: int = Field(..., ge=0, le=6, description="Number of Toy cards (0-6)")
    num_actions: int = Field(..., ge=0, le=6, description="Number of Action cards (0-6)")


class RandomDeckResponse(BaseModel):
    """Response with randomly generated deck."""
    deck: list[str] = Field(..., description="List of card names")
    num_toys: int = Field(..., description="Number of Toy cards in deck")
    num_actions: int = Field(..., description="Number of Action cards in deck")


class QuickPlayRequest(BaseModel):
    """Request to create a Quick Play game."""
    player_id: str = Field(..., description="Unique identifier for the player")
    player_name: str = Field(..., description="Display name for the player")


class QuickPlayResponse(BaseModel):
    """Response after creating a Quick Play game."""
    game_id: str = Field(..., description="Unique identifier for the created game")
    player_deck: list[str] = Field(..., description="Player's randomly assigned deck")
    ai_deck: list[str] = Field(..., description="AI's randomly assigned deck")
    first_player_id: str = Field(..., description="ID of the player who goes first")
    message: str = "Quick Play game created successfully"


class NarrativeRequest(BaseModel):
    """Request to generate narrative play-by-play."""
    play_by_play: List[Dict[str, Any]] = Field(..., description="Play-by-play entries from the game")


class NarrativeResponse(BaseModel):
    """Response with narrative story."""
    narrative: str = Field(..., description="Bedtime story narrative of the game")


class CardDataResponse(BaseModel):
    """Response with card information from CSV."""
    name: str
    card_type: str  # "Toy" or "Action"
    cost: int  # -1 for variable cost (Copy)
    effect: str
    speed: Optional[int] = None
    strength: Optional[int] = None
    stamina: Optional[int] = None
    primary_color: str
    accent_color: str


# ============================================================================
# PLAYER ACTIONS
# ============================================================================

class PlayCardRequest(BaseModel):
    """Request to play a card from hand."""
    player_id: str = Field(..., description="ID of player playing the card")
    card_id: str = Field(..., description="ID of card to play")
    target_card_id: Optional[str] = Field(None, description="Target card ID for effects that require targets")
    target_card_ids: Optional[List[str]] = Field(None, description="Multiple target card IDs (e.g., Sun)")
    alternative_cost_card_id: Optional[str] = Field(None, description="Card ID to break for alternative cost (e.g., Ballaber)")


class TussleRequest(BaseModel):
    """Request to initiate a tussle."""
    player_id: str = Field(..., description="ID of player initiating tussle")
    attacker_id: str = Field(..., description="ID of attacking card")
    defender_id: Optional[str] = Field(None, description="ID of defending card (None for direct attack)")


class EndTurnRequest(BaseModel):
    """Request to end the current turn."""
    player_id: str = Field(..., description="ID of player ending their turn")


class ActivateAbilityRequest(BaseModel):
    """Request to activate a card's ability."""
    player_id: str = Field(..., description="ID of player activating ability")
    card_id: str = Field(..., description="ID of card with ability")
    target_id: Optional[str] = Field(None, description="ID of target card for the ability")
    amount: Optional[int] = Field(1, description="Amount parameter (e.g., for Archer)")


class ActionResponse(BaseModel):
    """Generic response for player actions."""
    success: bool
    message: str
    game_state: Optional[Dict[str, Any]] = None
    ai_turn_summary: Optional[Dict[str, Any]] = Field(
        None, 
        description="Summary of AI's turn actions (action type, card, target, cost, reasoning)"
    )


# ============================================================================
# GAME STATE
# ============================================================================

class CardState(BaseModel):
    """Current state of a card."""
    id: str  # Unique card instance ID
    name: str
    card_type: str
    cost: int
    effective_cost: Optional[int] = None  # Current cost after modifications (None if same as base)
    effect_text: str = ""  # Card effect description
    zone: str
    owner: str
    controller: str
    speed: Optional[int] = None  # Current effective speed (with buffs)
    strength: Optional[int] = None  # Current effective strength (with buffs)
    stamina: Optional[int] = None  # Current effective max stamina (with buffs)
    current_stamina: Optional[int] = None  # Current stamina (can be damaged)
    base_speed: Optional[int] = None  # Original speed from card definition
    base_strength: Optional[int] = None  # Original strength from card definition
    base_stamina: Optional[int] = None  # Original stamina from card definition
    is_broken: bool = False
    primary_color: str = "#C74444"
    accent_color: str = "#C74444"


class PlayerState(BaseModel):
    """Current state of a player."""
    player_id: str
    name: str
    charge: int
    hand_count: int  # Don't reveal hand to opponent
    hand: Optional[List[CardState]] = None  # Only for the player themselves
    in_play: List[CardState]
    break_zone: List[CardState]
    direct_attacks_this_turn: int


class GameStateResponse(BaseModel):
    """Complete game state."""
    game_id: str
    turn_number: int
    phase: str
    active_player_id: str
    first_player_id: str
    players: Dict[str, PlayerState]
    winner: Optional[str] = None
    is_game_over: bool = False
    play_by_play: Optional[List[Dict[str, Any]]] = Field(
        None,
        description="Complete play-by-play history of all actions taken in the game"
    )


class ValidAction(BaseModel):
    """Description of a valid action a player can take."""
    action_type: str  # "play_card", "tussle", "end_turn", "activate_ability"
    card_id: Optional[str] = None  # Unique ID of the card for this action
    card_name: Optional[str] = None  # Display name (for UI convenience)
    ability_name: Optional[str] = Field(None, description="Name/type of activated ability")
    target_options: Optional[List[str]] = Field(None, description="List of valid target card IDs")
    max_targets: Optional[int] = Field(None, description="Maximum number of targets to select (e.g., 2 for Sun)")
    min_targets: Optional[int] = Field(None, description="Minimum number of targets to select (e.g., 0 for optional targeting)")
    tussle_options: Optional[Dict[str, List[str]]] = Field(
        None,
        description=(
            "Free tussles a card like Channel can start: attacker ID -> its targets "
            "(defender IDs or 'direct_attack'). Play with target_card_ids "
            "[attacker, defender], or [attacker] for a direct attack."
        ),
    )
    cost_charge: Optional[int] = None
    alternative_cost_available: Optional[bool] = Field(None, description="Whether an alternative cost is available (e.g., Ballaber)")
    alternative_cost_options: Optional[List[str]] = Field(None, description="Card IDs that can be broken for alternative cost")
    description: str


class ValidActionsResponse(BaseModel):
    """List of valid actions for the active player."""
    game_id: str
    player_id: str
    valid_actions: List[ValidAction]


# ============================================================================
# STATS AND LEADERBOARD
# ============================================================================

class CardStatsResponse(BaseModel):
    """Statistics for a specific card in a player's history."""
    card_name: str = Field(..., description="Name of the card")
    games_played: int = Field(..., description="Number of games using this card")
    games_won: int = Field(..., description="Number of wins using this card")
    win_rate: float = Field(..., description="Win percentage with this card")


class PlayerStatsResponse(BaseModel):
    """Complete statistics for a player."""
    player_id: str = Field(..., description="Player's unique ID")
    display_name: str = Field(..., description="Player's display name")
    games_played: int = Field(..., description="Total games played")
    games_won: int = Field(..., description="Total games won")
    win_rate: float = Field(..., description="Overall win percentage")
    total_tussles: int = Field(..., description="Total tussles initiated")
    tussles_won: int = Field(..., description="Total tussles won")
    tussle_win_rate: float = Field(..., description="Tussle win percentage")
    avg_turns: float = Field(..., description="Average turns per game")
    avg_game_duration_seconds: float = Field(..., description="Average game duration in seconds")
    card_stats: List[CardStatsResponse] = Field(
        default_factory=list,
        description="Per-card statistics sorted by usage"
    )


class LeaderboardEntry(BaseModel):
    """Single entry in the leaderboard."""
    rank: int = Field(..., description="Position on leaderboard")
    player_id: str = Field(..., description="Player's unique ID")
    display_name: str = Field(..., description="Player's display name")
    games_played: int = Field(..., description="Total games played")
    games_won: int = Field(..., description="Total games won")
    win_rate: float = Field(..., description="Win percentage")


class LeaderboardResponse(BaseModel):
    """Leaderboard with ranked players."""
    entries: List[LeaderboardEntry] = Field(..., description="Ranked list of players")
    total_players: int = Field(..., description="Number of players returned")
    min_games_required: int = Field(..., description="Minimum games to qualify")
    card_name: Optional[str] = Field(None, description="Card name if card-specific leaderboard")


class CardAggregateEntry(BaseModel):
    """Aggregate statistics for a single card across all players."""
    rank: int = Field(..., description="Position when sorted by win rate")
    card_name: str = Field(..., description="Name of the card")
    games_played: int = Field(..., description="Total games this card was picked across all players")
    games_won: int = Field(..., description="Total games won with this card")
    games_lost: int = Field(..., description="Total games lost with this card")
    win_rate: float = Field(..., description="Win percentage with this card")
    pick_rate: float = Field(..., description="Share of all deck slots that included this card")
    player_count: int = Field(..., description="Number of distinct players who used this card")


class CardAggregateResponse(BaseModel):
    """Per-card statistics aggregated across all players."""
    entries: List[CardAggregateEntry] = Field(..., description="Cards ranked by win rate")
    total_cards: int = Field(..., description="Number of cards returned")
    total_games: int = Field(..., description="Total player-games (pick rate denominator)")
    min_games_required: int = Field(..., description="Minimum games to qualify")

