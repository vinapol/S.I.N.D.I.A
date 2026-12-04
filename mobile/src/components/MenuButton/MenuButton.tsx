import { Pressable, View } from 'react-native';
import { useNavigation } from 'expo-router';
import styles from './MenuButton.styles';

type DrawerNav = { openDrawer?: () => void };

export default function MenuButton() {
  const navigation = useNavigation();
  return (
    <Pressable
      style={styles.hit}
      accessibilityLabel="Menu"
      onPress={() => (navigation as unknown as DrawerNav).openDrawer?.()}
      hitSlop={8}
    >
      <View style={styles.pill}>
        <View style={styles.bar} />
        <View style={styles.bar} />
        <View style={styles.bar} />
      </View>
    </Pressable>
  );
}
