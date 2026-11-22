import { Text, View } from 'react-native';
import { dateFR } from '../../lib/format';
import styles from './PredictionRow.styles';
import type { CausalPrediction } from '../../../lib/client';

const styleVerdict = {
  correcte: styles.verdictOk,
  fausse: styles.verdictKo,
  indeterminee: styles.verdictAttente,
} as const;

type Props = { prediction: CausalPrediction };

// Une prédiction émise par une règle : contenu + échéance + verdict.
export default function PredictionRow({ prediction }: Props) {
  return (
    <View style={styles.row}>
      <Text style={styles.contenu}>{prediction.contenu}</Text>
      <Text style={styles.meta}>échéance {dateFR(prediction.echeance)}</Text>
      <Text style={[styles.verdict, prediction.verdict ? styleVerdict[prediction.verdict] : styles.verdictAttente]}>
        {prediction.verdict === null ? 'en attente de vérification' : prediction.verdict}
      </Text>
    </View>
  );
}
