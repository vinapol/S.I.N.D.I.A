# Jeux d'évaluation figés (S4)

Ces jeux sont **versionnés et hashés**. Ils ne doivent **jamais** être mutés
par un patch auto-généré (zone interdite B5 / `forbidden.py`).

## Qui peut modifier

**Uniquement Moïse**, via une PR dédiée (Cursor propose → JARVIS relit → Moïse merge).
SINDIA peut *proposer* des cas (`validated_by_moise: false`) ; ils restent hors
baseline tant qu'ils ne sont pas acceptés et figés.

## Structure

- `manifest.json` — index des fichiers + hashes SHA-256 + métriques baseline
- `cases/*.json` — cas individuels (prompt, attendus, métriques)

Toute modification du contenu doit mettre à jour les hashes du manifeste.
