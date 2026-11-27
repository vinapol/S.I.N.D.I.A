"""Baseline Phase 0 — % de phrases couvertes par fast_path (sans LLM).

Usage (depuis sindia/backend) :
  PYTHONPATH=. python -m scripts.baseline_fast_path
"""

from __future__ import annotations

from input.parse_guard import fast_path

# Corpus quotidien FR — attendu = intent ou None si volontairement ambigu
CORPUS: list[tuple[str, str | None]] = [
    ("note que je préfère le thé vert", "REMEMBER"),
    ("rappelle-moi mes compétences", "RECALL"),
    ("tu te souviens de mon projet ?", "RECALL"),
    ("ouvre mon agenda", "LIST_AGENDA"),
    ("qu'est-ce que j'ai demain ?", "LIST_AGENDA"),
    ("mes prochains rdv", "LIST_AGENDA"),
    ("agenda de la semaine", "LIST_AGENDA"),
    ("bloque un rdv pour dentiste", "CREATE_EVENT"),
    ("montre mes mails", "LIST_MAIL"),
    ("mes derniers mails", "LIST_MAIL"),
    ("triage mes mails", "MAIL_TRIAGE"),
    ("météo à Lyon", "WEATHER_FREE"),
    ("weather Paris", "WEATHER_FREE"),
    ("quelle est la charge de ma machine ?", "SYSTEM_STATS"),
    ("CPU et RAM ?", "SYSTEM_STATS"),
    ("cherche Ollama embeddings", "SEARCH_WEB"),
    ("liste les fichiers", "LIST_FILES"),
    ("lis le fichier README.md", "READ_LOCAL_FILE"),
    ("lis la facture pdf", "READ_PDF_INVOICE"),
    ("génère une facture pour ACME 3j", "GENERATE_INVOICE_PDF"),
    ("émets une facture pour Client Dupont", "GENERATE_INVOICE_PDF"),
    ("Félix est un chat", "REMEMBER"),
    ("les chats sont des mammifères", "REMEMBER"),
    ("est-ce que Félix est un mammifère ?", "DEDUCE"),
    ("combien font 12 * 8 ?", "COMPUTE_ARITH"),
    ("remplis les relations depuis ce texte", "FILL_RELATIONS"),
    ("prépare un plan pour lancer le site", "PLANIFY"),
    ("et si j'annule le rendez-vous ?", "SIMULATE"),
    ("liste mes objectifs du jour", "DAY_STATUS"),
    ("où en sont mes plans HITL ?", "DAY_STATUS"),
    ("montre mes prospects", "PROSPECT"),
    ("pipeline leads", "PROSPECT"),
    ("qu'est-ce qu'il y a sur la table ?", "VISION"),
    ("analyse cette image", "VISION"),
    ("bonjour ça va ?", "CHITCHAT"),
    ("explique-moi ton architecture", None),  # ambigu → LLM OK
]


def main() -> None:
    ok = 0
    miss = 0
    wrong = 0
    still_llm: list[str] = []
    for msg, expected in CORPUS:
        hit = fast_path(msg)
        got = hit[0] if hit else None
        if expected is None:
            if got is None:
                ok += 1
                status = "OK  (llm)"
                still_llm.append(msg)
            else:
                wrong += 1
                status = f"OVER {got}"
        elif got == expected:
            ok += 1
            status = "OK"
        elif got is None:
            miss += 1
            status = "MISS"
            still_llm.append(msg)
        else:
            wrong += 1
            status = f"WRONG {got}"
        print(f"{status:12}  expect={expected!s:22}  {msg!r}")

    n = len(CORPUS)
    must = [(m, e) for m, e in CORPUS if e is not None]
    hit_must = sum(1 for m, e in must if (fast_path(m) or (None,))[0] == e)
    pct = 100.0 * hit_must / len(must) if must else 0.0
    print(f"\nscore={ok}/{n}  miss={miss}  wrong={wrong}")
    print(f"fast_path accuracy on expected intents: {hit_must}/{len(must)} = {pct:.1f}%")
    print(f"cible plan ≥70% — {'PASS' if pct >= 70 else 'TODO'}")
    if still_llm:
        print("encore LLM / miss:")
        for m in still_llm[:10]:
            print(f"  - {m}")


if __name__ == "__main__":
    main()
