INTENTS = frozenset(
    {
        "REMEMBER",
        "RECALL",
        "CHITCHAT",
        "ASSERT_SUBSET",
        "ASSERT_INSTANCE",
        "ASSERT_SET_OP",
        "ASSERT_RELATION",
        "ASSERT_PAIR",
        "DEDUCE",
        "DEDUCE_PAIR",
        "READ_DOCUMENT",
        "LIST_DOCUMENTS",
        "SAVE_DOCUMENT",
        "SEARCH_WEB",
        "FILL_RELATIONS",
    }
)

TOOLS = frozenset(
    {
        "create_memory",
        "recall_memory",
        "assert_subset",
        "assert_instance",
        "assert_set_op",
        "assert_relation",
        "assert_pair",
        "deduce_membership",
        "deduce_pair",
        "read_document",
        "list_documents",
        "save_document_text",
        "web_search",
        "fill_relations",
    }
)

ROUTE = {
    "REMEMBER": "create_memory",
    "RECALL": "recall_memory",
    "CHITCHAT": None,
    "ASSERT_SUBSET": "assert_subset",
    "ASSERT_INSTANCE": "assert_instance",
    "ASSERT_SET_OP": "assert_set_op",
    "ASSERT_RELATION": "assert_relation",
    "ASSERT_PAIR": "assert_pair",
    "DEDUCE": "deduce_membership",
    "DEDUCE_PAIR": "deduce_pair",
    "READ_DOCUMENT": "read_document",
    "LIST_DOCUMENTS": "list_documents",
    "SAVE_DOCUMENT": "save_document_text",
    "SEARCH_WEB": "web_search",
    "FILL_RELATIONS": "fill_relations",
}

REQUEST_TYPES = {
    "create_memory": frozenset({"user_id", "content"}),
    "recall_memory": frozenset({"user_id"}),
    "assert_subset": frozenset({"user_id", "child", "parent"}),
    "assert_instance": frozenset({"user_id", "element", "set_name"}),
    "assert_set_op": frozenset({"user_id", "result", "op", "left", "right"}),
    "assert_relation": frozenset({"user_id", "name", "domain", "codomain"}),
    "assert_pair": frozenset({"user_id", "rel_name", "left_el", "right_el"}),
    "deduce_membership": frozenset({"user_id", "element", "set_name"}),
    "deduce_pair": frozenset({"user_id", "rel_name", "left_el", "right_el"}),
    "read_document": frozenset({"user_id"}),
    "list_documents": frozenset({"user_id"}),
    "save_document_text": frozenset({"user_id", "content"}),
    "web_search": frozenset({"user_id", "query"}),
    "fill_relations": frozenset({"user_id"}),
}


def is_known_intent(intent: str) -> bool:
    return intent in INTENTS


def provided_args(payload: dict) -> frozenset:
    return frozenset(k for k, v in payload.items() if v is not None)
