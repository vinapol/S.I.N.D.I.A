import { useEffect, useState } from 'react';
import { FlatList, KeyboardAvoidingView, Platform, StyleSheet, Text, View } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { API_BASE, chat, ping, type ChatReply } from '../../lib/client';
import { colors, space, type } from '../theme';
import Screen from '../components/ui/Screen';
import NavHeader from '../components/ui/NavHeader';
import MessageBubble from '../components/MessageBubble/MessageBubble';
import ChatComposer from '../components/ChatComposer/ChatComposer';

type Message = { role: 'user' | 'bot'; text: string };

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
      setMessages((m) => [
        ...m,
        { role: 'bot', text: r.result?.reply ?? JSON.stringify(r.result) },
      ]);
    } catch (e) {
      setMessages((m) => [
        ...m,
        { role: 'bot', text: e instanceof Error ? e.message : 'erreur inconnue' },
      ]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen style={{ paddingHorizontal: 0 }}>
      <StatusBar style="light" />
      <KeyboardAvoidingView
        style={styles.avoid}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        keyboardVerticalOffset={2}
      >
        <View style={styles.pad}>
          <NavHeader
            title="Chat"
            subtitle={api === 'en ligne' ? 'Connectée' : `API ${api}`}
            showAvatar
          />
        </View>

        <FlatList
          style={styles.thread}
          contentContainerStyle={styles.threadContent}
          data={messages}
          keyExtractor={(_, i) => String(i)}
          renderItem={({ item }) => (
            <MessageBubble role={item.role} text={item.text} />
          )}
          ListEmptyComponent={
            <View style={styles.empty}>
              <Text style={styles.emptyTitle}>Bonjour</Text>
              <Text style={styles.emptyBody}>
                Écris un message pour parler à Sindia.
              </Text>
              <Text style={styles.emptyCap}>{API_BASE}</Text>
            </View>
          }
        />
        <ChatComposer
          value={draft}
          busy={busy}
          onChange={setDraft}
          onSend={send}
        />
      </KeyboardAvoidingView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  avoid: { flex: 1 },
  pad: { paddingHorizontal: space.lg },
  thread: { flex: 1 },
  threadContent: {
    paddingHorizontal: space.lg,
    paddingBottom: space.md,
    flexGrow: 1,
  },
  empty: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    paddingVertical: 80,
    gap: space.sm,
  },
  emptyTitle: { ...type.title1, color: colors.text },
  emptyBody: {
    ...type.body,
    color: colors.textDim,
    textAlign: 'center',
    maxWidth: 260,
  },
  emptyCap: { ...type.caption, color: colors.textFaint, marginTop: space.md },
});
