import { ActivityIndicator, Text, TextInput, View } from 'react-native';
import { colors } from '../../theme';
import styles from './ChatComposer.styles';

type Props = {
  value: string;
  busy: boolean;
  onChange: (text: string) => void;
  onSend: () => void;
};

// Ligne de saisie du Chat : champ question + bouton Envoyer
// (remplacé par un spinner pendant l'aller-retour API).
export default function ChatComposer({ value, busy, onChange, onSend }: Props) {
  return (
    <View style={styles.row}>
      <TextInput
        style={styles.input}
        value={value}
        onChangeText={onChange}
        placeholder="question…"
        placeholderTextColor="#667"
        onSubmitEditing={onSend}
      />
      {busy ? (
        <ActivityIndicator color={colors.accent} />
      ) : (
        <Text
          style={[styles.send, !value.trim() && styles.sendOff]}
          onPress={onSend}
        >
          Envoyer
        </Text>
      )}
    </View>
  );
}
