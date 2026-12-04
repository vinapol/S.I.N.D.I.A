import { Text, View } from 'react-native';
import styles from './MessageBubble.styles';

type Props = {
  role: 'user' | 'bot';
  text: string;
};

export default function MessageBubble({ role, text }: Props) {
  const isUser = role === 'user';
  return (
    <View style={isUser ? styles.rowUser : styles.rowBot}>
      <Text style={isUser ? styles.user : styles.bot}>{text}</Text>
    </View>
  );
}
