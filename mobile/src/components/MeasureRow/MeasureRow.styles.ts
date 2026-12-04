import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  mesure: { flexDirection: 'row', justifyContent: 'space-between' },
  mesureTxt: { color: colors.text, fontSize: 12 },
  hot: { color: colors.danger, fontWeight: '700' },
});
