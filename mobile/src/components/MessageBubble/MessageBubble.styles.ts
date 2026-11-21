import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  user: {
    color: colors.accent,
    alignSelf: 'flex-end',
    backgroundColor: colors.panelAlt,
    padding: 10,
    borderRadius: 10,
    maxWidth: '85%',
  },
  bot: {
    color: colors.text,
    alignSelf: 'flex-start',
    backgroundColor: colors.panel,
    padding: 10,
    borderRadius: 10,
    maxWidth: '85%',
  },
});
