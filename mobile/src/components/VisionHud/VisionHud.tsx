import {
  StyleSheet,
  Text,
  View,
  type StyleProp,
  type ViewStyle,
} from 'react-native';
import { radius, type } from '../../theme';

export type VisionBox =
  | number[]
  | {
      x?: number;
      y?: number;
      w?: number;
      h?: number;
      width?: number;
      height?: number;
    };

export type VisionDetection = {
  label: string;
  score?: number;
  box?: VisionBox | null;
  /** Élément graphe lié (ex. ordinateur_a1b2c3d4). */
  objetId?: string | null;
  /** Identifiant stable d’une piste (IoU ou track photo). */
  trackId?: string | null;
};

type Props = {
  detections: VisionDetection[];
  /** Décalage haut (sous la barre d’outils). */
  topInset?: number;
  /** Mode analyse backend (`ollama` | `yolo` | `stub` | …). */
  mode?: string | null;
  /** Avertissement backend (timeout, parse…). */
  warning?: string | null;
  style?: StyleProp<ViewStyle>;
};

function boxFrame(box: VisionBox | null | undefined): {
  left: `${number}%`;
  top: `${number}%`;
  width: `${number}%`;
  height: `${number}%`;
} | null {
  if (!box) return null;
  if (Array.isArray(box) && box.length >= 4) {
    const [a, b, c, d] = box.map(Number);
    if (![a, b, c, d].every((n) => Number.isFinite(n))) return null;
    if (a >= 0 && b >= 0 && c <= 1.05 && d <= 1.05 && c > a && d > b) {
      return {
        left: `${a * 100}%`,
        top: `${b * 100}%`,
        width: `${(c - a) * 100}%`,
        height: `${(d - b) * 100}%`,
      };
    }
    return null;
  }
  if (typeof box === 'object' && !Array.isArray(box)) {
    const x = Number(box.x ?? 0);
    const y = Number(box.y ?? 0);
    const w = Number(box.w ?? box.width ?? 0);
    const h = Number(box.h ?? box.height ?? 0);
    if (![x, y, w, h].every((n) => Number.isFinite(n)) || w <= 0 || h <= 0) {
      return null;
    }
    if (x >= 0 && y >= 0 && x + w <= 1.05 && y + h <= 1.05) {
      return {
        left: `${x * 100}%`,
        top: `${y * 100}%`,
        width: `${w * 100}%`,
        height: `${h * 100}%`,
      };
    }
  }
  return null;
}

function detectionCaption(d: VisionDetection): string {
  if (d.trackId) return `${d.label} · ${d.trackId}`;
  if (d.objetId && /_ds\d+/.test(d.objetId)) {
    return `${d.label} #${d.objetId.split('_ds').pop()}`;
  }
  return d.label;
}

/**
 * HUD : cadre quand une box est présente, nom au-dessus du cadre.
 */
export default function VisionHud({
  detections,
  topInset = 0,
  mode = null,
  warning = null,
  style,
}: Props) {
  const items = detections.filter((d) => d.label?.trim()).slice(0, 8);
  const isStub = Boolean(mode && /stub|empty/i.test(mode));

  if (!items.length && !warning) return null;

  const framed: {
    d: VisionDetection;
    frame: NonNullable<ReturnType<typeof boxFrame>>;
  }[] = [];
  const floating: VisionDetection[] = [];
  for (const d of items) {
    const frame = boxFrame(d.box);
    if (frame) framed.push({ d, frame });
    else floating.push(d);
  }

  return (
    <View style={[styles.root, style]} pointerEvents="none">
      {framed.map(({ d, frame }, i) => (
        <View
          key={`box-${d.trackId || d.label}-${i}`}
          style={[styles.frame, frame]}
        >
          <Text style={styles.frameLabel} numberOfLines={1}>
            {detectionCaption(d)}
          </Text>
        </View>
      ))}

      {(floating.length > 0 || warning) && (
        <View style={[styles.list, { top: topInset }]}>
          {warning ? (
            <Text style={styles.warnHint} numberOfLines={2}>
              {warning}
            </Text>
          ) : null}
          {floating.map((d, i) => (
            <View
              key={`list-${d.label}-${i}`}
              style={[styles.listChip, isStub && styles.listChipStub]}
            >
              <Text style={styles.name} numberOfLines={1}>
                {detectionCaption(d)}
              </Text>
            </View>
          ))}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  root: {
    ...StyleSheet.absoluteFill,
  },
  frame: {
    position: 'absolute',
    borderWidth: 2,
    borderColor: '#64D2FF',
    borderRadius: 4,
    backgroundColor: 'rgba(100, 210, 255, 0.12)',
  },
  frameLabel: {
    position: 'absolute',
    top: -18,
    left: -2,
    maxWidth: 180,
    paddingHorizontal: 6,
    paddingVertical: 2,
    borderRadius: radius.sm,
    backgroundColor: 'rgba(0,0,0,0.7)',
    color: '#fff',
    fontSize: 12,
    fontWeight: '700',
    overflow: 'hidden',
  },
  name: {
    ...type.footnote,
    color: '#fff',
    fontWeight: '700',
    textAlign: 'center',
    textShadowColor: 'rgba(0,0,0,0.85)',
    textShadowOffset: { width: 0, height: 1 },
    textShadowRadius: 3,
  },
  list: {
    position: 'absolute',
    left: 12,
    maxWidth: 168,
    gap: 6,
  },
  warnHint: {
    ...type.caption,
    color: 'rgba(255,180,140,0.9)',
    marginBottom: 4,
    maxWidth: 200,
  },
  listChip: {
    alignSelf: 'flex-start',
    backgroundColor: 'rgba(0,0,0,0.55)',
    borderRadius: radius.pill,
    paddingHorizontal: 10,
    paddingVertical: 5,
  },
  listChipStub: {
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: 'rgba(255,180,80,0.7)',
  },
});
