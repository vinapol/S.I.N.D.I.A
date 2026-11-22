import { useEffect, useState } from 'react';
import {
  ActivityIndicator, RefreshControl, ScrollView, StyleSheet, Text, View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import {
  decideAction,
  getCausalJournal,
  getPendingActions,
  type CausalAction,
  type CausalJournal,
} from '../../lib/client';
import { colors } from '../theme';
import MenuButton from '../components/MenuButton/MenuButton';
import SectionHeader from '../components/SectionHeader/SectionHeader';
import ActionRow from '../components/ActionRow/ActionRow';
import RuleRow from '../components/RuleRow/RuleRow';
import PredictionRow from '../components/PredictionRow/PredictionRow';

// Onglet Causalité (Phase 4) : file d'actions à valider (rien ne part sans
// confirmation) + journal des règles et prédictions.
export default function CausaliteScreen() {
  const [actions, setActions] = useState<CausalAction[] | null>(null);
  const [journal, setJournal] = useState<CausalJournal | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    async function poll() {
      try {
        const [a, j] = await Promise.all([getPendingActions(), getCausalJournal()]);
        if (active) { setActions(a); setJournal(j); setError(''); }
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : 'échec');
      }
    }
    poll();
    const id = setInterval(poll, 5000);
    return () => { active = false; clearInterval(id); };
  }, []);

  async function onRefresh() {
    setBusy(true);
    try {
      const [a, j] = await Promise.all([getPendingActions(), getCausalJournal()]);
      setActions(a);
      setJournal(j);
      setError('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'échec');
    } finally {
      setBusy(false);
    }
  }

  async function onDecide(actionId: string, approuve: boolean) {
    setBusy(true);
    try {
      await decideAction(actionId, approuve);
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'échec');
    } finally {
      setBusy(false);
    }
  }

  const nbEnAttente = actions?.length ?? 0;

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <ScrollView
        contentContainerStyle={styles.scroll}
        refreshControl={<RefreshControl refreshing={busy} onRefresh={onRefresh} tintColor={colors.accent} />}
      >
        <View style={styles.titleRow}>
          <MenuButton />
          <SectionHeader variant="page">Causalité</SectionHeader>
        </View>
        {error ? <Text style={styles.error}>{error}</Text> : null}

        <SectionHeader>
          À valider {nbEnAttente > 0 ? `· ${nbEnAttente} action(s)` : ''}
        </SectionHeader>
        {actions === null && !error ? (
          <ActivityIndicator color={colors.accent} />
        ) : nbEnAttente === 0 ? (
          <Text style={styles.meta}>aucune action en attente</Text>
        ) : (
          actions?.map((a) => (
            <ActionRow key={a.id} action={a} busy={busy} onDecide={onDecide} />
          ))
        )}

        <SectionHeader>
          Règles {journal && journal.regles.length > 0 ? `· ${journal.regles.length}` : ''}
        </SectionHeader>
        {journal && journal.regles.length > 0 ? (
          journal.regles.map((r) => <RuleRow key={r.id} regle={r} />)
        ) : (
          <Text style={styles.meta}>aucune règle</Text>
        )}

        <SectionHeader>
          Prédictions {journal && journal.predictions.length > 0 ? `· ${journal.predictions.length}` : ''}
        </SectionHeader>
        {journal && journal.predictions.length > 0 ? (
          journal.predictions.slice(0, 10).map((p) => (
            <PredictionRow key={p.id} prediction={p} />
          ))
        ) : (
          <Text style={styles.meta}>aucune prédiction</Text>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  scroll: { padding: 16, gap: 10 },
  titleRow: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  error: { color: colors.danger, fontSize: 12 },
  meta: { color: colors.textDim, fontSize: 12 },
});
