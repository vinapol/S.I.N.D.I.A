import { StyleSheet } from 'react-native';
import { colors, radius, space, type } from '../../theme';

export default StyleSheet.create({
  wrap: {
    paddingHorizontal: space.lg,
    paddingTop: space.sm,
    paddingBottom: space.md,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.hairline,
    backgroundColor: 'rgba(0,0,0,0.72)',
  },
  row: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    gap: space.sm,
  },
  input: {
    flex: 1,
    minHeight: 40,
    maxHeight: 120,
    ...type.body,
    color: colors.text,
    backgroundColor: colors.panelAlt,
    borderRadius: radius.pill,
    paddingHorizontal: space.lg,
    paddingVertical: 10,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.hairline,
  },
  sendHit: {
    width: 36,
    height: 36,
    borderRadius: 18,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.accent,
    marginBottom: 2,
  },
  sendHitOff: {
    backgroundColor: colors.panelAlt,
  },
  sendGlyph: {
    color: colors.accentText,
    fontSize: 18,
    fontWeight: '700',
    marginTop: -1,
  },
  sendGlyphOff: {
    color: colors.textFaint,
  },
  // legacy names kept for safety
  send: { color: colors.accent, fontWeight: '600', padding: 8 },
  sendOff: { color: colors.textFaint },
});
