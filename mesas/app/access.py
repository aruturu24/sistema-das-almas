"""Quem vê ficha, quem rola e quem edita."""

from __future__ import annotations


def view_level(user_id: int, membership: dict | None, character: dict) -> str:
    if membership is None or membership["table_id"] != character["table_id"]:
        return "none"
    if membership["user_id"] != user_id:
        return "none"
    if membership["role"] == "gm" or character["owner_user_id"] == user_id:
        return "all"
    if character["is_public"] and character["approved_json"]:
        return "approved"
    return "none"


def can_edit(user_id: int, membership: dict | None, character: dict) -> bool:
    return view_level(user_id, membership, character) == "all"


def can_roll(user_id: int, membership: dict | None, character: dict) -> bool:
    if not character["approved_json"]:
        return False
    if view_level(user_id, membership, character) != "all":
        return False
    return membership is not None and (
        membership["role"] == "gm" or character["owner_user_id"] == user_id
    )


def can_adjust_hp(user_id: int, membership: dict | None, character: dict) -> bool:
    return can_roll(user_id, membership, character)


def can_review(membership: dict | None) -> bool:
    return membership is not None and membership["role"] == "gm"


def has_associated_player(character: dict, table: dict) -> bool:
    return int(character["owner_user_id"]) != int(table["gm_user_id"])


def can_request_roll(membership: dict | None, character: dict, table: dict, payload: dict | None) -> bool:
    if not can_review(membership):
        return False
    if not character.get("approved_json"):
        return False
    if not has_associated_player(character, table):
        return False
    if not payload or payload.get("sheet") == "monster":
        return False
    return True


def can_fulfill_request(user_id: int, membership: dict | None, character: dict) -> bool:
    if membership is None or membership["table_id"] != character["table_id"]:
        return False
    if membership["user_id"] != user_id:
        return False
    if not character.get("approved_json"):
        return False
    return character["owner_user_id"] == user_id
