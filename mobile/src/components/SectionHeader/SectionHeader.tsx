import { Text } from 'react-native';
import styles from './SectionHeader.styles';

type Props = {
  children: React.ReactNode;
  /** « page » : titre d'écran ; « section » : titre de section (défaut). */
  variant?: 'page' | 'section';
};

// Titre d'écran ou de section (Machine, Perception…).
export default function SectionHeader({ children, variant = 'section' }: Props) {
  return (
    <Text style={[styles.text, variant === 'page' ? styles.page : styles.section]}>
      {children}
    </Text>
  );
}
