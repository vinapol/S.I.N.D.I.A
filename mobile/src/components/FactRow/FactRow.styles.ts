import { StyleSheet } from 'react-native';
import { colors, space, type } from '../../theme';

export default StyleSheet.create({
  card: {
    backgroundColor: colors.panel,
    paddingHorizontal: space.lg,
    paddingVertical: 14,
    gap: 4,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.hairline,
  },
  content: { ...type.body, color: colors.text },
  meta: { ...type.footnote, color: colors.textDim },
  badge: {
    ...type.caption,
    color: colors.danger,
    fontWeight: '700',
    textTransform: 'uppercase',
  },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  link: { ...type.subhead, color: colors.accent, paddingVertical: 4 },
  expired: { ...type.footnote, color: colors.textFaint, fontStyle: 'italic' },
});
