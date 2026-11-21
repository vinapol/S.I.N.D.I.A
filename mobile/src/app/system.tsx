import { useEffect, useState } from 'react';
import {
  ActivityIndicator, RefreshControl, ScrollView, StyleSheet, Text, View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import {
  deletePerceptionJob,
  getPerceptionJournal,
  getSystem,
  runPerceptionNow,
  upsertMachineJob,
  type PerceptionJournal,
} from '../../lib/client';
import { colors } from '../theme';
import MenuButton from '../components/MenuButton/MenuButton';
import Gauge from '../components/Gauge/Gauge';
import SectionHeader from '../components/SectionHeader/SectionHeader';
import JobRow from '../components/JobRow/JobRow';
import MeasureRow from '../components/MeasureRow/MeasureRow';
import PerceptionForm from '../components/PerceptionForm/PerceptionForm';

type Snap = Awaited<ReturnType<typeof getSystem>>;

// Onglet Système : machine backend + boucle perception (Phase 3).
export default function SystemScreen() {
  const [snap, setSnap] = useState<Snap | null>(null);
  const [journal, setJournal] = useState<PerceptionJournal | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [intervalleMin, setIntervalleMin] = useState('5');
  const [seuilRam, setSeuilRam] = useState('90');
  const [seuilCpu, setSeuilCpu] = useState('95');

  useEffect(() => {
    let active = true;
    async function poll() {
      try {
        const s = await getSystem();
        if (active) { setSnap(s); setError(''); }
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : 'échec');
      }
    }
    async function pollJournal() {
      try {
        const j = await getPerceptionJournal();
        if (active) setJournal(j);
      } catch { /* section optionnelle */ }
    }
    poll();
    pollJournal();
    const id = setInterval(() => { poll(); pollJournal(); }, 5000);
    return () => { active = false; clearInterval(id); };
  }, []);

  async function onRun() {
    setBusy(true);
    try {
      await runPerceptionNow();
      setJournal(await getPerceptionJournal());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'échec');
    } finally { setBusy(false); }
  }

  async function onSaveJob() {
    setBusy(true);
    try {
      const min = Math.max(1, Number(intervalleMin) * 60 || 300);
      const seuils: Record<string, number> = {};
      const cpu = Number(seuilCpu);
      const ram = Number(seuilRam);
      if (Number.isFinite(cpu)) seuils.cpu_pct = cpu;
      if (Number.isFinite(ram)) seuils.ram_pct = ram;
      await upsertMachineJob(min, seuils);
      setJournal(await getPerceptionJournal());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'échec');
    } finally { setBusy(false); }
  }

  async function onDelete(jobId: string) {
    setBusy(true);
    try {
      await deletePerceptionJob(jobId);
      setJournal(await getPerceptionJournal());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'échec');
    } finally { setBusy(false); }
  }

  const nbJobs = journal?.jobs.length ?? 0;

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <ScrollView
        contentContainerStyle={styles.scroll}
        refreshControl={<RefreshControl refreshing={busy} onRefresh={onRun} tintColor={colors.accent} />}
      >
        <View style={styles.titleRow}>
          <MenuButton />
          <SectionHeader variant="page">Système</SectionHeader>
        </View>
        <SectionHeader>Machine</SectionHeader>
        {error ? <Text style={styles.error}>{error}</Text> : null}
        {!snap ? (
          <ActivityIndicator color={colors.accent} />
        ) : (
          <Gauge label="CPU" pct={snap.cpu_pct} />
        )}
        {snap ? <Gauge label="RAM" pct={snap.ram_pct} /> : null}
        {snap && snap.swap_pct > 0 ? <Gauge label="Swap" pct={snap.swap_pct} /> : null}
        {snap ? <Gauge label="Disque" pct={snap.disk_pct} /> : null}
        {snap ? (
          <Text style={styles.meta}>
            charge(5 min) {snap.load5} · uptime {snap.uptime_h} h
          </Text>
        ) : null}

        <SectionHeader>
          Perception {nbJobs > 0 ? `· ${nbJobs} job(s)` : ''}
        </SectionHeader>
        {nbJobs > 0 ? journal?.jobs.map((j) => (
          <JobRow
            key={j.id}
            id={j.id}
            capteur={j.capteur}
            intervalle_s={j.intervalle_s}
            dernier_run={j.dernier_run}
            onDelete={onDelete}
          />
        )) : (
          <Text style={styles.meta}>aucun job capteur configuré</Text>
        )}
        <PerceptionForm
          intervalleMin={intervalleMin}
          seuilRam={seuilRam}
          seuilCpu={seuilCpu}
          busy={busy}
          onChange={(field, value) => {
            if (field === 'intervalleMin') setIntervalleMin(value);
            if (field === 'seuilRam') setSeuilRam(value);
            if (field === 'seuilCpu') setSeuilCpu(value);
          }}
          onSave={onSaveJob}
        />
        {journal && journal.mesures.length > 0 ? (
          <View>
            {journal.mesures.slice(0, 10).map((m) => (
              <MeasureRow key={m.id} mesure={m} />
            ))}
          </View>
        ) : null}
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
