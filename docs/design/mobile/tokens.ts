/**
 * Buckyou design tokens for the simulated bank app (React Native + Expo).
 *
 * Source of truth for the mobile engineer: import this file (copy it to `mobile/src/theme/`),
 * never hard-code a colour, size or duration in a screen. Spec: docs/design/mobile/README.md,
 * brand.md and components.md.
 *
 * Semantic names follow the operator dashboard (ADR-0042, web/src/app/globals.css) wherever
 * they mean the same thing, so the app and the dashboard read as one product:
 *   accent  = action, navigation, step-up (cobalt in the app, blue in the dashboard)
 *   warning = a deadline running, an amber notice (held Pix, limit close)
 *   danger  = blocked, denied, fraud report, a deadline passed
 *   ok      = done, protected, released
 *   synthetic = the "SIMULADO" marker (same amber family as the dashboard's SYNTHETIC badge)
 * App-only names: `hero*` (balance card), `brand.pitaya` (brand moments only, never a state),
 * `demo*` (the scenario panel, deliberately off-brand and identical in both themes).
 *
 * Every text/background pair used by a component is listed in CONTRAST at the end, with its
 * WCAG 2.2 ratio (computed with the relative-luminance formula). Body text needs >= 4.5:1,
 * large text (>= 18 pt regular or 14 pt bold) and UI component edges need >= 3:1.
 *
 * All values are SYNTHETIC design decisions for a fictitious bank.
 */

export type ThemeName = 'light' | 'dark';

export interface ColorTokens {
  // surfaces
  bg: string;
  surface: string;
  surface2: string;
  elevated: string;
  scrim: string;
  border: string;
  borderStrong: string;
  // text
  text: string;
  text2: string;
  muted: string;
  // action and step-up
  accent: string;
  accentStrong: string;
  accentPressed: string;
  accentBg: string;
  accentBorder: string;
  onAccent: string;
  // states
  warning: string;
  warningBg: string;
  warningBorder: string;
  danger: string;
  dangerStrong: string;
  dangerBg: string;
  dangerBorder: string;
  onDanger: string;
  ok: string;
  okBg: string;
  okBorder: string;
  // environment marker ("SIMULADO")
  synthetic: string;
  syntheticBg: string;
  syntheticBorder: string;
  // balance hero card
  heroTop: string;
  heroBottom: string;
  onHero: string;
  onHeroMuted: string;
  // skeleton shimmer
  skeleton: string;
  skeletonHighlight: string;
  // focus ring (keyboard, switch control, Android D-pad)
  focus: string;
}

export const color: Record<ThemeName, ColorTokens> = {
  light: {
    bg: '#F6F7FB',
    surface: '#FFFFFF',
    surface2: '#EEF1F7',
    elevated: '#FFFFFF',
    scrim: 'rgba(14, 21, 37, 0.48)',
    border: '#DDE2EC',
    borderStrong: '#7F8A9E',
    text: '#0E1525',
    text2: '#2A3447',
    muted: '#596476',
    accent: '#2347D6',
    accentStrong: '#2347D6',
    accentPressed: '#1A36A6',
    accentBg: '#E9EEFD',
    accentBorder: '#9FB1F2',
    onAccent: '#FFFFFF',
    warning: '#8A5A00',
    warningBg: '#FFF6E0',
    warningBorder: '#F0D08A',
    danger: '#B42318',
    dangerStrong: '#B42318',
    dangerBg: '#FEF0EE',
    dangerBorder: '#F4B8B0',
    onDanger: '#FFFFFF',
    ok: '#067647',
    okBg: '#E9F8F0',
    okBorder: '#A6E0C2',
    synthetic: '#8A5A00',
    syntheticBg: '#FFF6E0',
    syntheticBorder: '#F0D08A',
    heroTop: '#2347D6',
    heroBottom: '#152A8A',
    onHero: '#FFFFFF',
    onHeroMuted: '#D5DDFF',
    skeleton: '#E6EAF2',
    skeletonHighlight: '#F4F6FA',
    focus: '#2347D6',
  },
  dark: {
    bg: '#0A0E17',
    surface: '#121826',
    surface2: '#0E1420',
    elevated: '#182033',
    scrim: 'rgba(0, 0, 0, 0.64)',
    border: '#222C3F',
    borderStrong: '#64728A',
    text: '#E8EDF5',
    text2: '#C6D0DF',
    muted: '#97A3B6',
    accent: '#8FA6FF',
    accentStrong: '#3A5CF0',
    accentPressed: '#2C49D0',
    accentBg: '#17203F',
    accentBorder: '#3A4E9E',
    onAccent: '#FFFFFF',
    warning: '#F2B53D',
    warningBg: '#241C0E',
    warningBorder: '#5A4520',
    danger: '#FF8A8A',
    dangerStrong: '#C8352A',
    dangerBg: '#2A1416',
    dangerBorder: '#6B2B2B',
    onDanger: '#FFFFFF',
    ok: '#46D19A',
    okBg: '#0F2A1F',
    okBorder: '#2C6B4F',
    synthetic: '#F2B53D',
    syntheticBg: '#241C0E',
    syntheticBorder: '#5A4520',
    heroTop: '#2A47C9',
    heroBottom: '#141F5C',
    onHero: '#FFFFFF',
    onHeroMuted: '#C9D3FF',
    skeleton: '#1A2232',
    skeletonHighlight: '#232D40',
    focus: '#8FA6FF',
  },
};

/** Brand colours: logo, splash, illustrations. Never used to signal a state. */
export const brand = {
  cobalt: '#2347D6',
  cobaltDeep: '#152A8A',
  pitaya: { light: '#C81E63', dark: '#FF6FA5' },
  paper: '#F6F7FB',
  ink: '#0E1525',
} as const;

/**
 * The demo scenario panel. Same values in light and dark on purpose: it must never look like
 * part of the bank (demo-panel.md). Monospace type, hazard-yellow accent, striped header.
 */
export const demo = {
  bg: '#16140C',
  surface: '#211E12',
  border: '#4A4325',
  text: '#F4EFDC',
  muted: '#BDB59A',
  accent: '#F5C400',
  onAccent: '#16140C',
  danger: '#FF8A7A',
  stripeA: '#F5C400',
  stripeB: '#16140C',
} as const;

// ---------------------------------------------------------------------------------------------
// Typography
// ---------------------------------------------------------------------------------------------

/**
 * Fonts are open source (OFL-1.1) and bundled with the app (expo-font), never fetched at run
 * time: Inter (UI, amounts with tabular figures) and JetBrains Mono (identifiers on receipts,
 * the demo panel). Same families as the dashboard (ADR-0042).
 */
export const fontFamily = {
  regular: 'Inter_400Regular',
  medium: 'Inter_500Medium',
  semibold: 'Inter_600SemiBold',
  bold: 'Inter_700Bold',
  mono: 'JetBrainsMono_500Medium',
} as const;

export interface TypeStyle {
  fontFamily: string;
  fontSize: number; // pt (iOS) / sp (Android), scales with the system text size
  lineHeight: number;
  letterSpacing: number;
  /** Cap for allowFontScaling; layouts must reflow up to this multiplier. */
  maxFontSizeMultiplier: number;
  fontVariant?: Array<'tabular-nums'>;
}

export const type: Record<string, TypeStyle> = {
  display: { fontFamily: fontFamily.bold, fontSize: 34, lineHeight: 40, letterSpacing: -0.6, maxFontSizeMultiplier: 1.6 },
  title1: { fontFamily: fontFamily.bold, fontSize: 28, lineHeight: 34, letterSpacing: -0.4, maxFontSizeMultiplier: 1.8 },
  title2: { fontFamily: fontFamily.semibold, fontSize: 22, lineHeight: 28, letterSpacing: -0.2, maxFontSizeMultiplier: 2.0 },
  title3: { fontFamily: fontFamily.semibold, fontSize: 18, lineHeight: 24, letterSpacing: -0.1, maxFontSizeMultiplier: 2.0 },
  body: { fontFamily: fontFamily.regular, fontSize: 16, lineHeight: 24, letterSpacing: 0, maxFontSizeMultiplier: 2.4 },
  bodyStrong: { fontFamily: fontFamily.semibold, fontSize: 16, lineHeight: 24, letterSpacing: 0, maxFontSizeMultiplier: 2.4 },
  callout: { fontFamily: fontFamily.regular, fontSize: 15, lineHeight: 22, letterSpacing: 0, maxFontSizeMultiplier: 2.4 },
  label: { fontFamily: fontFamily.semibold, fontSize: 15, lineHeight: 20, letterSpacing: 0.1, maxFontSizeMultiplier: 2.0 },
  footnote: { fontFamily: fontFamily.regular, fontSize: 13, lineHeight: 18, letterSpacing: 0.1, maxFontSizeMultiplier: 2.4 },
  caption: { fontFamily: fontFamily.medium, fontSize: 12, lineHeight: 16, letterSpacing: 0.2, maxFontSizeMultiplier: 2.0 },
  overline: { fontFamily: fontFamily.semibold, fontSize: 11, lineHeight: 14, letterSpacing: 0.9, maxFontSizeMultiplier: 1.8 },
  amountXL: { fontFamily: fontFamily.semibold, fontSize: 44, lineHeight: 52, letterSpacing: -1, maxFontSizeMultiplier: 1.4, fontVariant: ['tabular-nums'] },
  amountL: { fontFamily: fontFamily.semibold, fontSize: 32, lineHeight: 40, letterSpacing: -0.6, maxFontSizeMultiplier: 1.6, fontVariant: ['tabular-nums'] },
  amountM: { fontFamily: fontFamily.semibold, fontSize: 18, lineHeight: 24, letterSpacing: 0, maxFontSizeMultiplier: 2.0, fontVariant: ['tabular-nums'] },
  mono: { fontFamily: fontFamily.mono, fontSize: 13, lineHeight: 18, letterSpacing: 0, maxFontSizeMultiplier: 2.0 },
  otp: { fontFamily: fontFamily.mono, fontSize: 28, lineHeight: 36, letterSpacing: 4, maxFontSizeMultiplier: 1.5, fontVariant: ['tabular-nums'] },
};

// ---------------------------------------------------------------------------------------------
// Space, size, radius, elevation
// ---------------------------------------------------------------------------------------------

/** 4-pt grid. Screen side margin is `space[5]` (20). */
export const space = [0, 2, 4, 8, 12, 16, 20, 24, 32, 40, 48, 64] as const;

export const layout = {
  screenPadding: 20,
  sectionGap: 24,
  cardPadding: 16,
  listItemMinHeight: 64,
  /** Minimum touch target: 48 on both platforms (above the 44 pt floor, meets Android 48 dp). */
  hitTargetMin: 48,
  buttonHeight: 56,
  buttonHeightCompact: 44, // only with hitSlop that brings the target to 48
  inputHeight: 56,
  tabBarHeight: 64,
  maxContentWidth: 560, // tablets and landscape: centre the column
  iconSize: { sm: 16, md: 20, lg: 24, xl: 32 },
  iconStroke: 1.75,
} as const;

export const radius = {
  xs: 6,
  sm: 10,
  md: 14,
  lg: 20,
  xl: 28,
  pill: 999,
} as const;

/** iOS shadow + Android elevation per level. Dark theme relies on `elevated` surface colour. */
export const elevation = {
  0: { shadowColor: '#0E1525', shadowOpacity: 0, shadowRadius: 0, shadowOffset: { width: 0, height: 0 }, elevation: 0 },
  1: { shadowColor: '#0E1525', shadowOpacity: 0.06, shadowRadius: 3, shadowOffset: { width: 0, height: 1 }, elevation: 1 },
  2: { shadowColor: '#0E1525', shadowOpacity: 0.1, shadowRadius: 12, shadowOffset: { width: 0, height: 4 }, elevation: 4 },
  3: { shadowColor: '#0E1525', shadowOpacity: 0.16, shadowRadius: 24, shadowOffset: { width: 0, height: 12 }, elevation: 12 },
} as const;

// ---------------------------------------------------------------------------------------------
// Motion
// ---------------------------------------------------------------------------------------------

/**
 * Durations in ms. With "Reduce Motion" (iOS) or "Remove animations" (Android) on, every
 * transform (slide, scale, spring) becomes an opacity cross-fade of `reduced`, and loops
 * (shimmer, the face oval pulse, the shield breathing) stop on a static frame.
 */
export const duration = {
  instant: 0,
  fast: 120,
  base: 200,
  slow: 320,
  deliberate: 480, // success check, receipt reveal
  reduced: 120,
  shimmerLoop: 1400,
  toast: 4000,
} as const;

/** Bezier control points for Reanimated `Easing.bezier(...)`. */
export const easing = {
  standard: [0.2, 0, 0, 1],
  enter: [0, 0, 0, 1],
  exit: [0.3, 0, 1, 1],
  emphasized: [0.3, 0, 0, 1],
} as const;

/** Reanimated `withSpring` configs. */
export const spring = {
  gentle: { damping: 20, stiffness: 180, mass: 1 },
  snappy: { damping: 18, stiffness: 320, mass: 0.9 },
} as const;

/** expo-haptics mapping, used the same way in every flow (components.md, "Haptics"). */
export const haptics = {
  selection: 'selectionAsync',
  confirm: 'impactAsync:Medium',
  success: 'notificationAsync:Success',
  warning: 'notificationAsync:Warning',
  error: 'notificationAsync:Error',
} as const;

// ---------------------------------------------------------------------------------------------
// Contrast (WCAG 2.2), computed on the values above
// ---------------------------------------------------------------------------------------------

export const CONTRAST: Record<ThemeName | 'demo', Array<[pair: string, ratio: number, use: string]>> = {
  light: [
    ['text / bg', 17.02, 'body'],
    ['text / surface', 18.22, 'body on cards'],
    ['text2 / surface', 12.5, 'secondary text'],
    ['muted / bg', 5.59, 'captions'],
    ['muted / surface', 5.98, 'captions on cards'],
    ['muted / surface2', 5.29, 'captions on grouped rows'],
    ['accent / bg', 6.66, 'links, icons'],
    ['accent / surface', 7.13, 'links on cards'],
    ['accent / accentBg', 6.15, 'step-up banner text'],
    ['onAccent / accentStrong', 7.13, 'primary button'],
    ['onAccent / accentPressed', 9.9, 'primary button pressed'],
    ['warning / warningBg', 5.51, 'held Pix banner'],
    ['warning / surface', 5.93, 'deadline text'],
    ['danger / dangerBg', 5.92, 'denied banner'],
    ['danger / surface', 6.57, 'error text'],
    ['onDanger / dangerStrong', 6.57, 'destructive button'],
    ['ok / okBg', 5.19, 'protected banner'],
    ['ok / surface', 5.69, 'success text'],
    ['onHero / heroTop', 7.13, 'balance (top of gradient)'],
    ['onHero / heroBottom', 12.14, 'balance (bottom of gradient)'],
    ['onHeroMuted / heroTop', 5.3, 'balance label'],
    ['synthetic / syntheticBg', 5.51, 'SIMULADO marker'],
    ['brand.pitaya / surface', 5.49, 'brand accent text (rare)'],
    ['borderStrong / surface', 3.48, 'input border (UI component, >= 3)'],
    ['borderStrong / bg', 3.25, 'input border on bg'],
  ],
  dark: [
    ['text / bg', 16.42, 'body'],
    ['text / surface', 15.08, 'body on cards'],
    ['text / elevated', 13.81, 'body in sheets'],
    ['text2 / surface', 11.39, 'secondary text'],
    ['muted / bg', 7.56, 'captions'],
    ['muted / surface', 6.95, 'captions on cards'],
    ['muted / elevated', 6.36, 'captions in sheets'],
    ['accent / bg', 8.33, 'links, icons'],
    ['accent / surface', 7.66, 'links on cards'],
    ['accent / accentBg', 6.9, 'step-up banner text'],
    ['onAccent / accentStrong', 5.29, 'primary button'],
    ['onAccent / accentPressed', 7.07, 'primary button pressed'],
    ['warning / warningBg', 9.18, 'held Pix banner'],
    ['danger / dangerBg', 7.65, 'denied banner'],
    ['onDanger / dangerStrong', 5.25, 'destructive button'],
    ['ok / okBg', 7.91, 'protected banner'],
    ['onHero / heroTop', 7.39, 'balance (top of gradient)'],
    ['onHero / heroBottom', 15.21, 'balance (bottom of gradient)'],
    ['onHeroMuted / heroTop', 5.01, 'balance label'],
    ['synthetic / syntheticBg', 9.18, 'SIMULADO marker'],
    ['brand.pitaya / surface', 6.81, 'brand accent text (rare)'],
    ['borderStrong / surface', 3.64, 'input border (UI component, >= 3)'],
    ['borderStrong / elevated', 3.34, 'input border in sheets'],
  ],
  demo: [
    ['text / bg', 16.0, 'panel body'],
    ['text / surface', 14.48, 'scenario cards'],
    ['muted / surface', 8.13, 'scenario description'],
    ['accent / bg', 11.21, 'DEMO label, active scenario'],
    ['onAccent / accent', 11.21, 'apply button'],
    ['danger / surface', 7.28, 'reset / destructive'],
  ],
};
