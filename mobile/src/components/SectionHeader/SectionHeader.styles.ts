import { StyleSheet } from 'react-native';
import { colors, space, type } from '../../theme';

export default StyleSheet.create({
  text: {},
  page: {
    ...type.largeTitle,
    color: colors.text,
    flex: 1,
  },
  section: {
    ...type.caption,
    color: colors.textDim,
    letterSpacing: 0.6,
    textTransform: 'uppercase',
    marginTop: space.lg,
    marginBottom: space.sm,
    paddingHorizontal: space.md,
  },
});
