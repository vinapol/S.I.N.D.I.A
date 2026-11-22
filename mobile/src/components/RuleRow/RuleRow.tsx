import { Text, View } from 'react-native';
import { confiancePct, dateFR } from '../../lib/format';
import styles from './RuleRow.styles';
import type { CausalRegle } from '../../../lib/client';

/** Texte lisible d'une règle selon son action. */
function resume(r: CausalRegle): string {
  const declencheur = `si ${r.metrique} ${r.op} ${r.seuil}`
    + (r.periodes > 1 ? ` pendant ${r.periodes} périodes` : '');
  if (r.action_kind === 'evenement') return `${declencheur} → événement « ${r.evenement} »`;
  if (r.action_kind === 'tool') return `${declencheur} → tool ${r.tool_name}`;
  if (r.action_kind === 'predire') return `${declencheur} → prédiction « ${r.prediction} »`;
  return `${declencheur} → ${r.action_kind}`;
}

type Props = { regle: CausalRegle };

// Une règle causale : résumé + confiance + état.
export default function RuleRow({ regle }: Props) {
  return (
    <View style={styles.row}>
      <Text style={styles.desc}>{resume(regle)}</Text>
      <Text style={styles.meta}>
        {regle.active ? 'active' : 'inactive'}
        {regle.confiance !== undefined && ` · confiance ${confiancePct(regle.confiance)}`}
        {regle.dernier_declenchement
          ? ` · dernier déclenchement ${dateFR(regle.dernier_declenchement)}`
          : ''}
      </Text>
    </View>
  );
}
