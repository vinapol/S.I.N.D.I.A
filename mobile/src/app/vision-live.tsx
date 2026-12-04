import { useCallback, useEffect, useRef, useState } from 'react';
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
  deleteAsync,
  EncodingType,
  readAsStringAsync,
} from 'expo-file-system/legacy';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { openVisionLiveSocket } from '../../lib/client';
import { colors, radius, space, type } from '../theme';
import MenuButton from '../components/MenuButton/MenuButton';
import VisionHud, {
  type VisionDetection,
} from '../components/VisionHud/VisionHud';

/**
 * Prototype de suivi live (écran séparé de l’étiquetage photo).
 *
 * Choix : expo-camera, déjà dans ce projet Expo 58, envoie des JPEG au
 * WebSocket `/perception/vision/stream`. Le serveur réutilise le backend
 * vision (YOLO si `VISION_BACKEND` le permet, sinon Ollama) et renvoie des
 * `track_id` / `objet_id` stables d’une image à l’autre (IoU). Aucun binaire
 * de modèle n’est ajouté au dépôt.
 *
 * Non retenu : react-native-vision-camera + MediaPipe ou TFLite on-device.
 * Ces modules natifs exigent un development build (`npx expo run:ios` ou
 * `eas build`) et un fichier de modèle volumineux. Ce prototype se lance
 * avec `npx expo start` / Expo Go. Le débit suit la latence du détecteur
 * (souvent bien en dessous de 1 Hz avec moondream ; YOLO local est le
 * chemin réaliste pour accélérer). Ce n’est pas du 30 fps dans le téléphone.
 */
export default function VisionLiveScreen() {
  const insets = useSafeAreaInsets();
  const cameraRef = useRef<CameraView>(null);
  const [permission, requestPermission] = useCameraPermissions();
  const readyRef = useRef(false);
  const [on, setOn] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [dets, setDets] = useState<VisionDetection[]>([]);
  const [mode, setMode] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const runRef = useRef(false);
  const genRef = useRef(0);
  const wsRef = useRef<WebSocket | null>(null);
  const waitRef = useRef<((ok: boolean) => void) | null>(null);

  const stop = useCallback(() => {
    genRef.current += 1;
    runRef.current = false;
    waitRef.current?.(false);
    waitRef.current = null;
    const sock = wsRef.current;
    wsRef.current = null;
    try {
      sock?.close();
    } catch {
      /* ignore */
    }
    setOn(false);
    setConnecting(false);
  }, []);

  useEffect(() => () => stop(), [stop]);

  const start = useCallback(async () => {
    if (runRef.current) return;
    const gen = genRef.current + 1;
    genRef.current = gen;
    const alive = () => genRef.current === gen && runRef.current;
    setErr(null);
    setWarning(null);
    setConnecting(true);
    runRef.current = true;
    setOn(true);
    let mine: WebSocket | null = null;
    try {
      mine = await openVisionLiveSocket();
      if (!alive()) {
        mine.close();
        return;
      }
      wsRef.current = mine;
      setConnecting(false);
      mine.onmessage = (ev) => {
        try {
          const data = JSON.parse(String(ev.data)) as {
            ok?: boolean;
            type?: string;
            mode?: string;
            warning?: string | null;
            error?: string;
            auth_required?: boolean;
            labels?: {
              label?: string;
              score?: number;
              box?: number[];
              track_id?: string;
              objet_id?: string;
            }[];
          };
          if (data.auth_required) {
            setErr(
              'Authentification refusée (HTTP 401). Vérifie EXPO_PUBLIC_AUTH_USER et EXPO_PUBLIC_AUTH_PASSWORD dans mobile/.env.',
            );
            runRef.current = false;
            return;
          }
          if (data.type === 'detections') {
            setMode(data.mode ?? null);
            setWarning(data.warning ? String(data.warning) : null);
            const next: VisionDetection[] = (data.labels || [])
              .map((l) => ({
                label: String(l.label || '').trim(),
                score: typeof l.score === 'number' ? l.score : undefined,
                box: l.box ?? null,
                objetId: l.objet_id ? String(l.objet_id) : null,
                trackId: l.track_id ? String(l.track_id) : null,
              }))
              .filter((l) => l.label);
            setDets(next);
            if (!next.length && data.warning) setErr(null);
          } else if (data.ok === false && data.error) {
            setErr(String(data.error));
          }
        } catch {
          setErr('réponse vision illisible');
        } finally {
          const finish = waitRef.current;
          waitRef.current = null;
          finish?.(true);
        }
      };
      mine.onclose = () => {
        if (genRef.current !== gen) return;
        if (runRef.current) setErr('connexion vision coupée');
        runRef.current = false;
        genRef.current += 1;
        setOn(false);
        setConnecting(false);
        const finish = waitRef.current;
        waitRef.current = null;
        finish?.(false);
      };

      while (alive() && mine.readyState === WebSocket.OPEN) {
        if (!readyRef.current || !cameraRef.current) {
          await new Promise((r) => setTimeout(r, 200));
          continue;
        }
        let shotUri: string | undefined;
        try {
          const shot = await cameraRef.current.takePictureAsync({
            quality: 0.35,
            shutterSound: false,
          });
          shotUri = shot?.uri;
          if (!shotUri || !alive()) break;
          const b64 = await readAsStringAsync(shotUri, {
            encoding: EncodingType.Base64,
          });
          if (!alive() || mine.readyState !== WebSocket.OPEN) break;
          const replied = await new Promise<boolean>((resolve) => {
            const timer = setTimeout(() => {
              if (waitRef.current) {
                waitRef.current = null;
                resolve(false);
              }
            }, 130_000);
            waitRef.current = (ok: boolean) => {
              clearTimeout(timer);
              resolve(ok);
            };
            mine?.send(JSON.stringify({ type: 'frame', jpeg_b64: b64 }));
          });
          if (!replied || !alive()) break;
        } finally {
          if (shotUri) {
            await deleteAsync(shotUri, { idempotent: true }).catch(() => undefined);
          }
        }
      }
    } catch (e) {
      if (alive()) {
        setErr(e instanceof Error ? e.message : 'suivi live échoué');
      }
    } finally {
      if (wsRef.current === mine) wsRef.current = null;
      try {
        mine?.close();
      } catch {
        /* ignore */
      }
      if (genRef.current === gen) {
        runRef.current = false;
        setOn(false);
        setConnecting(false);
      }
    }
  }, []);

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
        <Text style={styles.title}>Caméra requise</Text>
        <Text style={styles.body}>
          Le prototype envoie des images au serveur et garde un identifiant
          par objet d’une image à l’autre.
        </Text>
        <Pressable style={styles.primary} onPress={() => void requestPermission()}>
          <Text style={styles.primaryText}>Autoriser</Text>
        </Pressable>
      </View>
    );
  }

  return (
    <View style={styles.fill}>
      <StatusBar style="light" />
      <CameraView
        ref={cameraRef}
        style={StyleSheet.absoluteFill}
        facing="back"
        mode="picture"
        animateShutter={false}
        onCameraReady={() => {
          readyRef.current = true;
        }}
      />
      <VisionHud detections={dets} topInset={insets.top + 92} mode={mode} warning={warning} />
      <View style={[styles.top, { paddingTop: insets.top + 8 }]}>
        <MenuButton />
        <View style={{ flex: 1 }}>
          <Text style={styles.title}>Suivi live</Text>
          <Text style={styles.sub} numberOfLines={2}>
            {connecting
              ? 'Connexion…'
              : on
                ? `${dets.length} piste${dets.length > 1 ? 's' : ''}${mode ? ` · ${mode}` : ''}`
                : 'Arrêté · photo par photo vers le serveur'}
          </Text>
        </View>
      </View>
      <View style={[styles.bottom, { paddingBottom: insets.bottom + 16 }]}>
        <Text style={styles.notice}>
          Prototype : environ une image par réponse du serveur, identifiants
          stables (IoU). Pas un détecteur 30 fps dans le téléphone. YOLO côté
          backend est le réglage réaliste ; moondream reste lent.
        </Text>
        {err ? <Text style={styles.err}>{err}</Text> : null}
        <Pressable
          style={[styles.primary, (on || connecting) && styles.stop]}
          onPress={() => (on || connecting ? stop() : void start())}
        >
          <Text style={styles.primaryText}>
            {on || connecting ? 'Stop' : 'Démarrer'}
          </Text>
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, backgroundColor: colors.bg },
  center: { alignItems: 'center', justifyContent: 'center', gap: space.md },
  top: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingHorizontal: space.md,
  },
  title: { ...type.headline, color: '#fff' },
  sub: { ...type.caption, color: 'rgba(255,255,255,0.8)' },
  body: { ...type.body, color: colors.textDim, textAlign: 'center' },
  bottom: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    paddingHorizontal: space.lg,
    gap: space.sm,
  },
  notice: {
    ...type.caption,
    color: '#fff',
    backgroundColor: 'rgba(0,0,0,0.55)',
    borderRadius: radius.md,
    padding: space.sm,
  },
  err: { ...type.footnote, color: '#ffb4a8' },
  primary: {
    backgroundColor: colors.accent,
    borderRadius: radius.pill,
    minHeight: 48,
    alignItems: 'center',
    justifyContent: 'center',
  },
  stop: { backgroundColor: '#3A3A3C' },
  primaryText: { ...type.headline, color: '#fff' },
});
