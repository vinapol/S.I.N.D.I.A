import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingBottom: 8 },
  input: {
    flex: 1,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: 8,
    color: colors.text,
    padding: 10,
  },
  send: {
    color: colors.accentText,
    backgroundColor: colors.accent,
    paddingVertical: 10,
    paddingHorizontal: 14,
    borderRadius: 8,
    fontWeight: '700',
    overflow: 'hidden',
  },
  sendOff: { opacity: 0.4 },
});
