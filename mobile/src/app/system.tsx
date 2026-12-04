import { useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Accelerometer } from 'expo-sensors';
import {
  deletePerceptionJob,
  getPerceptionJournal,
  getSystem,
  physPhoneSample,
  physPhoneStatus,
  runPerceptionNow,
  upsertMachineJob,
  type PerceptionJournal,
} from '../../lib/client';
import { colors, space, type } from '../theme';
import { usePhysicalSensors } from '../lib/physicalSensors';
import NavHeader from '../components/ui/NavHeader';
import Gauge from '../components/Gauge/Gauge';
import SectionHeader from '../components/SectionHeader/SectionHeader';
import JobRow from '../components/JobRow/JobRow';
import MeasureRow from '../components/MeasureRow/MeasureRow';
import PerceptionForm from '../components/PerceptionForm/PerceptionForm';

type Snap = Awaited<ReturnType<typeof getSystem>>;

// Onglet Système : machine backend + boucle perception (Phase 3) + IMU phys.
export default function SystemScreen() {
  const [snap, setSnap] = useState<Snap | null>(null);
  const [journal, setJournal] = useState<PerceptionJournal | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [intervalleMin, setIntervalleMin] = useState('5');
  const [seuilRam, setSeuilRam] = useState('90');
  const [seuilCpu, setSeuilCpu] = useState('95');
  const [imuOn, setImuOn] = useState(false);
  const [imuLine, setImuLine] = useState('');
  const imuBuf = useRef<Array<{ ax: number; ay: number; az: number; ts: string }>>([]);
  const imuOnRef = useRef(false);
  imuOnRef.current = imuOn;
  const [mondeOn, setMondeOn] = useState(false); // opt-in, éteint par défaut
  const monde = usePhysicalSensors(mondeOn);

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

  useEffect(() => {
    if (!imuOn) return;
    let sub: { remove: () => void } | null = null;
    let flushId: ReturnType<typeof setInterval> | null = null;
    let cancelled = false;

    async function start() {
      try {
        Accelerometer.setUpdateInterval(200);
        sub = Accelerometer.addListener((data) => {
          imuBuf.current.push({
            ax: data.x,
            ay: data.y,
            az: data.z,
            ts: new Date().toISOString(),
          });
          if (imuBuf.current.length > 40) {
            imuBuf.current.splice(0, imuBuf.current.length - 40);
          }
        });
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : 'IMU indisponible');
          setImuOn(false);
        }
        return;
      }

      flushId = setInterval(() => {
        if (!imuOnRef.current || cancelled) return;
        const batch = imuBuf.current.splice(0, imuBuf.current.length);
        if (!batch.length) return;
        void physPhoneSample(batch, { symbolize: true })
          .then(async (out) => {
            const tilt = out.last?.tilt != null ? Number(out.last.tilt).toFixed(2) : '?';
            setImuLine(`n=${out.n_total ?? '?'} tilt=${tilt}`);
          })
          .catch((e) => {
            setError(e instanceof Error ? e.message : 'échec IMU');
            setImuOn(false);
          });
      }, 1500);
    }
    void start();

    return () => {
      cancelled = true;
      sub?.remove();
      if (flushId) clearInterval(flushId);
      const leftover = imuBuf.current.splice(0, imuBuf.current.length);
      if (leftover.length) {
        void physPhoneSample(leftover, { symbolize: true }).catch(() => undefined);
      }
    };
  }, [imuOn]);

  async function onImuToggle() {
    if (imuOn) {
      setImuOn(false);
      setImuLine('');
      return;
    }
    try {
      const st = await physPhoneStatus({ limit: 1 });
      setImuLine(st.n_samples != null ? `prêt · ${st.n_samples} samples` : 'prêt');
    } catch {
      setImuLine('prêt');
    }
    setImuOn(true);
  }

  const nbJobs = journal?.jobs.length ?? 0;

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <ScrollView
        contentContainerStyle={styles.scroll}
        refreshControl={<RefreshControl refreshing={busy} onRefresh={onRun} tintColor={colors.accent} />}
      >
        <NavHeader title="Système" subtitle="Machine et perception" />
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

        <SectionHeader>Physique · téléphone</SectionHeader>
        <Pressable
          onPress={() => { void onImuToggle(); }}
          style={[styles.imuBtn, imuOn && styles.imuBtnOn]}
          disabled={busy}
        >
          <Text style={styles.imuBtnText}>
            {imuOn ? 'IMU ON — appuyer pour stop' : 'Démarrer IMU → __phys'}
          </Text>
        </Pressable>
        {imuLine ? <Text style={styles.meta}>{imuLine}</Text> : null}

        <SectionHeader>Capteurs → monde</SectionHeader>
        <Pressable
          onPress={() => setMondeOn((v) => !v)}
          style={[styles.imuBtn, mondeOn && styles.imuBtnOn]}
        >
          <Text style={styles.imuBtnText}>
            {mondeOn ? 'Capteurs ON (lot / 5 s) — appuyer pour stop' : 'Partager IMU, baromètre, GPS avec SINDIA'}
          </Text>
        </Pressable>
        {mondeOn ? (
          <Text style={styles.meta}>
            {monde.sent} lot(s) · GPS {monde.gps}
            {monde.lastSentAt ? ` · dernier ${new Date(monde.lastSentAt).toLocaleTimeString()}` : ''}
          </Text>
        ) : null}
        {mondeOn && monde.error ? <Text style={styles.error}>{monde.error}</Text> : null}
        {mondeOn ? monde.facts.map((f) => (
          <Text key={f.args.join('.')} style={styles.meta}>
            {f.args[1]} = {f.value} · {Math.round(f.confidence * 100)} % · {Math.round(f.ttl_s)} s
          </Text>
        )) : null}
        {mondeOn ? monde.contradictions.map((c, i) => (
          <Text key={`c${i}`} style={styles.error}>⚠ {c.detail}</Text>
        )) : null}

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
  scroll: { paddingHorizontal: space.lg, paddingBottom: space.xxl, gap: space.sm },
  error: { color: colors.danger, fontSize: 13 },
  meta: { ...type.footnote, color: colors.textDim, paddingHorizontal: space.md },
  imuBtn: {
    marginHorizontal: space.md,
    paddingVertical: space.sm,
    paddingHorizontal: space.md,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.panel,
  },
  imuBtnOn: { borderColor: colors.accent },
  imuBtnText: { ...type.footnote, color: colors.text },
});
