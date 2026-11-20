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
    if task == "fill_relations":
        return {
            "user_id": args["user_id"],
            "content": args.get("content"),
            "query": args.get("query"),
        }
    return dict(args)
