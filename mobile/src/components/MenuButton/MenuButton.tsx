import { Text } from 'react-native';
import { useNavigation } from 'expo-router';
import styles from './MenuButton.styles';

// écran sous un Drawer : la navigation expose openDrawer à l'exécution,
// mais le typage générique d'expo-router ne le déclare pas.
type DrawerNav = { openDrawer?: () => void };

// Bouton Menu (coin haut-gauche de chaque écran) : ouvre le menu lateral.
// Le balayage depuis le bord gauche reste actif également.
export default function MenuButton() {
  const navigation = useNavigation();
  return (
    <Text
      style={styles.burger}
      onPress={() => (navigation as unknown as DrawerNav).openDrawer?.()}
    >
      Menu
    </Text>
  );
}
