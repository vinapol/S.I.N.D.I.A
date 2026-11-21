"""Normalisation des kwargs tools (plus de phrases préfabriquées ici)."""

from __future__ import annotations

from typing import Any


def prepare_args(task: str, args: dict[str, Any]) -> dict[str, Any]:
    """Normalise les kwargs avant l'appel tool."""
    if task == "create_memory":
        return {
            "content": args["content"],
            "user_id": args["user_id"],
            "tags": args.get("tags") or [],
        }
    if task == "recall_memory":
        return {
            "user_id": args["user_id"],
            "tags": args.get("tags"),
            "query": args.get("query"),
        }
    if task == "assert_subset":
        return {
            "user_id": args["user_id"],
            "child": args["child"],
            "parent": args["parent"],
        }
    if task == "assert_instance":
        return {
            "user_id": args["user_id"],
            "element": args["element"],
            "set_name": args["set_name"],
        }
    if task == "deduce_membership":
        return {
            "user_id": args["user_id"],
            "element": args["element"],
            "set_name": args["set_name"],
        }
    if task == "assert_set_op":
        return {
            "user_id": args["user_id"],
            "result": args["result"],
            "op": args["op"],
            "left": args["left"],
            "right": args["right"],
        }
    if task == "assert_relation":
        return {
            "user_id": args["user_id"],
            "name": args["name"],
            "domain": args["domain"],
            "codomain": args["codomain"],
        }
    if task == "assert_pair":
        return {
            "user_id": args["user_id"],
            "rel_name": args["rel_name"],
            "left_el": args["left_el"],
            "right_el": args["right_el"],
        }
    if task == "deduce_pair":
        return {
            "user_id": args["user_id"],
            "rel_name": args["rel_name"],
            "left_el": args["left_el"],
            "right_el": args["right_el"],
        }
    if task == "assert_rule":
        return {
            "user_id": args["user_id"],
            "condition": args["condition"],
            "conclusion": args["conclusion"],
            "exception": args.get("exception") or "",
        }
    if task == "assert_negative":
        return {
            "user_id": args["user_id"],
            "kind": args["kind"],
            "left_el": args["left_el"],
            "right_el": args["right_el"],
        }
    if task == "quant_query":
        return {
            "user_id": args["user_id"],
            "mode": args["mode"],
            "set_name": args["set_name"],
            "superset": args.get("superset") or "",
        }
    if task == "compute_arith":
        return {"expression": args["expression"]}
    if task == "assert_tool_trigger":
        return {
            "user_id": args["user_id"],
            "condition": args["condition"],
            "tool_name": args["tool_name"],
        }
    if task == "suggest_tools":
        return {
            "user_id": args["user_id"],
            "message": args.get("message") or "",
        }
    if task == "read_document":
        return {
            "user_id": args["user_id"],
            "document_id": args.get("document_id"),
            "title": args.get("title"),
            "query": args.get("query"),
        }
    if task == "list_documents":
        return {"user_id": args["user_id"]}
    if task == "save_document_text":
        return {
            "user_id": args["user_id"],
            "content": args["content"],
            "title": args.get("title"),
            "filename": args.get("filename"),
        }
    if task == "web_search":
        return {
            "user_id": args["user_id"],
            "query": args["query"],
            "max_results": args.get("max_results"),
        }
    if task == "read_page":
        return {
            "user_id": args["user_id"],
            "url": args["url"],
        }
    if task == "agenda_list":
        try:
            days = max(1, min(int(args.get("days") or 1), 30))
        except (TypeError, ValueError):
            days = 1
        return {
            "user_id": args["user_id"],
            "days": days,
            "from_date": args.get("from_date") or args.get("start"),
        }
    if task == "agenda_create":
        try:
            minutes = max(5, int(args.get("minutes") or 60))
        except (TypeError, ValueError):
            minutes = 60
        return {
            "user_id": args["user_id"],
            "title": args["title"],
            "start": args["start"],
            "end": args.get("end"),
            "minutes": minutes,
            "location": args.get("location"),
        }
    if task == "mail_list":
        return {
            "user_id": args["user_id"],
            "query": args.get("query"),
            "max_results": args.get("max_results"),
        }
    if task == "mail_send":
        return {
            "user_id": args["user_id"],
            "to": args["to"],
            "subject": args["subject"],
            "body": args.get("body") or "",
        }
    if task == "drive_list":
        return {
            "user_id": args["user_id"],
            "query": args.get("query"),
            "max_results": int(args["max_results"]) if args.get("max_results") else None,
        }
    if task == "sheets_read":
        return {
            "user_id": args["user_id"],
            "sheet_id": args["sheet_id"],
            "range_name": args.get("range_name") or "A1:Z100",
        }
    if task == "sheets_append":
        return {
            "user_id": args["user_id"],
            "sheet_id": args["sheet_id"],
            "values": args["values"],
            "range_name": args.get("range_name") or "A1",
        }
    if task == "fill_relations":
        return {
            "user_id": args["user_id"],
            "content": args.get("content"),
            "query": args.get("query"),
        }
    if task == "create_file":
        return {
            "user_id": args["user_id"],
            "path": args["path"],
            "content": args.get("content") or "",
            "append": bool(args.get("append")),
        }
    if task == "read_local_file":
        try:
            max_chars = max(1, min(int(args.get("max_chars") or 0), 50000))
        except (TypeError, ValueError):
            max_chars = 0
        return {
            "user_id": args["user_id"],
            "path": args["path"],
            "max_chars": max_chars or None,
        }
    if task == "list_files":
        try:
            limit = max(1, min(int(args.get("limit") or 50), 200))
        except (TypeError, ValueError):
            limit = 50
        return {"user_id": args["user_id"], "path": args.get("path") or ".", "limit": limit}
    if task == "mcp_call":
        arguments = args.get("arguments")
        if not isinstance(arguments, dict):
            arguments = {}
        return {
            "user_id": args["user_id"],
            "server": args["mcp_server"],
            "tool": args["mcp_tool"],
            "arguments": arguments,
        }
    return dict(args)
