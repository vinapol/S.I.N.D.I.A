import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  text: { fontWeight: '700' },
  page: { color: colors.text, fontSize: 20, letterSpacing: 1 },
  section: { color: colors.accent, fontSize: 15, marginTop: 12 },
});
