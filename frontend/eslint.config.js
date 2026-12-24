import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import tseslint from 'typescript-eslint'
import { defineConfig, globalIgnores } from 'eslint/config'

// Spacing values that have a --spacing-component-* token (src/index.css).
// Other px values (e.g. 6px, 10px) are allowed: they have no token.
const SPACING_PROP = 'Property[key.name=/^(padding|margin|gap$|rowGap$|columnGap$)/]'
const TOKEN_PX = '/(^|[^0-9.-])(4|8|12|16|24|32)px/'
const spacingTokenMessage =
  'Use a spacing token: 4px=2xs, 8px=xs, 12px=sm, 16px=md, 24px=lg, 32px=xl, e.g. var(--spacing-component-md).'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat['recommended-latest'],
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      ecmaVersion: 2020,
      globals: globals.browser,
    },
    rules: {
      'no-restricted-syntax': [
        'error',
        { selector: `${SPACING_PROP} Literal[value=${TOKEN_PX}]`, message: spacingTokenMessage },
        { selector: `${SPACING_PROP} TemplateElement[value.raw=${TOKEN_PX}]`, message: spacingTokenMessage },
        { selector: `${SPACING_PROP} > Literal[raw=/^(4|8|12|16|24|32)$/]`, message: spacingTokenMessage },
      ],
    },
  },
])
