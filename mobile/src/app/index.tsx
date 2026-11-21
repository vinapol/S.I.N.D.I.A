import { useEffect, useState } from 'react';
import { StatusBar } from 'expo-status-bar';
import { FlatList, KeyboardAvoidingView, Platform, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { API_BASE, chat, ping, type ChatReply } from '../../lib/client';
import { colors } from '../theme';
import MessageBubble from '../components/MessageBubble/MessageBubble';
import ChatComposer from '../components/ChatComposer/ChatComposer';
import MenuButton from '../components/MenuButton/MenuButton';

type Message = { role: 'user' | 'bot'; text: string };

// Onglet Chat : aller-retour /chat avec SINDIA.
export default function ChatScreen() {
  const [api, setApi] = useState<'inconnu' | 'en ligne' | 'hors ligne'>('inconnu');
  const [messages, setMessages] = useState<Message[]>([]);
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
      setMessages((m) => [...m, {
        role: 'bot', text: r.result?.reply ?? JSON.stringify(r.result),
      }]);
    } catch (e) {
      setMessages((m) => [...m, {
        role: 'bot', text: e instanceof Error ? e.message : 'erreur inconnue',
      }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <StatusBar style="light" />
      <KeyboardAvoidingView
        style={styles.avoid}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <View style={styles.titleRow}>
          <MenuButton />
          <Text style={styles.title}>S.I.N.D.I.A</Text>
        </View>
        <Text style={styles.status}>API : {api} — {API_BASE}</Text>
        <FlatList
          style={styles.thread}
          data={messages}
          keyExtractor={(_, i) => String(i)}
          renderItem={({ item }) => <MessageBubble role={item.role} text={item.text} />}
          ListEmptyComponent={<Text style={styles.hint}>Pose une question à SINDIA…</Text>}
        />
        <ChatComposer
          value={draft}
          busy={busy}
          onChange={setDraft}
          onSend={send}
        />
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  avoid: { flex: 1, paddingHorizontal: 16, gap: 10 },
  titleRow: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  title: { color: colors.text, fontSize: 24, fontFamily: 'System', fontWeight: '700', letterSpacing: 2, flex: 1 },
  status: { color: colors.textDim, fontSize: 12 },
  thread: { flex: 1, gap: 8 },
  hint: { color: colors.textFaint, marginTop: 20 },
});
