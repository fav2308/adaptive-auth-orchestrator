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
