import { ActivityIndicator, Pressable, Text, TextInput, View } from 'react-native';
import { colors } from '../../theme';
import styles from './ChatComposer.styles';

type Props = {
  value: string;
  busy: boolean;
  onChange: (text: string) => void;
  onSend: () => void;
};

export default function ChatComposer({ value, busy, onChange, onSend }: Props) {
  const can = Boolean(value.trim()) && !busy;
  return (
    <View style={styles.wrap}>
      <View style={styles.row}>
        <TextInput
          style={styles.input}
          value={value}
          onChangeText={onChange}
          placeholder="Message"
          placeholderTextColor={colors.placeholder}
          onSubmitEditing={onSend}
          multiline
          returnKeyType="send"
        />
        {busy ? (
          <ActivityIndicator color={colors.accent} style={{ marginBottom: 8 }} />
        ) : (
          <Pressable
            style={[styles.sendHit, !can && styles.sendHitOff]}
            onPress={onSend}
            disabled={!can}
            accessibilityLabel="Envoyer"
          >
            <Text style={[styles.sendGlyph, !can && styles.sendGlyphOff]}>↑</Text>
          </Pressable>
        )}
      </View>
    </View>
  );
}
