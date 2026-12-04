import { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { API_BASE, ping } from '../../lib/client';
import { colors, space, type } from '../theme';

const POLL_MS = 12_000;

/** Bannière rouge uniquement si l'API est injoignable (poll 12 s). */
export default function ApiHealthBanner() {
  const [online, setOnline] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const check = () => {
      ping().then((ok) => {
        if (!cancelled) setOnline(ok);
      });
    };
    check();
    const id = setInterval(check, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  if (online) return null;

  return (
    <View style={styles.banner} accessibilityRole="alert">
      <Text style={styles.text}>API hors ligne — {API_BASE}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    backgroundColor: colors.danger,
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
  },
  text: {
    ...type.footnote,
    color: colors.accentText,
    fontWeight: '600',
    textAlign: 'center',
  },
});
