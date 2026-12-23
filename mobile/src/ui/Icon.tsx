import Svg, { Circle, Path } from 'react-native-svg';

import { layout, useTheme, type ColorTokens } from '../theme';

/**
 * A small outline icon set in the brand grammar (brand.md §5: 24 pt grid, 1.75 stroke, round
 * caps). Icons are decorative here: the meaning is always in a label next to them.
 */
const PATHS = {
  shield: ['M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6l7-3z', 'M9 12l2 2 4-4'],
  cloudOff: [
    'M3 3l18 18',
    'M8.5 8.6A5 5 0 0 0 7 18h10.5',
    'M11 6.1A5.5 5.5 0 0 1 17.7 10H18a3.5 3.5 0 0 1 2.4 6',
  ],
  phoneLink: ['M8 3h8a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z', 'M11 18h2'],
  eye: ['M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z'],
  eyeOff: [
    'M3 3l18 18',
    'M10.6 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3 3.9',
    'M6.6 6.6A17 17 0 0 0 2 12s3.6 7 10 7a9.7 9.7 0 0 0 5.4-1.6',
  ],
  close: ['M6 6l12 12', 'M18 6L6 18'],
  check: ['M5 12.5l4.5 4.5L19 7.5'],
  message: ['M4 5h16v11H8l-4 4V5z'],
  face: [
    'M8 3H5a2 2 0 0 0-2 2v3',
    'M16 3h3a2 2 0 0 1 2 2v3',
    'M8 21H5a2 2 0 0 1-2-2v-3',
    'M16 21h3a2 2 0 0 0 2-2v-3',
    'M9 15c1.5 1.3 4.5 1.3 6 0',
  ],
  pin: [
    'M12 21s-6-5.5-6-11a6 6 0 0 1 12 0c0 5.5-6 11-6 11z',
    'M12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
  ],
  wifi: [
    'M2.5 9a14 14 0 0 1 19 0',
    'M5.5 12.5a9.5 9.5 0 0 1 13 0',
    'M8.7 16a5 5 0 0 1 6.6 0',
    'M12 19.5h.01',
  ],
  wave: ['M3 12h3l2-5 3 10 3-8 2 3h5'],
  sim: ['M7 3h7l4 4v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z', 'M9 11h6v6H9z'],
  home: ['M4 11l8-7 8 7', 'M6 9.5V20h12V9.5', 'M10 20v-5h4v5'],
  /** Our own "arrows exchange" glyph next to the word Pix, never the official symbol (Q-B2). */
  exchange: ['M5 9h13', 'M14 5l4 4-4 4', 'M19 15H6', 'M10 19l-4-4 4-4'],
  user: ['M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z', 'M4.5 20a7.5 7.5 0 0 1 15 0'],
  chevron: ['M9 5l7 7-7 7'],
  clock: ['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z', 'M12 7v5l3 2'],
  arrowOut: ['M7 17L17 7', 'M9 7h8v8'],
  arrowIn: ['M17 7L7 17', 'M15 17H7V9'],
  copy: ['M9 9h11v11H9z', 'M5 15H4V4h11v1'],
  card: ['M3 6h18v12H3z', 'M3 10h18', 'M7 15h4'],
  coins: [
    'M12 8c4.4 0 8-1.3 8-3s-3.6-3-8-3-8 1.3-8 3 3.6 3 8 3z',
    'M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5',
    'M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6',
  ],
  umbrella: ['M3 12a9 9 0 0 1 18 0z', 'M12 12v7a2 2 0 0 1-4 0'],
  barcode: ['M4 5v14', 'M7 5v14', 'M11 5v14', 'M14 5v14', 'M17 5v14', 'M20 5v14'],
  alert: ['M12 3l10 18H2L12 3z', 'M12 10v5', 'M12 18h.01'],
  key: ['M14 10a4 4 0 1 0-4 4', 'M10 14l-6 6', 'M6 18l2 2', 'M14 10l6-6'],
  qr: ['M4 4h6v6H4z', 'M14 4h6v6h-6z', 'M4 14h6v6H4z', 'M14 14h2v2h-2z', 'M18 18h2v2h-2z'],
  share: ['M12 3v12', 'M8 7l4-4 4 4', 'M5 13v7h14v-7'],
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({
  name,
  color = 'accent',
  size = layout.iconSize.lg,
}: {
  name: IconName;
  color?: keyof ColorTokens;
  size?: number;
}) {
  const { colors } = useTheme();
  const stroke = colors[color];
  return (
    <Svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      accessible={false}
      importantForAccessibility="no-hide-descendants"
    >
      {PATHS[name].map((d) => (
        <Path
          key={d}
          d={d}
          fill="none"
          stroke={stroke}
          strokeWidth={layout.iconStroke}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ))}
      {name === 'eye' ? (
        <Circle cx={12} cy={12} r={3} fill="none" stroke={stroke} strokeWidth={layout.iconStroke} />
      ) : null}
    </Svg>
  );
}
