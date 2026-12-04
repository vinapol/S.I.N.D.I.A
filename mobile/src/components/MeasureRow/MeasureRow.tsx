import { Text, View } from 'react-native';

import { type PerceptionMesure } from '../../../lib/client';
import { heure } from '../../lib/format';
import styles from './MeasureRow.styles';

// Une ligne de relevé capteur ; anomalie en surbrillance.
export default function MeasureRow({ mesure }: { mesure: PerceptionMesure }) {
  return (
    <View style={styles.mesure}>
      <Text style={[styles.mesureTxt, mesure.anomalie && styles.hot]}>
        {heure(mesure.mesure_at)} · {mesure.metrique} = {mesure.valeur} {mesure.unite}
      </Text>
      {mesure.anomalie ? <Text style={[styles.mesureTxt, styles.hot]}>anomalie</Text> : null}
    </View>
  );
}
