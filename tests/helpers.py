"""Recorded public data and a deterministic in-memory API double."""

import json
from copy import deepcopy
from pathlib import Path

from qan_tools.core.errors import QanError

FIXTURES = Path(__file__).parent / "fixtures"


def block():
    return json.loads((FIXTURES / "block_4262098.json").read_text(encoding="utf-8"))[
        "Block"
    ]


def receipts():
    return json.loads((FIXTURES / "receipts_4262098.json").read_text(encoding="utf-8"))[
        "TransactionReceipts"
    ]


class FakeClient:
    base_url = "https://example.invalid"

    def __init__(self):
        self.blocks = {}
        self.receipt_sets = {}
        self.block_calls = []
        self.receipt_calls = []
        self.fail_blocks = set()
        self.fail_receipts = set()
        self.interrupt_at = None
        self.chain = "1121"
        original = block()
        for number in range(10, 13):
            current = deepcopy(original)
            current.update(
                Number=str(number),
                Hash="0x" + f"{number:064x}",
                ParentHash="0x" + f"{number - 1:064x}",
            )
            current["Transactions"] = current["Transactions"][:1]
            for tx in current["Transactions"]:
                tx.update(
                    BlockNumber=str(number),
                    BlockHash=current["Hash"],
                    Hash="0x" + f"{number + 100:064x}",
                )
            receipt = deepcopy(receipts()[0])
            receipt.update(
                BlockNumber=str(number),
                BlockHash=current["Hash"],
                TransactionHash=current["Transactions"][0]["Hash"],
            )
            self.blocks[number] = current
            self.receipt_sets[number] = [receipt]

    def chain_id(self):
        return self.chain

    def latest_number(self):
        return str(max(self.blocks))

    def block(self, number, *, full=True):
        self.block_calls.append((number, full))
        if number == self.interrupt_at:
            raise KeyboardInterrupt
        if number in self.fail_blocks:
            raise QanError("Block unavailable")
        result = deepcopy(self.blocks[number])
        if not full:
            result["Transactions"] = [tx["Hash"] for tx in result["Transactions"]]
        return result

    def receipts(self, number):
        self.receipt_calls.append(number)
        if number in self.fail_receipts:
            raise QanError("Receipts unavailable")
        return deepcopy(self.receipt_sets[number])
