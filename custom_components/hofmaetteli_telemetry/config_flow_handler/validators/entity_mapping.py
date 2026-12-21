"""Validation of the remote entity IDs a share entry publishes its entities under."""

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from homeassistant.core import split_entity_id, valid_entity_id


def validate_entity_mapping(
    entity_ids: Iterable[str],
    user_input: Mapping[str, Any],
    taken: Iterable[str] = (),
) -> tuple[dict[str, str], dict[str, str]]:
    """
    Turn the remote ID form into a mapping, and check every remote ID it contains.

    A blank field, or one that repeats the local ID, means the entity keeps its local ID. Every
    entity's effective remote ID - mapped or not - must be unique, so two entities never overwrite
    each other on the server.

    Args:
        entity_ids: The selected local entity IDs.
        user_input: The submitted form, keyed by local entity ID.
        taken: The remote IDs other subentries of the entry already publish under.

    Returns:
        The mapping of local to remote entity ID for the entities that have one, and the form errors keyed by
        local entity ID. The mapping is only meaningful when there are no errors.

    """
    entity_ids = list(entity_ids)
    mapping: dict[str, str] = {}
    errors: dict[str, str] = {}

    for entity_id in entity_ids:
        remote_entity_id = str(user_input.get(entity_id) or "").strip()
        if not remote_entity_id or remote_entity_id == entity_id:
            continue
        if not valid_entity_id(remote_entity_id):
            errors[entity_id] = "invalid_remote_entity_id"
        elif split_entity_id(remote_entity_id)[0] != split_entity_id(entity_id)[0]:
            errors[entity_id] = "remote_domain_mismatch"
        else:
            mapping[entity_id] = remote_entity_id

    effective = {entity_id: mapping.get(entity_id, entity_id) for entity_id in entity_ids}
    counts = Counter(effective.values())
    taken = set(taken)
    for entity_id, remote_entity_id in effective.items():
        if (counts[remote_entity_id] > 1 or remote_entity_id in taken) and entity_id not in errors:
            errors[entity_id] = "duplicate_remote_entity_id"

    return mapping, errors


__all__ = ["validate_entity_mapping"]
