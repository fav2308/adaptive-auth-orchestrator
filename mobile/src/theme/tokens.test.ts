import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { themeFor } from './ThemeProvider';

describe('tokens', () => {
  it('are the designer’s file, unchanged', () => {
    const docs = readFileSync(
      join(__dirname, '..', '..', '..', 'docs', 'design', 'mobile', 'tokens.ts'),
      'utf8',
    );
    const app = readFileSync(join(__dirname, 'tokens.ts'), 'utf8');
    expect(app).toBe(docs);
  });

  it('give both themes', () => {
    expect(themeFor('light').colors.bg).toBe('#F6F7FB');
    expect(themeFor('dark').colors.bg).toBe('#0A0E17');
    expect(themeFor('dark').pitaya).toBe('#FF6FA5');
  });
});
