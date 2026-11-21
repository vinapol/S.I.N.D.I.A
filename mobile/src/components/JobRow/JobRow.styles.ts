import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  job: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  jobDesc: { color: colors.text, fontSize: 12, flex: 1 },
  link: { color: colors.accent, fontSize: 12, padding: 6 },
});
