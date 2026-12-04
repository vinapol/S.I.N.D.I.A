import { ReactNode } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { colors, radius, space, type } from '../../theme';

type Props = {
  header?: string;
  footer?: string;
  children: ReactNode;
};

/** Liste groupée iOS (fond panel, coins continus). */
export default function Group({ header, footer, children }: Props) {
  return (
    <View style={styles.wrap}>
      {header ? <Text style={styles.header}>{header.toUpperCase()}</Text> : null}
      <View style={styles.box}>{children}</View>
      {footer ? <Text style={styles.footer}>{footer}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: space.sm },
  header: {
    ...type.caption,
    color: colors.textDim,
    paddingHorizontal: space.md,
    letterSpacing: 0.6,
  },
  box: {
    backgroundColor: colors.panel,
    borderRadius: radius.lg,
    overflow: 'hidden',
  },
  footer: {
    ...type.footnote,
    color: colors.textDim,
    paddingHorizontal: space.md,
  },
});
