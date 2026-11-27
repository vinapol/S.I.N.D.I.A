import { StyleSheet } from 'react-native';
import { colors, radius, space } from '../../theme';

export default StyleSheet.create({
  hit: {
    minWidth: 44,
    minHeight: 44,
    alignItems: 'center',
    justifyContent: 'center',
  },
  pill: {
    width: 36,
    height: 36,
    borderRadius: radius.md,
    backgroundColor: colors.panelAlt,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 4,
  },
  bar: {
    width: 16,
    height: 1.5,
    borderRadius: 1,
    backgroundColor: colors.text,
  },
  // compat ancien style
  burger: {
    color: colors.accent,
    fontSize: 17,
    fontWeight: '600',
    paddingVertical: space.sm,
    paddingHorizontal: space.sm,
  },
});
