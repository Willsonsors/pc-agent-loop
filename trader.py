# -*- coding: utf-8 -*-
"""Trader — wykonuje swapy przez Jupiter Aggregator na Solana."""

import logging
import time
import base64
import httpx
from solders.transaction import VersionedTransaction
from solders.keypair import Keypair
from solana.rpc.api import Client
from solana.rpc.commitment import Confirmed

log = logging.getLogger("trader")

JUPITER_QUOTE_API = "https://quote-api.jup.ag/v6/quote"
JUPITER_SWAP_API = "https://quote-api.jup.ag/v6/swap"
SOL_MINT = "So11111111111111111111111111111111111111112"
LAMPORTS_PER_SOL = 1_000_000_000


class SolanaTrader:
    def __init__(self, wallet, risk_manager, config: dict):
        self.wallet = wallet
        self.rm = risk_manager
        self.client = httpx.Client(timeout=30)
        self.rpc = Client(config.get("rpc_url", "https://api.mainnet-beta.solana.com"))
        self.slippage_bps = config.get("trading", {}).get("slippage_bps", 500)  # 5%
        self.trades_history = []

    def buy_token(self, token_address: str, amount_sol: float, token_name: str = "") -> dict:
        """Kup token za SOL przez Jupiter."""
        try:
            amount_lamports = int(amount_sol * LAMPORTS_PER_SOL)

            # 1. Pobierz quote
            quote = self._get_quote(SOL_MINT, token_address, amount_lamports)
            if not quote:
                return {"success": False, "error": "Brak quote z Jupiter"}

            out_amount = int(quote.get("outAmount", 0))
            price_impact = float(quote.get("priceImpactPct", 0))

            if price_impact > 10:
                return {"success": False, "error": f"Za duży price impact: {price_impact:.1f}%"}

            # 2. Wykonaj swap
            tx_result = self._execute_swap(quote)
            if not tx_result["success"]:
                return tx_result

            trade = {
                "success": True,
                "type": "BUY",
                "token": token_address,
                "token_name": token_name,
                "amount_sol": amount_sol,
                "tokens_received": out_amount,
                "price_impact": price_impact,
                "tx_hash": tx_result.get("tx_hash", ""),
                "timestamp": time.time(),
            }
            self.trades_history.append(trade)
            log.info(f"KUPIONO {token_name}: {amount_sol} SOL → {out_amount} tokenów")
            return trade

        except Exception as e:
            log.error(f"Błąd kupna {token_name}: {e}")
            return {"success": False, "error": str(e)}

    def sell_token(self, token_address: str, amount: int, token_name: str = "", pct: float = 100) -> dict:
        """Sprzedaj token za SOL przez Jupiter."""
        try:
            sell_amount = int(amount * (pct / 100))

            # 1. Pobierz quote
            quote = self._get_quote(token_address, SOL_MINT, sell_amount)
            if not quote:
                return {"success": False, "error": "Brak quote z Jupiter"}

            out_amount = int(quote.get("outAmount", 0))
            sol_received = out_amount / LAMPORTS_PER_SOL

            # 2. Wykonaj swap
            tx_result = self._execute_swap(quote)
            if not tx_result["success"]:
                return tx_result

            trade = {
                "success": True,
                "type": "SELL",
                "token": token_address,
                "token_name": token_name,
                "tokens_sold": sell_amount,
                "sol_received": sol_received,
                "pct_sold": pct,
                "tx_hash": tx_result.get("tx_hash", ""),
                "timestamp": time.time(),
            }
            self.trades_history.append(trade)
            log.info(f"SPRZEDANO {token_name}: {sell_amount} tokenów → {sol_received:.4f} SOL")
            return trade

        except Exception as e:
            log.error(f"Błąd sprzedaży {token_name}: {e}")
            return {"success": False, "error": str(e)}

    def _get_quote(self, input_mint: str, output_mint: str, amount: int) -> dict:
        """Pobierz quote z Jupiter."""
        try:
            resp = self.client.get(JUPITER_QUOTE_API, params={
                "inputMint": input_mint,
                "outputMint": output_mint,
                "amount": str(amount),
                "slippageBps": self.slippage_bps,
            })
            if resp.status_code == 200:
                return resp.json()
            log.warning(f"Jupiter quote error: {resp.status_code} {resp.text[:200]}")
        except Exception as e:
            log.error(f"Jupiter quote error: {e}")
        return {}

    def _execute_swap(self, quote: dict) -> dict:
        """Wykonaj swap na Jupiter."""
        try:
            # Pobierz transakcję do podpisania
            resp = self.client.post(JUPITER_SWAP_API, json={
                "quoteResponse": quote,
                "userPublicKey": str(self.wallet.pubkey),
                "wrapAndUnwrapSol": True,
                "dynamicComputeUnitLimit": True,
                "prioritizationFeeLamports": "auto",
            })

            if resp.status_code != 200:
                return {"success": False, "error": f"Jupiter swap error: {resp.status_code}"}

            swap_data = resp.json()
            swap_tx_base64 = swap_data.get("swapTransaction", "")

            if not swap_tx_base64:
                return {"success": False, "error": "Brak transakcji w odpowiedzi Jupiter"}

            # Dekoduj i podpisz transakcję
            tx_bytes = base64.b64decode(swap_tx_base64)
            tx = VersionedTransaction.from_bytes(tx_bytes)

            # Podpisz
            signed_tx = VersionedTransaction(tx.message, [self.wallet.keypair])

            # Wyślij
            tx_bytes_signed = bytes(signed_tx)
            send_resp = self.rpc.send_raw_transaction(
                tx_bytes_signed,
                opts={"skip_preflight": True, "max_retries": 3}
            )

            tx_hash = str(send_resp.value)
            log.info(f"TX wysłana: {tx_hash}")

            # Poczekaj na potwierdzenie
            time.sleep(2)

            return {"success": True, "tx_hash": tx_hash}

        except Exception as e:
            log.error(f"Swap execution error: {e}")
            return {"success": False, "error": str(e)}

    def get_token_balance(self, token_address: str) -> int:
        """Pobierz ilość tokenów w portfelu."""
        try:
            from solders.pubkey import Pubkey
            from spl.token.instructions import get_associated_token_address

            token_mint = Pubkey.from_string(token_address)
            ata = get_associated_token_address(self.wallet.pubkey, token_mint)

            resp = self.rpc.get_token_account_balance(ata)
            if resp.value:
                return int(resp.value.amount)
        except Exception as e:
            log.debug(f"Token balance error for {token_address}: {e}")
        return 0
