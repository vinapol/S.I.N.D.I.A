import { useEffect } from 'react';
import { Drawer } from 'expo-router/drawer';
import { ensureAuth } from '../../lib/client';
import { colors } from '../theme';

/**
 * Drawer natif expo-router (pas de drawerContent custom) :
 * évite l’erreur LinkingContext liée au mismatch @react-navigation/drawer.
 */
export default function Layout() {
  useEffect(() => {
    ensureAuth().catch(() => {
      /* écran Système / prochain appel réessaiera */
    });
  }, []);

  return (
    <Drawer
      screenOptions={{
        headerShown: false,
        drawerType: 'front',
        overlayColor: 'rgba(0, 0, 0, 0.45)',
        drawerStyle: {
          backgroundColor: colors.bg,
          width: 300,
          borderRightWidth: 0,
        },
        drawerActiveBackgroundColor: colors.accentSoft,
        drawerActiveTintColor: colors.accent,
        drawerInactiveTintColor: colors.textDim,
        drawerLabelStyle: {
          fontSize: 17,
          fontWeight: '500',
          marginLeft: -4,
        },
        drawerItemStyle: {
          borderRadius: 12,
          marginHorizontal: 10,
          paddingVertical: 2,
        },
      }}
    >
      <Drawer.Screen name="index" options={{ title: 'Chat', drawerLabel: 'Chat' }} />
      <Drawer.Screen name="vision" options={{ title: 'Vision', drawerLabel: 'Vision' }} />
      <Drawer.Screen name="memory" options={{ title: 'Mémoire', drawerLabel: 'Mémoire' }} />
      <Drawer.Screen name="causalite" options={{ title: 'Causalité', drawerLabel: 'Causalité' }} />
      <Drawer.Screen name="system" options={{ title: 'Système', drawerLabel: 'Système' }} />
    </Drawer>
  );
}
