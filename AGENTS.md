# GGLTCG Project Context

This is a custom trading card game - verify mechanics against authoritative sources, don't assume.

Work in discrete steps. Use a subagent only for a genuinely independent, sizeable piece of work (unrelated modules, a wide multi-file investigation); do single-file reads, sequential steps and small tasks directly.

## Authoritative Sources

| Source | Content |
|--------|---------|
| `docs/rules/QUICK_REFERENCE.md` | Game rules, turn sequence, Charge mechanics, zones |
| `backend/data/cards.csv` | Card stats, costs, and effect definitions |
| `docs/rules/GGLTCG Rules v1_1.md` | Detailed rules for edge cases |

## Architecture Principles

**ID-Based Lookups**: Use `game_state.find_card_by_id(card_id)`, never name-based searches. Multiple cards can share names.

**Method-Based State**: Use `card.apply_damage(3)`, `player.gain_charge(4)`. Direct assignment bypasses game logic.

**GameEngine/GameState Split**: GameEngine contains logic, GameState is pure serializable data.

**Data-Driven Effects**: Card effects in `cards.csv`, parsed by EffectRegistry. Complex effects (Copy, Transform) still need code.

## AI System

Single architecture: deterministic enum-based action-sequence enumeration + one Gemini strategic-selection call per turn. No planner-mode switch, no provider abstraction — Gemini only.

- Enumerator (engine-side, no LLM call): `backend/src/game_engine/ai/enumerator.py`
- Strategic Selector (1 Gemini call/turn): `backend/src/game_engine/ai/prompts/strategic_selector.py`

See `docs/development/ai/AI_CURRENT_STATE.md` for the full reference.

## Testing

Tests must explicitly set `turn_number` and `active_player`. Turn parity: odd=P1, even=P2.

```python
# Correct - explicit and valid
setup, cards = create_game_with_cards(
    player1_hand=["Ka"],
    turn_number=1,           # Odd = P1 active
    active_player="player1",
)
```

## Git Workflow

Two GitHub accounts: `regisca-bot` for automated PRs, `RegisCA` for manual work.
Check `gh auth status` before commits. See `.github/instructions/bot-workflow.instructions.md` for PR workflow.

## Subsystem Guides

- `backend/AGENTS.md` - Game engine, effects, testing patterns
- `frontend/AGENTS.md` - Design system, React patterns, API contracts

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python 3.13, FastAPI, SQLAlchemy |
| Frontend | TypeScript, React 19, TanStack Query, Vite 7 |
| AI | Google Gemini (`gemini-flash-lite-latest`), enum-based action enumeration + strategic selection (1 LLM call/turn). |
| Database | PostgreSQL on Render (production, and usually local dev), SQLite (simulations, tests) |
| Deploy | Render (backend), Vercel (frontend) - auto-deploy from main |
