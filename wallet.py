# -*- coding: utf-8 -*-
"""Zarządzanie portfelem Solana — klucz prywatny Phantom."""

import logging
import base58
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solana.rpc.api import Client
from solana.rpc.commitment import Confirmed

log = logging.getLogger("wallet")

LAMPORTS_PER_SOL = 1_000_000_000


class SolanaWallet:
    def __init__(self, config: dict):
        private_key_b58 = config["wallet"]["private_key"]
        rpc_url = config.get("rpc_url", "https://api.mainnet-beta.solana.com")

        # Dekoduj klucz prywatny z base58
        secret_bytes = base58.b58decode(private_key_b58)
        self.keypair = Keypair.from_bytes(secret_bytes)
        self.pubkey = self.keypair.pubkey()
        self.client = Client(rpc_url)

        log.info(f"Portfel załadowany: {self.pubkey}")

    def get_balance_sol(self) -> float:
        """Pobierz saldo SOL."""
        try:
            resp = self.client.get_balance(self.pubkey, commitment=Confirmed)
            lamports = resp.value
            return lamports / LAMPORTS_PER_SOL
        except Exception as e:
            log.error(f"Błąd pobierania salda: {e}")
            return 0.0

    def get_token_accounts(self) -> list:
        """Pobierz tokeny SPL w portfelu."""
        try:
            from solana.rpc.types import TokenAccountOpts
            resp = self.client.get_token_accounts_by_owner(
                self.pubkey,
                TokenAccountOpts(program_id=Pubkey.from_string("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"))
            )
            accounts = []
            for acc in resp.value:
                accounts.append({
                    "pubkey": str(acc.pubkey),
                    "data": acc.account.data
                })
            return accounts
        except Exception as e:
            log.error(f"Błąd pobierania tokenów: {e}")
            return []

    def get_address(self) -> str:
        """Zwróć adres portfela."""
        return str(self.pubkey)
