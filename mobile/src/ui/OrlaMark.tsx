import Svg, { Circle, G, Path, Rect } from 'react-native-svg';

import { useI18n } from '../i18n/I18nProvider';
import { brand, useTheme } from '../theme';

/**
 * The Orla mark and wordmark (docs/design/mobile/brand/orla-mark.svg). The wordmark "orla" is
 * outlined to paths from Inter Bold (36 pt, -1.1 tracking, baseline 44), so it never depends
 * on an installed font. Spark: brand pitaya, the only pitaya element (brand.md §2).
 */
export const RING_PATH = 'M 45.95 30.78 A 14 14 0 1 1 33.22 18.05';

export const WORDMARK_PATH =
  'M91.04 44.39Q88.09 44.39 85.92 43.11Q83.76 41.84 82.59 39.56Q81.42 37.29 81.42 34.26Q81.42 31.2 82.59 28.93Q83.76 26.65 85.92 25.38Q88.09 24.1 91.04 24.1Q94.01 24.1 96.16 25.38Q98.32 26.65 99.49 28.93Q100.65 31.2 100.65 34.26Q100.65 37.29 99.49 39.56Q98.32 41.84 96.16 43.11Q94.01 44.39 91.04 44.39ZM91.04 40.24Q92.45 40.24 93.39 39.46Q94.34 38.67 94.82 37.31Q95.29 35.95 95.29 34.24Q95.29 32.5 94.82 31.15Q94.34 29.8 93.39 29.02Q92.45 28.25 91.04 28.25Q89.63 28.25 88.69 29.02Q87.75 29.8 87.28 31.15Q86.8 32.5 86.8 34.24Q86.8 35.95 87.28 37.31Q87.75 38.67 88.69 39.46Q89.63 40.24 91.04 40.24Z ' +
  'M103.23 44V24.35H108.33V27.78H108.54Q109.08 25.95 110.36 25.02Q111.63 24.08 113.28 24.08Q113.69 24.08 114.16 24.13Q114.64 24.17 114.99 24.26V28.97Q114.64 28.85 113.97 28.78Q113.3 28.71 112.7 28.71Q111.51 28.71 110.54 29.23Q109.57 29.74 109.04 30.67Q108.5 31.59 108.5 32.82V44Z ' +
  'M122.06 17.81V44H116.79V17.81Z ' +
  'M130.93 44.39Q129.07 44.39 127.58 43.73Q126.09 43.07 125.24 41.76Q124.39 40.45 124.39 38.5Q124.39 36.86 125 35.76Q125.6 34.65 126.65 33.98Q127.69 33.31 129.02 32.96Q130.35 32.61 131.81 32.47Q133.51 32.29 134.56 32.14Q135.6 31.99 136.09 31.67Q136.57 31.34 136.57 30.71V30.62Q136.57 29.78 136.22 29.2Q135.87 28.62 135.17 28.31Q134.48 28 133.49 28Q132.48 28 131.72 28.31Q130.96 28.62 130.49 29.13Q130.01 29.64 129.79 30.27L124.95 29.48Q125.46 27.76 126.64 26.56Q127.82 25.37 129.57 24.73Q131.32 24.1 133.51 24.1Q135.09 24.1 136.59 24.48Q138.08 24.86 139.27 25.65Q140.46 26.44 141.15 27.71Q141.84 28.99 141.84 30.76V44H136.85V41.28H136.68Q136.2 42.19 135.41 42.88Q134.62 43.58 133.5 43.98Q132.39 44.39 130.93 44.39ZM132.42 40.68Q133.67 40.68 134.61 40.19Q135.55 39.69 136.08 38.85Q136.61 38.01 136.61 36.97V34.84Q136.38 35.02 135.9 35.16Q135.43 35.3 134.85 35.4Q134.27 35.51 133.71 35.6Q133.14 35.69 132.7 35.74Q131.74 35.88 131 36.2Q130.26 36.51 129.86 37.03Q129.45 37.55 129.45 38.36Q129.45 39.11 129.84 39.63Q130.23 40.15 130.89 40.41Q131.56 40.68 132.42 40.68Z';

export interface OrlaMarkProps {
  /** Height in pt (the mark is square; the lockup is 176:64). Minimum 24 (brand.md). */
  size?: number;
  wordmark?: boolean;
}

export function OrlaMark({ size = 64, wordmark = false }: OrlaMarkProps) {
  const { colors } = useTheme();
  const { t } = useI18n();
  const width = wordmark ? (size * 176) / 64 : size;
  return (
    <Svg
      width={width}
      height={size}
      viewBox={wordmark ? '0 0 176 64' : '0 0 64 64'}
      accessible
      accessibilityRole="image"
      accessibilityLabel={t('a11y.logo')}
      testID="orla-mark"
    >
      <G>
        <Rect x={0} y={0} width={64} height={64} rx={18} fill={brand.cobalt} />
        <Path d={RING_PATH} fill="none" stroke="#FFFFFF" strokeWidth={8} strokeLinecap="round" />
        <Circle cx={41.9} cy={22.1} r={4} fill={brand.pitaya.dark} />
      </G>
      {wordmark ? <Path d={WORDMARK_PATH} fill={colors.text} /> : null}
    </Svg>
  );
}
