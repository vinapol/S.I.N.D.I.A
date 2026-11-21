import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  burger: {
    color: colors.accent,
    fontSize: 15,
    fontWeight: '700',
    padding: 8,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
});
