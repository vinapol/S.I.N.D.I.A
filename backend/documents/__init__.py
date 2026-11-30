"""Documents structurés SINDIA — XML validé → Markdown / HTML."""

from documents.structured import (
    DOC_TYPES,
    apply_structured_document_actions,
    approve_structured_document,
    build_xml_from_brief,
    create_structured_document,
    extract_actions,
    list_structured_templates,
    render_document_xml,
    validate_document_xml,
)

__all__ = [
    "DOC_TYPES",
    "apply_structured_document_actions",
    "approve_structured_document",
    "build_xml_from_brief",
    "create_structured_document",
    "extract_actions",
    "list_structured_templates",
    "render_document_xml",
    "validate_document_xml",
]
