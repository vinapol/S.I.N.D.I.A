import '../lib/rnThreeShims';
import { useEffect } from 'react';
import { View } from 'react-native';
import { Drawer } from 'expo-router/drawer';
import { ensureAuth } from '../../lib/client';
import ApiHealthBanner from '../components/ApiHealthBanner';
import { colors } from '../theme';

/**
 * Navigation mobile : Live (caméra + voix) en premier.
 * Les autres écrans restent accessibles via le drawer.
 */
export default function Layout() {
  useEffect(() => {
    ensureAuth().catch(() => {
      /* écran Système / prochain appel réessaiera */
    });
  }, []);

  return (
    <View style={{ flex: 1 }}>
      <ApiHealthBanner />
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
        <Drawer.Screen
          name="index"
          options={{ title: 'Live', drawerLabel: 'Live (caméra + voix)' }}
        />
        <Drawer.Screen name="chat" options={{ title: 'Chat texte', drawerLabel: 'Chat texte' }} />
        <Drawer.Screen name="vision" options={{ title: 'Vision', drawerLabel: 'Vision (photo)' }} />
        <Drawer.Screen
          name="vision-live"
          options={{ title: 'Suivi live', drawerLabel: 'Suivi live (prototype)' }}
        />
        <Drawer.Screen name="memory" options={{ title: 'Mémoire', drawerLabel: 'Mémoire' }} />
        <Drawer.Screen name="causalite" options={{ title: 'Causalité', drawerLabel: 'Causalité' }} />
        <Drawer.Screen name="system" options={{ title: 'Système', drawerLabel: 'Système' }} />
      </Drawer>
    </View>
  );
}
