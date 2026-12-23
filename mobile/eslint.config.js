// ESLint flat config: Expo's rules + Prettier compatibility (formatting is Prettier's job).
const { defineConfig } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');
const prettier = require('eslint-config-prettier');

module.exports = defineConfig([
  expoConfig,
  prettier,
  {
    // tokens.ts is the designer's file copied verbatim (a test checks it is unchanged).
    ignores: [
      'node_modules/*',
      'coverage/*',
      '.expo/*',
      'dist/*',
      '.bundle-check/*',
      'src/theme/tokens.ts',
    ],
  },
  {
    rules: {
      'no-console': ['error', { allow: ['warn', 'error'] }],
      eqeqeq: ['error', 'always'],
    },
  },
]);
