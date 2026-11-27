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
        "COMMON_SET",
        "ASSERT_RULE",
        "ASSERT_NEGATIVE",
        "TRANCHER",
        "JOURNAL_CAUSAL",
        "SIMULATE",
        "EXPLORE_SUJETS",
        "EXPLORE_WEB",
        "PLANIFY",
        "DAY_STATUS",
        "DRAFT_MAIL",
        "CONFIRM_MAIL",
        "MAIL_FOLLOW",
        "MAIL_TRIAGE",
        "RENAME_CONVERSATION",
        "ATTACH_CONVERSATION",
        "PROSPECT",
        "QUANT_QUERY",
        "COMPUTE_ARITH",
        "RUN_PYTHON",
        "ASSERT_TOOL_TRIGGER",
        "READ_DOCUMENT",
        "LIST_DOCUMENTS",
        "SAVE_DOCUMENT",
        "SEARCH_WEB",
        "READ_PAGE",
        "LIST_AGENDA",
        "CREATE_EVENT",
        "LIST_MAIL",
        "SEND_MAIL",
        "DRIVE_LIST",
        "SHEETS_READ",
        "SHEETS_APPEND",
        "FILL_RELATIONS",
        "CREATE_FILE",
        "READ_LOCAL_FILE",
        "READ_PDF_INVOICE",
        "GENERATE_INVOICE_PDF",
        "OCR_PDF",
        "PDF_ADOBE",
        "GITHUB_REST",
        "WEATHER_FREE",
        "WHISPER_SPEECH",
        "SPEECH_TEXT",
        "LIST_FILES",
        "MCP_LIST",
        "MCP_CALL",
        "SYSTEM_STATS",
        "VISION",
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
        "common_sets",
        "assert_rule",
        "assert_negative",
        "resolve_conflict",
        "journal_causal",
        "world_simulate",
        "quant_query",
        "compute_arith",
        "run_python",
        "assert_tool_trigger",
        "suggest_tools",
        "read_document",
        "list_documents",
        "save_document_text",
        "web_search",
        "read_page",
        "agenda_list",
        "agenda_create",
        "mail_list",
        "mail_send",
        "drive_list",
        "sheets_read",
        "sheets_append",
        "fill_relations",
        "create_file",
        "read_local_file",
        "read_pdf_invoice",
        "generate_invoice_pdf",
        "ocr_pdf",
        "pdf_adobe",
        "github_rest",
        "weather_free",
        "whisper_speech",
        "speech_text",
        "list_files",
        "mcp_list",
        "mcp_call",
        "system_stats",
        "analyze_image",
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
    "COMMON_SET": "common_sets",
    "ASSERT_RULE": "assert_rule",
    "ASSERT_NEGATIVE": "assert_negative",
    "QUANT_QUERY": "quant_query",
    "COMPUTE_ARITH": "compute_arith",
    "RUN_PYTHON": "run_python",
    "ASSERT_TOOL_TRIGGER": "assert_tool_trigger",
    "READ_DOCUMENT": "read_document",
    "LIST_DOCUMENTS": "list_documents",
    "SAVE_DOCUMENT": "save_document_text",
    "SEARCH_WEB": "web_search",
    "READ_PAGE": "read_page",
    "LIST_AGENDA": "agenda_list",
    "CREATE_EVENT": "agenda_create",
    "LIST_MAIL": "mail_list",
    "SEND_MAIL": "mail_send",
    "DRIVE_LIST": "drive_list",
    "SHEETS_READ": "sheets_read",
    "SHEETS_APPEND": "sheets_append",
    "FILL_RELATIONS": "fill_relations",
    "CREATE_FILE": "create_file",
    "READ_LOCAL_FILE": "read_local_file",
    "READ_PDF_INVOICE": "read_pdf_invoice",
    "GENERATE_INVOICE_PDF": "generate_invoice_pdf",
    "OCR_PDF": "ocr_pdf",
    "PDF_ADOBE": "pdf_adobe",
    "GITHUB_REST": "github_rest",
    "WEATHER_FREE": "weather_free",
    "WHISPER_SPEECH": "whisper_speech",
    "SPEECH_TEXT": "speech_text",
    "LIST_FILES": "list_files",
    "MCP_LIST": "mcp_list",
    "MCP_CALL": "mcp_call",
    "SYSTEM_STATS": "system_stats",
    "VISION": "analyze_image",
    "TRANCHER": "resolve_conflict",
    "JOURNAL_CAUSAL": "journal_causal",
    "SIMULATE": "world_simulate",
    "EXPLORE_SUJETS": None,  # traité dans dispatch (set_sujets + start)
    "EXPLORE_WEB": None,  # traité dans dispatch (add_web_links)
    "PLANIFY": None,
    "DAY_STATUS": None,
    "DAY_STATUS": None,  # traité dans dispatch (world.plan)
    "DRAFT_MAIL": None,
    "CONFIRM_MAIL": None,
    "MAIL_FOLLOW": None,
    "MAIL_TRIAGE": None,
    "RENAME_CONVERSATION": None,
    "ATTACH_CONVERSATION": None,
    "PROSPECT": None,
}

# Déclaration UNIQUE du contrat kwargs des tools (dette 3) : une entrée par tool.
#   "req"    : kwargs obligatoires (route_task refuse s'il en manque)
#   "opt"    : kwargs optionnels transmis tels quels si présents
#   "int"    : kwargs optionnels convertis en int (clamp min/max)
#   "bool"   : kwargs optionnels convertis en bool
#   "alias"  : renommages {nom_source: nom_tool}
TOOL_SPECS: dict[str, dict] = {
    "create_memory": {"req": ("user_id", "content"), "opt": ("tags", "valid_from", "valid_until", "source", "confiance")},
    "recall_memory": {"req": ("user_id",), "opt": ("tags", "query")},
    "assert_subset": {"req": ("user_id", "child", "parent")},
    "assert_instance": {"req": ("user_id", "element", "set_name")},
    "assert_set_op": {"req": ("user_id", "result", "op", "left", "right")},
    "assert_relation": {"req": ("user_id", "name", "domain", "codomain")},
    "assert_pair": {"req": ("user_id", "rel_name", "left_el", "right_el")},
    "deduce_membership": {"req": ("user_id", "element", "set_name")},
    "deduce_pair": {"req": ("user_id", "rel_name", "left_el", "right_el")},
    "common_sets": {
        "req": ("user_id", "left_el", "right_el"),
        "alias": {"element": "left_el", "related_element": "right_el"},
    },
    "assert_rule": {
        "req": ("user_id", "condition", "conclusion"),
        "opt": ("exception", "metrique", "op", "seuil", "periodes",
                "evenement", "tool_action", "predire", "delai_min"),
    },
    "assert_negative": {"req": ("user_id", "kind", "left_el", "right_el")},
    "resolve_conflict": {"req": ("user_id", "content"), "opt": ("mode",)},
    "journal_causal": {"req": ("user_id",)},
    "world_simulate": {"req": ("user_id",), "opt": ("text", "hypothesis", "horizon_s"),
                       "int": ("horizon_s",)},
    "quant_query": {"req": ("user_id", "mode", "set_name"), "opt": ("superset",)},
    "compute_arith": {"req": ("expression",)},
    "run_python": {
        "req": ("user_id",),
        "opt": ("code", "path", "content", "query", "timeout_s"),
    },
    "assert_tool_trigger": {"req": ("user_id", "condition", "tool_name")},
    "suggest_tools": {"req": ("user_id",), "opt": ("message",)},
    "read_document": {"req": ("user_id",), "opt": ("document_id", "title", "query")},
    "list_documents": {"req": ("user_id",)},
    "save_document_text": {"req": ("user_id", "content"), "opt": ("title", "filename")},
    "web_search": {"req": ("user_id", "query"), "opt": ("max_results",)},
    "read_page": {"req": ("user_id", "url"), "int": ("max_chars",)},
    "agenda_list": {"req": ("user_id",), "int": ("days",), "opt": ("from_date",)},
    "agenda_create": {"req": ("user_id", "title", "start"), "int": ("minutes",), "opt": ("end", "location")},
    "desktop_notify": {"req": ("user_id",), "opt": ("title", "body", "manual_key")},
    "ensure_world_plan": {"req": ("user_id", "goal"), "opt": ("manual_key",)},
    "ensure_daily_objectives": {"req": ("user_id",), "opt": ("force", "manual_key")},
    "analyze_image": {
        "req": ("user_id",),
        "opt": (
            "path",
            "obs_id",
            "media_uri",
            "filename",
            "propose",
            "action",
            "query",
        ),
        "bool": ("propose",),
    },
    "mail_list": {"req": ("user_id",), "opt": ("query", "max_results")},
    "mail_send": {"req": ("user_id", "to", "subject"), "opt": ("body",)},
    "drive_list": {"req": ("user_id",), "int": ("max_results",), "opt": ("query",)},
    "sheets_read": {"req": ("user_id", "sheet_id"), "opt": ("range_name",)},
    "sheets_append": {"req": ("user_id", "sheet_id", "values"), "opt": ("range_name",)},
    "fill_relations": {"req": ("user_id",), "opt": ("content", "query")},
    "create_file": {"req": ("user_id", "path"), "opt": ("content", "append")},
    "read_local_file": {"req": ("user_id", "path"), "int": ("max_chars",)},
    "read_pdf_invoice": {
        "req": ("user_id",),
        "opt": ("path", "query"),
        "int": ("max_chars",),
    },
    "generate_invoice_pdf": {
        "req": ("user_id",),
        "opt": (
            "client_name",
            "client_address",
            "client_siren",
            "client_tva",
            "lines",
            "days",
            "description",
            "invoice_number",
            "issue_date",
            "service_date",
            "due_days",
            "tva_rate",
            "notes",
            "force",
        ),
        "int": ("due_days",),
        "bool": ("force",),
    },
    "ocr_pdf": {
        "req": ("user_id",),
        "opt": ("path", "query", "lang"),
        "int": ("max_chars",),
    },
    "pdf_adobe": {
        "req": ("user_id",),
        "opt": ("path", "query", "lang"),
        "int": ("max_chars",),
    },
    "github_rest": {
        "req": ("user_id",),
        "opt": ("query", "repo", "action", "state"),
        "int": ("issue_number", "max_results"),
    },
    "weather_free": {
        "req": ("user_id",),
        "opt": ("query", "city", "latitude", "longitude"),
    },
    "whisper_speech": {
        "req": ("user_id",),
        "opt": ("path", "query", "language"),
    },
    "speech_text": {
        "req": ("user_id",),
        "opt": ("path", "query", "language"),
    },
    "list_files": {"req": ("user_id",), "int": ("limit",), "opt": ("path",)},
    "mcp_list": {"req": ("user_id",)},
    "mcp_call": {"req": ("user_id", "server", "tool"), "opt": ("arguments",),
                 "alias": {"mcp_server": "server", "mcp_tool": "tool"}},
    "system_stats": {"req": ("user_id",)},
}

# Compat : dérivé de TOOL_SPECS (lecture seuleailleurs dans le code/tests)
REQUEST_TYPES = {
    tool: frozenset(spec["req"]) for tool, spec in TOOL_SPECS.items()
}


def is_known_intent(intent: str) -> bool:
    return intent in INTENTS


def provided_args(payload: dict) -> frozenset:
    return frozenset(k for k, v in payload.items() if v is not None)


def missing_args(tool: str, payload: dict) -> frozenset:
    """Requis manquants, après résolution des alias déclarés (spec)."""
    spec = TOOL_SPECS.get(tool) or {}
    aliases = spec.get("alias") or {}
    return frozenset(
        req
        for req in spec.get("req", ())
        if payload.get(req) is None
        and not any(
            payload.get(src) is not None
            for src, dst in aliases.items()
            if dst == req
        )
    )
