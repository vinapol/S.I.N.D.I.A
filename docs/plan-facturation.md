# SINDIA — Facturation & e-invoicing FR (notes, 27/11/2026)

Objectif : le graphe porte assez de **symboles** pour générer / valider une facture
(et plus tard une Factur-X), y compris depuis une photo ou un PDF.

## Cadre légal (synthèse)

Sources : [impots.gouv.fr](https://www.impots.gouv.fr/japprofondis-mes-connaissances-sur-la-reforme),
[Service-Public Entreprendre](https://entreprendre.service-public.gouv.fr/vosdroits/F23208).

| Échéance | Qui | Obligation |
|----------|-----|------------|
| **1er sept. 2026** | Toutes les entreprises assujetties TVA | **Recevoir** des factures électroniques |
| **1er sept. 2026** | Grandes entreprises & ETI | **Émettre** via plateforme agréée + e-reporting |
| **1er sept. 2027** | PME & micro-entreprises | **Émettre** via plateforme agréée + e-reporting |

- Formats socle : **Factur-X**, **UBL**, **CII**
- Transmission B2B : **plateforme agréée (PDP)**
- B2G : **Chorus Pro** (référence secteur public)

### Mentions classiques (toujours)

Date / n° unique / date prestation / identité vendeur & acheteur / SIREN /
désignation / qté / PU HT / taux TVA / totaux HT·TVA·TTC / échéance /
escompte (ou néant) / pénalités / indemnité 40 € (B2B) / …

### 4 mentions e-invoicing (émission selon calendrier)

1. **SIREN du client**
2. **Catégorie d’opération** : biens / services / mixte
3. **Option TVA sur les débits** (si applicable)
4. **Adresse de livraison** si ≠ adresse de facturation

## Graphe (seed)

Script : `backend/scripts/seed_facture_graph.py`

- Taxonomie `facture` → document, lignes, montants, TVA, statuts
- Checklist `mentionne` sur `facture_type_prestation`
- Formats + PDP / Chorus Pro
- Profil : Moïse / Techer, TJM 200 € HT, prestations en jours-homme

## Parcours produit (photo → facture)

```
photo / PDF
  → vision.observe + analyze  OU  read_pdf_invoice
  → symboles (emetteur, destinataire, lignes, TVA)
  → relation_candidates (HITL)
  → assert graphe (+ media_uri)
  → generate_invoice_pdf  (PDF A4 ReportLab sous /media/invoices/…)
  → [ensuite] Factur-X / PDP
```

## Générateur PDF (branché)

- Tool : `generate_invoice_pdf` — intent `GENERATE_INVOICE_PDF`
- Fast-path chat : « génère une facture pour X », « facture pour client Y 3j »
- Sortie : `MEDIA_PATH/invoices/{user}/FAC-….pdf` + `media_uri`
- TJM défaut : `MOISE_TJM` / `SLACK_CODEUR_TJM` (200)
- Émetteur : `INVOICE_ISSUER_*` (SIREN/SIRET/TVA)
- **Checklist bloquante** : sans SIREN émetteur + SIREN client → `ok=false` sauf `force=true`
- Mentions B2B : escompte néant, pénalités, indemnité 40 €, catégorie services
- `plan_next` : PDF généré → `create_memory` (si auto-remember)

## Hors scope immédiat

- Connexion PDP réelle / dépôt Chorus
- Générateur Factur-X XML (prochaine brique)
- Calcul fiscal automatique (reste déterministe + HITL)
