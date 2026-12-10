// ESLint flat configuration for the HRMS React frontend.
// Connected files: package.json (lint script & ESLint plugins), vite.config.js, and all JS/JSX files under src/.

// Import ESLint core rules, browser globals, React plugins, and flat config helpers
import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import { defineConfig, globalIgnores } from 'eslint/config'

// Export the flat ESLint configuration array used when running lint checks
export default defineConfig([
  // Skip linting compiled Vite build output
  globalIgnores(['dist']),
  {
    // Target all JavaScript and React JSX source files
    files: ['**/*.{js,jsx}'],
    // Inherit recommended JS, React Hooks, and Vite React Fast Refresh rules
    extends: [
      js.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    // Configure modern ECMAScript + JSX parsing and browser global variables
    languageOptions: {
      ecmaVersion: 2020,
      globals: globals.browser,
      parserOptions: {
        ecmaVersion: 'latest',
        ecmaFeatures: { jsx: true },
        sourceType: 'module',
      },
    },
    // Allow uppercase or underscore-prefixed unused bindings (such as component/constant imports)
    rules: {
      'no-unused-vars': ['error', { varsIgnorePattern: '^[A-Z_]' }],
    },
  },
])
