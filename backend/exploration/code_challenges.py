"""Gestionnaire d'exercices de code pour l'errance active (Niveau 2).

Maintient une file de challenges Python prédéfinis (et extensibles).
Chaque challenge est un exercice avec signature + assertions déterministes.
Statuts : pending → passed | failed | skipped.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any

# ---------------------------------------------------------------------------
# Exercices préchargés  (ne requièrent que la stdlib Python)
# ---------------------------------------------------------------------------

BUILTIN_CHALLENGES: list[dict[str, Any]] = [
    {
        "id": str(uuid.UUID(int=1)),
        "sujet": "algorithmique",
        "description": "Écris une fonction `trier(lst)` qui retourne une nouvelle liste triée en ordre croissant.",
        "assertions": (
            "assert trier([3, 1, 2]) == [1, 2, 3]\n"
            "assert trier([]) == []\n"
            "assert trier([7]) == [7]\n"
            "assert trier([5, 5, 1]) == [1, 5, 5]"
        ),
        "difficulte": 1,
        "statut": "pending",
        "tentatives": 0,
        "snippet_id": None,
    },
    {
        "id": str(uuid.UUID(int=2)),
        "sujet": "algorithmique",
        "description": "Écris une fonction `fibonacci(n)` qui retourne le n-ième terme de la suite de Fibonacci (F(0)=0, F(1)=1).",
        "assertions": (
            "assert fibonacci(0) == 0\n"
            "assert fibonacci(1) == 1\n"
            "assert fibonacci(10) == 55\n"
            "assert fibonacci(20) == 6765"
        ),
        "difficulte": 1,
        "statut": "pending",
        "tentatives": 0,
        "snippet_id": None,
    },
    {
        "id": str(uuid.UUID(int=3)),
        "sujet": "texte",
        "description": "Écris une fonction `palindrome(mot)` qui retourne True si le mot est un palindrome (insensible à la casse).",
        "assertions": (
            "assert palindrome('radar') == True\n"
            "assert palindrome('Radar') == True\n"
            "assert palindrome('bonjour') == False\n"
            "assert palindrome('') == True"
        ),
        "difficulte": 1,
        "statut": "pending",
        "tentatives": 0,
        "snippet_id": None,
    },
    {
        "id": str(uuid.UUID(int=4)),
        "sujet": "texte",
        "description": (
            "Écris une fonction `compter_mots(texte)` qui retourne le nombre de mots dans un texte "
            "(mots séparés par des espaces ou ponctuation courante)."
        ),
        "assertions": (
            "assert compter_mots('bonjour monde') == 2\n"
            "assert compter_mots('') == 0\n"
            "assert compter_mots('un, deux, trois.') == 3\n"
            "assert compter_mots('  espaces  ') == 1"
        ),
        "difficulte": 2,
        "statut": "pending",
        "tentatives": 0,
        "snippet_id": None,
    },
    {
        "id": str(uuid.UUID(int=5)),
        "sujet": "structures",
        "description": (
            "Écris une fonction `inverser_dict(d)` qui retourne un dictionnaire inversé "
            "(valeurs → clés). Si plusieurs clés ont la même valeur, conserve la dernière."
        ),
        "assertions": (
            "assert inverser_dict({'a': 1, 'b': 2}) == {1: 'a', 2: 'b'}\n"
            "assert inverser_dict({}) == {}\n"
            "assert inverser_dict({'x': 'y'}) == {'y': 'x'}"
        ),
        "difficulte": 2,
        "statut": "pending",
        "tentatives": 0,
        "snippet_id": None,
    },
    {
        "id": str(uuid.UUID(int=6)),
        "sujet": "structures",
        "description": (
            "Écris une fonction `aplatir(lst)` qui aplatit une liste de listes de profondeur 1 "
            "en une seule liste."
        ),
        "assertions": (
            "assert aplatir([[1, 2], [3, 4]]) == [1, 2, 3, 4]\n"
            "assert aplatir([]) == []\n"
            "assert aplatir([[1], [], [2, 3]]) == [1, 2, 3]"
        ),
        "difficulte": 1,
        "statut": "pending",
        "tentatives": 0,
        "snippet_id": None,
    },
    {
        "id": str(uuid.UUID(int=7)),
        "sujet": "algorithmique",
        "description": "Écris une fonction `est_premier(n)` qui retourne True si n est un nombre premier.",
        "assertions": (
            "assert est_premier(2) == True\n"
            "assert est_premier(3) == True\n"
            "assert est_premier(4) == False\n"
            "assert est_premier(17) == True\n"
            "assert est_premier(1) == False\n"
            "assert est_premier(0) == False"
        ),
        "difficulte": 2,
        "statut": "pending",
        "tentatives": 0,
        "snippet_id": None,
    },
    {
        "id": str(uuid.UUID(int=8)),
        "sujet": "texte",
        "description": (
            "Écris une fonction `extraire_nombres(texte)` qui retourne la liste de tous les "
            "entiers présents dans une chaîne de texte."
        ),
        "assertions": (
            "assert extraire_nombres('il y a 3 chats et 12 chiens') == [3, 12]\n"
            "assert extraire_nombres('aucun') == []\n"
            "assert extraire_nombres('42') == [42]"
        ),
        "difficulte": 2,
        "statut": "pending",
        "tentatives": 0,
        "snippet_id": None,
    },
    {
        "id": str(uuid.UUID(int=9)),
        "sujet": "structures",
        "description": (
            "Écris une fonction `compter_occurrences(lst)` qui retourne un dictionnaire "
            "{ élément: nombre_d_occurrences } pour chaque élément de la liste."
        ),
        "assertions": (
            "assert compter_occurrences([1, 2, 1, 3, 2, 1]) == {1: 3, 2: 2, 3: 1}\n"
            "assert compter_occurrences([]) == {}\n"
            "assert compter_occurrences(['a', 'b', 'a']) == {'a': 2, 'b': 1}"
        ),
        "difficulte": 1,
        "statut": "pending",
        "tentatives": 0,
        "snippet_id": None,
    },
    {
        "id": str(uuid.UUID(int=10)),
        "sujet": "algorithmique",
        "description": (
            "Écris une fonction `recherche_binaire(lst, cible)` qui retourne l'index de `cible` "
            "dans une liste triée, ou -1 si absente."
        ),
        "assertions": (
            "assert recherche_binaire([1, 3, 5, 7, 9], 5) == 2\n"
            "assert recherche_binaire([1, 3, 5, 7, 9], 6) == -1\n"
            "assert recherche_binaire([], 1) == -1\n"
            "assert recherche_binaire([42], 42) == 0"
        ),
        "difficulte": 3,
        "statut": "pending",
        "tentatives": 0,
        "snippet_id": None,
    },
]


def get_all_challenges() -> list[dict]:
    """Retourne tous les challenges intégrés (copie profonde)."""
    import copy
    return copy.deepcopy(BUILTIN_CHALLENGES)


def get_pending_challenges() -> list[dict]:
    """Retourne les challenges en attente (non encore traités)."""
    return [c for c in get_all_challenges() if c["statut"] == "pending"]


def challenges_summary() -> dict:
    """Résumé statistique de la file de challenges."""
    all_c = get_all_challenges()
    return {
        "total": len(all_c),
        "pending": sum(1 for c in all_c if c["statut"] == "pending"),
        "passed": 0,   # sera enrichi par snippet_store si DB dispo
        "failed": 0,
        "skipped": 0,
    }
