import js from '@eslint/js'
import globals from 'globals'

export default [
  { ignores: ['node_modules/**', 'python/**'] },
  js.configs.recommended,
  {
    files: ['**/*.js'],
    languageOptions: { ecmaVersion: 2022, sourceType: 'module', globals: { ...globals.node, Bun: 'readonly' } },
    rules: {
      indent: ['error', 2, { SwitchCase: 1 }],
      semi: ['error', 'never'],
      quotes: ['error', 'single', { avoidEscape: true, allowTemplateLiterals: true }],
      'no-control-regex': 'off',
    },
  },
]
