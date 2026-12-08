import { useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import {
  DEFAULT_USER_ID,
  clearAuthSession,
  hasAuthCredentials,
  login,
  setAuthCredentials,
} from '../../lib/client';
import { colors, space, type } from '../theme';

type Props = {
  onAuthed: () => void;
};

/**
 * F24 — saisie du mot de passe (jamais EXPO_PUBLIC_AUTH_PASSWORD dans le bundle).
 */
export default function LoginGate({ onAuthed }: Props) {
  const [userId, setUserId] = useState(DEFAULT_USER_ID);
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (hasAuthCredentials()) {
    return null;
  }

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      setAuthCredentials(userId.trim() || DEFAULT_USER_ID, password);
      await login(userId.trim() || DEFAULT_USER_ID, password);
      onAuthed();
    } catch (e) {
      clearAuthSession();
      setError(e instanceof Error ? e.message : 'échec connexion');
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={styles.wrap} pointerEvents="box-none">
      <View style={styles.card}>
        <Text style={styles.title}>Connexion SINDIA</Text>
        <Text style={styles.hint}>
          Le mot de passe n&apos;est plus dans le bundle. Saisis le compte backend.
        </Text>
        <TextInput
          style={styles.input}
          autoCapitalize="none"
          autoCorrect={false}
          placeholder="utilisateur"
          placeholderTextColor={colors.textDim}
          value={userId}
          onChangeText={setUserId}
        />
        <TextInput
          style={styles.input}
          autoCapitalize="none"
          autoCorrect={false}
          secureTextEntry
          placeholder="mot de passe"
          placeholderTextColor={colors.textDim}
          value={password}
          onChangeText={setPassword}
          onSubmitEditing={submit}
        />
        {error ? <Text style={styles.error}>{error}</Text> : null}
        <Pressable
          style={[styles.btn, busy && styles.btnDisabled]}
          onPress={submit}
          disabled={busy || !password}
        >
          {busy ? (
            <ActivityIndicator color={colors.bg} />
          ) : (
            <Text style={styles.btnText}>Se connecter</Text>
          )}
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: 'rgba(0,0,0,0.72)',
    justifyContent: 'center',
    padding: space.lg,
    zIndex: 50,
  },
  card: {
    backgroundColor: colors.panel,
    borderRadius: 16,
    padding: space.lg,
    gap: space.sm,
  },
  title: {
    fontSize: 20,
    fontWeight: '600',
    color: colors.text,
  },
  hint: {
    ...type.body,
    color: colors.textDim,
    marginBottom: space.sm,
  },
  input: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 12,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    color: colors.text,
    backgroundColor: colors.panelAlt,
  },
  error: {
    color: colors.danger,
    ...type.body,
  },
  btn: {
    marginTop: space.sm,
    backgroundColor: colors.accent,
    borderRadius: 12,
    paddingVertical: space.md,
    alignItems: 'center',
  },
  btnDisabled: { opacity: 0.6 },
  btnText: {
    color: colors.accentText,
    fontWeight: '600',
  },
});
