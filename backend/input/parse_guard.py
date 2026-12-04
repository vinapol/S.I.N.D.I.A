"""Garde-fous déterministes post-LLM (cas ambigus fréquents)."""

from __future__ import annotations

import re

from core.infer_symbols import sans_accents
from input.dates_fr import extract_date, strip_date_expr

_GREETING_RE = re.compile(
    r"(?i)^\s*(?:bonjour|salut|hey|hello|coucou|bonsoir|hi)\b"
)
_DAY_PLAN_RE = re.compile(
    r"(?i)\b(?:qu['’]as[- ]tu|qu['’]avez[- ]vous|as[- ]tu|avez[- ]vous)\s+"
    r"pr[eé]vu\b"
    r"|\bpr[eé]vu\s+(?:de\s+faire\s+)?aujourd['’]hui\b"
    r"|\b(?:tes|vos|mes)\s+(?:plans?|objectifs?)\s+(?:du\s+jour|aujourd['’]hui)\b"
    r"|\bquoi\s+(?:de\s+)?pr[eé]vu\s+aujourd['’]hui\b"
    r"|\bprogramme\s+aujourd['’]hui\b"
)
_LIST_DAY_STATUS_RE = re.compile(
    r"(?i)\b(?:liste|lister|montre|affiche|donne|quels?\s+sont)\b.{0,40}\b"
    r"(?:objectifs?|plans?\s*hitl|plans?\s+hitl|checklist|pack\s+du\s+jour)\b"
    r"|\bobjectifs?\b.{0,30}\bplans?\s*hitl\b"
    r"|\bplans?\s*hitl\b.{0,30}\bobjectifs?\b"
    r"|\bo[uù]\s+en\s+(?:sont|est)\b.{0,40}\b(?:plans?\s*hitl|objectifs?|checklist)\b"
    r"|\b(?:mes\s+)?plans?\s*hitl\b"
)
_WORLD_STATUS_RE = re.compile(
    r"(?i)"
    r"(?:\bo[uù]\s+en\s+est\s+le\s+monde\b)"
    r"|(?:\b[eé]tat\s+du\s+monde\b)"
    r"|(?:\bmonde\s+num[eé]rique\b)"
    r"|(?:\bstatus\s+monde\b)"
    r"|(?:\b(?:montre|affiche|donne)\b.{0,24}\b(?:[eé]tat\s+(?:du\s+)?monde|slots?\s+monde)\b)"
    r"|(?:\bdigital\s*state\b)"
)
_MY_TICKETS_RE = re.compile(
    r"(?i)"
    r"(?:\b(?:mes|mon)\s+tickets?\b)"
    r"|(?:\btickets?\s+qui\s+me\s+(?:sont|est)\s+attribu[eé]s?\b)"
    r"|(?:\btickets?\s+(?:qui\s+)?m['’](?:ont|a)\s+[eé]t[eé]\s+attribu[eé]s?\b)"
    r"|(?:\bt[aâ]ches?\s+qui\s+me\s+(?:sont|est)\s+attribu[eé]e?s?\b)"
    r"|(?:\b(?:liste|lister|montre|affiche|donne)\b.{0,40}\b"
    r"(?:mes\s+)?(?:tickets?|t[aâ]ches?)\b.{0,40}\b"
    r"(?:attribu|assign|texer)\b)"
    r"|(?:\b(?:tickets?|t[aâ]ches?)\b.{0,24}\b(?:texer|assign[eé]e?s?)\b)"
)
_REMEMBER_RE = re.compile(
    r"(?i)^\s*(note\s+que|note\s*:|enregistre\s+que|retiens\s+que|"
    r"souviens[- ]toi\s+que|mémorise\s+que)\b"
)
_RECALL_RE = re.compile(
    r"(?i)\b(tu te souviens|rappelle[- ]moi|quel(?:le)?\s+(?:est\s+)?mon\b|"
    r"c['’]était\s+quoi)\b"
)
_INSTANCE_RE = re.compile(
    r"(?i)^\s*(.+?)\s+est\s+(?:un|une|des)\s+(.+?)\s*\??\s*$"
)
_SUBSET_RE = re.compile(
    r"(?i)^\s*les\s+(.+?)\s+sont\s+(?:des|de\s+la|du)\s+(.+?)\s*\.?\s*$"
)
# Localisation spatiale : « X est en Y », « X se trouve en Y », « X est situé
# dans Y » → relation nommée (pair situé_dans), PAS une instance ni un subset
# (subset relie deux ensembles ; « lyon ∈ franca » ferait de franca un sac
# d'éléments hétérogènes). « à » seul écarté (ambigu : « ce livre est à moi »,
# « à 500 km »). Les négations n'y entrent pas.
SPATIAL_RE = re.compile(
    r"(?i)^(?:les\s+|la\s+|le\s+|l['’])?(.+?)\s+"
    r"(?:est\s+situ[ée]e?|sont\s+situ[ée]s?|est\s+plac[ée]e?|se\s+trouve(?:nt)?|"
    r"se\s+situe(?:nt)?|est|sont)\s+"
    r"(?:sur\s+(?:la|le|les|l['’])?|en|au|aux|dans(?:\s+(?:la|le|les|l['’]))?)"
    r"\s+(.+?)\s*[.,!?]?\s*$"
)
# Linguistique : ces mots marquent une négation → pas de candidate positive.
_NEGATION_RE = re.compile(r"(?i)\b(ne|pas|jamais|plus|aucun|aucune|ni)\b")
_DEDUCE_RE = re.compile(
    r"(?i)^\s*est[- ]ce\s+que\s+(.+?)\s+est\s+(?:un|une|des)?\s*(.+?)\s*\??\s*$"
)
# Question d'inclusion plurielle : « est-ce que les X sont des Y ? »
_QUESTION_SUBSET_RE = re.compile(
    r"(?i)^\s*est[- ]ce\s+que\s+les\s+(.+?)\s+sont\s+(?:des|de\s+la|du)\s+(.+?)\s*\?\s*$"
)
# Question d'appartenance sans « est-ce que » : « le canari est un oiseau ou pas ? »
_QUESTION_DEDUCE_RE = re.compile(
    r"(?i)^\s*(?:est[- ]ce\s+que\s+)?(.+?)\s+est\s+(?:un|une|des)\s+(.+?)\?\s*$"
)
# Linguistique : ces mots en tête de question → pas une déduction symbolique
_INTERROGATIVES = ("quel", "quoi", "qui", "comment", "combien", "où", "pourquoi", "quand")
# Accélérateur : formulations directes + polies (« tu peux me chercher… »)
_SEARCH_RE = re.compile(
    r"(?i)^\s*"
    r"(?:(?:est[- ]ce\s+que\s+)?(?:tu\s+)?(?:peux|pourrais)(?:[- ]tu)?\s+(?:me\s+)?)?"
    r"(?:cherche(?:r)?|recherche(?:r)?|trouve(?:r|-moi)?|google|search)"
    r"(?:\s+(?:sur\s+(?:le\s+)?(?:web|internet)))?"
    r"(?:\s+moi)?"
    r"\s+(.+)$"
)
# Filet correct_intent : besoin d'info externe même hors verbe « cherche »
_EXTERNAL_INFO_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:cherche(?:r)?|recherche(?:r)?|trouve(?:r|-moi)?|google|search)\b|"
    r"\b(?:sur\s+(?:le\s+)?(?:web|internet)|en\s+ligne)\b|"
    r"\b(?:où\s+(?:trouver|chercher)|quels?\s+sites?|sites?\s+de|"
    r"plateformes?\s+(?:pour|de)|alternatives?\s+(?:à|a|open))"
    r"\b|"
    r"\b(?:derni[eè]res?\s+news|actualit[ée]s?)\b"
    r")"
)
# Bloque la recherche web seulement pour les données locales de l'utilisateur.
# « projet de loi », « facture électronique », « mémoire DDR » restent des
# sujets web : le mot seul ne suffit plus.
_SEARCH_LOCAL_BLOCK_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:souviens(?:-toi)?|rappelle[- ]moi)\b"
    r"|\b(?:mon|ma|mes|notre|nos|ton|ta|tes)\s+"
    r"(?:drive|gmail|e?-?mails?|courriels?|agenda|rdv|rendez[- ]vous|"
    r"fichiers?|dossiers?|factures?|projets?|graphes?|m[eé]moires?)\b"
    r"|\b(?:dans|sur|du)\s+(?:le|la|mon|ma|mes|notre|nos)\s+"
    r"(?:drive|gmail|agenda|graphe|m[eé]moire|fichiers?)\b"
    r"|\bfichiers?\s+(?:local(?:aux)?|sur\s+(?:le\s+)?disque)\b"
    r")"
)


def _extract_search_query(msg: str) -> str:
    """Query SEARCH_WEB depuis un message (fast_path / filet correct_intent)."""
    text = (msg or "").strip()
    m = _SEARCH_RE.match(text)
    if m:
        return m.group(1).strip(" ?.!")[:300]
    q = re.sub(
        r"(?i)^\s*(?:est[- ]ce\s+que\s+)?(?:tu\s+)?(?:peux|pourrais)(?:[- ]tu)?\s+(?:me\s+)?",
        "",
        text,
    )
    q = re.sub(
        r"(?i)^\s*(?:cherche(?:r)?|recherche(?:r)?|trouve(?:r|-moi)?|google|search)"
        r"(?:\s+(?:sur\s+(?:le\s+)?(?:web|internet)))?(?:\s+moi)?\s+",
        "",
        q,
    )
    q = re.sub(r"(?i)^\s*(?:où\s+(?:trouver|chercher)|quels?\s+sites?)\s+", "", q)
    q = q.strip(" ?.!")[:300]
    return q or text[:300]


def wants_web_search(msg: str) -> bool:
    """True si le message demande clairement une info live / externe."""
    text = (msg or "").strip()
    if not text or _SEARCH_LOCAL_BLOCK_RE.search(text):
        return False
    if _SEARCH_RE.match(text):
        return True
    return bool(_EXTERNAL_INFO_RE.search(text))


_FILL_RE = re.compile(
    r"(?i)\b(remplis?\s+les\s+relations|extrais?\s+les\s+(?:ensembles|relations)|"
    r"mets?\s+[àa]\s+jour\s+le\s+graphe|alimente\s+le\s+graphe)\b"
)
# Ensemble commun / relation entre A et B (graphe symbolique)
_COMMON_SET_RE = re.compile(
    r"(?i)(?:premier\s+|premi[eè]re\s+)?(?:ensemble|set)\s+commun\w*"
    r"\s+(?:entre|de)\s+(.+?)\s+et\s+(.+?)(?:\s*\?|$)"
)
_RELATION_ENTRE_RE = re.compile(
    r"(?i)(?:quelle\s+)?relations?\s+"
    r"(?:y\s+a[- ]t[- ]il\s+)?"
    r"(?:entre|de)\s+(.+?)\s+et\s+(.+?)(?:\s*\?|$)"
)
_GRAPH_NOISE_RE = re.compile(
    r"(?i)\s*(?:dans\s+(?:ton|le)\s+graph(?:he)?(?:\s+de\s+relations?)?"
    r"|en\s+te\s+basant\s+sur.{0,40}"
    r"|sur\s+(?:les\s+)?relations?\s+que\s+tu\s+connais"
    r"|d['’]apr[eè]s\s+(?:ton|le)\s+graph(?:he)?)\s*"
)
_CREATE_FILE_RE = re.compile(
    r"(?i)\b(?:"
    r"cr[ée](?:[ée]z?|er|[ée])\s+(?:moi\s+)?(?:un\s+|le\s+|nouveau\s+)?"
    r"(?:fichier|script|module)(?:\s+(?:python|texte|txt|markdown|md|json))?"
    r"|"
    r"(?:g[ée]n[èe]re|fais|fait)\s+(?:moi\s+)?(?:un\s+)?"
    r"(?:fichier|script)(?:\s+(?:python|texte|txt|\.py|\.txt))?"
    r"|"
    r"[ée]cris?\s+(?:moi\s+)?(?:dans|sur|un)\s+(?:le\s+fichier\s+|fichier\s+|un\s+fichier\s+)?"
    r"|"
    r"sauvegarde\s+(?:[çc]a\s+|ceci\s+)?(?:dans|en)\s+(?:un\s+)?fichier"
    r")"
)
_CREATE_FILE_PATH_RE = re.compile(
    r"(?i)(~/[\w./\-]+|/[\w./\-]+|"
    r"[\w./\-]+\.(?:py|txt|md|json|ts|tsx|js|jsx|css|html|csv|sh|yml|yaml|toml))"
)
_READ_FILE_RE = re.compile(r"(?i)\b(lis|ouvre|affiche)\s+(?:le\s+|la\s+)?fichier\b")
_GENERATE_INVOICE_RE = re.compile(
    r"(?i)\b(?:"
    r"(?:g[eé]n[eè]re|g[eé]n[eé]rer|cr[eé]e|cr[eé]er|[eé]mets?|[eé]mettre|"
    r"produis|produire|fais|faire)\s+(?:moi\s+)?(?:une?\s+|la\s+)?"
    r"(?:facture|invoice)\b"
    r"|"
    r"(?:facture|invoice)\s+(?:pdf\s+)?(?:pour|client)\b"
    r"|"
    r"(?:nouvelle|nouvel)\s+facture\b"
    r")"
)
_VISION_SCENE_RE = re.compile(
    r"(?i)\b(?:"
    r"qu['’]est[- ]ce\s+qu['’]il\s+y\s+a\s+(?:sur|dans|devant)\b|"
    r"que\s+vois[- ]tu\b|"
    r"objets?\s+(?:sur|dans)\s+(?:la\s+|le\s+|l['’])?(?:table|bureau|sc[eè]ne)|"
    r"inventaire\s+(?:de\s+)?(?:la\s+)?sc[eè]ne|"
    r"analyse(?:r)?\s+(?:cette\s+|l['’]|la\s+)?(?:image|photo|capture)|"
    r"observe(?:r)?\s+(?:cette\s+|l['’]|la\s+)?(?:image|photo|sc[eè]ne)"
    r")"
)
_RUN_PYTHON_RE = re.compile(
    r"(?i)\b(?:"
    r"(?:ex[eé]cute|execute|lance|run|[eé]value)\s+"
    r"(?:(?:moi\s+)?(?:ce|le|du|un)\s+)?(?:code\s+)?python\b|"
    r"python\s*:\s*|"
    r"```(?:python|py)\b"
    r")"
)
_INVOICE_CLIENT_RE = re.compile(
    r"(?i)\b(?:pour|client)\s+(?:le\s+|la\s+|l['’])?"
    r"([A-Za-zÀ-ÿ0-9][\wÀ-ÿ .&\-]{1,60})"
)
_INVOICE_DAYS_RE = re.compile(
    r"(?i)\b(\d+(?:[.,]\d+)?)\s*(?:j(?:ours?)?(?:-homme)?|jh)\b"
)
_READ_PDF_INVOICE_RE = re.compile(
    r"(?i)\b(?:"
    r"(?:lis|ouvre|affiche|extrais?|parse)\s+(?:moi\s+)?(?:la\s+|le\s+|une?\s+)?"
    r"(?:facture|invoice)\b"
    r"|"
    r"facture\s+(?:pdf|PDF)\b"
    r"|"
    r"(?:lis|ouvre)\s+(?:le\s+)?(?:pdf|PDF)\s+(?:de\s+)?(?:la\s+)?facture\b"
    r")"
)
_PDF_PATH_RE = re.compile(
    r"(?i)(~/[\w./\-]+\.pdf|/[\w./\-]+\.pdf|[\w./\-]+\.pdf)"
)
_LIST_FILES_RE = re.compile(r"(?i)\b(liste|liste-moi|lister)\s+(?:les\s+fichiers|le\s+dossier|mon\s+dossier|le\s+contenu)")
# « tous les X sont Y sauf Z » → règle avec exception
_RULE_SAUFA_ALL_RE = re.compile(
    r"(?i)^tous\s+les\s+(.+?)\s+(?:sont|seront)\s+(.+?)\s+"
    r"sauf\s+(?:les\s+|le\s+|la\s+|l'|des\s+|de\s+la\s+|du\s+)?(.+?)\s*[.,!?]?\s*$"
)
# « tous les X [verbe en -ent] Y [sauf Z] » → même traitement
_RULE_VERBE_RE = re.compile(
    r"(?i)^tous\s+les\s+(.+?)\s+(\S+ent)(?:\s+(.+?))?\s*[.,!?]?\s*$"
)
_RULE_SAUF_SPLIT_RE = re.compile(
    r"^(.*?)(?:\s+sauf\s+(?:les\s+|le\s+|la\s+|l')?(.+))?\s*$"
)
# pluriel → singulier naïf pour les verbes (conclusion = symbole de propriété)
_IRREG_PLURIEL = {
    "peuvent": "peut", "vont": "va", "font": "fait", "ont": "a",
    "savent": "sait", "doivent": "doit", "viennent": "vient",
    "sont": "est", "seront": "sera",
}
_RULE_IF_RE = re.compile(r"(?i)^si\s+.+?\s+(?:est|sont)\b.+\balors\b")
# --- Négations explicites ---
# « les X ne sont pas des Y » → not_subset
_NEG_NOT_SUBSET_RE = re.compile(
    r"(?i)^les\s+(.+?)\s+ne\s+(?:sont|seront)\s+pas\s+(?:des|de\s+la|du|de\s+l')\s*(.+?)\s*[.!?]?\s*$"
)
# « le/l'/la X n'est pas un(e) Y » → not_instance
_NEG_NOT_INSTANCE_RE = re.compile(
    r"(?i)^(?:un|une|le|la|l')?\s*(.+?)\s+n['’](?:est|est\s+plus)\s+pas\s+(?:(?:un|une|le|la|l'|des|de\s+la|du)\s*)?(.+?)\s*[.!?]?\s*$"
)
# « les X ne <verbe> pas [obj] » → not_instance (verbe → prédicat au singulier)
_NEG_VERBE_RE = re.compile(
    r"(?i)^les\s+(.+?)\s+ne\s+(\S+?)(?:\s+(.+?))?\s+pas\s*[.!?]?\s*$"
)
# --- Quantificateurs ---
_COUNT_RE = re.compile(r"(?i)^combien\s+(?:d['’]|de\s+|des\s+)(.+?)\s*\??\s*$")
_EXISTS_RE = re.compile(
    r"(?i)^(?:est[- ]ce\s+qu[e'’]\s*)?(?:y\s+a[- ]t[- ]il|existe[- ]t[- ]il|il\s+y\s+a)\s+"
    r"(?:des?\s+|du\s+|de\s+la\s+|d['’])?(.+?)\s*\??\s*$"
)
_FORALL_Q_RE = re.compile(
    r"(?i)^tous\s+les\s+(.+?)\s+\S+?-ils\s+(?:des\s+|de\s+la\s+|du\s+|de\s+l')?(.+?)\s*\?\s*$"
)
# --- Arithmétique ---
_ARITH_PREFIX_RE = re.compile(
    r"(?i)^(?:combien\s+font|calcule[rz]?|que\s+vaut|combien\s+(?:ça|c['’])\s*(?:fait|vaut))\s*:?\s*(.+)$"
)
_ARITH_ONLY_RE = re.compile(r"^[0-9+\-*/%()^. ,]+$")
# --- Déclencheurs d'outils ---
# « quand je parle d'oiseaux, cherche sur le web » → prefix capte le sujet,
# la queue (après la virgule) décide de l'outil.
_TRIGGER_PREFIX_RE = re.compile(
    r"(?i)^(?:quand|si|lorsque|des\s+que)\s+(?:je\s+)?(?:parle[sz]?\b|mentionne[sz]*\b|"
    r"[ée]voque[sz]*\b|il\s+est\s+question\s+|c['’]est\s+)"
    r"(?:d['’]|de\s+(?:l['’]|la|le)|des|du|d['’]un[e]?)?\s*(?:un[e]?\s+|le\s+|la\s+|l['’])?"
    r"(.+?)\s*[,.;:!?]"
)
# outil déduit de la queue de phrase
_TRIG_WEB_RE = re.compile(r"(?i)\b(recherc\w+|google\w*|sur\s+le\s+web|cherche\w*)\b")
_TRIG_PAGE_RE = re.compile(r"(?i)\b(lis|lire|ouvre|ouvrir|affiche\w*|page\s+web|consulte\w*)\b")
_TRIG_AGENDA_LIST_RE = re.compile(
    r"(?i)\b(consulte\w*\s+(?:mon|le|l')?\s*agenda|regarde\s+(?:mon|le)?\s*agenda|l'agenda|mon\s+agenda)\b"
)
_TRIG_AGENDA_CREATE_RE = re.compile(r"(?i)\b(ajoute\w*|cr[ée]\w*|bloque\w*)\b.{0,40}\bagenda\b|\bagenda\b.{0,20}\b(ajout\w*|cr[ée]\w*)\b")
_TRIG_MAIL_LIST_RE = re.compile(r"(?i)\b((?:lis|lire|consulte\w*|regarde\w*|affiche|liste|check)\w*\s+(?:mes\s+)?mails?\b|mails?\b.{0,25}\b(lis|lire|consulte\w*|regarde\w*|affiche|liste)\b)")
_TRIG_MAIL_SEND_RE = re.compile(r"(?i)\b(envoie\w*|envoyer)\b.{0,30}\bmail\b")
_TRIG_DOC_RE = re.compile(r"(?i)\b(document\w*|mes\s+docs)\b")
# --- Drive / Sheets ---
_SHEET_URL_RE = re.compile(r"(?i)docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{20,})")
_AJOUT_FEUILLE_RE = re.compile(
    r"(?i)\bajoute[rz]?\s+(?:une\s+ligne\s+|la\s+ligne\s+)?[«\"']?(.+?)[»\"']?\s*"
    r"à\s+(?:ma|la|mon|au)\s+(?:feuille|classeur|sheet)"
)
_SHEET_READ_VERB_RE = re.compile(r"(?i)\b(lis|lire|ouvre|affiche|montre|consulte)\b")


def singularize(s: str) -> str:
    """Sans accent + strip + singulier FR naïf (casse préservée, casse basse
    appliquée plus tard par norm_symbol côté graphe)."""
    t = sans_accents(s).strip()
    if len(t) > 4 and t.endswith("eaux"):
        return t[:-1]
    if len(t) > 4 and t.endswith("aux"):
        return t[:-3] + "al"
    if len(t) > 3 and t.endswith("s") and not t.endswith(("us", "is", "ss", "ois")):
        return t[:-1]
    return t


def _strip_deduce_noise(term: str) -> str:
    """élément/set_name d'une question : retire article, « est-ce qu' » et « ou pas »."""
    t = (term or "").strip()
    t = re.sub(r"(?i)^est[- ]ce\s+qu[e'’]?\s*", "", t)
    t = re.sub(r"(?i)^(?:les|des|un|une|le|la|l')\s+", "", t)
    t = re.sub(r"(?i)\s+ou\s+pas\s*$", "", t)
    return t.strip(" ?.")


def spatial_pair(msg: str) -> tuple[str, str] | None:
    """(gauche, droite) d'une localisation spatiale, sans négation, sinon None.

    Partagé par le fast_path, correct_intent et l'extraction de candidates —
    les trois chemins ne peuvent pas diverger sur un même message.
    """
    text = (msg or "").strip()
    if _REMEMBER_RE.search(text):
        return None
    # « est-ce que … ? » : préfixe retiré, sinon le sujet devient « est-ce que lyon »
    text = re.sub(r"(?i)^est[- ]ce\s+qu[e'’]?\s*", "", text)
    # « où / qui / quand … » : interrogatif en tête, pas un sujet symbolique
    if text.lower().startswith(_INTERROGATIVES):
        return None
    m = SPATIAL_RE.match(text)
    if not m or _NEGATION_RE.search(text):
        return None
    left = singularize((m.group(1) or "").strip(" ,."))
    right = singularize((m.group(2) or "").strip(" ,."))
    if left and right:
        return left, right
    return None


def _clean_common_entity(raw: str) -> str:
    t = _GRAPH_NOISE_RE.sub(" ", raw or "")
    t = re.sub(
        r"(?i)\b(la\s+relation|leur\s+relation|une\s+relation|des\s+relations|"
        r"le\s+premier|la\s+premi[eè]re|ensemble\s+commun|set\s+commun)\b",
        " ",
        t,
    )
    return singularize(_strip_deduce_noise(t)).strip(" ?.,;:«»\"'")


def catch_common_set(message: str) -> tuple[str, dict] | None:
    """COMMON_SET si « ensemble commun / relation entre A et B » est ancré."""
    msg = (message or "").strip()
    if not msg:
        return None
    # Évite de voler FILL_RELATIONS explicite
    if _FILL_RE.search(msg) and not re.search(
        r"(?i)\b(ensemble\s+commun|relation\s+entre)\b", msg
    ):
        return None
    m = _COMMON_SET_RE.search(msg) or _RELATION_ENTRE_RE.search(msg)
    if not m:
        # Variante « quelle relation … mozart et einstein … graph »
        m2 = re.search(
            r"(?i)\b(?:relation|lien)\b.{0,40}?\b([A-Za-zÀ-ÖØ-öø-ÿ][\w\-']{1,40})"
            r"\s+et\s+([A-Za-zÀ-ÖØ-öø-ÿ][\w\-']{1,40})\b",
            msg,
        )
        if not m2:
            return None
        left, right = _clean_common_entity(m2.group(1)), _clean_common_entity(m2.group(2))
    else:
        left, right = _clean_common_entity(m.group(1)), _clean_common_entity(m.group(2))
    if not left or not right or left == right:
        return None
    if left.lower().startswith(_INTERROGATIVES) or right.lower().startswith(_INTERROGATIVES):
        return None
    return "COMMON_SET", _nulled(left_el=left, right_el=right)


def correct_intent(message: str, intent: str, payload: dict) -> tuple[str, dict]:
    out = dict(payload)
    msg = message or ""

    # Ensemble commun / relation entre A et B → avant FILL / DEDUCE foireux
    caught = catch_common_set(msg)
    if caught and intent in {
        "CHITCHAT",
        "DEDUCE",
        "DEDUCE_PAIR",
        "FILL_RELATIONS",
        "RECALL",
        "SEARCH_WEB",
        "QUANT_QUERY",
    }:
        return caught

    # Négation hallucinée : le parseur a la main lourde sous charge — une
    # ASSERT_*_NÉGATIVE sans marque de négation repasse par le chemin copule.
    if intent == "ASSERT_NEGATIVE" and not re.search(
        r"(?i)\b(ne|pas|jamais|≠|aucun|ni)\b", out.get("content") or msg
    ):
        if _SUBSET_RE.match(msg):
            intent = "ASSERT_SUBSET"
        elif _INSTANCE_RE.match(msg):
            intent = "ASSERT_INSTANCE"
        else:
            intent = "CHITCHAT"
        for k in ("kind", "left_el", "right_el"):
            out[k] = None

    if (
        msg.rstrip().endswith("?")
        and intent in {"CHITCHAT", "ASSERT_INSTANCE", "ASSERT_SUBSET", "DEDUCE"}
    ):
        # Question spatiale (« lyon est en france ? ») : relation nommée,
        # jamais une appartenance d'ensemble (set_name « en france » est faux).
        spat = spatial_pair(msg)
        if spat:
            intent = "DEDUCE_PAIR"
            out["rel_name"] = "situé_dans"
            out["left_el"], out["right_el"] = spat
            for k in ("query", "content", "element", "set_name", "child", "parent"):
                out[k] = None
        else:
            # Question plurielle (« est-ce que les X sont des Y ? ») : inclusion
            # d'ensembles, jamais une assertion (item interrogatif ≠ croyance).
            m_sub = _QUESTION_SUBSET_RE.match(msg.strip())
            if m_sub:
                out["element"] = singularize(_strip_deduce_noise(m_sub.group(1)))
                out["set_name"] = singularize(_strip_deduce_noise(m_sub.group(2)))
                if out["element"] and out["set_name"]:
                    intent = "DEDUCE"
                    out["query"] = None
                    out["content"] = None
                    out["child"] = None
                    out["parent"] = None
            elif intent != "DEDUCE":
                m = _QUESTION_DEDUCE_RE.match(msg.strip())
                if m and not m.group(1).lower().startswith(_INTERROGATIVES):
                    out["element"] = _strip_deduce_noise(m.group(1))
                    out["set_name"] = _strip_deduce_noise(m.group(2))
                    if out["element"] and out["set_name"]:
                        intent = "DEDUCE"
                        out["query"] = None
                        out["content"] = None

    # Rename / attach / objet mail — avant REMEMBER qui volerait le message
    # État du monde numérique mal classé → WORLD_STATUS
    if _WORLD_STATUS_RE.search(msg) and intent not in {"WORLD_STATUS", "SIMULATE"}:
        return "WORLD_STATUS", _nulled(content=msg, text=msg, query=None)

    # Tickets Texer assignés mal classés → MY_TICKETS
    if _MY_TICKETS_RE.search(msg) and intent not in {"MY_TICKETS", "MCP_CALL", "MCP_LIST"}:
        return "MY_TICKETS", _nulled(content=msg, text=msg, query=None)

    # Objectifs / plans HITL mal classés → DAY_STATUS
    if _LIST_DAY_STATUS_RE.search(msg) and intent not in {"DAY_STATUS", "PLANIFY"}:
        return "DAY_STATUS", _nulled(content=msg, text=msg, query=None)

    # Recherche + notes structurées (avant CR XML / SEARCH_WEB seuls)
    if _wants_research_document(msg) and intent not in {"RESEARCH_AND_DOCUMENT"}:
        return "RESEARCH_AND_DOCUMENT", _research_document_payload(msg)

    # CR / doc XML mal classé (PROSPECT via « pipeline », DRAFT_MAIL via « rédige »…)
    if _wants_structured_document(msg) and intent not in {
        "CREATE_STRUCTURED_DOCUMENT",
        "APPLY_STRUCTURED_DOCUMENT_ACTIONS",
        "LIST_STRUCTURED_TEMPLATES",
        "RESEARCH_AND_DOCUMENT",
    }:
        return "CREATE_STRUCTURED_DOCUMENT", _structured_document_payload(msg)

    # Salutation / « prévu aujourd'hui » mal classés (QUANT_QUERY etc.) → CHITCHAT
    if (
        intent not in {"CHITCHAT", "LIST_AGENDA", "DAY_STATUS", "WORLD_STATUS"}
        and (_GREETING_RE.match(msg) or _DAY_PLAN_RE.search(msg))
        and not re.search(r"(?i)\bagenda\b|\brdv\b", msg)
    ):
        intent = "CHITCHAT"
        out = _nulled(content=msg, text=msg, query=None)

    if intent in {"CHITCHAT", "REMEMBER", "RECALL", "TRANCHER"}:
        m_ren = re.search(
            r"(?i)^\s*(?:renomm(?:e|er|ez)|change(?:r)?\s+(?:le\s+)?titre)"
            r"(?:\s+(?:de\s+)?(?:cette|la)\s+(?:conversation|discussion))?"
            r"\s+(?:en|:)\s*[«\"']?(.+?)[»\"']?\s*$",
            msg.strip(),
        )
        if m_ren:
            title = m_ren.group(1).strip().rstrip(".")
            if title:
                out["title"] = title
                return "RENAME_CONVERSATION", out
        if re.search(
            r"(?i)\b(?:ajoute|mets?|rattache|assigne)\b.{0,40}\b"
            r"(?:conversation|discussion)\b.{0,40}\bprojet\b",
            msg,
        ):
            return "ATTACH_CONVERSATION", out
        if re.search(
            r"(?i)\b(?:objet|sujet)(?:\s+du\s+mail)?\s*(?:est\b|:|\ben\b)",
            msg,
        ):
            return "DRAFT_MAIL", out

    if _REMEMBER_RE.search(msg) and intent in {"RECALL", "CHITCHAT"}:
        intent = "REMEMBER"
        if not out.get("content"):
            parts = _REMEMBER_RE.split(msg.strip(), maxsplit=1)
            out["content"] = (parts[-1] if parts else msg).strip() or msg
            out["query"] = None
        # Date FR relative (« hier », « le 12 mars »…) → valid_from déterministe
        iso_date, expr = extract_date(out.get("content") or "")
        if iso_date:
            out["valid_from"] = iso_date
            out["content"] = strip_date_expr(out.get("content") or "", expr)
    elif _RECALL_RE.search(msg) and intent == "REMEMBER":
        intent = "RECALL"
        if not out.get("query"):
            out["query"] = msg
            out["content"] = None

    if _FILL_RE.search(msg) and intent in {"SEARCH_WEB", "CHITCHAT", "REMEMBER"}:
        intent = "FILL_RELATIONS"
        if not out.get("content") and not out.get("query"):
            out["content"] = msg
    elif wants_web_search(msg) and intent in {"CHITCHAT", "RECALL"}:
        intent = "SEARCH_WEB"
        if not out.get("query"):
            out["query"] = _extract_search_query(msg)

    if _CREATE_FILE_RE.search(msg) and intent in {
        "CHITCHAT",
        "REMEMBER",
        "SAVE_DOCUMENT",
        "RECALL",
        "ASSIST_CODE",
    }:
        intent = "CREATE_FILE"
        if not out.get("path"):
            pm = _CREATE_FILE_PATH_RE.search(msg)
            if pm:
                out["path"] = pm.group(1)
    elif _GENERATE_INVOICE_RE.search(msg) and intent in {
        "CHITCHAT",
        "READ_PDF_INVOICE",
        "CREATE_FILE",
        "RECALL",
        "COMPUTE_ARITH",
    }:
        intent = "GENERATE_INVOICE_PDF"
        out = _invoice_generate_payload(msg, out)
    elif _VISION_SCENE_RE.search(msg) and intent in {
        "CHITCHAT",
        "RECALL",
        "DEDUCE",
        "SEARCH_WEB",
    }:
        intent = "VISION"
        out = {
            **out,
            "action": "scene_inventory",
            "query": msg,
            "propose": True,
        }
    elif _RUN_PYTHON_RE.search(msg) and intent in {
        "CHITCHAT",
        "COMPUTE_ARITH",
        "CREATE_FILE",
        "RECALL",
    }:
        intent = "RUN_PYTHON"
        from tools.run_python import extract_python_code

        code = extract_python_code(msg)
        if code:
            out["code"] = code
        out["content"] = msg
    elif _READ_PDF_INVOICE_RE.search(msg) and intent in {
        "CHITCHAT", "READ_DOCUMENT", "READ_LOCAL_FILE", "RECALL",
    }:
        intent = "READ_PDF_INVOICE"
        if not out.get("path") and not out.get("query"):
            pm = _PDF_PATH_RE.search(msg)
            if pm:
                out["path"] = pm.group(1)
                out["query"] = pm.group(1)
    elif _READ_FILE_RE.search(msg) and intent in {"CHITCHAT", "READ_DOCUMENT", "RECALL"}:
        intent = "READ_LOCAL_FILE"
    elif _LIST_FILES_RE.search(msg) and intent in {"CHITCHAT", "LIST_DOCUMENTS", "RECALL"}:
        intent = "LIST_FILES"

    if intent in {"CHITCHAT", "ASSERT_SUBSET", "ASSERT_INSTANCE", "REMEMBER"}:
        intent, out = _catch_rule(msg, intent, out)

    if intent in {"CHITCHAT", "ASSERT_SUBSET", "ASSERT_INSTANCE", "ASSERT_RULE", "DEDUCE"}:
        intent, out = _catch_negative(msg, intent, out)

    if intent in {"CHITCHAT", "DEDUCE", "REMEMBER", "RECALL"}:
        intent, out = _catch_quant(msg, intent, out)

    if intent in {"CHITCHAT", "REMEMBER", "RECALL", "DEDUCE"}:
        intent, out = _catch_arith(msg, intent, out)

    if intent in {"CHITCHAT", "ASSERT_RULE", "REMEMBER"}:
        intent, out = _catch_trigger(msg, intent, out)

    if intent in {
        "CHITCHAT", "LIST_DOCUMENTS", "READ_DOCUMENT", "READ_PAGE",
        "SEARCH_WEB", "RECALL", "REMEMBER", "SAVE_DOCUMENT",
        "READ_LOCAL_FILE", "LIST_FILES",
    }:
        intent, out = _catch_drive_sheets(msg, intent, out)

    # Copule énoncée au chat → MÉMOIRE (Phase 2/2bis), jamais une écriture
    # graphe directe : c'est la détection de conflit (badge + Trancher) et la
    # file « À valider » (auto-alimentation) qui décident de la croyance.
    # Les ASSERT_* restent les outils déterministes (API, chaînes, fill).
    # Localisation spatiale énoncée : pareil (« lyon est en france »).
    if intent == "CHITCHAT" and not msg.rstrip().endswith("?") and spatial_pair(msg):
        intent = "REMEMBER"
        out["content"] = msg
        out["query"] = None
    if intent in {"ASSERT_SUBSET", "ASSERT_INSTANCE"} and not msg.rstrip().endswith("?"):
        intent = "REMEMBER"
        out["content"] = msg
        out["query"] = None
        for k in ("child", "parent", "element", "set_name"):
            out[k] = None

    # Tranchage conversationnel d'un conflit (Phase 2) : « garde les oiseaux »,
    # « c'est vrai, ... », « c'est faux, ... », « je corrige : ... ». Ancré en
    # tête de message pour éviter les faux positifs ; les « retiens que » /
    # « note que » restent de la mémoire ordinaire.
    if intent in {"CHITCHAT", "REMEMBER", "RECALL"} and not _REMEMBER_RE.search(msg):
        if re.match(
            r"(?i)^\s*(?:garde[sz]?\b|gardons\b|on\s+retient\b|"
            r"c['’]est\s+vrai\b|je\s+confirme\b)",
            msg,
        ):
            mode = "garde"
        elif re.match(
            r"(?i)^\s*(?:c['’]est\s+(?:faux|pas\s+vrai)|pas\s+vrai\b|"
            r"je\s+corrige\b|[ée]vid?amment\s+non\b|r[ée]tract\w+|annul\w+)",
            msg,
        ):
            mode = "retire"
        else:
            mode = None
        if mode:
            intent = "TRANCHER"
            out["content"] = msg
            out["query"] = None
            out["mode"] = mode

    # « pourquoi tu me parles de X ? » → journal causal : la chaîne
    # causes/règles/prédictions est la seule vraie réponse (Phase 4).
    # Sans filtre d'intent : le fallback LLM (« précisez votre requête »)
    # sortait quand le classifieur ratait CHITCHAT/RECALL — le pattern
    # explicite (^pourquoi + verbe parler) est assez précis pour
    # écraser n'importe quel intent entrant.
    if re.match(
        r"(?i)^\s*pourquoi\b", msg
    ) and re.search(r"(?i)\b(parles?|parlez|mentionnes?|dis|parle[sz]?)\b", msg):
        intent = "JOURNAL_CAUSAL"
        for k in ("content", "query", "child", "parent", "element", "set_name"):
            out[k] = None

    # Phase 15 — plan court
    from world.plan import extract_goal, is_plan_utterance

    if is_plan_utterance(msg):
        intent = "PLANIFY"
        out["goal"] = extract_goal(msg)
        out["text"] = msg
        out["content"] = msg
        out["query"] = None

    # Phase 12 — simulation « et si… »
    if re.match(
        r"(?i)^\s*(?:et\s+si\b|simule(?:r)?\b|simulation\b|"
        r"que\s+se\s+passe[- ]t[- ]il\s+si\b)",
        msg,
    ):
        intent = "SIMULATE"
        out["text"] = msg
        out["content"] = msg
        out["query"] = None

    out = _force_set_symbols(msg, intent, out)
    return intent, out


def _catch_trigger(msg: str, intent: str, out: dict) -> tuple[str, dict]:
    """« quand je parle de X, …outil… » → ASSERT_TOOL_TRIGGER (déterministe)."""
    m = _TRIGGER_PREFIX_RE.match(msg.strip())
    if not m:
        return intent, out
    tail = msg.strip()[m.end():]

    if _TRIG_WEB_RE.search(tail):
        tool = "web_search"
    elif _TRIG_AGENDA_LIST_RE.search(tail):
        tool = "agenda_list"
    elif _TRIG_AGENDA_CREATE_RE.search(tail):
        tool = "agenda_create"
    elif _TRIG_MAIL_SEND_RE.search(tail):
        tool = "mail_send"
    elif _TRIG_MAIL_LIST_RE.search(tail):
        tool = "mail_list"
    elif _TRIG_PAGE_RE.search(tail):
        tool = "read_page"
    elif _TRIG_DOC_RE.search(tail):
        tool = "list_documents"
    else:
        return intent, out

    out["condition"] = singularize(_strip_article(m.group(1).strip()))
    out["tool_name"] = tool
    return "ASSERT_TOOL_TRIGGER", out


def _catch_drive_sheets(msg: str, intent: str, out: dict) -> tuple[str, dict]:
    """Drive / Sheets : correction déterministe (URL → sheet_id, drive → DRIVE_LIST)."""
    low = (msg or "").casefold()
    m = _SHEET_URL_RE.search(msg or "")
    if m:
        out["sheet_id"] = m.group(1)
        if re.search(r"(?i)\b(ajoute|ajouter)\b", low):
            return "SHEETS_APPEND", out
        return "SHEETS_READ", out
    if re.search(r"(?i)\b(sheets|feuille|classeur)\b", low):
        am = _AJOUT_FEUILLE_RE.search(msg or "")
        if am:
            cells = [c.strip(" «»\"'").strip() for c in am.group(1).split(",")]
            cells = [c for c in cells if c]
            if cells:
                out["values"] = [[c if not c.replace(".", "", 1).isdigit() else c for c in cells]]
                return "SHEETS_APPEND", out
        if _SHEET_READ_VERB_RE.search(low):
            return "SHEETS_READ", out
    if "drive" in low and intent in {"SEARCH_WEB", "RECALL", "REMEMBER", "READ_DOCUMENT"}:
        if "web" not in low:
            qm = re.search(r"(?i)\bcherch\w+\s+(.+?)\s+(?:dans|sur|du)\s+(?:mon|le)\s+drive\b", low)
            if qm and not out.get("query"):
                out["query"] = qm.group(1)
            return "DRIVE_LIST", out
    if "drive" in low and intent in {"CHITCHAT", "LIST_DOCUMENTS"}:
        if re.search(r"(?i)\b(fichiers?|liste|lister|contenu|cherche)\b", low):
            qm = re.search(r"(?i)\bcherch\w+\s+(.+?)\s+(?:dans|sur|du)\s+(?:mon|le)\s+drive\b", low)
            if qm and not out.get("query"):
                out["query"] = qm.group(1)
            return "DRIVE_LIST", out
    return intent, out


def _catch_negative(msg: str, intent: str, out: dict) -> tuple[str, dict]:
    """Négation explicite → ASSERT_NEGATIVE avec extraction déterministe."""
    m = _NEG_NOT_SUBSET_RE.match(msg.strip())
    if m:
        out["kind"] = "not_subset"
        out["left_el"] = singularize(_strip_article(m.group(1).strip()))
        out["right_el"] = singularize(_strip_article(m.group(2).strip(" ,.")))
        return "ASSERT_NEGATIVE", out
    m = _NEG_NOT_INSTANCE_RE.match(msg.strip())
    if m:
        out["kind"] = "not_instance"
        out["left_el"] = singularize(_strip_article(m.group(1).strip()))
        out["right_el"] = singularize(_strip_article(m.group(2).strip(" ,.")))
        return "ASSERT_NEGATIVE", out
    m = _NEG_VERBE_RE.match(msg.strip())
    if m:
        cond = m.group(1).strip()
        neg_verbe = m.group(2).strip().casefold()
        if neg_verbe not in {"sont", "est", "sera", "seront"}:
            rest = (m.group(3) or "").strip()
            concl = _sing_verbe(neg_verbe) + ((" " + rest) if rest else "")
            out["kind"] = "not_instance"
            out["left_el"] = singularize(_strip_article(cond))
            out["right_el"] = singularize(_strip_article(concl.strip()))
            return "ASSERT_NEGATIVE", out
    return intent, out


def _catch_quant(msg: str, intent: str, out: dict) -> tuple[str, dict]:
    """Questions ∃ / ∀ / cardinal → QUANT_QUERY."""
    # coupe le prédicat : « combien d'oiseaux sont mortels ? » → oiseau
    def _head(t: str) -> str:
        return re.split(
            r"(?i)\s+(?:sont|est|ont|existent|se\s+trouvent|peuvent|se\s+nourrissent)\b",
            t, maxsplit=1,
        )[0]

    m = _COUNT_RE.match(msg.strip())
    if m and not _ARITH_PREFIX_RE.match(msg.strip()):
        out["mode"] = "count"
        out["set_name"] = singularize(_strip_article(_head(m.group(1)).strip(" ?.")))
        out.pop("element", None)
        return "QUANT_QUERY", out
    m = _EXISTS_RE.match(msg.strip())
    if m:
        out["mode"] = "exists"
        out["set_name"] = singularize(_strip_article(_head(m.group(1)).strip(" ?.")))
        out.pop("element", None)
        return "QUANT_QUERY", out
    m = _FORALL_Q_RE.match(msg.strip())
    if m:
        out["mode"] = "forall"
        out["set_name"] = singularize(_strip_article(m.group(1).strip()))
        out["superset"] = singularize(_strip_article(m.group(2).strip(" ?.")))
        out.pop("element", None)
        return "QUANT_QUERY", out
    return intent, out


def _catch_arith(msg: str, intent: str, out: dict) -> tuple[str, dict]:
    """Calcul numérique pur → COMPUTE_ARITH (jamais eval, AST dans le tool)."""
    m = _ARITH_PREFIX_RE.match(msg.strip())
    expr = m.group(1).strip(" ?.") if m else msg.strip().rstrip("?").strip()
    if _ARITH_ONLY_RE.match(expr) and any(c.isdigit() for c in expr):
        out["expression"] = expr.replace(" ", "")
        return "COMPUTE_ARITH", out
    return intent, out


def _sing_verbe(v: str) -> str:
    v = (v or "").strip().casefold()
    if v in _IRREG_PLURIEL:
        return _IRREG_PLURIEL[v]
    if v.endswith("ent") and len(v) > 4:
        return v[:-3] + "e"
    return v


_ARTICLE_RE = re.compile(r"^(?:les\s+|des\s+|de\s+la\s+|du\s+|de\s+l'\s*|le\s+|la\s+|l\s*'|d['’])")


def _strip_article(s: str) -> str:
    return _ARTICLE_RE.sub("", (s or "").strip()).strip()


def _catch_rule(msg: str, intent: str, out: dict) -> tuple[str, dict]:
    """« tous les X sont Y sauf Z » → ASSERT_RULE avec extraction déterministe."""
    m = _RULE_SAUFA_ALL_RE.match(msg.strip())
    if not m:
        m2 = _RULE_VERBE_RE.match(msg.strip())
        if m2:
            cond = m2.group(1).strip()
            verbe = m2.group(2).strip()
            rest = (m2.group(3) or "").strip()
            exception = ""
            if rest.startswith("sauf "):
                exception = singularize(_strip_article(rest[5:].strip(" ,.")))
                rest = ""
            else:
                sm = _RULE_SAUF_SPLIT_RE.match(rest)
                if sm and sm.group(2):
                    rest = (sm.group(1) or "").strip()
                    exception = singularize(sm.group(2).strip(" ,."))
            concl = _sing_verbe(verbe) + ((" " + rest) if rest else "")
            out["condition"] = singularize(_strip_article(cond))
            out["conclusion"] = singularize(_strip_article(concl.strip()))
            out["exception"] = exception
            return "ASSERT_RULE", out
    else:
        out["condition"] = singularize(m.group(1).strip())
        out["conclusion"] = singularize(_strip_article(m.group(2).strip(" ,.")))
        out["exception"] = singularize(m.group(3).strip(" ,."))
        return "ASSERT_RULE", out

    if _RULE_IF_RE.match(msg.strip()) and not (
        out.get("condition") and out.get("conclusion")
    ):
        intent = "ASSERT_RULE"
    return intent, out


def _force_set_symbols(msg: str, intent: str, out: dict) -> dict:
    if intent == "ASSERT_INSTANCE":
        m = _INSTANCE_RE.match(msg)
        if m:
            out["element"] = singularize(m.group(1))
            out["set_name"] = singularize(m.group(2))
    elif intent == "ASSERT_SUBSET":
        m = _SUBSET_RE.match(msg)
        if m:
            out["child"] = singularize(m.group(1))
            out["parent"] = singularize(m.group(2))
    elif intent == "DEDUCE":
        m = _DEDUCE_RE.match(msg)
        if m:
            out["element"] = singularize(m.group(1))
            out["set_name"] = singularize(m.group(2))
    return out


_FAST_NULL_FIELDS = ("content", "query", "child", "parent", "element", "set_name")

# Recall personnel à forme ancrée (question 1 du protocole S4, memo personnel).
_FAST_RECALL_RE = re.compile(
    r"(?i)^(?:\s*"
    r"qu['’]as[- ]tu\s+(?:retenu|observ\w+|fait|appris)\b|"
    r"qu['’]est[- ]ce\s+que\s+tu\s+(?:as\s+(?:retenu|observ\w+|fait|appris)|sais)\b|"
    r"où\s+(?:est[- ]ce\s+que\s+)?j['’]?\s*habite\b|"
    r"rappelle[- ]moi\b|"
    r"tu\s+te\s+souviens\b|"
    r"c['’]était\s+quoi\b|"
    r"qu['’]est[- ]ce\s+que\s+tu\s+(?:connais|retiens)\s+(?:sur|de)\b|"
    r"quel(?:le)?\s+(?:est|sont)\s+mes?\b"
    r")"
)

_FAST_WEATHER_RE = re.compile(
    r"(?i)^\s*(?:m[eé]t[eé]o|weather)\b(?:\s+.+)?\s*\??\s*$"
    r"|^\s*(?:quel\s+temps|il\s+fait\s+quel\s+temps)\b"
)

_FAST_CAD_BOX_RE = re.compile(
    r"(?i)\b(?:cr[eé]er?|g[eé]n[eè]rer?|fais|faire|mod[eé]liser?)\b.+\b(?:bo[iî]te|plaque|parall[eé]l[eé]pip[eè]de|cube)\b"
    r"|\b(?:bo[iî]te|plaque)\b.+\b(?:mm|cm)\b"
)

_FAST_CAD_BRACKET_RE = re.compile(
    r"(?i)\b(?:cr[eé]er?|g[eé]n[eè]rer?|fais|faire|mod[eé]liser?)\b.+\b(?:[eé]querre|bracket|corni[eè]re)\b"
    r"|\b[eé]querre\b.+\b(?:mm|cm|cad|3d)\b"
)

_FAST_CAD_INFO_RE = re.compile(
    r"(?i)\b(?:mesure|bbox|dimensions?|info)\b.+\b(?:mesh|stl|pi[eè]ce|cad)\b"
    r"|\bcad\s+backends?\b|\bbackends?\s+cad\b"
)

_FAST_CAD_LIST_RE = re.compile(
    r"(?i)\b(?:liste|lister|affiche|montre)\b.+\b(?:pi[eè]ces?|meshes?|stl|cad)\b"
    r"|\b(?:mes\s+)?pi[eè]ces?\s+3d\b|\bmeshes?\s+(?:dispo|disponibles?)\b"
)

_FAST_CAD_DELETE_RE = re.compile(
    r"(?i)\b(?:supprime|supprimer|efface|effacer|delete|retire|enlever)\b.+\b"
    r"(?:pi[eè]ce|mesh|stl|plaque|bo[iî]te|[eé]querre)\b"
)

_FAST_CAD_ATELIER_UNDO_RE = re.compile(
    r"(?i)\b(?:undo|annule|annuler)\b.+\b(?:op|op[eé]ration|extrude|fillet|bevel|chamfer|trou|pocket)?\b"
    r"|\b(?:annule\s+la\s+derni[eè]re\s+op)\b"
)

_FAST_CAD_ATELIER_OP_RE = re.compile(
    r"(?i)\b(?:extrude|extrusion|bossage|fillet|bevel|arrondi|chanfrein|chamfer|"
    r"pocket|inset|poche|fraisage|vissage|taraudage|"
    r"(?:fais|ajoute|cr[eé]e)\s+(?:un\s+)?trou)\b"
)

# Strict : verbe de création + forme. Pas de match « cylindre + mm » seul
# (évite calculs / blabla / fausses consignes vocales).
_FAST_CAD_ATELIER_NEW_RE = re.compile(
    r"(?i)\b(?:nouvelle?\s+pi[eè]ce\s+atelier|d[eé]marre\s+(?:l[''])?atelier|"
    r"atelier\s+(?:box|bo[iî]te|plaque|cube|cylindre|sph[eè]re|c[oô]ne|tore|[eé]querre)|"
    r"(?:cr[eé]e[sz]?|cr[eé]er|g[eé]n[eè]re[sz]?|g[eé]n[eè]rer|ajoute[sz]?|ajouter|"
    r"mod[eé]lise[sz]?|mod[eé]liser|fais(?:\s+moi)?)\s+"
    r"(?:un[e]?\s+|la\s+|l['’])?(?:cube|cylindre|sph[eè]re|c[oô]ne|tore|coin|plaque|bo[iî]te|[eé]querre)\b)"
)

_CAD_NON_MODELING_RE = re.compile(
    r"(?i)\b(?:calcul(?:e|er)?|aire|volume|p[eé]rim[eè]tre|formule|combien|pourquoi|"
    r"c['’]est\s+quoi|explique|sera|serait|n[eé]cessaires?\s+pour)\b|\?"
)

_FAST_SYSTEM_RE = re.compile(
    r"(?i)\b(?:charge\s+(?:de\s+)?(?:ma\s+|la\s+)?machine|"
    r"(?:stats?|statistiques?)\s+(?:syst[eè]me|machine|pc)|"
    r"\bCPU\b.*\bRAM\b|\bRAM\b.*\bCPU\b|"
    r"utilisation\s+(?:du\s+)?(?:cpu|processeur|m[eé]moire|ram)|"
    r"combien\s+(?:de\s+)?(?:ram|m[eé]moire)\b|"
    r"[eé]tat\s+(?:de\s+)?(?:ma\s+|la\s+)?machine)\b"
)

_FAST_MAIL_LIST_RE = re.compile(
    r"(?i)^\s*(?:(?:montre|affiche|lis|liste|voir|check(?:e)?)\s+)?"
    r"(?:mes\s+)?(?:derniers?\s+)?(?:mails?|e-?mails?|courriels?)\b"
    r"(?:\s+(?:r[eé]cents?|non\s+lus?|du\s+jour))?\s*\??\s*$"
    r"|^\s*(?:des?\s+mails?\s+(?:de|pour)\s+\w+)\s*\??\s*$"
    r"|^\s*(?:ma\s+)?bo[iî]te\s+(?:mail|r[eé]ception)\s*\??\s*$"
)

# Recherche + document (Tech Lead) — avant CREATE_STRUCTURED / SEARCH_WEB
_RESEARCH_DOC_RE = re.compile(
    r"(?i)\b(?:"
    r"research_and_document|"
    r"(?:recherche|research)\s+(?:et\s+)?(?:documente|r[eé]dige|cr[eé]e)\b|"
    r"(?:documente|synth[eé]tise)\s+(?:apr[eè]s\s+)?(?:une?\s+)?recherche\b|"
    r"(?:fais|fait|cr[eé]e|r[eé]dige)\s+(?:moi\s+)?(?:une?\s+)?"
    r"(?:note|notes?|brief|rapport)\s+de\s+recherche\b|"
    r"notes?\s+de\s+recherche\s+(?:sur|à\s+propos|au\s+sujet)\b|"
    r"brief\s+concurren\w*|"
    r"veille\s+document(?:[ée]e?)?|"
    r"(?:documente|synth[eé]tise)\s+(?:ta\s+|la\s+)?(?:veille|concurren\w*)"
    r")"
)

# Document structuré XML (avant PROSPECT / DRAFT_MAIL — « rédige un CR »)
_STRUCTURED_DOC_RE = re.compile(
    r"(?i)\b(?:compte[- ]?rendu|meeting[- ]?notes|document\s+structur\w*|"
    r"create_structured_document|templates?\s+xml\b|"
    r"(?:spec|sp[eé]cification|brief|rapport|checklist|rfc|howto|"
    r"release[- ]?notes|todo[- ]?list|risk[- ]?log)\b|"
    r"(?:note|m[eé]mo|lettre|offre|proposition)\s+structur|"
    r"xml\s*\(\s*meeting[- ]?notes|"
    r"enregistre?\s+en\s+md(?:\+html|\s*\+\s*html)?)\b"
)


def _wants_research_document(msg: str) -> bool:
    """True si recherche web + doc structuré (pas search seul, pas CR seul)."""
    return bool(_RESEARCH_DOC_RE.search(msg or ""))


def _research_document_payload(msg: str) -> dict:
    formats = "md"
    if re.search(r"(?i)\bhtml\b", msg):
        formats = "md,html" if re.search(r"(?i)\bmd\b|markdown", msg) else "html"
    title_m = re.search(
        r"(?i)\btitre\s*[:=]?\s*[«\"']([^»\"']+)[»\"']"
        r"|\btitre\s*[:=]\s*([^\n.;]+)",
        msg,
    )
    title = (title_m.group(1) or title_m.group(2) or "").strip() if title_m else None
    try:
        from tools.research_document import (
            detect_research_doc_type,
            extract_research_query,
        )

        query = extract_research_query(msg)
        doc_type = detect_research_doc_type(msg)
    except Exception:
        query = _extract_search_query(msg)
        query = re.sub(
            r"(?i)^\s*(?:fais|fait|cr[eé]e|r[eé]dige|documente|synth[eé]tise)\s+"
            r"(?:moi\s+)?(?:une?\s+)?(?:note|notes?|brief|rapport)\s+de\s+recherche\s+"
            r"(?:sur|à\s+propos(?:\s+de)?|au\s+sujet\s+de)\s+",
            "",
            query or "",
        ).strip() or _extract_search_query(msg)
        doc_type = "research-notes"
        if re.search(r"(?i)\bbrief\s+concurren|\bconcurren", msg or ""):
            doc_type = "brief"
        elif re.search(r"(?i)\brapport\b", msg or ""):
            doc_type = "report"
    read_pages = not bool(
        re.search(r"(?i)\bsans\s+(?:lire|lecture)\s+(?:les\s+)?pages?\b", msg)
    )
    return _nulled(
        query=query or msg,
        content=msg,
        text=msg,
        formats=formats,
        doc_type=doc_type,
        title=title,
        max_sources=3,
        read_pages=read_pages,
    )


def _wants_structured_document(msg: str) -> bool:
    if _wants_research_document(msg):
        return False
    if _STRUCTURED_DOC_RE.search(msg or ""):
        return True
    return bool(
        re.search(r"(?i)\b(?:r[eé]dige|cr[eé]e|g[eé]n[eè]re)\b", msg or "")
        and re.search(
            r"(?i)\b(?:xml|meeting[- ]?notes|spec|document\s+structur|"
            r"brief|rapport|checklist|rfc)\b",
            msg or "",
        )
        and not re.search(r"(?i)\b(?:mail|e-?mail|courriel)\b", msg or "")
    )


def _structured_document_payload(msg: str) -> dict:
    formats = "md"
    want: list[str] = []
    if re.search(r"(?i)\b(?:md|markdown)\b", msg):
        want.append("md")
    if re.search(r"(?i)\bhtml\b", msg):
        want.append("html")
    if re.search(r"(?i)\b(?:pptx|powerpoint|slides?)\b", msg):
        want.append("pptx")
    if re.search(r"(?i)\b(?:docx|word)\b", msg):
        want.append("docx")
    if re.search(r"(?i)\bpdf\b", msg):
        want.append("pdf")
    if want:
        formats = ",".join(dict.fromkeys(want))
    try:
        from documents.structured import _detect_doc_type

        doc_type = _detect_doc_type(msg)
    except Exception:
        doc_type = "meeting-notes"
    schedule = bool(
        re.search(
            r"(?i)\b(?:agenda|planifie(?:r)?\s+les\s+actions|"
            r"schedule_actions|dans\s+l['’]?agenda)\b",
            msg,
        )
    )
    propose = bool(
        re.search(r"(?i)\b(?:propose_plans|plans?\s*hitl|world\s*plans?)\b", msg)
    )
    title_m = re.search(
        r"(?i)\btitre\s*[:=]?\s*[«\"']([^»\"']+)[»\"']"
        r"|\btitre\s*[:=]\s*([^\n.;]+)",
        msg,
    )
    title = (title_m.group(1) or title_m.group(2) or "").strip() if title_m else None
    return _nulled(
        content=msg,
        text=msg,
        query=None,
        formats=formats,
        doc_type=doc_type,
        title=title,
        schedule_actions=schedule,
        propose_plans=propose,
    )


_INVOICE_SIREN_RE = re.compile(
    r"(?i)\b(?:siren|siret)\s*[:=]?\s*(\d{9,14})\b|\b(\d{14})\b|\b(\d{9})\b"
)
_INVOICE_ADDR_RE = re.compile(
    r"(?i)\badresse(?:\s+client)?\s*[:=]\s*(.+?)(?=\s+(?:siren|siret|prestation|objet)\b|$)"
)
_INVOICE_DESC_RE = re.compile(
    r"(?i)\b(?:prestation|objet|désignation|description)\s*[:=]\s*(.+?)(?=\s+(?:siren|siret|adresse)\b|$)"
)


def _invoice_generate_payload(msg: str, base: dict | None = None) -> dict:
    """Extrait client / jours / description / SIREN / adresse pour GENERATE_INVOICE_PDF."""
    out = dict(base or {})
    out.setdefault("content", msg)
    out["query"] = None
    cm = _INVOICE_CLIENT_RE.search(msg)
    if cm and not out.get("client_name"):
        name = cm.group(1).strip(" .,;:!?)")
        # Couper avant « pour N j » / « de 3 jours » / SIREN / adresse
        name = re.split(
            r"(?i)\s+(?:de\s+)?\d|\s+(?:jours?|jh)\b|\s+à\s+|\s+siren\b|\s+siret\b|\s+adresse\b|\s+prestation\b",
            name,
            maxsplit=1,
        )[0].strip()
        if name:
            out["client_name"] = name
    dm = _INVOICE_DAYS_RE.search(msg)
    if dm and out.get("days") is None:
        try:
            out["days"] = float(dm.group(1).replace(",", "."))
        except Exception:
            pass
    if not out.get("client_siren"):
        sm = _INVOICE_SIREN_RE.search(msg)
        if sm:
            digits = next((g for g in sm.groups() if g), "") or ""
            if len(digits) >= 9:
                out["client_siren"] = digits[:9]
    if not out.get("client_address"):
        am = _INVOICE_ADDR_RE.search(msg)
        if am:
            addr = am.group(1).strip(" .,;")
            if addr:
                out["client_address"] = addr
    if not out.get("description"):
        dm2 = _INVOICE_DESC_RE.search(msg)
        if dm2:
            desc = dm2.group(1).strip(" .,;")
            if desc:
                out["description"] = desc
                # Si c'est un id court catalogue, exposer aussi comme prestation
                if re.fullmatch(r"[a-zA-Z][\w\-]{1,40}", desc):
                    out.setdefault("prestation", desc)
    if not out.get("prestation"):
        pm = re.search(
            r"(?i)\bprestation\s*[:=]\s*([^\n,;]+)",
            msg,
        )
        if pm:
            prest = pm.group(1).strip(" .,;")
            prest = re.split(
                r"(?i)\s+(?:siren|siret|adresse|jours?|jh)\b",
                prest,
                maxsplit=1,
            )[0].strip(" .,;")
            if prest:
                out["prestation"] = prest
                if not out.get("description"):
                    out["description"] = prest
        else:
            # Mentions libres : « facture … pour du dev web »
            for alias, pid in (
                (r"\bdev(?:eloppement|éloppement)?\s*web\b|\bdev_web\b", "dev_web"),
                (r"\bgestion(?:\s+de)?\s+projet\b|\bgestion_projet\b", "gestion_projet"),
                (r"\bmission(?:\s+)?freelance\b|\bmission_freelance\b", "mission_freelance"),
            ):
                if re.search(alias, msg, re.I):
                    out["prestation"] = pid
                    break
    if re.search(r"(?i)\b(?:brouillon|force|draft)\b", msg):
        out["force"] = True
    return out


def _nulled(**keep) -> dict:
    """Payload affranchi : champs de parsing LLM annulés, sauf ceux fournis."""
    out = {k: None for k in _FAST_NULL_FIELDS}
    out.update(keep)
    return out


def fast_path(message: str) -> tuple[str, dict] | None:
    """Chemin déterministe PRÉ-LLM (Phase 6).

    Reconnaît les messages reconnables à 100 % par pattern (ancrés, haute
    précision) et construit le (intent, payload) complet sans appeler le LLM :
    la latence des questions codées ne dépend plus de l'inférence locale.
    Retour None = rien de sûr → le parse LLM prend la main comme avant.
    Les regex reappliquent EXACTEMENT celles de correct_intent : les deux
    chemins ne peuvent pas diverger sur un même message.
    """
    msg = message or ""
    if not msg.strip():
        return None

    # Liste objectifs + plans HITL (déterministe, pas d'intent inventé par le LLM)
    if _LIST_DAY_STATUS_RE.search(msg):
        return "DAY_STATUS", _nulled(content=msg, text=msg, query=None)

    # État du monde numérique (DigitalState s_t)
    if _WORLD_STATUS_RE.search(msg):
        return "WORLD_STATUS", _nulled(content=msg, text=msg, query=None)

    # Tickets Texer assignés
    if _MY_TICKETS_RE.search(msg):
        return "MY_TICKETS", _nulled(content=msg, text=msg, query=None)

    # Salutations / « qu'as-tu prévu aujourd'hui ? » → CHITCHAT (évite timeout CPU)
    # « programme / objectifs aujourd'hui » sans « liste » → aussi DAY_STATUS
    if _DAY_PLAN_RE.search(msg) and not re.search(
        r"(?i)\bagenda\b|\brdv\b|\brendez[- ]vous\b", msg
    ):
        if re.search(r"(?i)\b(?:objectifs?|plans?|programme|checklist|hitl)\b", msg):
            return "DAY_STATUS", _nulled(content=msg, text=msg, query=None)
        return "CHITCHAT", _nulled(content=msg, text=msg, query=None)
    if _GREETING_RE.match(msg):
        if not re.search(r"(?i)\bagenda\b|\brdv\b|\brendez[- ]vous\b", msg):
            return "CHITCHAT", _nulled(content=msg, text=msg, query=None)

    # « pourquoi tu me parles de X ? » → JOURNAL_CAUSAL
    if re.match(r"(?i)^\s*pourquoi\b", msg) and re.search(
        r"(?i)\b(parles?|parlez|mentionnes?|dis|parle[sz]?)\b", msg
    ):
        return "JOURNAL_CAUSAL", _nulled()

    # Organisation — agenda
    if (
        re.match(
            r"(?i)^\s*(?:qu['’]est[- ]ce\s+que\s+j['’]ai|"
            r"montre[- ]moi\s+(?:mon\s+)?agenda|"
            r"(?:ouvre|ouvrir|liste|voir|affiche|consulte)\s+(?:mon\s+|le\s+|l['’])?agenda|"
            r"mes\s+(?:rdv|rendez[- ]vous|cr[eé]neaux|prochains?\s+rdv)|"
            r"aujourd['’]hui\s+dans\s+l['’]agenda|"
            r"(?:demain|cette\s+semaine)\s+(?:dans\s+l['’]agenda|pour\s+moi)|"
            r"agenda\s+(?:du\s+jour|de\s+la\s+semaine|demain))\b",
            msg,
        )
        or re.match(r"(?i)^\s*(?:mon\s+|le\s+|l['’])?agenda\s*\??\s*$", msg)
        or re.match(
            r"(?i)^\s*(?:mes\s+)?(?:prochains?\s+)?(?:rdv|rendez[- ]vous)\s*\??\s*$",
            msg,
        )
    ):
        days = 7 if re.search(r"(?i)semaine", msg) else 1
        if re.search(r"(?i)\bdemain\b", msg):
            days = 2
        return "LIST_AGENDA", _nulled(days=days, content=msg, query=None)

    if re.match(
        r"(?i)^\s*(?:bloque|ajoute|cr[eé]e)\s+(?:un\s+)?(?:cr[eé]neau|rdv|"
        r"rendez[- ]vous|[eé]v[eé]nement)\b",
        msg,
    ):
        from datetime import timedelta

        from core.horloge import maintenant

        title = re.sub(
            r"(?i)^\s*(?:bloque|ajoute|cr[eé]e)\s+(?:un\s+)?(?:cr[eé]neau|rdv|"
            r"rendez[- ]vous|[eé]v[eé]nement)\s*(?:pour\s+|:\s*)?",
            "",
            msg,
        ).strip() or msg
        start = (
            maintenant() + timedelta(days=1)
        ).replace(hour=10, minute=0, second=0, microsecond=0).isoformat()
        return "CREATE_EVENT", _nulled(
            title=title[:120], start=start, minutes=60, content=msg, query=None
        )

    # Mails — lecture seule (avant triage qui est plus spécifique)
    if _FAST_MAIL_LIST_RE.search(msg) and not re.search(
        r"(?i)\b(?:tri(?:er|e)?|classifie|s[eé]pare|relance|r[eé]dige|"
        r"[eé]cris|envoie|envoyer|prospect)\b",
        msg,
    ):
        return "LIST_MAIL", _nulled(content=msg, query=msg, max_results=8)

    # Météo
    if _FAST_WEATHER_RE.search(msg):
        q = re.sub(
            r"(?i)^\s*(?:m[eé]t[eé]o|weather)\s*(?:[àa]|de|pour|sur)?\s*",
            "",
            msg,
        ).strip(" ?.") or msg
        return "WEATHER_FREE", _nulled(query=q[:120], content=msg)

    # CAD atelier — modelage (avant les primitives simples)
    if _FAST_CAD_ATELIER_UNDO_RE.search(msg):
        return "CAD_ATELIER_UNDO", _nulled(content=msg, query=msg[:200])
    if _FAST_CAD_ATELIER_OP_RE.search(msg):
        op = None
        face = None
        ql = msg.lower()
        if re.search(r"(?i)\b(?:fillet|bevel|arrondi)\b", msg):
            op = "fillet"
        elif re.search(r"(?i)\b(?:chamfer|chanfrein)\b", msg):
            op = "chamfer"
        elif re.search(r"(?i)\b(?:extrude|extrusion|bossage)\b", msg):
            op = "extrude"
        elif re.search(r"(?i)\b(?:vissage|taraudage|trou|hole|vis)\b", msg):
            op = "hole"
        elif re.search(r"(?i)\b(?:pocket|inset|poche|fraisage)\b", msg):
            op = "pocket"
        m_face = re.search(
            r"(?i)\bface\s+(top|bottom|front|back|left|right|haut|bas|avant|arri[eè]re)\b",
            msg,
        )
        if m_face:
            raw = m_face.group(1).lower()
            face = {
                "haut": "top",
                "bas": "bottom",
                "avant": "front",
                "arriere": "back",
                "arrière": "back",
            }.get(raw, raw)
        payload = _nulled(content=msg, query=msg[:200], op=op, face=face)
        nums = re.findall(r"(\d+(?:[.,]\d+)?)\s*mm", msg, flags=re.I)
        if nums:
            val = float(nums[0].replace(",", "."))
            if op == "fillet":
                payload["radius"] = val
            elif op == "chamfer":
                payload["length"] = val
            elif op == "extrude":
                payload["distance"] = val
            elif op == "hole":
                payload["diameter"] = val
            elif op == "pocket":
                payload["depth"] = val
        return "CAD_ATELIER_OP", payload
    # Jamais de pièce sur calcul / question (« le rayon sera… », « aire… »)
    if _FAST_CAD_ATELIER_NEW_RE.search(msg) and not _CAD_NON_MODELING_RE.search(
        msg
    ):
        kind = "box"
        if re.search(r"(?i)[eé]querre|bracket", msg):
            kind = "bracket"
        elif re.search(r"(?i)cylindre|cylinder", msg):
            kind = "cylinder"
        elif re.search(r"(?i)sph[eè]re|sphere", msg):
            kind = "sphere"
        elif re.search(r"(?i)c[oô]ne|cone", msg):
            kind = "cone"
        elif re.search(r"(?i)\btore\b|torus", msg):
            kind = "torus"
        elif re.search(r"(?i)\bcoin\b|wedge", msg):
            kind = "wedge"
        payload = _nulled(content=msg, query=msg[:160], kind=kind)
        # dims : Ø20 / diamètre de 15 / rayon 10 / hauteur de 10 / 40x25x10
        m_dia = re.search(
            r"(?i)(?:[Øø]|diam(?:[eè]tre)?)\s*(?:de\s+|:=?\s*)?(\d+(?:[.,]\d+)?)",
            msg,
        )
        m_r = re.search(
            r"(?i)rayon\s*(?:de\s+|:=?\s*)?(\d+(?:[.,]\d+)?)",
            msg,
        )
        m_h = re.search(
            r"(?i)(?:hauteur|height)\s*(?:de\s+|:=?\s*)?(\d+(?:[.,]\d+)?)",
            msg,
        )
        dims = re.findall(
            r"(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)",
            msg,
            flags=re.I,
        )
        if m_dia:
            payload["diameter"] = float(m_dia.group(1).replace(",", "."))
        if m_r:
            payload["radius"] = float(m_r.group(1).replace(",", "."))
        if m_h:
            payload["height"] = float(m_h.group(1).replace(",", "."))
        if dims:
            a, b, c = dims[0]
            payload["sx"] = float(a.replace(",", "."))
            payload["sy"] = float(b.replace(",", "."))
            payload["sz"] = float(c.replace(",", "."))
        return "CAD_ATELIER_NEW", payload

    # CAD — équerre / boîte / info / liste / suppression
    if _FAST_CAD_DELETE_RE.search(msg):
        m_id = re.search(
            r"(?i)\b(?:id|mesh[_-]?id)\s*[:=]?\s*([0-9a-f-]{8,})",
            msg,
        )
        m_path = re.search(
            r"(/[^\s]+\.(?:stl|obj|ply)|~[/\\][^\s]+\.(?:stl|obj|ply))",
            msg,
            flags=re.I,
        )
        return "CAD_DELETE_MESH", _nulled(
            content=msg,
            mesh_id=m_id.group(1) if m_id else None,
            path=m_path.group(1) if m_path else None,
            query=msg[:200],
        )
    if _FAST_CAD_LIST_RE.search(msg):
        return "CAD_LIST_MESHES", _nulled(content=msg, query=msg[:160])
    if _FAST_CAD_BRACKET_RE.search(msg):
        return "CAD_MAKE_BRACKET", _nulled(content=msg, query=msg[:160], name=None)
    if _FAST_CAD_BOX_RE.search(msg):
        dims = re.findall(r"(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)", msg, flags=re.I)
        payload = _nulled(content=msg, query=msg[:160], name=None)
        if dims:
            a, b, c = dims[0]
            payload["sx"] = float(a.replace(",", "."))
            payload["sy"] = float(b.replace(",", "."))
            payload["sz"] = float(c.replace(",", "."))
        return "CAD_MAKE_BOX", payload
    if _FAST_CAD_INFO_RE.search(msg):
        if re.search(r"(?i)backend", msg):
            return "CAD_BACKENDS", _nulled(content=msg)
        m_path = re.search(r"(/[^\s]+\.(?:stl|obj|ply)|~[/\\][^\s]+\.(?:stl|obj|ply))", msg, flags=re.I)
        return "CAD_MESH_INFO", _nulled(
            content=msg,
            path=m_path.group(1) if m_path else None,
            query=msg[:200],
        )

    # Stats machine
    if _FAST_SYSTEM_RE.search(msg):
        return "SYSTEM_STATS", _nulled(content=msg, query=None)

    # Recherche + document AVANT SEARCH_WEB (« Recherche et documente… »)
    if _wants_research_document(msg):
        return "RESEARCH_AND_DOCUMENT", _research_document_payload(msg)

    # Recherche web ancrée (accélérateur — formulations directes / polies)
    if _SEARCH_RE.match(msg):
        return "SEARCH_WEB", _nulled(query=_extract_search_query(msg), content=msg)

    # Lecture d'une URL explicite
    m_url = re.search(r"(?i)(https?://\S+)", msg)
    if m_url and re.search(
        r"(?i)\b(?:lis|lire|ouvre|ouvrir|affiche|consulte|charge)\b", msg
    ):
        url = m_url.group(1).rstrip(").,;]")
        return "READ_PAGE", _nulled(url=url, content=msg, query=None)

    # Catalogue prestations facturables
    if re.search(
        r"(?i)\b(?:liste|lister|montre|afficher?|voir|quelles?\s+sont)\s+"
        r"(?:mes\s+|les\s+)?prestations?\b"
        r"|\bprestations?\s+(?:dispo|disponibles?|facturables?)\b"
        r"|\bquelles?\s+prestations?\b",
        msg,
    ) and not _GENERATE_INVOICE_RE.search(msg):
        return "LIST_PRESTATIONS", _nulled(content=msg)

    # Registre factures — liste / lecture par n°
    if re.search(
        r"(?i)\b(?:liste|lister|montre|afficher?|voir)\s+(?:mes\s+|les\s+)?factures?\b"
        r"|\bmes\s+factures\b"
        r"|\bfactures?\s+enregistr",
        msg,
    ) and not _GENERATE_INVOICE_RE.search(msg):
        cm = re.search(r"(?i)\b(?:client|pour)\s+([A-Za-z0-9][\w &.'-]{1,60})", msg)
        return "LIST_INVOICES", _nulled(
            content=msg,
            client=cm.group(1).strip() if cm else None,
        )
    m_fac = re.search(r"(?i)\b(FAC-\d{6}-\w+)\b", msg)
    if m_fac and re.search(
        r"(?i)\b(?:facture|montre|ouvre|retrouver|référence|reference)\b", msg
    ):
        return "GET_INVOICE", _nulled(
            content=msg,
            invoice_number=m_fac.group(1).upper(),
            query=m_fac.group(1).upper(),
        )

    # Générer une facture PDF (avant lecture — « génère une facture »)
    if _GENERATE_INVOICE_RE.search(msg):
        return "GENERATE_INVOICE_PDF", _invoice_generate_payload(msg, _nulled(content=msg))
    # Vision / inventaire scène (graphe + tracks — pas de caption LLM)
    if _VISION_SCENE_RE.search(msg):
        return "VISION", _nulled(
            content=msg,
            query=msg,
            action="scene_inventory",
            propose=True,
        )
    # Exécuteur Python sandbox
    if _RUN_PYTHON_RE.search(msg):
        from tools.run_python import extract_python_code

        code = extract_python_code(msg)
        out = _nulled(content=msg, query=None)
        if code:
            out["code"] = code
        return "RUN_PYTHON", out
    # Fichiers locaux / facture PDF
    if _READ_PDF_INVOICE_RE.search(msg):
        out = _nulled(content=msg, query=None)
        pm = _PDF_PATH_RE.search(msg)
        if pm:
            out["path"] = pm.group(1)
            out["query"] = pm.group(1)
        return "READ_PDF_INVOICE", out
    if _LIST_FILES_RE.search(msg):
        return "LIST_FILES", _nulled(content=msg, query=None)
    if _READ_FILE_RE.search(msg):
        out = _nulled(content=msg, text=msg, query=None)
        pm = _CREATE_FILE_PATH_RE.search(msg)
        if pm:
            out["path"] = pm.group(1)
        return "READ_LOCAL_FILE", out

    # Remplir le graphe depuis un texte
    if _FILL_RE.search(msg):
        return "FILL_RELATIONS", _nulled(content=msg, query=None)

    # Triage inbox pub / utiles (boucle HITL)
    if re.search(
        r"(?i)\b(?:tri(?:er|e|age)?\s+(?:mes\s+)?mails?|"
        r"mails?\s+(?:pub(?:licitaires?)?|promo)|"
        r"s[eé]pare(?:r)?\s+(?:les\s+)?(?:pubs?|publicit[eé]s?)|"
        r"classifie(?:r)?\s+(?:mes\s+)?mails?|"
        r"bo[iî]te\s+(?:mail|r[eé]ception).{0,20}\btri)\b",
        msg,
    ):
        return "MAIL_TRIAGE", _nulled(content=msg, query=None)

    # Relances mail dues (horloge propre)
    if re.search(
        r"(?i)\b(?:relances?(?:\s+[àa]\s+faire)?|mails?\s+[àa]\s+relancer|"
        r"suivre\s+(?:mes\s+)?mails?|fils?\s+mail)\b",
        msg,
    ):
        return "MAIL_FOLLOW", _nulled(content=msg, query=None)

    # Mail HITL — brouillon puis confirmation
    if re.match(
        r"(?i)^\s*(?:envoie|envoyez|envoie[- ]le|envoie[- ]le[- ]moi|"
        r"confirme(?:r)?\s+l['’]?envoi|confirme(?:r)?\s+l['’]?envoi|"
        r"ok\s+envoie)\s*"
        r"(?:[àa]\s+[\w.+-]+@[\w.-]+\.\w+)?\s*\.?\s*$",
        msg,
    ):
        return "CONFIRM_MAIL", _nulled(content=msg, query=None)

    # Renommage discussion (avant REMEMBER / TRANCHER qui voleraient le message)
    m_ren = re.search(
        r"(?i)^\s*(?:renomm(?:e|er|ez)|change(?:r)?\s+(?:le\s+)?titre)"
        r"(?:\s+(?:de\s+)?(?:cette|la)\s+(?:conversation|discussion))?"
        r"\s+(?:en|:)\s*[«\"']?(.+?)[»\"']?\s*$",
        msg.strip(),
    )
    if m_ren:
        title = m_ren.group(1).strip().rstrip(".")
        if title:
            return "RENAME_CONVERSATION", _nulled(title=title, content=msg, text=msg)

    # Rattacher la conversation au projet actif
    if re.search(
        r"(?i)\b(?:ajoute|mets?|rattache|assigne)\b.{0,40}\b"
        r"(?:conversation|discussion)\b.{0,40}\bprojet\b"
        r"|\bau\s+projet\s+actif\b",
        msg,
    ):
        return "ATTACH_CONVERSATION", _nulled(content=msg, text=msg, query=None)

    # Recherche web + document structuré (orchestrateur)
    if _wants_research_document(msg):
        return "RESEARCH_AND_DOCUMENT", _research_document_payload(msg)

    # Document structuré XML → md/html (+ agenda/plans opt-in)
    if _wants_structured_document(msg):
        return "CREATE_STRUCTURED_DOCUMENT", _structured_document_payload(msg)

    if re.search(
        r"(?i)\b(?:liste|montre|affiche)\b.{0,40}\b"
        r"(?:templates?\s+xml|templates?\s+structur|documents?\s+structur)",
        msg,
    ):
        return "LIST_STRUCTURED_TEMPLATES", _nulled(content=msg, text=msg, query=None)

    # Correction d'objet mail (miroir du destinataire)
    if re.search(
        r"(?i)\b(?:objet|sujet)(?:\s+du\s+mail)?\s*(?:est\b|:|\ben\b)",
        msg,
    ):
        return "DRAFT_MAIL", _nulled(content=msg, text=msg, query=None)

    # Correction d'adresse sur brouillon existant
    if re.search(
        r"(?i)\b(?:destinataire|adresse)\s+(?:est\s+|:\s*)?"
        r"[\w.+-]+@[\w.-]+\.\w+",
        msg,
    ) or re.fullmatch(r"[\w.+-]+@[\w.-]+\.\w+", msg.strip()):
        return "DRAFT_MAIL", _nulled(content=msg, text=msg, query=None)

    if re.search(
        r"(?i)\b(?:r[eé]dige|r[eé]diger|[eé]cris|[eé]crire|pr[eé]pare)\b"
        r".{0,40}\b(?:mail|e-?mail|courriel)\b"
        r"|\b(?:mail|e-?mail|courriel)\b.{0,20}\b(?:[àa]|pour)\b"
        r"|(?:propos(?:e|er)|g[eé]n[eè]re(?:r)?)\s+(?:moi\s+)?(?:un\s+)?"
        r"(?:texte|mail|message).{0,40}\b(?:prospect|relance|envoyer)\b"
        r"|\b(?:prospection|relance)\b.{0,40}\b(?:texte|mail|envoyer|propos)\b",
        msg,
    ):
        return "DRAFT_MAIL", _nulled(content=msg, text=msg, query=None)

    # Prospection (listes / leads — pas le mot « pipeline » seul)
    if re.search(
        r"(?i)\b(?:prospect(?:s|er|ion)?|leads?|opportunit[eé]s?|"
        r"pipeline\s+(?:commercial|sdr|vente)|"
        r"relance(?:r)?\s+(?:les\s+)?(?:clients?|leads?|prospects?))\b",
        msg,
    ) and not re.search(r"(?i)\b(?:mail|e-?mail|courriel|texte|propos)", msg):
        return "PROSPECT", _nulled(content=msg, text=msg, query=None)

    # Phase 15 — « prépare un plan pour… » / « planifie… »
    from world.plan import extract_goal, is_plan_utterance

    if is_plan_utterance(msg):
        return "PLANIFY", _nulled(
            goal=extract_goal(msg), text=msg, content=msg, query=None
        )

    # Phase 12 — « et si… » / « simule… » → SIMULATE
    if re.match(
        r"(?i)^\s*(?:et\s+si\b|simule(?:r)?\b|simulation\b|"
        r"que\s+se\s+passe[- ]t[- ]il\s+si\b)",
        msg,
    ):
        return "SIMULATE", _nulled(text=msg, content=msg, query=None)

    # Errance web : liens http(s) + verbe d'errance / « lis ce lien »
    from exploration.web_wander import extract_urls_from_text

    urls_in_msg = extract_urls_from_text(msg)
    if urls_in_msg and re.search(
        r"(?i)\b(?:explore(?:r)?|errance|erre|parcours|visite|lis|lire|"
        r"ouvre|ouvrir|ajoute(?:r)?|mets?|ing[eè]re)\b",
        msg,
    ):
        return "EXPLORE_WEB", _nulled(urls=urls_in_msg, content=msg, query=None)
    # Message qui n'est qu'une (ou plusieurs) URL(s)
    if urls_in_msg and re.match(
        r"(?i)^\s*(?:https?://\S+|www\.\S+)(?:\s+(?:https?://\S+|www\.\S+))*\s*$",
        msg.strip(),
    ):
        return "EXPLORE_WEB", _nulled(urls=urls_in_msg, content=msg, query=None)

    # Errance : « explore le sujet X » / « errance sur Y, Z »
    m_expl = re.match(
        r"(?i)^\s*(?:explore(?:r)?|errance)\s+"
        r"(?:(?:le|la|les|du|de\s+la|des)\s+)?(?:sujet[s]?\s+)?"
        r"(?:sur\s+)?(.+)$",
        msg.strip(),
    )
    if m_expl:
        raw = m_expl.group(1).strip().rstrip(".!?")
        # Si le reste contient encore des URLs, prioriser web
        more_urls = extract_urls_from_text(raw)
        if more_urls:
            return "EXPLORE_WEB", _nulled(urls=more_urls, content=msg, query=None)
        sujets = [
            p.strip()
            for p in re.split(r"[,;/]| et ", raw)
            if p.strip() and len(p.strip()) > 1
        ]
        if sujets:
            return "EXPLORE_SUJETS", _nulled(sujets=sujets, content=msg, query=None)

    # Tranchage conversationnel (garde/retire) — « note que » reste mémoire.
    if not _REMEMBER_RE.search(msg):
        if re.match(
            r"(?i)^\s*(?:garde[sz]?\b|gardons\b|on\s+retient\b|"
            r"c['’]est\s+vrai\b|je\s+confirme\b)",
            msg,
        ):
            return "TRANCHER", _nulled(content=msg, query=None, mode="garde")
        if re.match(
            r"(?i)^\s*(?:c['’]est\s+(?:faux|pas\s+vrai)|pas\s+vrai\b|"
            r"je\s+corrige\b|[ée]vid?amment\s+non\b|r[ée]tract\w+|annul\w+)",
            msg,
        ):
            return "TRANCHER", _nulled(content=msg, query=None, mode="retire")

    # Création / écriture de fichier — sans LLM (évite JSON cassé du parse)
    # Ne PAS mettre content=msg : ce serait collé tel quel comme corps du fichier.
    if _CREATE_FILE_RE.search(msg):
        out = _nulled(text=msg, query=None)
        pm = _CREATE_FILE_PATH_RE.search(msg)
        if pm:
            out["path"] = pm.group(1)
        return "CREATE_FILE", out

    # « note que… » / « retiens que… » → REMEMBER (+ date FR relative)
    if _REMEMBER_RE.search(msg):
        parts = _REMEMBER_RE.split(msg.strip(), maxsplit=1)
        content = (parts[-1] if parts else msg).strip() or msg
        out = _nulled(content=content, query=None)
        iso_date, expr = extract_date(content)
        if iso_date:
            out["valid_from"] = iso_date
            out["content"] = strip_date_expr(content, expr)
        return "REMEMBER", out

    # Recall personnel à forme ancrée (« qu'as-tu retenu de moi ? »,
    # « où est-ce que j habite ? ») → RECALL requête = message entier.
    if _FAST_RECALL_RE.match(msg):
        return "RECALL", _nulled(query=msg)

    # Ensemble commun / relation entre A et B (graphe)
    caught = catch_common_set(msg)
    if caught:
        return caught

    # Question de déduction (plurielle ou « est un »), jamais une croyance.
    if msg.rstrip().endswith("?"):
        spat = spatial_pair(msg.strip())
        if spat:
            return "DEDUCE_PAIR", _nulled(
                rel_name="situé_dans", left_el=spat[0], right_el=spat[1]
            )
        m = _QUESTION_SUBSET_RE.match(msg.strip())
        if m:
            element = singularize(_strip_deduce_noise(m.group(1)))
            set_name = singularize(_strip_deduce_noise(m.group(2)))
            if element and set_name:
                return "DEDUCE", _nulled(element=element, set_name=set_name)
        m = _QUESTION_DEDUCE_RE.match(msg.strip())
        if m and not m.group(1).lower().startswith(_INTERROGATIVES):
            element = _strip_deduce_noise(m.group(1))
            set_name = _strip_deduce_noise(m.group(2))
            if element and set_name:
                return "DEDUCE", _nulled(element=element, set_name=set_name)

    # Négations explicites (les X ne sont pas des Y, X n'est pas un Y…)
    intent, out = _catch_negative(msg, "CHITCHAT", _nulled())
    if intent == "ASSERT_NEGATIVE":
        return intent, out

    # Règles à extraction complète (« tous les X sont Y sauf Z », « tous les
    # X <verbe> Y ») ; le « si … alors » sans extraction reste au LLM.
    intent, out = _catch_rule(msg, "CHITCHAT", _nulled())
    if intent == "ASSERT_RULE" and out.get("condition") and out.get("conclusion"):
        return intent, out

    # Quantificateurs (combien de / existe-t-il / tous les X sont-ils Y)
    intent, out = _catch_quant(msg, "CHITCHAT", _nulled())
    if intent == "QUANT_QUERY":
        return intent, out

    # Calcul numérique pur
    intent, out = _catch_arith(msg, "CHITCHAT", _nulled())
    if intent == "COMPUTE_ARITH":
        return intent, out

    # Déclencheurs d'outils appris (« quand je parle de X, cherche… »)
    intent, out = _catch_trigger(msg, "CHITCHAT", _nulled())
    if intent == "ASSERT_TOOL_TRIGGER":
        return intent, out

    # Copules énoncées (Phase 2) → mémoire, jamais le graphe direct.
    # Localisation spatiale : pareil — le fait va en mémoire, la candidate
    # pair « situé_dans » est extraite côté mémoire (file À valider).
    if not msg.rstrip().endswith("?"):
        if _SUBSET_RE.match(msg) or spatial_pair(msg):
            return "REMEMBER", _nulled(content=msg)
        if _INSTANCE_RE.match(msg):
            return "REMEMBER", _nulled(content=msg)

    return None
