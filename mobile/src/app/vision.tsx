import { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Image,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { StatusBar } from 'expo-status-bar';
import * as ImagePicker from 'expo-image-picker';
import {
  absoluteUrl,
  visionObserve,
  visionPriors,
  visionTrack,
  visionTrackReanalyze,
  visionScene,
  visionObservations,
} from '../../lib/client';
import { colors, radius, space, type } from '../theme';
import Screen from '../components/ui/Screen';
import NavHeader from '../components/ui/NavHeader';
import Group from '../components/ui/Group';

export default function VisionScreen() {
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<string | null>(null);
  const [last, setLast] = useState<Record<string, unknown> | null>(null);
  const [priors, setPriors] = useState<string[]>([]);
  const [scene, setScene] = useState<string>('');
  const [obs, setObs] = useState<Array<Record<string, unknown>>>([]);
  const [trackId, setTrackId] = useState(`trk-${Date.now().toString(36)}`);
  const [err, setErr] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [p, o, s] = await Promise.all([
        visionPriors({ contexte: 'bureau' }),
        visionObservations({ limit: 8 }),
        visionScene({ query: 'table bureau' }),
      ]);
      setPriors(Array.isArray(p.priors) ? p.priors : []);
      setObs(Array.isArray(o.observations) ? o.observations : []);
      setScene(typeof s.reply === 'string' ? s.reply : '');
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'refresh échoué');
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function pick(fromCamera: boolean) {
    setErr(null);
    const perm = fromCamera
      ? await ImagePicker.requestCameraPermissionsAsync()
      : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) {
      setErr('Permission refusée');
      return;
    }
    const result = fromCamera
      ? await ImagePicker.launchCameraAsync({
          quality: 0.7,
          allowsEditing: true,
          aspect: [1, 1],
        })
      : await ImagePicker.launchImageLibraryAsync({
          quality: 0.7,
          allowsEditing: true,
          aspect: [1, 1],
        });
    if (result.canceled || !result.assets?.[0]?.uri) return;
    const uri = result.assets[0].uri;
    setPreview(uri);
    setBusy(true);
    try {
      // MVP-2.2/2.4 : tick track ; reclassif seulement si instable
      let needAnalyze = true;
      try {
        const check = await visionTrackReanalyze(trackId);
        needAnalyze = Boolean(check.reanalyze ?? true);
        if (!needAnalyze) {
          await visionTrack(trackId, {
            label: String(check.label || 'scene'),
            score: 0.7,
          });
          setLast({
            skipped_analyze: true,
            reason: check.reason,
            objet_id: check.objet_id,
            track_id: trackId,
            priors,
          });
          await refresh();
          return;
        }
        await visionTrack(trackId, { label: 'scene', score: 0.5 });
      } catch {
        /* track optionnel */
      }
      const out = await visionObserve(uri, {
        filename: `scene-bureau-${Date.now()}.jpg`,
        track_id: trackId,
        analyze: needAnalyze,
      });
      // Remonter le score track après analyse réussie
      try {
        const labs = (out.analysis as { labels?: Array<{ label?: string; score?: number }> })
          ?.labels;
        const top = labs?.[0];
        if (top?.label) {
          await visionTrack(trackId, {
            label: String(top.label),
            score: Number(top.score ?? 0.75),
          });
        }
      } catch {
        /* ignore */
      }
      setLast(out);
      await refresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'upload échoué');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen scroll>
      <StatusBar style="light" />
      <NavHeader
        title="Vision"
        subtitle="Observer l’environnement"
        showAvatar
      />

      <View style={styles.actions}>
        <Pressable
          style={[styles.primary, busy && styles.disabled]}
          onPress={() => pick(true)}
          disabled={busy}
        >
          <Text style={styles.primaryText}>Caméra</Text>
        </Pressable>
        <Pressable
          style={[styles.secondary, busy && styles.disabled]}
          onPress={() => pick(false)}
          disabled={busy}
        >
          <Text style={styles.secondaryText}>Photos</Text>
        </Pressable>
      </View>

      <Text style={styles.meta}>Track {trackId}</Text>
      {busy ? <ActivityIndicator color={colors.accent} /> : null}
      {err ? <Text style={styles.err}>{err}</Text> : null}

      {preview ? <Image source={{ uri: preview }} style={styles.hero} /> : null}

      {last ? (
        <Group header="Dernière observation">
          <View style={styles.row}>
            <Text style={styles.rowLabel}>ID</Text>
            <Text style={styles.rowValue} numberOfLines={1}>
              {String(last.obs_id ?? '').slice(0, 8)}
            </Text>
          </View>
          <View style={styles.sep} />
          <View style={styles.row}>
            <Text style={styles.rowLabel}>URI</Text>
            <Text style={styles.rowValue} numberOfLines={1}>
              {String(last.media_uri ?? '')}
            </Text>
          </View>
          {last.analysis ? (
            <>
              <View style={styles.sep} />
              <View style={styles.rowCol}>
                <Text style={styles.rowLabel}>Labels</Text>
                <Text style={styles.rowValueMulti}>
                  {(() => {
                    const a = last.analysis as {
                      mode?: string;
                      labels?: Array<{ label?: string; score?: number }>;
                    };
                    const labs = (a.labels || [])
                      .map((l) => `${l.label ?? "?"} (${l.score ?? "?"})`)
                      .join(" · ");
                    return `${a.mode ?? "?"} · ${labs || "aucun label"}`;
                  })()}
                </Text>
              </View>
            </>
          ) : null}
        </Group>
      ) : null}

      <Group
        header="Scène (graphe)"
        footer="MVP-2.4 — inventaire sans VLM, borné par les priors."
      >
        <View style={styles.rowCol}>
          <Text style={styles.rowValueMulti}>{scene || 'Vide'}</Text>
        </View>
      </Group>

      <Group header="Priors bureau" footer="Candidats pour borner la vision device.">
        <View style={styles.rowCol}>
          <Text style={styles.rowValueMulti}>
            {priors.join(' · ') || 'Aucun'}
          </Text>
        </View>
      </Group>

      <Group header="Historique">
        {obs.length === 0 ? (
          <View style={styles.row}>
            <Text style={styles.rowValue}>Aucune observation</Text>
          </View>
        ) : (
          obs.map((o, i) => (
            <View key={String(o.id)}>
              {i > 0 ? <View style={styles.sep} /> : null}
              <View style={styles.obsRow}>
                {o.media_uri ? (
                  <Image
                    source={{ uri: absoluteUrl(String(o.media_uri)) ?? undefined }}
                    style={styles.thumb}
                  />
                ) : (
                  <View style={[styles.thumb, styles.thumbEmpty]} />
                )}
                <View style={{ flex: 1 }}>
                  <Text style={styles.obsTitle}>{String(o.id).slice(0, 8)}</Text>
                  <Text style={styles.obsSub}>conf {String(o.confiance)}</Text>
                </View>
              </View>
            </View>
          ))
        )}
      </Group>

      <Pressable
        onPress={() => setTrackId(`trk-${Date.now().toString(36)}`)}
        style={styles.linkBtn}
      >
        <Text style={styles.link}>Nouveau track</Text>
      </Pressable>
    </Screen>
  );
}

const styles = StyleSheet.create({
  actions: { flexDirection: 'row', gap: space.sm },
  primary: {
    flex: 1,
    backgroundColor: colors.accent,
    borderRadius: radius.pill,
    paddingVertical: 14,
    alignItems: 'center',
  },
  primaryText: { ...type.headline, color: colors.accentText },
  secondary: {
    flex: 1,
    backgroundColor: colors.panel,
    borderRadius: radius.pill,
    paddingVertical: 14,
    alignItems: 'center',
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.hairline,
  },
  secondaryText: { ...type.headline, color: colors.text },
  disabled: { opacity: 0.45 },
  meta: { ...type.caption, color: colors.textFaint },
  err: { ...type.footnote, color: colors.danger },
  hero: {
    width: '100%',
    height: 240,
    borderRadius: radius.xl,
    backgroundColor: colors.panel,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: space.lg,
    paddingVertical: 14,
    gap: space.md,
  },
  rowCol: {
    paddingHorizontal: space.lg,
    paddingVertical: 14,
    gap: 6,
  },
  rowLabel: { ...type.body, color: colors.text },
  rowValue: { ...type.body, color: colors.textDim, flexShrink: 1, textAlign: 'right' },
  rowValueMulti: { ...type.subhead, color: colors.textDim },
  sep: {
    height: StyleSheet.hairlineWidth,
    backgroundColor: colors.hairline,
    marginLeft: space.lg,
  },
  obsRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingVertical: 12,
  },
  thumb: { width: 44, height: 44, borderRadius: radius.sm },
  thumbEmpty: { backgroundColor: colors.panelAlt },
  obsTitle: { ...type.headline, color: colors.text },
  obsSub: { ...type.footnote, color: colors.textDim },
  linkBtn: { alignItems: 'center', paddingVertical: space.md },
  link: { ...type.body, color: colors.accent },
});
