"""Chain-scoped address labels and their local provenance."""

import json
from datetime import date
from functools import lru_cache
from importlib.resources import files
from pathlib import Path

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import address

_REQUIRED = {
    "chain_id",
    "address",
    "label",
    "category",
    "source",
    "added_date",
    "last_reviewed_date",
}
_FIELDS = _REQUIRED | {"notes"}
_DISPLAY = ("label", "category")
_ORIGINS = ("community", "local")


def _chain_id(value):
    if type(value) is not int or value < 1:
        raise QanError("Registry chain_id must be a positive JSON integer")
    return value


def _text(value):
    if not isinstance(value, str) or any(
        (ord(char) < 32 and char not in "\t\n\r")
        or 0xD800 <= ord(char) <= 0xDFFF
        or ord(char) in {0xFFFE, 0xFFFF}
        for char in value
    ):
        raise QanError("Address label fields must be plain text")
    return value


def _entry(raw):
    if not isinstance(raw, dict) or not _REQUIRED <= raw.keys() <= _FIELDS:
        raise QanError(
            "Registry entry requires chain_id, address, label, category, source and dates"
        )
    row = {key: _text(raw[key]) for key in sorted(raw.keys() - {"chain_id", "address"})}
    for key in ("label", "category", "source"):
        if not row[key].strip():
            raise QanError(f"Registry {key} must not be empty")
    for key in ("added_date", "last_reviewed_date"):
        try:
            if date.fromisoformat(row[key]).isoformat() != row[key]:
                raise ValueError
        except ValueError as exc:
            raise QanError(f"Registry {key} must be a YYYY-MM-DD date") from exc
    if row["last_reviewed_date"] < row["added_date"]:
        raise QanError("Registry last_reviewed_date precedes added_date")
    return {
        "chain_id": _chain_id(raw["chain_id"]),
        "address": address(raw["address"]),
        **row,
    }


def _add(records, key, row):
    if key in records and records[key] != row:
        raise QanError("Conflicting annotations for the same normalized address")
    records[key] = row


class AddressRegistry:
    """Validated registry that can be reused across reports and networks."""

    def __init__(self, entries=()):
        self._entries = {}
        for raw in entries:
            row = _entry(raw)
            _add(self._entries, (row["chain_id"], row["address"]), row)

    @classmethod
    def from_document(cls, data):
        if (
            not isinstance(data, dict)
            or set(data) != {"schema_version", "entries"}
            or type(data["schema_version"]) is not int
            or data["schema_version"] != 1
            or not isinstance(data["entries"], list)
        ):
            raise QanError(
                "Registry JSON requires schema_version 1 and an entries array"
            )
        return cls(data["entries"])

    def lookup(self, chain_id, value):
        """Return a copy of the exact chain/address match, or None."""
        row = self._entries.get((_chain_id(chain_id), address(value)))
        return None if row is None else dict(row)

    def document(self):
        return {
            "schema_version": 1,
            "entries": [dict(self._entries[key]) for key in sorted(self._entries)],
        }

    def write_json(self, stream):
        json.dump(self.document(), stream, indent=2, sort_keys=True, ensure_ascii=True)
        stream.write("\n")


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        _add(result, key, value)
    return result


def _read(stream):
    try:
        limit = 128 * 1024 * 1024
        raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise QanError("Address labels input exceeds the JSON byte limit")
        return json.loads(raw, object_pairs_hook=_unique_keys)
    except (ValueError, UnicodeError) as exc:
        raise QanError("Address labels input is not valid JSON") from exc


def load_registry(path):
    """Import a local JSON registry."""
    with Path(path).open("rb") as stream:
        return AddressRegistry.from_document(_read(stream))


@lru_cache(maxsize=1)
def _community_registry():
    with files("qan_tools").joinpath("address_registry.json").open("rb") as stream:
        return AddressRegistry.from_document(_read(stream))


def community_registry():
    """Return the version-controlled registry bundled with the package."""
    return AddressRegistry.from_document(_community_registry().document())


def read_labels(path):
    with Path(path).open("rb") as stream:
        return analyst_labels(_read(stream))


def analyst_labels(labels):
    if labels is None:
        return {}
    if not isinstance(labels, dict):
        raise QanError("Labels must be an address-keyed object")
    normalized = {}
    for value, annotation in labels.items():
        if not isinstance(annotation, dict) or annotation.keys() - set(_DISPLAY):
            raise QanError("Labels map addresses to label/category objects")
        _add(
            normalized,
            address(value),
            {key: _text(item) for key, item in annotation.items()},
        )
    return normalized


def recorded_label(node, chain_id, value):
    """Validate a serialized annotation and preserve its original source."""
    origin = node.get("label_source")
    if origin == "analyst":
        return {key: _text(node.get(key, "")) for key in _DISPLAY} | {
            "label_source": origin
        }
    if origin in _ORIGINS:
        row = _entry(node.get("label_provenance"))
        if (row["chain_id"], row["address"]) != (chain_id, value):
            raise QanError(
                "Label provenance does not match the recorded chain and address"
            )
        return _annotation(row, origin)
    return {}


def _annotation(row, origin):
    return {
        "label": row["label"],
        "category": row["category"],
        "label_source": origin,
        "label_provenance": row,
    }


def resolve(
    chain_id, addresses, *, registry=None, recorded=None, labels=None, nodes=None
):
    """Return matching annotations keyed by full normalized address."""
    _chain_id(chain_id)
    if registry is not None and not isinstance(registry, AddressRegistry):
        raise QanError("registry must be an AddressRegistry")
    community = _community_registry()
    analyst = analyst_labels(labels)
    saved = {}
    if recorded is not None:
        if not isinstance(recorded, dict):
            raise QanError("Recorded address_labels must be an address-keyed object")
        for value, annotation in recorded.items():
            value = address(value)
            if not isinstance(annotation, dict):
                raise QanError("Recorded address labels must be objects")
            _add(saved, value, recorded_label(annotation, chain_id, value))
    for value, node in (nodes or {}).items():
        annotation = recorded_label(node, chain_id, value)
        if annotation:
            saved[value] = annotation
    result = {}
    for value in sorted({address(value) for value in addresses if value is not None}):
        annotation = saved.get(value) or {}
        if not annotation:
            row = community.lookup(chain_id, value)
            if row is not None:
                annotation = _annotation(row, "community")
        if registry is not None:
            row = registry.lookup(chain_id, value)
            if row is not None:
                annotation = _annotation(row, "local")
        if value in analyst:
            fields = annotation if annotation.get("label_source") == "analyst" else {}
            annotation = fields | analyst[value] | {"label_source": "analyst"}
        if annotation:
            result[value] = annotation
    return result
