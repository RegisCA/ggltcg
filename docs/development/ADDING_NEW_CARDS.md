# Adding New Cards to GGLTCG

This guide provides a complete checklist for adding new cards to the game.
Following all steps ensures the card works correctly in gameplay, tests pass,
and the AI can play the card strategically.

## Quick Reference Checklist

Use this checklist when adding new cards:

- [ ] **Step 1**: Add card to `backend/data/cards.csv`
- [ ] **Step 2**: Add effect handler(s) if needed
- [ ] **Step 3**: Wire up the AI layer (guidance, metadata, optional examples)
- [ ] **Step 4**: Write comprehensive tests
- [ ] **Step 5**: Run full test suite
- [ ] **Step 6**: Playtest the card

---

## Step 1: Add Card to CSV

**File**: `backend/data/cards.csv`

Add a new row with all required fields. The canonical header (as of December
2025) is:

```csv
name,status,cost,effect,speed,strength,stamina,faction,quote,primary_color,accent_color,effects

```

### Field Descriptions

- `name` (Required) — Unique card name
- `status` (Required) — Status code (18 = active)
- `cost` (Required) — Charge cost to play (0–5 typical)
- `effect` (Required) — Human-readable effect description (shown in UI)
- `speed` — Toys only — Speed stat for tussles
- `strength` — Toys only — Strength stat for tussles
- `stamina` — Toys only — Base stamina (health)
- `faction` — **Deprecated / unused** — never adopted. Leave empty. The column
is kept for now to avoid a schema change; do not put data here.
- `quote` — **Deprecated / unused** — never adopted. Leave empty.
- `primary_color` (Required) — Hex color for card display
- `accent_color` (Required) — Hex color for card accent
- `effects` (Required) — Machine-readable effect code(s) used by the effect
system. Leave empty for a vanilla Toy with no effect.

### Effect Definitions Syntax

Effect definitions are semicolon-separated for multiple effects:

```python
single_effect:param1:param2
effect1;effect2;effect3

```

### Available Effect Types (from `EffectFactory`)

#### Stat Boosts (Continuous)

- `stat_boost:strength:N` – Your Toys get +N strength
- `stat_boost:speed:N` – Your Toys get +N speed
- `stat_boost:stamina:N` – Your Toys get +N stamina
- `stat_boost:all:N` – Your Toys get +N to all stats

#### Temporary Boosts

- `turn_stat_boost:all:N` – This turn only, +N to all stats

#### Charge Effects

- `gain_charge:N` – Gain N Charge when played
- `gain_charge:N:not_first_turn` – Gain N Charge (cannot play on your first turn)
- `start_of_turn_gain_charge:N` – Gain N Charge at start of your turn
- `on_card_played_gain_charge:N` – Gain N Charge when you play another card
- `gain_charge_when_broken:N` – Gain N Charge when this card is broken from play
- `opponent_lose_all_charge` – Your opponent's Charge is set to 0 (Laundry Lad).
  Not stopped by card immunity — Charge is not a card

#### Targeting Effects

- `break_target:N[:opponent]` – Break N target card(s) in play. Default scope is
  both sides; `:opponent` limits it to cards the opponent controls
- `return_target_to_hand:N[:opponent]` – Return N target card(s) to their owner's
  hand. Same optional `:opponent` scope
- `fix:N` – Return N card(s) from your break zone to hand
- `fix:actions:N` – Return N Action card(s) from your break zone to hand
- `fix:toys:N` – Return N Toy card(s) from your break zone to hand

#### Protection Effects

- `opponent_immunity` – This card is immune to opponent's effects
- `team_opponent_immunity` – All your cards are immune to opponent's effects

#### Combat Modifiers

- `auto_win_tussle_on_own_turn` – This card wins all tussles it enters on your
turn

- `set_tussle_cost:N` – Your tussles cost N Charge
- `set_self_tussle_cost:N:not_turn_1` – This card's tussles cost N Charge, but not
on turn 1

- `channel_free_tussle` – Action (Channel): you may have 1 of your cards start a
  tussle for free. Targets are `[attacker, defender]`, or `[attacker]` for a direct
  attack; valid pairs are exposed as `tussle_options` on the play's ValidAction

- `cannot_tussle` – This card cannot initiate tussles
- `direct_attack` – This card may attack the opponent directly even when they
have cards in play

- `remove_stamina_ability:charge_cost[:amount]` – Activated ability: remove
stamina from an opponent's card. Both parameters are validated, but the ability
currently always costs 1 Charge and removes 1 stamina per activation

#### Special Effects

- `break_all` – Break all Toys in play
- `damage_all_opponent_cards:N` – Monster (Toy, when played): set **every** other
  card in play (both sides) to 1 stamina; cards with a natural stamina of 1 are
  broken instead. The name and `N` are legacy — `N` is ignored.
- `return_all_to_hand` – Return all cards in play to owners' hands
- `copy_card` – Action: copy the effects of another card
- `take_control` – Action: take control of an opponent's Toy

#### Cost Modifiers

- `reduce_cost_by_broken` – Cost reduced by 1 per card in your break zone
- `self_cost_increase_by_broken` – Cost increased by 1 per card in your break zone
- `alternative_cost_break_card` – May break one of your cards instead of paying
Charge

- `opponent_cost_increase:N` – Opponent's cards cost N more Charge to play

> If you introduce a new effect string that is not yet parsed in >
`EffectFactory.parse_effects`, you **must** add a parser there as part of > the
same change.

### Example Cards

> The `faction` and `quote` columns (positions 8 and 9) are deprecated but
> still present, so every row needs two empty fields between `stamina` and
> `primary_color`. The examples below show the correct 12-field layout.

**Toy Card (no effect — vanilla stats)**:

```csv
Blockhead,18,1,A sturdy little toy.,2,2,4,,,#eb9113,#eb9113,

```

**Action Card (simple)**:

```csv
Surge,18,0,Gain 1 Charge.,,,,,,#e612d0,#e612d0,gain_charge:1

```

**Toy Card (stat boost)**:

```csv
Drum,18,1,Your cards have 2 more speed.,1,3,2,,,#eb9113,#eb9113,stat_boost:speed:2

```

**Toy Card (triggered effect)**:

```csv
Belchaletta,18,1,"At the start of your turn, gain 2 charge.",3,3,4,,,#eb9113,#eb9113,start_of_turn_gain_charge:2

```

**Toy Card ("When played" effect)**:

```csv
Sock Serpent,18,3,"When played, you may break a card your opponent has in play.",4,6,4,,,#d8c7fa,#d8c7fa,break_target:1:opponent

```

### "When Played" Toys

A "When played" Toy uses the **same effect codes as an Action** — no prefix.
Any play effect (`fix`, `break_target`, `return_target_to_hand`, `gain_charge`,
`opponent_lose_all_charge`, ...) on a Toy resolves once, after the Toy enters
play from hand (`GameEngine._trigger_when_played_effects`). The rest comes for free:

- Targeting is **always optional** on a Toy: `PlayEffect.get_min_targets`
  returns 0 when the source card is a Toy, so the target modal offers "(optional)", the AI
  enumerator also tries the no-target line, and a Toy with no legal target is
  still playable for its stats.
- Target options, executor validation and the play-by-play clause
  ("Played Sock Serpent, broke Knight") are card-type agnostic.
- `gain_charge:N` on a Toy feeds the AI's Charge table (`card_metadata.py`)
  automatically.

Only playing the card triggers it — Copy/Clone copying the Toy, or Twist taking
it, does not. See "When Played" Effects in `docs/rules/GGLTCG Rules v1_1.md`.
Monster predates this and uses a `WHEN_PLAYED` `TriggeredEffect` instead; both
forms are resolved by the same engine method.

---

## Step 2: Add Effect Handler (If Needed)

If your card uses a **new effect type** not listed above, you need to implement
it in the existing data-driven effect system.

### 2a. Extend `EffectFactory`

**File**: `backend/src/game_engine/rules/effects/effect_registry.py`

Add a new branch in `EffectFactory.parse_effects` that recognizes your effect
string and dispatches to a dedicated parser, e.g.:

```python
elif effect_type == "my_new_effect":
    effect = cls._parse_my_new_effect(parts, source_card)
    effects.append(effect)

```

### 2b. Create Effect Class

Choose the appropriate base class:

- `PlayEffect` — Effect triggers when card is played
- `ContinuousEffect` — Effect is always active while in play
- `TriggeredEffect` — Effect triggers on specific game events
- `ActivatedEffect` — Player can activate effect by paying cost

```python
class MyNewEffect(PlayEffect):
    """Description of what this effect does."""

    def __init__(self, source_card: Card, param: int):
        super().__init__(source_card)
        self.param = param

    def apply(self, game_state: GameState, **kwargs: Any) -> None:
        # Implementation here
        ...

    def requires_targets(self) -> bool:
        return False  # or True if targeting

    def get_valid_targets(self, game_state: GameState, player: Optional[Player] = None) -> List[Card]:
        return []  # Return valid target cards if requires_targets is True

```

### 2c. Add a Parser Branch

**File**: `backend/src/game_engine/rules/effects/effect_registry.py`

Add a branch for the new keyword in `EffectFactory.parse_effects`, with a
`_parse_<keyword>` method that validates the parameters and returns the effect.
This is the only registration step: there is no separate name-based registry.

---

## Step 3: Wire Up the AI Layer

> **Note**: The old `backend/src/game_engine/ai/prompts.py` module was
> **deleted in November 2025** and split into the `ai/prompts/` package.
> Do not look for `prompts.py` — the AI touchpoints are the files below.

The AI player has a single architecture: a deterministic enumerator computes
every engine-legal action sequence for the turn (no LLM call, no card-specific
code needed there — it just calls the same `ActionValidator`/`ActionExecutor`
the live game trusts), then one Gemini call picks the best sequence. See
[AI_CURRENT_STATE.md](ai/AI_CURRENT_STATE.md) for the full architecture.

The AI-layer touchpoint for a new card is:

- **`backend/src/game_engine/ai/prompts/card_guidance.yaml`** — strategic
  guidance (traps, reminders, threat level), sent in full to the
  strategic-selection prompt for any card present in the game. See 3a.

A card with a **Charge-gain on play** effect (`gain_charge:N` in the `effects`
column) needs no AI-side edit — `game_engine/ai/card_metadata.py` derives the
Charge-gain table from `cards.csv` automatically.

### Card-Specific Guidance (Optional but Recommended)

**File**: `backend/src/game_engine/ai/prompts/card_guidance.yaml`

Add an entry if your card has common AI traps or strategic nuances:

```yaml
MyNewCard:
  trap: "Key gotcha that AI might miss (e.g., 'Cannot play turn 1' or 'Requires opponent toys')"
  reminder: "Strategic guidance and action_type specification (e.g., 'Use action_type: activate_ability')"
  threat: "CRITICAL/HIGH/MEDIUM/LOW"
```

**Action Type Specifications** (critical for abilities):

- **Passive effects** (automatic): `"No activate_ability - happens on play"`
- **Activated abilities**: `"Use action_type: activate_ability (costs N Charge)"`
- **Combat abilities**: `"Can tussle (action_type: tussle) OR direct_attack"`

**Examples**:

```yaml
Paper Plane:
  trap: "PASSIVE bypass: Can direct_attack with opponent toys present (NO activate_ability!)"
  reminder: "Action types: direct_attack (2 Charge) OR regular tussle (2 Charge). Has NO activated ability"
  threat: "MEDIUM"

Archer:
  trap: "0 STR = CANNOT tussle or direct_attack! Defensive only (blocks opponent attacks)"
  reminder: "Only action: activate_ability (1 Charge, repeatable). Reduce enemy STA to 0 = auto-break"
  threat: "MEDIUM"
```

### Strategic Use Categories

Use these prefixes for consistency:

- `FORCE MULTIPLIER` - Boosts other cards
- `CHARGE ENGINE` - Generates Charge advantage
- `PROTECTION` - Defensive capability
- `BOARD WIPE` - Clears multiple cards
- `PRECISION REMOVAL` - Removes specific threats
- `TEMPO BOUNCE` - Disrupts opponent's board
- `COMBO ENABLER` - Works well with other cards
- `FINISHER` - Helps close out games

### Threat Levels

- `CRITICAL` - Must deal with immediately (Twist, Clean, Sock Sorcerer)
- `HIGH` - Significant board impact (Ka, stat boosters, Charge generators)
- `MEDIUM` - Solid value but manageable
- `LOW` - Minor impact

---

## Step 4: Write Tests

**File**: `backend/tests/test_<card_name>.py` or add to existing test file

### Minimum Test Coverage

1. **Basic play test** - Card can be played and effect applies
1. **Effect verification** - Effect does what it should
1. **Edge cases** - Empty board, no valid targets, etc.
1. **Interaction tests** - How it works with protection (Beary, Knight, Sock
Sorcerer)

### Test Template

```python
import pytest
from conftest import create_game_with_cards

class TestMyNewCard:
    """Tests for MyNewCard."""

    def test_basic_play(self):
        """MyNewCard can be played and effect applies."""
        setup, cards = create_game_with_cards(
            player1_hand=["MyNewCard"],
            player1_in_play=["Ka"],
            active_player="player1",
            player1_charge=5,
        )

        my_card = cards["p1_hand_MyNewCard"]

        # Play the card
        setup.engine.play_card(setup.player1, my_card)

        # Verify effect
        assert some_expected_condition

    def test_interaction_with_protection(self):
        """MyNewCard respects opponent immunity."""
        setup, cards = create_game_with_cards(
            player1_hand=["MyNewCard"],
            player2_in_play=["Beary"],  # Has opponent_immunity
            active_player="player1",
        )

        # Test that protected cards aren't affected
        ...

```

### Using Test Fixtures

Always use `create_game_with_cards` from `conftest.py`:

```python
setup, cards = create_game_with_cards(
    player1_hand=["Card1", "Card2"],
    player1_in_play=["Card3"],
    player1_break=["Card4"],
    player2_hand=["Card5"],
    player2_in_play=["Card6"],
    active_player="player1",  # or "player2"
    turn_number=3,  # default is 2 — odd turns = player1, even = player2; keep them consistent
    player1_charge=5,  # Optional, default 10
    player2_charge=3,  # Optional, default 10
)

# Access cards by key: p{1|2}_{zone}_{CardName}
card = cards["p1_hand_Card1"]

```

---

## Step 5: Run Full Test Suite

```bash
cd /path/to/ggltcg
source .venv/bin/activate
pytest backend/tests/ -v

```

### Common Test Failures

- `test_card_data_integrity.py` failures — Cause: a malformed CSV row (bad
cost, partial stats, bad color), an unparseable `effects` string, or a card with
an effect but no `card_guidance.yaml` entry. The test id names the card.
- `Unknown effect` — Cause: Effect not registered. Fix: Check
`EffectFactory.parse_effects` & spelling
- `Card not found` — Cause: Card name mismatch. Fix: Verify CSV name matches test

---

## Step 6: Playtest

1. Start backend: `cd backend && python run_server.py`
1. Start frontend: `cd frontend && npm run dev`
1. Open `http://localhost:5173`
1. Play several games with the new card
1. Verify:

- Card displays correctly
- Effect triggers at right time
- AI plays the card reasonably
- No console errors

---

## Card Data Validation

`backend/tests/test_card_data_integrity.py` runs in CI and checks every active
row of `cards.csv` against the raw CSV (the card loader silently falls back on
bad data, so the loaded `Card` can look fine when the row is not):

- Names are unique; cost is an integer; stats are all-or-nothing integers
- Colors are `#RRGGBB`
- The `effects` string parses through `EffectFactory`
- Every card with an effect has a `card_guidance.yaml` entry, and no guidance
  entry is orphaned

```bash
pytest backend/tests/test_card_data_integrity.py
```

---

## Troubleshooting

### Card doesn't appear in game

1. Check `status` field is `18` (active)
1. Verify CSV has no syntax errors (commas in text need quotes)
1. Restart backend server

### Effect doesn't work

1. Check the `effects` column spelling exactly matches the parser
1. Verify effect handler is properly registered
1. Add logging to effect's `apply()` method
1. Check if protection effects are blocking it

### AI doesn't play card well

1. Verify a `card_guidance.yaml` entry exists for the card
1. Check the guidance gives clear strategic direction
1. Test if AI understands when card is valuable

### Tests fail after adding card

1. Run `pytest backend/tests/test_card_data_integrity.py`
1. Verify test fixtures use correct card names

---

## Files Modified When Adding Cards

- `backend/data/cards.csv` — Card definition (always)
- `backend/src/game_engine/ai/prompts/card_guidance.yaml` — AI strategic guidance (recommended)
- `backend/tests/test_*.py` — Unit tests (always)
- `backend/src/game_engine/rules/effects/*.py` — Effect implementation (if adding
  a new effect)

---

## Example: Adding a Simple Card

Let's add "Zap" - an Action that deals 1 damage to a target.

### 1. CSV Entry

```csv
Zap,18,1,Deal 1 damage to target card.,,,,,,#ff0000,#ff0000,damage_target:1

```

### 2. Effect Handler (if `damage_target` is new)

```python
class DamageTargetEffect(PlayEffect):
    def __init__(self, source_card, amount: int):
        super().__init__(source_card)
        self.amount = amount

    def apply(self, game_state, **kwargs):
        # The engine resolves target_ids into Card objects under "targets".
        for target in (kwargs.get("targets") or [])[:1]:
            if not game_state.is_protected_from_effect(target, self):
                target.apply_damage(self.amount)

    def requires_targets(self) -> bool:
        return True

    def get_valid_targets(self, game_state, player=None):
        player = player or game_state.get_active_player()
        opponent = game_state.get_opponent(player.player_id)
        return [c for c in opponent.in_play
                if c.is_toy() and not game_state.is_protected_from_effect(c, self)]

```

### 3. AI Guidance Entry

In `backend/src/game_engine/ai/prompts/card_guidance.yaml`:

```yaml
Zap:
  trap: "Requires an opponent Toy in play to target"
  reminder: "PRECISION DAMAGE — finish wounded cards or weaken targets"
  threat: "MEDIUM"
```

### 4. Test

```python
def test_zap_deals_damage(self):
    setup, cards = create_game_with_cards(
        player1_hand=["Zap"],
        player2_in_play=["Ka"],
        active_player="player1",
    )

    zap = cards["p1_hand_Zap"]
    ka = cards["p2_inplay_Ka"]
    initial_stamina = ka.current_stamina

    setup.engine.play_card(setup.player1, zap, target_ids=[ka.id])

    assert ka.current_stamina == initial_stamina - 1

```

---

## Related Documentation

- [EFFECT_SYSTEM_ARCHITECTURE.md](./EFFECT_SYSTEM_ARCHITECTURE.md) - Deep dive
into effect system

- [ARCHITECTURE.md](./ARCHITECTURE.md) - Overall system architecture
- [coding.instructions.md](../../.github/instructions/coding.instructions.md) -
Coding standards

- [testing.instructions.md](../../.github/instructions/testing.instructions.md)
- Testing patterns
