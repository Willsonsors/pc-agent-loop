# -*- coding: utf-8 -*-
"""Zarządzanie ryzykiem — Solana memecoin trading."""

import logging
import time
from datetime import date

log = logging.getLogger("risk_manager")


class RiskManager:
    def __init__(self, config: dict):
        trading = config.get("trading", {})
        self.max_position_sol = trading.get("max_position_sol", 0.5)
        self.min_position_sol = trading.get("min_position_sol", 0.1)
        self.max_daily_loss_pct = trading.get("max_daily_loss_pct", 10)
        self.max_open_positions = trading.get("max_open_positions", 5)
        self.take_profit_1 = trading.get("take_profit_1x", 5)  # 5x = 500%
        self.take_profit_2 = trading.get("take_profit_2x", 10)  # 10x = 1000%
        self.stop_loss_pct = trading.get("stop_loss_pct", 20)
        self.trailing_stop_pct = trading.get("trailing_stop_pct", 5)

        self.daily_pnl_sol = 0.0
        self.current_date = date.today()
        self.positions = {}  # token_address -> position_info
        self.initial_capital_sol = 0.0

    def set_capital(self, sol_balance: float):
        """Ustaw kapitał początkowy."""
        if self.initial_capital_sol == 0:
            self.initial_capital_sol = sol_balance
        log.info(f"Kapitał: {sol_balance:.4f} SOL")

    def can_buy(self, sol_balance: float) -> tuple:
        """Sprawdź czy można kupić nowy token."""
        self._reset_daily()

        # Max pozycji
        if len(self.positions) >= self.max_open_positions:
            return False, f"Max {self.max_open_positions} otwartych pozycji"

        # Dzienny limit strat
        if self.initial_capital_sol > 0:
            loss_pct = abs(self.daily_pnl_sol) / self.initial_capital_sol * 100
            if self.daily_pnl_sol < 0 and loss_pct >= self.max_daily_loss_pct:
                return False, f"Dzienny limit strat ({self.max_daily_loss_pct}%) osiągnięty"

        # Minimum SOL na koncie
        if sol_balance < self.min_position_sol + 0.01:  # +0.01 na fees
            return False, f"Za mało SOL: {sol_balance:.4f}"

        return True, "OK"

    def get_buy_amount(self, sol_balance: float) -> float:
        """Oblicz ile SOL zainwestować."""
        # Max position size, ale nie więcej niż dostępne
        amount = min(self.max_position_sol, sol_balance * 0.2)  # Max 20% portfela
        amount = max(amount, self.min_position_sol)
        amount = min(amount, sol_balance - 0.01)  # Zostaw na fees
        return round(amount, 4)

    def add_position(self, token_address: str, token_name: str, amount_sol: float, tokens_received: int):
        """Dodaj pozycję do trackingu."""
        self.positions[token_address] = {
            "name": token_name,
            "entry_sol": amount_sol,
            "tokens": tokens_received,
            "entry_time": time.time(),
            "highest_value_sol": amount_sol,
            "tp1_hit": False,
        }
        log.info(f"Pozycja dodana: {token_name} ({amount_sol} SOL)")

    def check_exit(self, token_address: str, current_value_sol: float) -> dict:
        """Sprawdź czy zamknąć pozycję (TP/SL/Trailing)."""
        pos = self.positions.get(token_address)
        if not pos:
            return {"action": "HOLD"}

        entry = pos["entry_sol"]
        pnl_pct = ((current_value_sol - entry) / entry) * 100 if entry > 0 else 0

        # Update highest value
        if current_value_sol > pos["highest_value_sol"]:
            pos["highest_value_sol"] = current_value_sol

        # STOP LOSS: -20%
        if pnl_pct <= -self.stop_loss_pct:
            return {"action": "SELL_ALL", "reason": f"Stop-loss: {pnl_pct:.1f}%", "pct": 100}

        # TRAILING STOP: spadek 5% od ATH
        if pos["highest_value_sol"] > entry * 2:  # Aktywuj trailing po 2x
            drop_from_high = ((pos["highest_value_sol"] - current_value_sol) / pos["highest_value_sol"]) * 100
            if drop_from_high >= self.trailing_stop_pct:
                return {"action": "SELL_ALL", "reason": f"Trailing stop: -{drop_from_high:.1f}% od ATH", "pct": 100}

        # TAKE PROFIT 1: 5x — sprzedaj 50%
        if pnl_pct >= (self.take_profit_1 - 1) * 100 and not pos["tp1_hit"]:
            pos["tp1_hit"] = True
            return {"action": "SELL_PARTIAL", "reason": f"TP1: +{pnl_pct:.0f}% (5x)", "pct": 50}

        # TAKE PROFIT 2: 10x — sprzedaj resztę
        if pnl_pct >= (self.take_profit_2 - 1) * 100:
            return {"action": "SELL_ALL", "reason": f"TP2: +{pnl_pct:.0f}% (10x)", "pct": 100}

        return {"action": "HOLD", "pnl_pct": pnl_pct}

    def remove_position(self, token_address: str, pnl_sol: float):
        """Usuń pozycję i zaktualizuj PnL."""
        if token_address in self.positions:
            del self.positions[token_address]
        self.daily_pnl_sol += pnl_sol
        log.info(f"Pozycja zamknięta. PnL: {pnl_sol:+.4f} SOL. Dzienny: {self.daily_pnl_sol:+.4f} SOL")

    def _reset_daily(self):
        """Reset dzienny."""
        today = date.today()
        if today != self.current_date:
            log.info(f"Nowy dzień. Wczorajszy PnL: {self.daily_pnl_sol:+.4f} SOL")
            self.daily_pnl_sol = 0.0
            self.current_date = today

    def get_status(self) -> dict:
        """Status risk managera."""
        return {
            "open_positions": len(self.positions),
            "max_positions": self.max_open_positions,
            "daily_pnl_sol": round(self.daily_pnl_sol, 4),
            "positions": {addr: {"name": p["name"], "entry_sol": p["entry_sol"]} for addr, p in self.positions.items()},
        }
