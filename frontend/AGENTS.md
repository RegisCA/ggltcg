# Frontend Guide

**Purpose**: Frontend-specific context for GitHub Copilot agents  
**Parent**: See root `AGENTS.md` for project-wide context  
**Last Updated**: January 7, 2026

---

## Check Frontend Facts First

### API Contracts

**Problem**: Frontend sends card names instead of IDs to API

**Solution**: All API requests use card IDs, never card names

```typescript
// ✅ CORRECT
interface PlayCardRequest {
  player_id: string;
  card_id: string;        // NOT card_name
  target_card_ids?: string[];  // NOT card names
}

// ❌ WRONG
interface PlayCardRequest {
  player_id: string;
  card_name: string;      // Backend will reject this
}
```

### Spacing Values

**Problem**: Agents hardcode spacing values instead of using design tokens

**Solution**: Use CSS custom properties

| ✅ CORRECT | ❌ WRONG |
|------------|----------|
| `var(--spacing-component-md)` | `16px` |
| `var(--spacing-component-sm)` | `12px` |
| `className="card-padding"` | `style={{ padding: '16px' }}` |

---

## Design System

### Spacing Tokens

Defined in `frontend/src/index.css`:

```css
@theme {
  --spacing-component-2xs: 4px;  /* Hairline spacing: label to value, badges */
  --spacing-component-xs: 8px;   /* Tight spacing within components */
  --spacing-component-sm: 12px;  /* Standard component padding */
  --spacing-component-md: 16px;  /* Default content spacing */
  --spacing-component-lg: 24px;  /* Section separation */
  --spacing-component-xl: 32px;  /* Major layout spacing */
}
```

### Utility Classes

```css
.card-padding    /* padding: var(--spacing-component-md) */
.modal-padding   /* padding: var(--spacing-component-lg); -md at 640px and below */
.content-spacing /* margin-top: var(--spacing-component-md) between children */
```

### Usage Examples

```tsx
// ✅ CORRECT - design tokens
<div style={{ padding: 'var(--spacing-component-md)' }}>
  <div style={{ gap: 'var(--spacing-component-sm)' }}>
    Content
  </div>
</div>

// ✅ CORRECT - utility classes
<div className="card-padding">
  <div className="content-spacing">
    Content
  </div>
</div>

// ❌ WRONG - hardcoded values
<div style={{ padding: '16px' }}>
<div style={{ gap: '12px' }}>
```

`npm run lint` rejects any `padding`, `margin` or `gap` in an inline style that uses a px value with a matching token (4, 8, 12, 16, 24, 32px). In-between sizes such as `6px` or `10px` have no token and are allowed for fine detail, mostly on cards, the message log and the target modal.

---

## Typography

**Source**: `docs/plans/DESIGN_SYSTEM_PAPER_AND_INK.md` §3

**Summary**:

- **Lato** (400/700/900) for all UI text: stats, effect text, labels, buttons
- **Gochi Hand** via `var(--font-card-name)` for card names and existing screen titles

```tsx
// ✅ CORRECT
<h1 className="text-3xl font-bold">Game Title</h1>
<p className="text-base font-normal">Body text</p>
<span style={{ fontFamily: 'var(--font-card-name)' }}>{card.name}</span>

// ❌ WRONG - Bangers is retired
<div style={{ fontFamily: "'Bangers', sans-serif" }}>
```

Don't add other font families.

---

## React Patterns

### Component Structure

```typescript
interface CardDisplayProps {
  card: Card;
  onClick?: () => void;
  isSelected?: boolean;
}

export const CardDisplay: React.FC<CardDisplayProps> = ({
  card,
  onClick,
  isSelected = false
}) => {
  return (...);
};
```

### React Query for API State

Use the hooks in `src/hooks/useGame.ts`, which own the query keys:

```typescript
const { data: gameState } = useGameState(gameId, playerId, {
  refetchInterval: 2000,  // Poll for updates
});
```

### Card Factory Functions

**File**: `frontend/src/utils/cardFactory.ts`

```typescript
import { createCardFromApiData } from '../utils/cardFactory';

// ✅ CORRECT - use factory functions
const card = createCardFromApiData(apiResponse, 'preview');

// ❌ WRONG - manual Card object creation (misses required fields)
const card: Card = { id: `preview-${data.name}`, name: data.name, ... };
```

---

## API Response Types

```typescript
interface GameState {
  game_id: string;
  turn_number: number;
  phase: 'Start' | 'Main' | 'End';
  active_player_id: string;
  first_player_id: string;
  players: Record<string, Player>;
  winner: string | null;
  is_game_over: boolean;
  play_by_play?: PlayByPlayEntry[];
}
```

### Route Consistency

- Frontend route: `/games/{game_id}/activate-ability`
- Backend route: Must match exactly
- Use `/docs` endpoint for OpenAPI reference

---

## Layout Patterns

### GameBoard Layout

One CSS grid at every width: `.game-board-grid` in `frontend/src/index.css`.
`GameBoard.tsx` only assigns each zone its `gridArea`.

```css
grid-template-areas:
  "my-inplay opp-inplay"
  "my-break  opp-break"
  "hand      hand"
  "actionbar actionbar";
```

### Zone Organization

- Your zones are the left column, the opponent's the right
- Hand spans the full width below both boards
- The message log is a full-width ticker above the grid
- The turn bar sticks to the bottom of the viewport

---

## Local Development

```bash
cd /Users/regis/Projects/ggltcg/frontend
npm install
npm run dev
# Frontend: http://localhost:5173
```

**Backend required**: Frontend expects API at http://localhost:8000

---

## Key Files

| File | Purpose |
|------|---------|
| `src/index.css` | Design tokens, utility classes |
| `src/utils/cardFactory.ts` | Card creation helpers |
| `src/api/gameService.ts` | API client |
| `src/components/GameBoard.tsx` | Main game UI |
| `src/types/` | TypeScript interfaces |
