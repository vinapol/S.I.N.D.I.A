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
  desc: { color: colors.text, fontSize: 12 },
  meta: { color: colors.textFaint, fontSize: 11, marginTop: 2 },
});
