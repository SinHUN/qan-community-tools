"""Verified public QAN TestNet configuration; no MainNet assumptions."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Network:
    name: str = "QAN TestNet"
    chain_id: int = 1121
    rpc_url: str = "https://rpc-testnet.qanplatform.com"
    native_decimals: int = 18
    explorer_url: str = "https://testnet.qanscan.com"


TESTNET = Network()
