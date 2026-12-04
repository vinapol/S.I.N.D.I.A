import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  row: {
    backgroundColor: colors.panel,
    borderColor: colors.border,
    borderRadius: 8,
    borderWidth: 1,
    padding: 10,
    marginBottom: 8,
  },
  tool: { color: colors.accent, fontSize: 13, fontWeight: '700' },
  args: { color: colors.textDim, fontSize: 12, marginTop: 2 },
  when: { color: colors.textFaint, fontSize: 11, marginTop: 2 },
  btns: { flexDirection: 'row', gap: 8, marginTop: 8 },
  btnOk: {
    backgroundColor: colors.accent,
    borderRadius: 6,
    paddingVertical: 6,
    paddingHorizontal: 14,
  },
  btnOkText: { color: colors.accentText, fontSize: 12, fontWeight: '700' },
  btnNo: {
    backgroundColor: 'transparent',
    borderColor: colors.danger,
    borderRadius: 6,
    borderWidth: 1,
    paddingVertical: 6,
    paddingHorizontal: 14,
  },
  btnNoText: { color: colors.danger, fontSize: 12, fontWeight: '700' },
});
