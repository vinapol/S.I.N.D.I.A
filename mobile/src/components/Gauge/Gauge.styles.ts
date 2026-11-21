import { StyleSheet } from 'react-native';
import { colors } from '../../theme';

export default StyleSheet.create({
  gauge: { gap: 4 },
  gaugeHead: { flexDirection: 'row', justifyContent: 'space-between' },
  gaugeLabel: { color: colors.text, fontSize: 13 },
  gaugeDetail: { color: colors.textDim, fontSize: 12 },
  bar: { height: 6, borderRadius: 3, backgroundColor: colors.panelAlt, overflow: 'hidden' },
  barFill: { height: '100%', backgroundColor: colors.gauge },
  barCool: { backgroundColor: colors.gaugeCool },
  barHot: { backgroundColor: colors.danger },
});
