import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  card: {
    backgroundColor: colors.panel,
    borderRadius: 10,
    padding: 10,
    gap: 4,
  },
  content: { color: colors.text, fontSize: 14 },
  meta: { color: colors.textDim, fontSize: 11 },
  badge: {
    color: colors.danger,
    fontSize: 11,
    fontWeight: '700',
    textTransform: 'uppercase',
  },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  link: { color: colors.accent, fontSize: 12, paddingVertical: 4 },
  expired: { color: colors.textFaint, fontSize: 11, fontStyle: 'italic' },
});
