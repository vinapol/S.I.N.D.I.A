import { StyleSheet } from 'react-native';
import { colors, radius, space, type } from '../../theme';

export default StyleSheet.create({
  rowUser: {
    alignSelf: 'flex-end',
    maxWidth: '82%',
    marginVertical: 3,
  },
  rowBot: {
    alignSelf: 'flex-start',
    maxWidth: '88%',
    marginVertical: 3,
  },
  user: {
    ...type.body,
    color: colors.accentText,
    backgroundColor: colors.bubbleUser,
    paddingHorizontal: space.md,
    paddingVertical: 10,
    borderRadius: radius.xl,
    borderBottomRightRadius: 6,
    overflow: 'hidden',
  },
  bot: {
    ...type.body,
    color: colors.text,
    backgroundColor: colors.bubbleBot,
    paddingHorizontal: space.md,
    paddingVertical: 10,
    borderRadius: radius.xl,
    borderBottomLeftRadius: 6,
    overflow: 'hidden',
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.hairline,
  },
});
