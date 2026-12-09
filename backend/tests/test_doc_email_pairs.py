from tools.doc_email_pairs import extract_startup_email_pairs


def test_extract_from_markdown_table():
    text = """
| Priorité | Entreprise | Site web | Email public |
| --- | --- | --- | --- |
| 1 | Biolevate | https://biolevate.com | contact@biolevate.com |
| 2 | Dydu | https://dydu.ai | contact@dydu.ai |
| 3 | Delos | https://delos.ai | Pas d'email ni formulaire trouvés |
| 4 | 55.agency | https://55.agency | hi@55.agency |
"""
    pairs = extract_startup_email_pairs(text)
    mails = {p["right_el"] for p in pairs}
    names = {p["left_el"] for p in pairs}
    assert pairs
    assert all(p["rel_name"] == "a_pour_email" for p in pairs)
    assert "contact@biolevate.com" in mails
    assert "contact@dydu.ai" in mails
    assert "hi@55.agency" in mails
    assert "Biolevate" in names
    assert "Delos" not in names
