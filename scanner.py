# -*- coding: utf-8 -*-
"""Skaner Pump.fun — wyszukuje nowe memecoiny spełniające kryteria."""

import logging
import time
import httpx

log = logging.getLogger("scanner")

DEXSCREENER_API = "https://api.dexscreener.com/latest/dex"
PUMPFUN_API = "https://frontend-api.pump.fun"


class PumpFunScanner:
    def __init__(self, config: dict):
        self.min_volume_sol = config.get("scanner", {}).get("min_volume_sol", 20)
        self.min_holders = config.get("scanner", {}).get("min_holders", 100)
        self.min_liquidity_usd = config.get("scanner", {}).get("min_liquidity_usd", 5000)
        self.max_age_minutes = config.get("scanner", {}).get("max_age_minutes", 30)
        self.seen_tokens = set()
        self.client = httpx.Client(timeout=15)

    def scan_new_tokens(self) -> list:
        """Skanuj nowe tokeny na Pump.fun / DexScreener."""
        opportunities = []

        # Metoda 1: DexScreener — nowe pary na Solana
        try:
            tokens = self._scan_dexscreener()
            opportunities.extend(tokens)
        except Exception as e:
            log.warning(f"DexScreener scan error: {e}")

        # Metoda 2: Pump.fun API
        try:
            tokens = self._scan_pumpfun()
            opportunities.extend(tokens)
        except Exception as e:
            log.warning(f"Pump.fun scan error: {e}")

        # Filtruj duplikaty
        unique = []
        for t in opportunities:
            if t["address"] not in self.seen_tokens:
                unique.append(t)
                self.seen_tokens.add(t["address"])

        # Ogranicz pamięć seen_tokens
        if len(self.seen_tokens) > 5000:
            self.seen_tokens = set(list(self.seen_tokens)[-2000:])

        return unique

    def _scan_dexscreener(self) -> list:
        """Skanuj DexScreener po nowe pary Solana."""
        results = []
        try:
            resp = self.client.get(f"{DEXSCREENER_API}/search?q=pump.fun")
            if resp.status_code != 200:
                return results

            data = resp.json()
            pairs = data.get("pairs", [])

            for pair in pairs:
                if pair.get("chainId") != "solana":
                    continue

                volume_24h = float(pair.get("volume", {}).get("h24", 0) or 0)
                liquidity = float(pair.get("liquidity", {}).get("usd", 0) or 0)
                age_hours = pair.get("pairCreatedAt", 0)

                # Konwertuj volume USD na SOL (przybliżenie)
                sol_price = self._get_sol_price()
                volume_sol = volume_24h / sol_price if sol_price > 0 else 0

                if volume_sol >= self.min_volume_sol and liquidity >= self.min_liquidity_usd:
                    token = {
                        "address": pair.get("baseToken", {}).get("address", ""),
                        "name": pair.get("baseToken", {}).get("name", "Unknown"),
                        "symbol": pair.get("baseToken", {}).get("symbol", "???"),
                        "price_usd": float(pair.get("priceUsd", 0) or 0),
                        "volume_24h_usd": volume_24h,
                        "volume_sol": volume_sol,
                        "liquidity_usd": liquidity,
                        "price_change_5m": float(pair.get("priceChange", {}).get("m5", 0) or 0),
                        "price_change_1h": float(pair.get("priceChange", {}).get("h1", 0) or 0),
                        "pair_address": pair.get("pairAddress", ""),
                        "dex": pair.get("dexId", ""),
                        "url": pair.get("url", ""),
                        "source": "dexscreener",
                    }
                    results.append(token)

        except Exception as e:
            log.error(f"DexScreener error: {e}")

        return results[:10]  # Max 10 na skan

    def _scan_pumpfun(self) -> list:
        """Skanuj Pump.fun po najnowsze tokeny."""
        results = []
        try:
            # Pump.fun coins endpoint
            resp = self.client.get(
                f"{PUMPFUN_API}/coins",
                params={"offset": 0, "limit": 50, "sort": "last_trade_timestamp"}
            )
            if resp.status_code != 200:
                return results

            coins = resp.json()
            if not isinstance(coins, list):
                return results

            for coin in coins:
                market_cap = float(coin.get("usd_market_cap", 0) or 0)
                volume = float(coin.get("volume", 0) or 0)

                # Filtr podstawowy
                if market_cap < 1000:
                    continue

                sol_price = self._get_sol_price()
                volume_sol = volume / sol_price if sol_price > 0 else 0

                token = {
                    "address": coin.get("mint", ""),
                    "name": coin.get("name", "Unknown"),
                    "symbol": coin.get("symbol", "???"),
                    "price_usd": float(coin.get("price", 0) or 0),
                    "volume_24h_usd": volume,
                    "volume_sol": volume_sol,
                    "liquidity_usd": market_cap * 0.1,  # Estimate
                    "market_cap": market_cap,
                    "price_change_5m": 0,
                    "price_change_1h": 0,
                    "pair_address": "",
                    "dex": "pump.fun",
                    "url": f"https://pump.fun/{coin.get('mint', '')}",
                    "source": "pumpfun",
                }
                results.append(token)

        except Exception as e:
            log.error(f"Pump.fun error: {e}")

        return results[:10]

    def _get_sol_price(self) -> float:
        """Pobierz cenę SOL w USD."""
        try:
            resp = self.client.get(f"{DEXSCREENER_API}/tokens/So11111111111111111111111111111111111111112")
            if resp.status_code == 200:
                data = resp.json()
                pairs = data.get("pairs", [])
                if pairs:
                    return float(pairs[0].get("priceUsd", 150) or 150)
        except:
            pass
        return 150.0  # Fallback

    def check_rugcheck(self, token_address: str) -> dict:
        """Sprawdź token na RugCheck."""
        try:
            resp = self.client.get(f"https://api.rugcheck.xyz/v1/tokens/{token_address}/report")
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "safe": data.get("score", 0) >= 50,
                    "score": data.get("score", 0),
                    "risks": data.get("risks", []),
                }
        except Exception as e:
            log.warning(f"RugCheck error for {token_address}: {e}")

        return {"safe": False, "score": 0, "risks": ["Nie można sprawdzić"]}

    def filter_token(self, token: dict) -> tuple:
        """Sprawdź czy token spełnia wszystkie kryteria. Zwraca (pass, reason)."""
        # Volume check
        if token["volume_sol"] < self.min_volume_sol:
            return False, f"Niski wolumen: {token['volume_sol']:.1f} SOL"

        # Liquidity check
        if token["liquidity_usd"] < self.min_liquidity_usd:
            return False, f"Niska likwidność: ${token['liquidity_usd']:.0f}"

        # RugCheck
        rug = self.check_rugcheck(token["address"])
        if not rug["safe"]:
            return False, f"RugCheck score: {rug['score']}/100"

        return True, "OK"
