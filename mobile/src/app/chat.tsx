import { useCallback, useState } from 'react';
import {
  ActivityIndicator,
  FlatList,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { StatusBar } from 'expo-status-bar';
import {
  API_BASE,
  chat,
  deleteSession,
  getSession,
  listSessions,
  newSessionId,
  type SessionSummary,
} from '../../lib/client';
import { colors, radius, space, type } from '../theme';
import Screen from '../components/ui/Screen';
import NavHeader from '../components/ui/NavHeader';
import MessageBubble from '../components/MessageBubble/MessageBubble';
import ChatComposer from '../components/ChatComposer/ChatComposer';

type Message = { role: 'user' | 'bot'; text: string };

function turnsToMessages(
  turns: Array<{ role: string; content: string }>,
): Message[] {
  const out: Message[] = [];
  for (const t of turns || []) {
    const role = t.role === 'user' || t.role === 'human' ? 'user' : 'bot';
    const text = (t.content || '').trim();
    if (!text) continue;
    out.push({ role, text });
  }
  return out;
}

export default function ChatScreen() {
  const [sessionId, setSessionId] = useState(() => newSessionId());
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [sessionsBusy, setSessionsBusy] = useState(false);
  const [sessionTitle, setSessionTitle] = useState('Nouvelle conversation');

  const refreshSessions = useCallback(async () => {
    setSessionsBusy(true);
    try {
      setSessions(await listSessions());
    } catch {
      setSessions([]);
    } finally {
      setSessionsBusy(false);
    }
  }, []);

  async function openPicker() {
    setPickerOpen(true);
    await refreshSessions();
  }

  async function loadSession(id: string, title?: string) {
    setBusy(true);
    try {
      const detail = await getSession(id);
      setSessionId(detail.id);
      setSessionTitle(detail.title || title || 'Conversation');
      setMessages(turnsToMessages(detail.turns || []));
      setPickerOpen(false);
    } catch (e) {
      setMessages([
        {
          role: 'bot',
          text: e instanceof Error ? e.message : 'session introuvable',
        },
      ]);
    } finally {
      setBusy(false);
    }
  }

  function startNewChat() {
    setSessionId(newSessionId());
    setMessages([]);
    setSessionTitle('Nouvelle conversation');
    setDraft('');
    setPickerOpen(false);
  }

  async function removeSession(id: string) {
    try {
      await deleteSession(id);
      if (id === sessionId) startNewChat();
      await refreshSessions();
    } catch {
      /* ignore */
    }
  }

  async function send() {
    const message = draft.trim();
    if (!message || busy) return;
    setDraft('');
    setMessages((m) => [...m, { role: 'user', text: message }]);
    if (sessionTitle === 'Nouvelle conversation') {
      setSessionTitle(message.slice(0, 48));
    }
    setBusy(true);
    try {
      const r = await chat(message, { session_id: sessionId });
      if (r.session_id && r.session_id !== sessionId) {
        setSessionId(r.session_id);
      }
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
            subtitle={sessionTitle}
            showAvatar
          />
          <View style={styles.toolbar}>
            <Pressable
              style={styles.toolBtn}
              onPress={openPicker}
              accessibilityLabel="Conversations"
            >
              <Text style={styles.toolBtnText}>Conversations</Text>
            </Pressable>
            <Pressable
              style={styles.toolBtn}
              onPress={startNewChat}
              accessibilityLabel="Nouveau chat"
            >
              <Text style={styles.toolBtnText}>Nouveau</Text>
            </Pressable>
          </View>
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

      <Modal
        visible={pickerOpen}
        animationType="slide"
        presentationStyle="pageSheet"
        onRequestClose={() => setPickerOpen(false)}
      >
        <View style={styles.modal}>
          <View style={styles.modalHead}>
            <Text style={styles.modalTitle}>Conversations</Text>
            <Pressable onPress={() => setPickerOpen(false)} hitSlop={12}>
              <Text style={styles.modalClose}>Fermer</Text>
            </Pressable>
          </View>
          <Pressable style={styles.newRow} onPress={startNewChat}>
            <Text style={styles.newRowText}>+ Nouvelle conversation</Text>
          </Pressable>
          {sessionsBusy ? (
            <ActivityIndicator color={colors.accent} style={{ marginTop: 24 }} />
          ) : (
            <FlatList
              data={sessions}
              keyExtractor={(s) => s.id}
              contentContainerStyle={{ paddingBottom: 40 }}
              ListEmptyComponent={
                <Text style={styles.emptyList}>Aucune conversation encore.</Text>
              }
              renderItem={({ item }) => (
                <View style={styles.sessionRow}>
                  <Pressable
                    style={styles.sessionMain}
                    onPress={() => void loadSession(item.id, item.title)}
                  >
                    <Text style={styles.sessionTitle} numberOfLines={1}>
                      {item.title || 'Sans titre'}
                    </Text>
                    {item.preview ? (
                      <Text style={styles.sessionPreview} numberOfLines={2}>
                        {item.preview}
                      </Text>
                    ) : null}
                  </Pressable>
                  <Pressable
                    onPress={() => void removeSession(item.id)}
                    hitSlop={8}
                    accessibilityLabel="Supprimer"
                  >
                    <Text style={styles.sessionDelete}>Suppr.</Text>
                  </Pressable>
                </View>
              )}
            />
          )}
        </View>
      </Modal>
    </Screen>
  );
}

const styles = StyleSheet.create({
  avoid: { flex: 1 },
  pad: { paddingHorizontal: space.lg },
  toolbar: {
    flexDirection: 'row',
    gap: space.sm,
    marginBottom: space.sm,
  },
  toolBtn: {
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    borderRadius: radius.pill,
    backgroundColor: colors.accentSoft,
  },
  toolBtnText: {
    ...type.footnote,
    color: colors.accent,
    fontWeight: '600',
  },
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
  modal: {
    flex: 1,
    backgroundColor: colors.bg,
    paddingTop: space.xl,
    paddingHorizontal: space.lg,
  },
  modalHead: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: space.md,
  },
  modalTitle: { ...type.title2, color: colors.text },
  modalClose: { ...type.body, color: colors.accent, fontWeight: '600' },
  newRow: {
    paddingVertical: space.md,
    marginBottom: space.sm,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.hairline,
  },
  newRowText: { ...type.headline, color: colors.accent },
  emptyList: {
    ...type.body,
    color: colors.textDim,
    textAlign: 'center',
    marginTop: 40,
  },
  sessionRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingVertical: space.md,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.hairline,
  },
  sessionMain: { flex: 1, minWidth: 0 },
  sessionTitle: { ...type.headline, color: colors.text },
  sessionPreview: { ...type.footnote, color: colors.textDim, marginTop: 2 },
  sessionDelete: { ...type.footnote, color: colors.danger },
});
