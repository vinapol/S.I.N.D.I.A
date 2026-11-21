"""Autorisation Google une pour toutes — navigateur local, token caché.

Usage (depuis backend/) :
  ../.venv/bin/python tools/google_oauth.py

Pré-requis : backend/credentials.json (OAuth client ID, application de bureau).
Résultat : backend/data/google_token.json (rafraîchi automatiquement ensuite).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from google_auth_oauthlib.flow import InstalledAppFlow

from tools.google_api import CREDENTIALS_FILE, SCOPES, TOKEN_FILE


def main() -> None:
    if not CREDENTIALS_FILE.is_file():
        print(f"credentials introuvable : {CREDENTIALS_FILE}")
        print(
            "Google Cloud Console → APIs et services → Identifiants → "
            "OAuth client ID → Application de bureau → télécharger le JSON → "
            "le placer dans backend/credentials.json"
        )
        sys.exit(1)
    if TOKEN_FILE.is_file():
        print(f"un token existe déjà ({TOKEN_FILE}) — reprise de l'autorisation")
    flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
    creds = flow.run_local_server(port=61335, prompt="consent")
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(creds.to_json())
    print(f"OK — token enregistré : {TOKEN_FILE}")
    print("Les tools agenda_* et mail_* sont prêts (GOOGLE_INTEGRATIONS=1).")


if __name__ == "__main__":
    main()
