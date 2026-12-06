"""Optional decoding against an analyst-supplied Solidity JSON ABI."""

from collections import defaultdict
from decimal import Decimal

from qan_tools.core.errors import QanError


def _json_value(value):
    if isinstance(value, bytes):
        return "0x" + value.hex()
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, Decimal)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


class Decoder:
    def __init__(self, abi):
        if isinstance(abi, dict):
            abi = abi.get("abi")
        if not isinstance(abi, list) or not all(isinstance(item, dict) for item in abi):
            raise QanError(
                "ABI must be a Solidity JSON array or an object with an abi array"
            )
        try:
            from eth_abi import decode, encode, is_encodable_type
            from eth_abi.exceptions import DecodingError, EncodingError
            from eth_abi.grammar import normalize, parse
            from eth_hash.auto import keccak
            from eth_utils.abi import collapse_if_tuple
        except ImportError as exc:
            raise QanError(
                "ABI decoding requires pip install 'qan-community-tools[abi]'"
            ) from exc
        self.decode, self.encode = decode, encode
        self.decode_errors = (DecodingError, EncodingError, ValueError, OverflowError)
        self.calls, self.events = defaultdict(list), defaultdict(list)
        for item in abi:
            kind = item.get("type")
            if kind not in ("function", "event") or item.get("anonymous") is True:
                continue
            try:
                name, inputs = item["name"], item["inputs"]
                if not isinstance(name, str) or not isinstance(inputs, list):
                    raise ValueError()
                types = [normalize(collapse_if_tuple(field)) for field in inputs]
                for typ in types:
                    parse(typ).validate()
                    if not is_encodable_type(typ):
                        raise ValueError(f"Unsupported ABI type {typ}")
                signature = name + "(" + ",".join(types) + ")"
                key = "0x" + keccak(signature.encode()).hex()
                indexed = [field.get("indexed") is True for field in inputs]
                fields = [field.get("name", "") for field in inputs]
                record = (signature, types, indexed, fields)
            except Exception as exc:
                raise QanError(
                    "Invalid function or event entry in the supplied ABI"
                ) from exc
            target, key = (
                (self.calls, key[:10]) if kind == "function" else (self.events, key)
            )
            if record not in target[key]:
                target[key].append(record)

    def _values(self, types, data):
        raw = bytes.fromhex(data[2:])
        values = self.decode(types, raw)
        if self.encode(types, values) != raw:
            raise ValueError("Noncanonical ABI encoding")
        return values

    def call(self, selector, data):
        matches = self.calls.get(selector, ())
        if len(matches) != 1:
            return None
        signature, types, _, names = matches[0]
        try:
            values = self._values(types, "0x" + data[10:])
        except self.decode_errors:
            return None
        return {
            "signature": signature,
            "arguments": [
                {"name": name, "type": typ, "value": _json_value(value)}
                for name, typ, value in zip(names, types, values)
            ],
        }

    def event(self, topics, data):
        matches = self.events.get(topics[0], ()) if topics else ()
        if len(matches) != 1:
            return None
        signature, types, indexed, names = matches[0]
        if len(topics) - 1 != sum(indexed):
            return None
        try:
            plain = iter(
                self._values([t for t, i in zip(types, indexed) if not i], data)
            )
            keys = iter(topics[1:])
            arguments = []
            for name, typ, index in zip(names, types, indexed):
                hashed = index and (
                    typ in ("bytes", "string") or "[" in typ or "(" in typ
                )
                value = next(keys) if index else next(plain)
                if index and not hashed:
                    value = self._values([typ], value)[0]
                arguments.append(
                    {
                        "name": name,
                        "type": typ,
                        "indexed": index,
                        "indexed_hash": hashed,
                        "value": _json_value(value),
                    }
                )
        except self.decode_errors:
            return None
        return {"signature": signature, "arguments": arguments}
