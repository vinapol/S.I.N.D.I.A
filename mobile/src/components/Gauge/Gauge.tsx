import { Text, View } from 'react-native';
import styles from './Gauge.styles';

type Props = {
  label: string;
  pct: number;
};

// Jauge horizontale (CPU, RAM, Swap, Disque) : passe en rouge au-delà de 90 %.
export default function Gauge({ label, pct }: Props) {
  const clamped = Math.min(100, Math.max(0, pct));
  return (
    <View style={styles.gauge}>
      <View style={styles.gaugeHead}>
        <Text style={styles.gaugeLabel}>{label}</Text>
        <Text style={styles.gaugeDetail}>{pct} %</Text>
      </View>
      <View style={styles.bar}>
        <View
          style={[
            styles.barFill,
            pct >= 90 && styles.barHot,
            pct < 75 && styles.barCool,
            { width: `${clamped}%` },
          ]}
        />
      </View>
    </View>
  );
}
