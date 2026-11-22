import { Text, TouchableOpacity, View } from 'react-native';
import { dateFR } from '../../lib/format';
import styles from './ActionRow.styles';
import type { CausalAction } from '../../../lib/client';

/** Résumé court des args d'une action en attente. */
function argsResume(args: Record<string, unknown>): string {
  const parts = Object.entries(args)
    .filter(([, v]) => v !== null && v !== undefined && `${v}`.trim() !== '')
    .map(([k, v]) => `${k}=${typeof v === 'string' ? v.slice(0, 40) : String(v)}`);
  return parts.length > 0 ? parts.join(' · ') : 'aucun argument';
}

type Props = {
  action: CausalAction;
  busy: boolean;
  onDecide: (id: string, approuve: boolean) => void;
};

// Une action à effet sortant en attente : ci + args + boutons trancher.
export default function ActionRow({ action, busy, onDecide }: Props) {
  return (
    <View style={styles.row}>
      <Text style={styles.tool}>{action.tool_name}</Text>
      <Text style={styles.args}>{argsResume(action.args)}</Text>
      <Text style={styles.when}>créée {dateFR(action.created_at)}</Text>
      <View style={styles.btns}>
        <TouchableOpacity
          style={styles.btnOk}
          disabled={busy}
          onPress={() => onDecide(action.id, true)}
        >
          <Text style={styles.btnOkText}>confirmer</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={styles.btnNo}
          disabled={busy}
          onPress={() => onDecide(action.id, false)}
        >
          <Text style={styles.btnNoText}>rejeter</Text>
        </TouchableOpacity>
      </View>
    </View>
  );
}
