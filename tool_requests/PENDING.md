# Tool requests — file d'attente

> Regénéré automatiquement (2026-12-03 15:25 UTC). **7** demande(s) `pending` / `approved`.

Ouvre ce fichier de temps en temps, implémente, puis `POST /assist/tools/requests/{id}/fulfill`.

---

## Index

1. [`aucun_tool`](#aucun_tool) — prio 8 — `929e0a20-c4c3-4cdb-bc77-11d0e2870106`
2. [`ocr_pdf`](#ocr_pdf) — prio 5 — `0e768fb9-443d-47e8-a712-8ef480f38796`
3. [`pdf_adobe`](#pdf_adobe) — prio 5 — `e7120179-da7d-4fa6-adfb-cc75b8bae1c7`
4. [`speech_text`](#speech_text) — prio 5 — `8112a78b-484a-4e78-8d84-4d192d6479cb`
5. [`whisper_speech`](#whisper_speech) — prio 5 — `b201efce-6dd0-4ecd-8f7f-6ad965653c6a`
6. [`github_rest`](#github_rest) — prio 5 — `7638cfd3-7d24-4d06-82c6-103e751c19fe`
7. [`weather_free`](#weather_free) — prio 5 — `e0166e6f-ee9d-4cf3-95f5-9e546237939d`

---

# Tool request — `aucun_tool`

- **id**: `929e0a20-c4c3-4cdb-bc77-11d0e2870106`
- **user_id**: `moise`
- **priority**: 8
- **source**: `missing_tool`
- **statut**: `pending`

## Intent

Implémenter l'outil `aucun_tool` manquant au registre

## Why

Dispatch a cité `aucun_tool` absent de TOOL_FUNCS. msg: q

## Args schema

```json
{
  "type": "object",
  "required": [
    "user_id"
  ],
  "properties": {
    "query": {
      "type": "string"
    },
    "user_id": {
      "type": "string"
    }
  }
}
```

## Context

```json
{
  "message": "q",
  "tool_name": "aucun_tool"
}
```

## Cursor checklist

1. Implémenter la fonction dans `backend/tools/`
2. L'ajouter à `TOOL_FUNCS` + `TOOL_META` dans `tools/registry.py`
3. Appeler `POST /assist/tools/requests/929e0a20-c4c3-4cdb-bc77-11d0e2870106/fulfill` avec `tool_name` + `conditions`
4. La file globale se met à jour dans `tool_requests/PENDING.md`

---

# Tool request — `ocr_pdf`

- **id**: `0e768fb9-443d-47e8-a712-8ef480f38796`
- **user_id**: `moise`
- **priority**: 5
- **source**: `web_explore`
- **statut**: `approved`

## Intent

Outil `ocr_pdf` : capacité liée à « ocr » (inspiré de : OCR PDF | PDF Services API - Adobe Inc.)

## Why

Exploration web — gap vs registre actuel. Source: OCR PDF | PDF Services API - Adobe Inc. — https://developer.adobe.com/document-services/docs/overview/pdf-services-api/howtos/ocr-pdf

## Args schema

```json
{
  "type": "object",
  "required": [
    "user_id"
  ],
  "properties": {
    "query": {
      "type": "string"
    },
    "user_id": {
      "type": "string"
    }
  }
}
```

## Context

```json
{
  "url": "https://developer.adobe.com/document-services/docs/overview/pdf-services-api/howtos/ocr-pdf",
  "focus": "ocr",
  "title": "OCR PDF | PDF Services API - Adobe Inc.",
  "no_graph": true
}
```

## Cursor checklist

1. Implémenter la fonction dans `backend/tools/`
2. L'ajouter à `TOOL_FUNCS` + `TOOL_META` dans `tools/registry.py`
3. Appeler `POST /assist/tools/requests/0e768fb9-443d-47e8-a712-8ef480f38796/fulfill` avec `tool_name` + `conditions`
4. La file globale se met à jour dans `tool_requests/PENDING.md`

---

# Tool request — `pdf_adobe`

- **id**: `e7120179-da7d-4fa6-adfb-cc75b8bae1c7`
- **user_id**: `moise`
- **priority**: 5
- **source**: `web_explore`
- **statut**: `approved`

## Intent

Outil `pdf_adobe` : capacité liée à « pdf » (inspiré de : Adobe Developer — PDF Services API — OCR PDF - Adobe Developers)

## Why

Exploration web — gap vs registre actuel. Source: Adobe Developer — PDF Services API — OCR PDF - Adobe Developers — https://developer.adobe.com/document-services/apis/pdf-services/ocr-pdf/

## Args schema

```json
{
  "type": "object",
  "required": [
    "user_id"
  ],
  "properties": {
    "query": {
      "type": "string"
    },
    "user_id": {
      "type": "string"
    }
  }
}
```

## Context

```json
{
  "url": "https://developer.adobe.com/document-services/apis/pdf-services/ocr-pdf/",
  "focus": "pdf",
  "title": "Adobe Developer — PDF Services API — OCR PDF - Adobe Developers",
  "no_graph": true
}
```

## Cursor checklist

1. Implémenter la fonction dans `backend/tools/`
2. L'ajouter à `TOOL_FUNCS` + `TOOL_META` dans `tools/registry.py`
3. Appeler `POST /assist/tools/requests/e7120179-da7d-4fa6-adfb-cc75b8bae1c7/fulfill` avec `tool_name` + `conditions`
4. La file globale se met à jour dans `tool_requests/PENDING.md`

---

# Tool request — `speech_text`

- **id**: `8112a78b-484a-4e78-8d84-4d192d6479cb`
- **user_id**: `moise`
- **priority**: 5
- **source**: `web_explore`
- **statut**: `approved`

## Intent

Outil `speech_text` : capacité liée à « speech » (inspiré de : Best Speech to Text API - Voice AI API for Devs)

## Why

Exploration web — gap vs registre actuel. Source: Best Speech to Text API - Voice AI API for Devs — https://www.bing.com/aclick?ld=e88JBKD4KB8-I236j0tb_ePDVUCUy7P_RrfcgCgPBYSg5kW9rEXQARYU8bCbz7uw0SsgOnGkRVsnfs2JPSTrkRg_U

## Args schema

```json
{
  "type": "object",
  "required": [
    "user_id"
  ],
  "properties": {
    "query": {
      "type": "string"
    },
    "user_id": {
      "type": "string"
    }
  }
}
```

## Context

```json
{
  "url": "https://www.bing.com/aclick?ld=e88JBKD4KB8-I236j0tb_ePDVUCUy7P_RrfcgCgPBYSg5kW9rEXQARYU8bCbz7uw0SsgOnGkRVsnfs2JPSTrkRg_UVQqjh3xQBiob4p0mmA-evtmE9Ch69Q1QuXAbrIRywjsirM1rPjWy0FSQsjzys0x0zte892Bzvmunzdd5qeLKk7zLvnKsZUtPJQtKsozvy6htCNQ&u=aHR0cHMlM2ElMmYlMmZqb2luLmVsZXZlbmxhYnMuaW8lMmZhcGklMmZzcGVlY2gtdG8tdGV4dCUzZnV0bV9zb3VyY2UlM2RiaW5nJTI2dXRtX21lZGl1bSUzZGNwYyUyNnV0bV9jYW1wYWlnbiUzZGV1X25vbmJyYW5kc2VhcmNoX2RldmVsb3BlcnNfZW5nbGlzaCUyNnV0bV9pZCUzZDU3MDc3MDI0MSUyNnV0bV90ZXJtJTNkc3BlZWNoJTI1MjB0byUyNTIwdGV4dCUyNTIwd2hpc3BlciUyNTIwYXBpJTI2dXRtX2NvbnRlbnQlM2RkZXZlbG9wZXJfLV9zcGVlY2hfdG9fdGV4dF9hcGklMjZtc2Nsa2lkJTNkZTBiM2VmM2ViZjdkMTY3ZjRmNzI4NDM2YTFmZjJjMzE&rlid=e0b3ef3ebf7d167f4f728436a1ff2c31",
  "focus": "speech",
  "title": "Best Speech to Text API - Voice AI API for Devs",
  "no_graph": true
}
```

## Cursor checklist

1. Implémenter la fonction dans `backend/tools/`
2. L'ajouter à `TOOL_FUNCS` + `TOOL_META` dans `tools/registry.py`
3. Appeler `POST /assist/tools/requests/8112a78b-484a-4e78-8d84-4d192d6479cb/fulfill` avec `tool_name` + `conditions`
4. La file globale se met à jour dans `tool_requests/PENDING.md`

---

# Tool request — `whisper_speech`

- **id**: `b201efce-6dd0-4ecd-8f7f-6ad965653c6a`
- **user_id**: `moise`
- **priority**: 5
- **source**: `web_explore`
- **statut**: `approved`

## Intent

Outil `whisper_speech` : capacité liée à « whisper » (inspiré de : Whisper Speech To Text - Transcription in seconds)

## Why

Exploration web — gap vs registre actuel. Source: Whisper Speech To Text - Transcription in seconds — https://www.bing.com/aclick?ld=e8MfitW9TzrEE6ALBzjRFrDjVUCUwdn_KXbN59ZvbPbKXBc6dOt9S-cD3-0EOZ5z34qQxZ2rhrROOUEfxFSttH2JA

## Args schema

```json
{
  "type": "object",
  "required": [
    "user_id"
  ],
  "properties": {
    "query": {
      "type": "string"
    },
    "user_id": {
      "type": "string"
    }
  }
}
```

## Context

```json
{
  "url": "https://www.bing.com/aclick?ld=e8MfitW9TzrEE6ALBzjRFrDjVUCUwdn_KXbN59ZvbPbKXBc6dOt9S-cD3-0EOZ5z34qQxZ2rhrROOUEfxFSttH2JAfe8dFXg0q19hKRWQcuh9yD2Z5WwJkSB-qfBltUXvcXF6BFqiBGQco-lThIPaONYannigWozJ3wjFuswFE836ppbN53bEbFaFiMJT2XCSXuUihVw&u=aHR0cHMlM2ElMmYlMmZmaWxld29ybGQuY28lMmZlbiUyZmF1ZGlvdG90ZXh0JTNmbXNjbGtpZCUzZGZlYTMzNWNhN2UzMTFiNzg1MmEzNWVjMjYwYjM3ZDdm&rlid=fea335ca7e311b7852a35ec260b37d7f",
  "focus": "whisper",
  "title": "Whisper Speech To Text - Transcription in seconds",
  "no_graph": true
}
```

## Cursor checklist

1. Implémenter la fonction dans `backend/tools/`
2. L'ajouter à `TOOL_FUNCS` + `TOOL_META` dans `tools/registry.py`
3. Appeler `POST /assist/tools/requests/b201efce-6dd0-4ecd-8f7f-6ad965653c6a/fulfill` avec `tool_name` + `conditions`
4. La file globale se met à jour dans `tool_requests/PENDING.md`

---

# Tool request — `github_rest`

- **id**: `7638cfd3-7d24-4d06-82c6-103e751c19fe`
- **user_id**: `moise`
- **priority**: 5
- **source**: `web_explore`
- **statut**: `approved`

## Intent

Outil `github_rest` : capacité liée à « github » (inspiré de : REST API endpoints for issues - GitHub Docs)

## Why

Exploration web — gap vs registre actuel. Source: REST API endpoints for issues - GitHub Docs — https://docs.github.com/en/rest/issues

## Args schema

```json
{
  "type": "object",
  "required": [
    "user_id"
  ],
  "properties": {
    "query": {
      "type": "string"
    },
    "user_id": {
      "type": "string"
    }
  }
}
```

## Context

```json
{
  "url": "https://docs.github.com/en/rest/issues",
  "focus": "github",
  "title": "REST API endpoints for issues - GitHub Docs",
  "no_graph": true
}
```

## Cursor checklist

1. Implémenter la fonction dans `backend/tools/`
2. L'ajouter à `TOOL_FUNCS` + `TOOL_META` dans `tools/registry.py`
3. Appeler `POST /assist/tools/requests/7638cfd3-7d24-4d06-82c6-103e751c19fe/fulfill` avec `tool_name` + `conditions`
4. La file globale se met à jour dans `tool_requests/PENDING.md`

---

# Tool request — `weather_free`

- **id**: `e0166e6f-ee9d-4cf3-95f5-9e546237939d`
- **user_id**: `moise`
- **priority**: 5
- **source**: `web_explore`
- **statut**: `approved`

## Intent

Outil `weather_free` : capacité liée à « weather » (inspiré de : Free Weather API - 50+ Weather API Endpoints)

## Why

Exploration web — gap vs registre actuel. Source: Free Weather API - 50+ Weather API Endpoints — https://www.bing.com/aclick?ld=e8638Nd8iJfa3suSfchEkUXTVUCUzUEFHRq06TrUAsPVK_wOjGgMb19FB_2UjF0ma1NAgqhxaARCU_G6K4R7so_Xc

## Args schema

```json
{
  "type": "object",
  "required": [
    "user_id"
  ],
  "properties": {
    "query": {
      "type": "string"
    },
    "user_id": {
      "type": "string"
    }
  }
}
```

## Context

```json
{
  "url": "https://www.bing.com/aclick?ld=e8638Nd8iJfa3suSfchEkUXTVUCUzUEFHRq06TrUAsPVK_wOjGgMb19FB_2UjF0ma1NAgqhxaARCU_G6K4R7so_Xc0urGDmvvTxj4Ok02-BonZXNxkhRz8olvaxrcbNY5nqX2YsRGBU3NUIpmIbFrXKFNPBpdIh_5XCt4__du_2D8SzAdTODtcqt6kXNVDYxsOLfg6kQ&u=aHR0cHMlM2ElMmYlMmZ3d3cueHdlYXRoZXIuY29tJTJmcHJvZHVjdHMlMmZ3ZWF0aGVyLWFwaSUzZm1zY2xraWQlM2RhZmVkMzkxYzgzMjAxODZjM2JhYzUyMTQ5ZGE1MWI2YSUyNnV0bV9zb3VyY2UlM2RiaW5nJTI2dXRtX21lZGl1bSUzZGNwYyUyNnV0bV9jYW1wYWlnbiUzZEFQSSUyNTIwYW5kJTI1MjBNYXBwaW5nJTI1MjAtJTI1MjBQYWlkJTI1MjBzZWFyY2glMjZ1dG1fdGVybSUzZGphdmFzY3JpcHQlMjUyMHdlYXRoZXIlMjUyMGFwaSUyNnV0bV9jb250ZW50JTNkQVBJJTI1MjBhbmQlMjUyME1hcHBpbmc&rlid=afed391c8320186c3bac52149da51b6a",
  "focus": "weather",
  "title": "Free Weather API - 50+ Weather API Endpoints",
  "no_graph": true
}
```

## Cursor checklist

1. Implémenter la fonction dans `backend/tools/`
2. L'ajouter à `TOOL_FUNCS` + `TOOL_META` dans `tools/registry.py`
3. Appeler `POST /assist/tools/requests/e0166e6f-ee9d-4cf3-95f5-9e546237939d/fulfill` avec `tool_name` + `conditions`
4. La file globale se met à jour dans `tool_requests/PENDING.md`
