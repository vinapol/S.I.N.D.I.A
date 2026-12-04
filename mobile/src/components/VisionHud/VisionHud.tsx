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

type PctPoint = {
  left: `${number}%`;
  top: `${number}%`;
};

/** Centre d’une box API (xyxy 0–1 ou {x,y,w,h}). */
function boxCenter(box: VisionBox | null | undefined): PctPoint | null {
  if (!box) return null;

  if (Array.isArray(box) && box.length >= 4) {
    const [a, b, c, d] = box.map(Number);
    if (![a, b, c, d].every((n) => Number.isFinite(n))) return null;
    if (a >= 0 && b >= 0 && c <= 1.05 && d <= 1.05 && c >= a && d >= b) {
      return {
        left: `${((a + c) / 2) * 100}%`,
        top: `${((b + d) / 2) * 100}%`,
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
        left: `${(x + w / 2) * 100}%`,
        top: `${(y + h / 2) * 100}%`,
      };
    }
  }
  return null;
}

/**
 * HUD caméra : nom seul, centré sur l’objet (pas de cadre).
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

  const anchored: Array<{ d: VisionDetection; point: PctPoint }> = [];
  const floating: VisionDetection[] = [];
  for (const d of items) {
    const point = boxCenter(d.box);
    if (point) anchored.push({ d, point });
    else floating.push(d);
  }

  return (
    <View style={[styles.root, style]} pointerEvents="none">
      {anchored.map(({ d, point }, i) => (
        <View
          key={`name-${d.label}-${i}`}
          style={[
            styles.nameWrap,
            {
              left: point.left,
              top: point.top,
            },
          ]}
        >
          <Text style={styles.name} numberOfLines={1}>
            {d.objetId && /_ds\d+/.test(d.objetId)
              ? `${d.label} #${d.objetId.split('_ds').pop()}`
              : d.label}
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
                {d.label}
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
  nameWrap: {
    position: 'absolute',
    transform: [{ translateX: -40 }, { translateY: -12 }],
    maxWidth: 140,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: radius.sm,
    backgroundColor: 'rgba(0,0,0,0.55)',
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
