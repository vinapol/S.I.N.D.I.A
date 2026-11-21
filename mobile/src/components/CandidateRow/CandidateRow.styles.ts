import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  card: {
    backgroundColor: colors.panel,
    borderRadius: 10,
    padding: 10,
    gap: 4,
  },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  desc: { color: colors.text, fontSize: 13, flex: 1 },
  kind: {
    color: colors.accentText,
    backgroundColor: colors.accent,
    fontSize: 10,
    fontWeight: '700',
    paddingVertical: 2,
    paddingHorizontal: 6,
    borderRadius: 6,
    overflow: 'hidden',
  },
  meta: { color: colors.textDim, fontSize: 11 },
  actions: { flexDirection: 'row', justifyContent: 'flex-end', gap: 8 },
  link: { color: colors.accent, fontSize: 12, paddingVertical: 4, paddingHorizontal: 6 },
  linkOff: { color: colors.textDim },
});
