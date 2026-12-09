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
