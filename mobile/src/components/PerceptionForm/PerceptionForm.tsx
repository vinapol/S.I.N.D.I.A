import { Text, TextInput, View } from 'react-native';
import styles from './PerceptionForm.styles';

type Props = {
  intervalleMin: string;
  seuilRam: string;
  seuilCpu: string;
  busy: boolean;
  onChange: (field: 'intervalleMin' | 'seuilRam' | 'seuilCpu', value: string) => void;
  onSave: () => void;
};

// Formulaire de configuration du job machine : intervalle + seuils ram/cpu.
export default function PerceptionForm({
  intervalleMin, seuilRam, seuilCpu, busy, onChange, onSave,
}: Props) {
  return (
    <View style={styles.form}>
      <Text style={styles.meta}>toutes les</Text>
      <TextInput
        style={styles.input}
        value={intervalleMin}
        onChangeText={(v) => onChange('intervalleMin', v)}
        keyboardType="number-pad"
      />
      <Text style={styles.meta}>min · ram &gt;</Text>
      <TextInput
        style={styles.input}
        value={seuilRam}
        onChangeText={(v) => onChange('seuilRam', v)}
        keyboardType="number-pad"
      />
      <Text style={styles.meta}>% · cpu &gt;</Text>
      <TextInput
        style={styles.input}
        value={seuilCpu}
        onChangeText={(v) => onChange('seuilCpu', v)}
        keyboardType="number-pad"
      />
      <Text style={styles.link} onPress={busy ? undefined : onSave}>enregistrer</Text>
    </View>
  );
}
