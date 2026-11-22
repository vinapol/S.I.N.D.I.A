import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  row: {
    backgroundColor: colors.panel,
    borderColor: colors.border,
    borderRadius: 8,
    borderWidth: 1,
    padding: 10,
    marginBottom: 8,
  },
  contenu: { color: colors.text, fontSize: 12 },
  meta: { color: colors.textFaint, fontSize: 11, marginTop: 2 },
  verdict: { fontSize: 11, marginTop: 2, fontWeight: '600' },
  verdictOk: { color: colors.gauge },
  verdictKo: { color: colors.danger },
  verdictAttente: { color: colors.textDim },
});
