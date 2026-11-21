import { Text, View } from 'react-native';
import { type RelationCandidate } from '../../../lib/client';
import styles from './CandidateRow.styles';

type Props = {
  candidate: RelationCandidate;
  busy: boolean;
  onDecide: (id: string, accept: boolean) => void;
};

// Une relation proposée (Phase 2 bis) : accept = écriture dans le graphe,
// reject = archivage sans écriture.
export default function CandidateRow({ candidate, busy, onDecide }: Props) {
  return (
    <View style={styles.card}>
      <View style={styles.row}>
        <Text style={styles.desc}>
          {candidate.gauche} —{candidate.rel}→ {candidate.droite}
        </Text>
        <Text style={styles.kind}>{candidate.kind}</Text>
      </View>
      <View style={styles.row}>
        <Text style={styles.meta}>{candidate.source}</Text>
        <View style={styles.actions}>
          <Text
            style={[styles.link, busy && styles.linkOff]}
            onPress={busy ? undefined : () => onDecide(candidate.id, true)}
          >
            Accepter
          </Text>
          <Text
            style={[styles.link, styles.linkOff, busy && styles.linkOff]}
            onPress={busy ? undefined : () => onDecide(candidate.id, false)}
          >
            Rejeter
          </Text>
        </View>
      </View>
    </View>
  );
}
