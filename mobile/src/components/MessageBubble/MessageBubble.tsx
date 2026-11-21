import { Text } from 'react-native';
import styles from './MessageBubble.styles';

type Props = {
  role: 'user' | 'bot';
  text: string;
};

// Bulle d'un message du fil de discussion (Chat).
export default function MessageBubble({ role, text }: Props) {
  return (
    <Text style={role === 'user' ? styles.user : styles.bot}>{text}</Text>
  );
}
