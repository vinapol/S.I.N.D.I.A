import { Component, useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { CameraView, useCameraPermissions } from 'expo-camera';
import {
  AudioModule,
  RecordingPresets,
  createAudioPlayer,
  setAudioModeAsync,
  useAudioRecorder,
  useAudioRecorderState,
} from 'expo-audio';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Accelerometer, DeviceMotion } from 'expo-sensors';
import {
  absoluteUrl,
  chat,
  newSessionId,
  physPhoneSample,
  synthesizeSpeech,
  transcribeAudio,
  visionCommit,
  visionObserve,
  visionTrack,
} from '../../lib/client';
import { colors, radius, space, type } from '../theme';
import MenuButton from '../components/MenuButton/MenuButton';
import AvatarGLB from '../components/AvatarGLB/AvatarGLB';
import VisionHud, {
  type VisionDetection,
} from '../components/VisionHud/VisionHud';

/** Empêche un crash 3D de faire tomber toute la scène Live. */
class AvatarBoundary extends Component<
  { children: ReactNode },
  { broken: boolean }
> {
  state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  componentDidCatch(err: unknown) {
    console.warn('[Live] avatar boundary', err);
  }

  render() {
    if (this.state.broken) {
      return (
        <View style={styles.avatarFallback} pointerEvents="none">
          <Text style={styles.avatarFallbackText}>3D off</Text>
        </View>
      );
    }
    return this.props.children;
  }
}

/** Boucle Live : relance dès que possible, avec un plancher anti-spam. */
const VISION_MIN_GAP_MS = 1_600;

type Phase = 'idle' | 'listening' | 'thinking' | 'speaking';

export default function LiveCameraScreen() {
  const insets = useSafeAreaInsets();
  const cameraRef = useRef<CameraView>(null);
  const [permission, requestPermission] = useCameraPermissions();
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY);
  const recorderState = useAudioRecorderState(recorder);

  const [facing, setFacing] = useState<'back' | 'front'>('back');
  const [sessionId] = useState(() => newSessionId());
  const [trackId] = useState(() => `trk-${Date.now().toString(36)}`);
  const [phase, setPhase] = useState<Phase>('idle');
  const [caption, setCaption] = useState('');
  const [detections, setDetections] = useState<VisionDetection[]>([]);
  const [visionMode, setVisionMode] = useState<string | null>(null);
  const [visionWarning, setVisionWarning] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [liveOn, setLiveOn] = useState(true);
  const [cameraReady, setCameraReady] = useState(false);
  const [lastObsId, setLastObsId] = useState<string | null>(null);
  const [savingGraph, setSavingGraph] = useState(false);
  const [tiltLabel, setTiltLabel] = useState<string | null>(null);

  const visionBusy = useRef(false);
  const voiceBusy = useRef(false);
  const phaseRef = useRef<Phase>('idle');
  const playerRef = useRef<ReturnType<typeof createAudioPlayer> | null>(null);
  const imuBuf = useRef<Array<Record<string, unknown>>>([]);
  const lastAttitude = useRef<{ pitch?: number; roll?: number; tilt?: number }>(
    {},
  );
  phaseRef.current = phase;

  const flushImu = useCallback(
    async (opts: { obs_id?: string | null; symbolize?: boolean } = {}) => {
      const batch = imuBuf.current.splice(0, imuBuf.current.length);
      if (!batch.length && !opts.obs_id) return;
      const samples = batch.length
        ? batch
        : [
            {
              capteur: 'phone_orient',
              ...lastAttitude.current,
              ts: new Date().toISOString(),
            },
          ];
      try {
        await physPhoneSample(samples, {
          symbolize: Boolean(opts.symbolize),
          obs_id: opts.obs_id,
        });
      } catch {
        /* soft — backend offline */
      }
    },
    [],
  );

  useEffect(() => {
    void (async () => {
      await AudioModule.requestRecordingPermissionsAsync();
      await setAudioModeAsync({
        playsInSilentMode: true,
        allowsRecording: true,
      });
    })();
    return () => {
      try {
        playerRef.current?.remove?.();
      } catch {
        /* ignore */
      }
      playerRef.current = null;
    };
  }, []);

  // Capteurs téléphone → backend (IMU / orientation), hors DigitalState
  useEffect(() => {
    if (!liveOn) return;
    let cancelled = false;
    const subs: Array<{ remove: () => void }> = [];
    void (async () => {
      try {
        Accelerometer.setUpdateInterval(100);
        DeviceMotion.setUpdateInterval(100);
        subs.push(
          Accelerometer.addListener((d) => {
            if (cancelled) return;
            imuBuf.current.push({
              capteur: 'phone_imu',
              ax: d.x,
              ay: d.y,
              az: d.z,
              ts: new Date().toISOString(),
            });
            if (imuBuf.current.length > 40) {
              imuBuf.current.splice(0, imuBuf.current.length - 40);
            }
          }),
        );
        subs.push(
          DeviceMotion.addListener((d) => {
            if (cancelled) return;
            const rot = d.rotation || {};
            const pitch = typeof rot.beta === 'number' ? rot.beta : undefined;
            const roll = typeof rot.gamma === 'number' ? rot.gamma : undefined;
            const yaw = typeof rot.alpha === 'number' ? rot.alpha : undefined;
            const tilt =
              pitch != null && roll != null
                ? Math.hypot(pitch, roll)
                : pitch != null
                  ? Math.abs(pitch)
                  : undefined;
            lastAttitude.current = { pitch, roll, tilt };
            if (tilt != null) {
              const band =
                tilt > 0.7 ? 'fort' : tilt > 0.35 ? 'moyen' : 'faible';
              setTiltLabel(`tilt ${band}`);
            }
            imuBuf.current.push({
              capteur: 'phone_orient',
              pitch,
              roll,
              yaw,
              tilt,
              ax: d.accelerationIncludingGravity?.x,
              ay: d.accelerationIncludingGravity?.y,
              az: d.accelerationIncludingGravity?.z,
              ts: new Date().toISOString(),
            });
          }),
        );
      } catch (e) {
        console.warn('[Live] sensors unavailable', e);
      }
    })();
    const flushTimer = setInterval(() => {
      if (!cancelled) void flushImu({ symbolize: false });
    }, 1200);
    return () => {
      cancelled = true;
      clearInterval(flushTimer);
      for (const s of subs) {
        try {
          s.remove();
        } catch {
          /* ignore */
        }
      }
    };
  }, [liveOn, flushImu]);

  const stopSpeech = useCallback(() => {
    try {
      playerRef.current?.pause();
      playerRef.current?.remove();
    } catch {
      /* ignore */
    }
    playerRef.current = null;
  }, []);

  const playAudioUrl = useCallback(
    async (url: string) => {
      stopSpeech();
      const player = createAudioPlayer(url);
      playerRef.current = player;
      setPhase('speaking');
      player.play();
      await new Promise<void>((resolve) => {
        const started = Date.now();
        const tick = () => {
          const p = playerRef.current;
          if (!p) {
            resolve();
            return;
          }
          const nearEnd =
            p.isLoaded &&
            p.duration > 0 &&
            p.currentTime >= Math.max(0, p.duration - 0.2);
          const stopped = !p.playing && p.currentTime > 0.25;
          if (nearEnd || stopped || Date.now() - started > 120_000) {
            resolve();
            return;
          }
          setTimeout(tick, 200);
        };
        setTimeout(tick, 400);
      });
      stopSpeech();
      setPhase('idle');
      setCaption('');
    },
    [stopSpeech],
  );

  const speakText = useCallback(
    async (text: string, audioUrl?: string | null) => {
      const url = audioUrl
        ? absoluteUrl(audioUrl)
        : await synthesizeSpeech(text).catch(() => null);
      if (url) {
        await playAudioUrl(url);
        return;
      }
      setPhase('idle');
    },
    [playAudioUrl],
  );

  const tickVision = useCallback(async () => {
    if (!liveOn || !cameraReady || visionBusy.current || voiceBusy.current) {
      return false;
    }
    const p = phaseRef.current;
    // Continuer pendant speaking pour rester « en direct » ; pause micro seulement
    if (p === 'listening' || p === 'thinking') return false;
    const cam = cameraRef.current;
    if (!cam) return false;
    visionBusy.current = true;
    const started = Date.now();
    try {
      // Qualité réelle (sans skipProcessing) : les frames « fast » étaient
      // souvent grises/vides → YOLO 0 détection → pas de tracking à l’écran.
      const shot = await cam.takePictureAsync({
        quality: 0.35,
        shutterSound: false,
        exif: true,
      });
      if (!shot?.uri) {
        setErr('capture caméra vide');
        return false;
      }

      const out = await visionObserve(shot.uri, {
        filename: `scene-bureau-${Date.now()}.jpg`,
        track_id: trackId,
        analyze: true,
        // Live = suivi YOLO+DeepSORT seulement ; graphe via « Enreg. »
        propose: false,
      });
      if (!out?.ok) {
        setErr(String(out?.error || 'observe refusé'));
        return false;
      }
      if (out.obs_id) {
        const oid = String(out.obs_id);
        setLastObsId(oid);
        // Pont vision ↔ attitude téléphone → faits symboliques
        void flushImu({ obs_id: oid, symbolize: true });
      }
      const analysis = (out.analysis || {}) as {
        ok?: boolean;
        mode?: string;
        warning?: string;
        error?: string;
        labels?: Array<{
          label?: string;
          score?: number;
          box?: VisionDetection['box'];
          objet_id?: string;
          deepsort_id?: number;
        }>;
      };
      const mode = analysis.mode || null;
      setVisionMode(mode);
      setVisionWarning(analysis.warning || null);
      const labs = analysis.labels || [];
      const next: VisionDetection[] = labs
        .map((l) => ({
          label: String(l.label || '').trim(),
          score: typeof l.score === 'number' ? l.score : undefined,
          box: l.box ?? null,
          objetId: l.objet_id ? String(l.objet_id) : null,
        }))
        .filter((l) => l.label && l.label.toLowerCase() !== 'objet')
        .slice(0, 12);

      if (
        analysis.ok === false ||
        (mode && /stub|empty|error/i.test(mode)) ||
        !next.length
      ) {
        // Garder le dernier tracking visible (ne pas vider l’HUD)
        if (next.length) setDetections(next);
        // Erreur soft : pas de spam si frame ratée
        if (!next.length && mode === 'error') {
          setVisionWarning(
            String(analysis.error || analysis.warning || 'frame sans détection'),
          );
        }
        return false;
      }

      setErr(null);
      setDetections(next);
      // Persiste chaque détection (box + élément graphe) côté tracks
      await Promise.all(
        next.slice(0, 4).map(async (d) => {
          try {
            const boxArr = Array.isArray(d.box)
              ? (d.box as number[]).slice(0, 4).map(Number)
              : undefined;
            await visionTrack(`${trackId}:${d.label}`, {
              label: d.label,
              score: Number(d.score ?? 0.75),
              box: boxArr,
              objet_id: d.objetId || undefined,
            });
          } catch {
            /* ignore */
          }
        }),
      );
      return true;
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'vision échouée');
      return false;
    } finally {
      visionBusy.current = false;
      void started;
    }
  }, [liveOn, cameraReady, trackId, flushImu]);

  useEffect(() => {
    if (!permission?.granted || !liveOn || !cameraReady) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const loop = async () => {
      if (cancelled) return;
      const t0 = Date.now();
      await tickVision();
      if (cancelled) return;
      const wait = Math.max(VISION_MIN_GAP_MS - (Date.now() - t0), 120);
      timer = setTimeout(() => {
        void loop();
      }, wait);
    };

    timer = setTimeout(() => {
      void loop();
    }, 400);

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [permission?.granted, liveOn, cameraReady, tickVision]);

  const saveToGraph = useCallback(async () => {
    if (savingGraph) return;
    setSavingGraph(true);
    setErr(null);
    try {
      // Capture + analyse avec écriture graphe (YOLO classifie → graphe)
      if (cameraReady && cameraRef.current) {
        const shot = await cameraRef.current.takePictureAsync({
          quality: 0.4,
          shutterSound: false,
          exif: true,
        });
        if (shot?.uri) {
          const out = await visionObserve(shot.uri, {
            filename: `save-bureau-${Date.now()}.jpg`,
            track_id: trackId,
            analyze: true,
            propose: true,
          });
          if (out?.obs_id) setLastObsId(String(out.obs_id));
          const analysis = (out?.analysis || {}) as {
            ok?: boolean;
            labels?: Array<{ label?: string }>;
            error?: string;
          };
          const labs = (analysis.labels || [])
            .map((l) => String(l.label || '').trim())
            .filter(Boolean);
          if (analysis.ok === false && !labs.length) {
            throw new Error(analysis.error || 'classification échouée');
          }
          setCaption(
            labs.length
              ? `Enregistré sur le graphe : ${labs.slice(0, 5).join(', ')}`
              : 'Scène enregistrée sur le graphe',
          );
          return;
        }
      }
      // Repli : commit de la dernière obs Live
      const committed = await visionCommit({
        obs_id: lastObsId || undefined,
      });
      const labs = ((committed.labels || []) as Array<{ label?: string }>)
        .map((l) => String(l.label || '').trim())
        .filter(Boolean);
      setCaption(
        labs.length
          ? `Enregistré sur le graphe : ${labs.slice(0, 5).join(', ')}`
          : 'Scène enregistrée sur le graphe',
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'échec enregistrement');
    } finally {
      setSavingGraph(false);
    }
  }, [savingGraph, cameraReady, trackId, lastObsId]);

  async function startListen() {
    if (voiceBusy.current || recorderState.isRecording) return;
    setErr(null);
    stopSpeech();
    try {
      await recorder.prepareToRecordAsync();
      recorder.record();
      setPhase('listening');
      setCaption('Je t’écoute… relâche pour envoyer');
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'micro indisponible');
      setPhase('idle');
    }
  }

  async function stopListenAndTalk() {
    if (!recorderState.isRecording && phase !== 'listening') return;
    voiceBusy.current = true;
    setPhase('thinking');
    setCaption('Je réfléchis…');
    try {
      await recorder.stop();
      const uri = recorder.uri;
      if (!uri) throw new Error('enregistrement vide');

      const stt = await transcribeAudio(uri, { language: 'fr' });
      if (!stt.ok || !stt.text) {
        throw new Error(stt.error || 'rien entendu');
      }
      setCaption(`Toi : ${stt.text}`);

      // « enregistre / sauve sur le graphe » → YOLO + graphe, pas le chat
      if (/enregistr|sauve.*(graph|graphe)|classifi/i.test(stt.text)) {
        setPhase('idle');
        await saveToGraph();
        return;
      }

      const reply = await chat(stt.text, {
        session_id: sessionId,
        voice: true,
      });
      const text =
        reply.result?.reply ||
        reply.result?.message ||
        'Je n’ai pas de réponse.';
      setCaption(text);
      await speakText(text, reply.audio_url);
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'échec vocal');
      setPhase('idle');
      setCaption('');
    } finally {
      voiceBusy.current = false;
    }
  }

  if (!permission) {
    return (
      <View style={[styles.fill, styles.center]}>
        <ActivityIndicator color={colors.accent} />
      </View>
    );
  }

  if (!permission.granted) {
    return (
      <View style={[styles.fill, styles.center, { padding: space.xl }]}>
        <Text style={styles.permTitle}>Caméra requise</Text>
        <Text style={styles.permBody}>
          SINDIA observe en direct et discute à la voix.
        </Text>
        <Pressable style={styles.primaryBtn} onPress={() => void requestPermission()}>
          <Text style={styles.primaryBtnText}>Autoriser</Text>
        </Pressable>
      </View>
    );
  }

  const micActive = phase === 'listening' || recorderState.isRecording;
  const phaseLabel =
    phase === 'listening'
      ? 'Écoute'
      : phase === 'thinking'
        ? '…'
        : phase === 'speaking'
          ? 'Parle'
          : 'Prête';
  const topHudInset = insets.top + 64;

  return (
    <View style={styles.fill}>
      <StatusBar style="light" />
      <CameraView
        ref={cameraRef}
        style={StyleSheet.absoluteFill}
        facing={facing}
        mode="picture"
        animateShutter={false}
        onCameraReady={() => setCameraReady(true)}
      />

      {/* Voile bas pour lisibilité */}
      <View style={styles.bottomScrim} pointerEvents="none" />

      {/* Labels objets détectés — overlay caméra */}
      <VisionHud
        detections={detections}
        topInset={topHudInset}
        mode={visionMode}
        warning={visionWarning}
      />

      {/* Top bar */}
      <View style={[styles.topBar, { paddingTop: insets.top + 8 }]}>
        <View style={styles.menuWrap}>
          <MenuButton />
        </View>
        <View style={styles.topMeta}>
          <Text style={styles.topTitle}>SINDIA Live</Text>
          <Text style={styles.topSub} numberOfLines={1}>
            {detections.length
              ? `${detections
                  .map((d) => d.label)
                  .slice(0, 3)
                  .join(', ')}${
                  detections.length > 3 ? ` +${detections.length - 3}` : ''
                }${visionMode ? ` · ${visionMode}` : ''}${
                  tiltLabel ? ` · ${tiltLabel}` : ''
                } · ${phaseLabel}`
              : liveOn
                ? `Analyse…${visionMode ? ` · ${visionMode}` : ''}${
                    tiltLabel ? ` · ${tiltLabel}` : ''
                  } · ${phaseLabel}`
                : `Pause · ${phaseLabel}`}
          </Text>
        </View>
        <Pressable
          style={styles.iconBtn}
          onPress={() => {
            setCameraReady(false);
            setFacing((f) => (f === 'back' ? 'front' : 'back'));
          }}
          accessibilityLabel="Inverser caméra"
        >
          <Text style={styles.iconGlyph}>⟳</Text>
        </Pressable>
      </View>

      {/* Caption + erreurs — au-dessus du dock (avatar qui dépasse + barre boutons) */}
      <View style={[styles.captionWrap, { bottom: insets.bottom + 280 }]}>
        {caption ? (
          <Text style={styles.caption} numberOfLines={4}>
            {caption}
          </Text>
        ) : null}
        {err ? (
          <Text style={styles.err} numberOfLines={2}>
            {err}
          </Text>
        ) : null}
      </View>

      {/*
        Dock bas : cadre noir translucide = boutons seulement.
        Avatar au-dessus de Stop, peut dépasser hors du cadre (overflow visible).
      */}
      <View
        style={[styles.bottomDock, { paddingBottom: insets.bottom + 12 }]}
        pointerEvents="box-none"
      >
        <View style={styles.avatarOverflow} pointerEvents="none">
          <AvatarBoundary>
            <AvatarGLB speaking={phase === 'speaking'} compact />
          </AvatarBoundary>
        </View>

        <View style={styles.controlsBar}>
          <Pressable
            style={[styles.sideBtn, !liveOn && styles.sideBtnOff]}
            onPress={() => setLiveOn((v) => !v)}
          >
            <Text style={styles.sideBtnText}>{liveOn ? 'Live' : 'Pause'}</Text>
          </Pressable>

          <Pressable
            style={[styles.mic, micActive && styles.micHot]}
            onPressIn={() => void startListen()}
            onPressOut={() => void stopListenAndTalk()}
            accessibilityLabel="Maintenir pour parler"
          >
            {phase === 'thinking' ? (
              <ActivityIndicator color="#fff" />
            ) : (
              <Text style={styles.micGlyph}>{micActive ? '●' : '🎙'}</Text>
            )}
          </Pressable>

          <Pressable
            style={[styles.sideBtn, savingGraph && styles.sideBtnOff]}
            onPress={() => void saveToGraph()}
            disabled={savingGraph}
            accessibilityLabel="Enregistrer les objets détectés sur le graphe"
          >
            {savingGraph ? (
              <ActivityIndicator color="#fff" />
            ) : (
              <Text style={styles.sideBtnText}>Enreg.</Text>
            )}
          </Pressable>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, backgroundColor: '#000' },
  center: { justifyContent: 'center', alignItems: 'center', gap: space.md },
  permTitle: { ...type.title2, color: colors.text },
  permBody: {
    ...type.body,
    color: colors.textDim,
    textAlign: 'center',
    maxWidth: 280,
  },
  primaryBtn: {
    marginTop: space.md,
    backgroundColor: colors.accent,
    paddingHorizontal: 28,
    paddingVertical: 14,
    borderRadius: radius.pill,
  },
  primaryBtnText: { ...type.headline, color: colors.accentText },
  bottomScrim: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    height: 180,
    backgroundColor: 'rgba(0,0,0,0.35)',
  },
  topBar: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: space.md,
    gap: space.sm,
    zIndex: 2,
  },
  menuWrap: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: 'rgba(0,0,0,0.45)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  iconBtn: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: 'rgba(0,0,0,0.45)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  iconGlyph: { color: '#fff', fontSize: 18 },
  topMeta: { flex: 1, minWidth: 0 },
  topTitle: { ...type.headline, color: '#fff' },
  topSub: { ...type.caption, color: 'rgba(255,255,255,0.7)' },
  bottomDock: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    alignItems: 'center',
    overflow: 'visible',
    zIndex: 2,
  },
  /** Hors du cadre translucide — peut dépasser au-dessus de la barre boutons. */
  avatarOverflow: {
    width: 236,
    height: 236,
    marginBottom: -28,
    alignSelf: 'flex-end',
    marginRight: -10,
    alignItems: 'center',
    justifyContent: 'flex-end',
    overflow: 'visible',
    zIndex: 3,
  },
  avatarFallback: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'flex-end',
    paddingBottom: 4,
  },
  avatarFallbackText: {
    fontSize: 10,
    color: 'rgba(255,255,255,0.75)',
    backgroundColor: 'rgba(0,0,0,0.55)',
    overflow: 'hidden',
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 999,
  },
  captionWrap: {
    position: 'absolute',
    left: 16,
    right: 16,
    gap: 4,
    zIndex: 1,
  },
  caption: {
    ...type.subhead,
    color: '#fff',
    textAlign: 'center',
    textShadowColor: 'rgba(0,0,0,0.8)',
    textShadowOffset: { width: 0, height: 1 },
    textShadowRadius: 4,
  },
  err: {
    ...type.caption,
    color: colors.danger,
    textAlign: 'center',
  },
  /** Cadre noir translucide compact — taille boutons uniquement (pas l’avatar). */
  controlsBar: {
    alignSelf: 'stretch',
    marginHorizontal: space.md,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-around',
    paddingVertical: 8,
    paddingHorizontal: space.md,
    borderRadius: 28,
    backgroundColor: 'rgba(0,0,0,0.55)',
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: 'rgba(255,255,255,0.14)',
    overflow: 'visible',
    zIndex: 2,
  },
  sideBtn: {
    minWidth: 64,
    paddingVertical: 10,
    paddingHorizontal: 12,
    borderRadius: radius.pill,
    backgroundColor: 'rgba(255,255,255,0.14)',
    alignItems: 'center',
  },
  sideBtnOff: { backgroundColor: 'rgba(233,30,140,0.35)' },
  sideBtnText: { ...type.footnote, color: '#fff', fontWeight: '600' },
  mic: {
    width: 72,
    height: 72,
    borderRadius: 36,
    backgroundColor: colors.accent,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 3,
    borderColor: 'rgba(255,255,255,0.35)',
  },
  micHot: {
    backgroundColor: colors.danger,
    transform: [{ scale: 1.06 }],
  },
  micGlyph: { fontSize: 28, color: '#fff' },
});
