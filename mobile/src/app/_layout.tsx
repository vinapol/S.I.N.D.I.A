import { Drawer } from 'expo-router/drawer';
import { colors } from '../theme';

// Navigation par menu latéral : Chat (sources → réponses SINDIA), Mémoire
// (faits datés + conflits + candidats, Phases 1/2/2bis), Causalité
// (file d'actions à valider + journal règles/prédictions, Phase 4) et
// Système (machine + boucle perception Phase 3). Ouvert par balayage depuis
// le bord gauche ou par le bouton ☰ de chaque écran.
export default function Layout() {
  return (
    <Drawer
      screenOptions={{
        headerShown: false,
        drawerStyle: {
          backgroundColor: '#0f1613',
          width: 250,
          borderRightColor: '#24352c',
          borderRightWidth: 1,
        },
        overlayColor: 'rgba(0, 0, 0, 0.5)',
        drawerActiveTintColor: colors.accent,
        drawerInactiveTintColor: colors.textDim,
        drawerLabelStyle: { fontSize: 15, fontWeight: '600' },
      }}
    >
      <Drawer.Screen name="index" options={{ title: 'Chat' }} />
      <Drawer.Screen name="memory" options={{ title: 'Mémoire' }} />
      <Drawer.Screen name="causalite" options={{ title: 'Causalité' }} />
      <Drawer.Screen name="system" options={{ title: 'Système' }} />
    </Drawer>
  );
}
