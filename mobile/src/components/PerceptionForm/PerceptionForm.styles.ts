import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  form: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 6 },
  meta: { color: colors.textDim, fontSize: 12 },
  input: {
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: 8,
    color: colors.text,
    padding: 6,
    width: 52,
    textAlign: 'center',
  },
  link: { color: colors.accent, fontSize: 12, padding: 6 },
});
