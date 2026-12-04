import { Image, StyleSheet, Text, View } from 'react-native';
import { colors, space, type } from '../../theme';
import MenuButton from '../MenuButton/MenuButton';

const portraitIdle = require('../../../assets/avatar/portrait-idle.png');

type Props = {
  title: string;
  subtitle?: string;
  showAvatar?: boolean;
  large?: boolean;
};

export default function NavHeader({
  title,
  subtitle,
  showAvatar,
  large = true,
}: Props) {
  return (
    <View style={styles.wrap}>
      <View style={styles.top}>
        <MenuButton />
        {showAvatar ? (
          <Image source={portraitIdle} style={styles.avatar} accessibilityLabel="Sindia" />
        ) : (
          <View style={styles.spacer} />
        )}
      </View>
      <Text style={large ? styles.largeTitle : styles.title}>{title}</Text>
      {subtitle ? <Text style={styles.sub}>{subtitle}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: space.sm, paddingTop: space.xs, paddingBottom: space.md },
  top: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    minHeight: 44,
  },
  spacer: { width: 36, height: 36 },
  avatar: {
    width: 36,
    height: 36,
    borderRadius: 18,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.accent,
  },
  largeTitle: { ...type.largeTitle, color: colors.text },
  title: { ...type.title2, color: colors.text },
  sub: { ...type.footnote, color: colors.textDim, marginTop: -2 },
});
