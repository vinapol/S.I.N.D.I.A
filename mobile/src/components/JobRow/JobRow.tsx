import { Text, View } from 'react-native';
import { heure } from '../../lib/format';
import styles from './JobRow.styles';

type Props = {
  id: string;
  capteur: string;
  intervalle_s: number;
  dernier_run: string | null;
  onDelete: (id: string) => void;
};

// Une ligne job capteur : description + action supprimer.
export default function JobRow({ id, capteur, intervalle_s, dernier_run, onDelete }: Props) {
  return (
    <View style={styles.job}>
      <Text style={styles.jobDesc}>
        {capteur} · toutes les {Math.round(intervalle_s / 60)} min · dernier relevé {heure(dernier_run)}
      </Text>
      <Text style={styles.link} onPress={() => onDelete(id)}>supprimer</Text>
    </View>
  );
}
