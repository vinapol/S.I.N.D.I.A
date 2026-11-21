import { useEffect, useState } from 'react';
import { StatusBar } from 'expo-status-bar';
import { ActivityIndicator, Button, FlatList, KeyboardAvoidingView, Platform, StyleSheet, Text, TextInput, View } from 'react-native';
import { API_BASE, chat, ping, type ChatReply } from './lib/client';

// Écran de démarrage minimal : un test de connexion et un aller-retour /chat.
// Point de départ — remplace-le par ta propre IHM.
export default function App() {
  const [api, setApi] = useState<'inconnu' | 'en ligne' | 'hors ligne'>('inconnu');
  const [messages, setMessages] = useState<{ role: 'user' | 'bot'; text: string }[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    ping().then((ok) => setApi(ok ? 'en ligne' : 'hors ligne'));
  }, []);

  async function send() {
    const message = draft.trim();
    if (!message || busy) return;
    setDraft('');
    setMessages((m) => [...m, { role: 'user', text: message }]);
    setBusy(true);
    try {
      const r: ChatReply = await chat(message, { session_id: 'mobile' });
      setMessages((m) => [...m, { role: 'bot', text: r.result?.reply ?? JSON.stringify(r.result) }]);
    } catch (e) {
      setMessages((m) => [...m, { role: 'bot', text: e instanceof Error ? e.message : 'erreur inconnue' }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <KeyboardAvoidingView style={styles.container} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <StatusBar style="light" />
      <Text style={styles.title}>S.I.N.D.I.A</Text>
      <Text style={styles.status}>API : {api} — {API_BASE}</Text>
      <FlatList
        style={styles.thread}
        data={messages}
        keyExtractor={(_, i) => String(i)}
        renderItem={({ item }) => <Text style={item.role === 'user' ? styles.user : styles.bot}>{item.text}</Text>}
        ListEmptyComponent={<Text style={styles.hint}>Pose une question à SINDIA…</Text>}
      />
      <View style={styles.row}>
        <TextInput
          style={styles.input}
          value={draft}
          onChangeText={setDraft}
          placeholder="question…"
          placeholderTextColor="#667"
          onSubmitEditing={send}
        />
        {busy ? (
          <ActivityIndicator color="#c6f24d" />
        ) : (
          <Button title="Envoyer" onPress={send} disabled={!draft.trim()} />
        )}
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#0c1210', paddingTop: 60, paddingHorizontal: 16, gap: 10 },
  title: { color: '#e8f0ea', fontSize: 24, fontFamily: 'System', fontWeight: '700', letterSpacing: 2 },
  status: { color: '#8aa094', fontSize: 12 },
  thread: { flex: 1, gap: 8 },
  hint: { color: '#5c6f66', marginTop: 20 },
  user: { color: '#c6f24d', alignSelf: 'flex-end', backgroundColor: '#1c2e26', padding: 10, borderRadius: 10, maxWidth: '85%' },
  bot: { color: '#e8f0ea', alignSelf: 'flex-start', backgroundColor: '#14201a', padding: 10, borderRadius: 10, maxWidth: '85%' },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingBottom: 20 },
  input: { flex: 1, borderColor: '#24352c', borderWidth: 1, borderRadius: 8, color: '#e8f0ea', padding: 10 },
});
