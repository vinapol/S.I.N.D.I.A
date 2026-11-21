import { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import {
  decideRelationCandidate,
  listMemoryFacts,
  listRelationCandidates,
  resolveFact,
  type Fact,
  type RelationCandidate,
} from '../../lib/client';
import { colors } from '../theme';
import MenuButton from '../components/MenuButton/MenuButton';
import SectionHeader from '../components/SectionHeader/SectionHeader';
import FactRow from '../components/FactRow/FactRow';
import CandidateRow from '../components/CandidateRow/CandidateRow';

// Onglet Mémoire : faits datés (Phase 1), conflits + trancher (Phase 2),
// file de validation des relations (Phase 2 bis).
export default function MemoryScreen() {
  const [facts, setFacts] = useState<Fact[]>([]);
  const [candidates, setCandidates] = useState<RelationCandidate[]>([]);
  const [onlyConflit, setOnlyConflit] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  // Récupération sans toucher à `busy` : appelée depuis les effets
  // (setState purement asynchrone) ou derrière refresh() pour l'action.
  const fetchAll = useCallback(async (showConflits: boolean) => {
    const [f, c] = await Promise.all([
      listMemoryFacts({ conflit: showConflits ? true : undefined }),
      listRelationCandidates('pending'),
    ]);
    setFacts(f);
    setCandidates(c);
    setError('');
  }, []);

  async function refresh(showConflits: boolean) {
    setBusy(true);
    try {
      await fetchAll(showConflits);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'échec');
    } finally {
      setBusy(false);
      setLoaded(true);
    }
  }

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [f, c] = await Promise.all([
          listMemoryFacts({ conflit: onlyConflit ? true : undefined }),
          listRelationCandidates('pending'),
        ]);
        if (active) { setFacts(f); setCandidates(c); setError(''); }
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : 'échec');
      } finally {
        if (active) setLoaded(true);
      }
    })();
    return () => { active = false; };
  }, [onlyConflit]);

  async function onResolve(factId: string) {
    setBusy(true);
    try {
      const r = await resolveFact(factId);
      if (!r?.ok) throw new Error(r?.error ?? 'échec du trancher');
      await fetchAll(onlyConflit);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'échec');
    } finally {
      setBusy(false);
    }
  }

  async function onDecide(candidateId: string, accept: boolean) {
    setBusy(true);
    try {
      const r = await decideRelationCandidate(candidateId, accept);
      if (!r?.ok) throw new Error(r?.error ?? 'échec de la décision');
      await fetchAll(onlyConflit);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'échec');
    } finally {
      setBusy(false);
    }
  }

  const nbPending = candidates.length;

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <ScrollView
        contentContainerStyle={styles.scroll}
        refreshControl={
          <RefreshControl refreshing={busy} onRefresh={() => refresh(onlyConflit)} tintColor={colors.accent} />
        }
      >
        {error ? <Text style={styles.error}>{error}</Text> : null}

        <View style={styles.titleRow}>
          <MenuButton />
          <Text style={styles.title}>Mémoire</Text>
        </View>

        <SectionHeader>
          À valider {nbPending > 0 ? `· ${nbPending}` : ''}
        </SectionHeader>
        {nbPending > 0 ? candidates.map((c) => (
          <CandidateRow key={c.id} candidate={c} busy={busy} onDecide={onDecide} />
        )) : (
          <Text style={styles.meta}>aucune relation en attente de validation</Text>
        )}

        <SectionHeader>Faits</SectionHeader>
        <View style={styles.row}>
          <Text style={styles.meta}>{facts.length} fait(s) vivant(s)</Text>
          <Pressable
            onPress={() => setOnlyConflit((v) => !v)}
            style={[styles.toggle, onlyConflit && styles.toggleOn]}
          >
            <Text style={[styles.toggleTxt, onlyConflit && styles.toggleTxtOn]}>
              conflits seuls
            </Text>
          </Pressable>
        </View>
        {!loaded || (busy && facts.length === 0) ? (
          <ActivityIndicator color={colors.accent} />
        ) : null}
        {loaded && facts.length === 0 ? (
          <Text style={styles.meta}>aucun fait</Text>
        ) : null}
        {facts.map((f) => (
          <FactRow key={f.id} fact={f} onResolve={onResolve} />
        ))}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  scroll: { padding: 16, gap: 10 },
  error: { color: colors.danger, fontSize: 12 },
  titleRow: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  title: { color: colors.text, fontSize: 20, fontWeight: '700', letterSpacing: 1, flex: 1 },
  meta: { color: colors.textDim, fontSize: 12 },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  toggle: {
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: 8,
    paddingVertical: 4,
    paddingHorizontal: 10,
  },
  toggleOn: { borderColor: colors.accent },
  toggleTxt: { color: colors.textDim, fontSize: 12 },
  toggleTxtOn: { color: colors.accent, fontWeight: '700' },
});
