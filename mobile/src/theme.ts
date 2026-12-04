// Design system mobile — iOS-like (dark) + accent Sindia magenta.
export const colors = {
  // Fonds (iOS dark grouped)
  bg: '#000000',
  bgGrouped: '#000000',
  panel: '#1C1C1E',
  panelAlt: '#2C2C2E',
  elevated: '#3A3A3C',
  border: 'rgba(84, 84, 88, 0.65)',
  hairline: 'rgba(84, 84, 88, 0.45)',

  // Textes
  text: '#FFFFFF',
  textDim: 'rgba(235, 235, 245, 0.6)',
  textFaint: 'rgba(235, 235, 245, 0.3)',
  placeholder: 'rgba(235, 235, 245, 0.3)',

  // Marque
  accent: '#E91E8C',
  accentText: '#FFFFFF',
  accentSoft: 'rgba(233, 30, 140, 0.18)',
  cream: '#F5F0E8',
  lavender: '#C4B0E0',
  navy: '#1A1F2E',

  // Sémantique
  danger: '#FF453A',
  ok: '#30D158',
  gauge: '#E91E8C',
  gaugeCool: '#64D2FF',

  // Chat (iMessage-ish)
  bubbleUser: '#E91E8C',
  bubbleBot: '#1C1C1E',
} as const;

export const space = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 20,
  xxl: 28,
} as const;

export const radius = {
  sm: 10,
  md: 14,
  lg: 18,
  xl: 22,
  pill: 999,
} as const;

export const type = {
  largeTitle: { fontSize: 34, fontWeight: '700' as const, letterSpacing: 0.37 },
  title1: { fontSize: 28, fontWeight: '700' as const },
  title2: { fontSize: 22, fontWeight: '700' as const },
  title3: { fontSize: 20, fontWeight: '600' as const },
  headline: { fontSize: 17, fontWeight: '600' as const },
  body: { fontSize: 17, fontWeight: '400' as const },
  callout: { fontSize: 16, fontWeight: '400' as const },
  subhead: { fontSize: 15, fontWeight: '400' as const },
  footnote: { fontSize: 13, fontWeight: '400' as const },
  caption: { fontSize: 12, fontWeight: '400' as const },
};
