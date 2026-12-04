import { Text, View } from 'react-native';
import { type Fact } from '../../../lib/client';
import { confiancePct, dateFR } from '../../lib/format';
import styles from './FactRow.styles';

type Props = {
  fact: Fact;
  onResolve?: (id: string) => void;
};

// Un fait mémoire : contenu, source, confiance, dates de validité.
// Si `conflit`, badge + action « Trancher » (le fait gagne, rivaux rétractés).
export default function FactRow({ fact, onResolve }: Props) {
  return (
    <View style={styles.card}>
      <View style={styles.row}>
        <Text style={styles.content}>{fact.content}</Text>
        {fact.conflit ? (
          <Text style={styles.badge}>conflit</Text>
        ) : null}
      </View>
      <Text style={styles.meta}>
        {fact.source ?? 'source ?'} · conf. {confiancePct(fact.confiance)}
        {fact.valid_from ? ` · depuis ${dateFR(fact.valid_from)}` : ''}
        {fact.valid_until ? ` · jusqu'à ${dateFR(fact.valid_until)}` : ''}
      </Text>
      {fact.conflit && onResolve ? (
        <Text style={styles.link} onPress={() => onResolve(fact.id)}>
          Trancher
        </Text>
      ) : null}
      {fact.valid_until && fact.valid_until < new Date().toISOString() ? (
        <Text style={styles.expired}>rétracté</Text>
      ) : null}
    </View>
  );
}
