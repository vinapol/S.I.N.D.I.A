"""Enrichissement du graphe de relations de moise (faits généraux cohérents)."""
import sys
sys.path.insert(0, "/home/vinapol/Documents/Chatbot repo/chatbot-architectures-showcase/sindia/backend")

from core.relations_store import (
    add_instance,
    add_negative,
    add_pair,
    add_relation_decl,
    add_rule,
    add_set_op,
    add_subset,
)

USER = "moise"
ok = fail = 0


def sub(child, parent):
    global ok, fail
    r = add_subset(USER, child, parent)
    ok += 1 if r.get("ok") else 0
    fail += 0 if r.get("ok") else 1


def inst(el, s):
    global ok, fail
    r = add_instance(USER, el, s)
    ok += 1 if r.get("ok") else 0
    fail += 0 if r.get("ok") else 1


def rule(cond, concl, exc=""):
    global ok, fail
    r = add_rule(USER, cond, concl, exc)
    ok += 1 if r.get("ok") else 0
    fail += 0 if r.get("ok") else 1


def neg(kind, l, r_):
    global ok, fail
    r_ = add_negative(USER, kind, l, r_)
    ok += 1 if r_.get("ok") else 0
    fail += 0 if r_.get("ok") else 1


def decl(name, dom, cod):
    global ok, fail
    r_ = add_relation_decl(USER, name, dom, cod)
    ok += 1 if r_.get("ok") else 0
    fail += 0 if r_.get("ok") else 1


def pair(rel, l, r_):
    global ok, fail
    r_ = add_pair(USER, rel, l, r_)
    ok += 1 if r_.get("ok") else 0
    fail += 0 if r_.get("ok") else 1


def op(res, o, l, r_):
    global ok, fail
    r_ = add_set_op(USER, res, o, l, r_)
    ok += 1 if r_.get("ok") else 0
    fail += 0 if r_.get("ok") else 1


# ---- Animaux : compléter les chaînes existantes
sub("oiseau", "animal"); sub("rapace", "oiseau"); sub("aigle", "rapace")
sub("moineau", "oiseau"); sub("pingouin", "oiseau"); sub("toucan", "oiseau")
sub("chat", "mammifere"); sub("chien", "mammifere"); sub("cetace", "mammifere")
sub("baleine", "cetace"); sub("poisson", "animal"); sub("reptile", "animal")
sub("singe", "primate"); sub("guitariste", "musicien"); sub("musicien", "humain")
inst("pingouin", "pingouin"); inst("aigle", "rapace"); inst("faucon", "rapace")
rule("rapace", "chasse")
rule("cetace", "nage"); rule("poisson", "nage")

# ---- Aliments
sub("pomme", "fruit"); sub("poire", "fruit"); sub("banane", "fruit")
sub("fruit", "aliment"); sub("carotte", "legume"); sub("tomate", "legume")
sub("legume", "aliment"); sub("pain", "aliment"); sub("fromage", "aliment")
inst("granny_smith", "pomme")

# ---- Sciences
sub("mathematiques", "science"); sub("physique", "science"); sub("chimie", "science")
sub("biologie", "science"); sub("scientifique", "humain"); sub("physicien", "scientifique")
sub("chimiste", "scientifique"); sub("mathematicien", "scientifique")
inst("einstein", "physicien"); inst("marie_curie", "chimiste")
inst("newton", "mathematicien"); inst("darwin", "biologie")

# ---- Culture
sub("piano", "instrument"); sub("guitare", "instrument"); sub("violon", "instrument")
sub("outil", "objet"); sub("instrument", "objet")
sub("ecrivain", "humain"); sub("compositeur", "humain")
inst("victor_hugo", "ecrivain"); inst("mozart", "compositeur")
inst("stephen_king", "ecrivain")

# ---- Géographie
sub("ville", "lieu"); sub("pays", "lieu"); sub("france", "pays")
sub("europe", "continent")
inst("paris", "ville"); inst("lyon", "ville"); inst("marseille", "ville")
inst("berlin", "ville"); inst("allemagne", "pays")
decl("capitale_de", "ville", "pays")
pair("capitale_de", "paris", "france")
pair("capitale_de", "berlin", "allemagne")
decl("joue_de", "humain", "instrument")
pair("joue_de", "mozart", "piano")

# ---- Anti-repain : intersections / ensembles définis
op("animal_aquatique", "intersection", "animal", "creature_aquatique")
op("scientifique_francais", "difference", "scientifique", "allemagne")  # exemples jouables

# ---- Négations explicites (monde clos)
neg("not_subset", "baleine", "poisson")
neg("not_instance", "autruche", "vole")
sub("autruche", "oiseau")

# ---- Philosophes supplémentaires (chaîne socrate → mortel, etc.)
inst("socrate", "philosophe"); inst("aristote", "philosophe")
inst("descartes", "philosophe"); inst("kant", "philosophe")

print(f"INSERTS OK: {ok} / erreurs: {fail}")
