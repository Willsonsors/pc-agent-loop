# -*- coding: utf-8 -*-
"""
Solana Memecoin Auto-Trader
Pump.fun Sniper + Jupiter Swaps + Phantom Wallet + Telegram
Zero pracy człowieka po uruchomieniu.
"""

import asyncio
import json
import logging
import time

from wallet import SolanaWallet
from scanner import PumpFunScanner
from trader import SolanaTrader
from risk_manager import RiskManager
from telegram_bot import TelegramBot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("/home/ubuntu/solana-memecoin-trader/bot.log", encoding="utf-8"),
    ],
)
log = logging.getLogger("main")

CONFIG_PATH = "/home/ubuntu/solana-memecoin-trader/config.json"


def load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


async def monitor_positions(tg: TelegramBot, trader: SolanaTrader, rm: RiskManager):
    """Monitoruj otwarte pozycje — TP/SL/Trailing."""
    while True:
        try:
            if not tg.trading_active:
                await asyncio.sleep(5)
                continue

            positions = dict(rm.positions)  # Copy
            for token_address, pos in positions.items():
                # Sprawdź aktualną wartość
                balance = trader.get_token_balance(token_address)
                if balance <= 0:
                    rm.remove_position(token_address, 0)
                    continue

                # Pobierz aktualną cenę przez Jupiter quote
                from trader import SOL_MINT, LAMPORTS_PER_SOL
                quote_resp = trader.client.get(
                    "https://quote-api.jup.ag/v6/quote",
                    params={
                        "inputMint": token_address,
                        "outputMint": SOL_MINT,
                        "amount": str(balance),
                        "slippageBps": "500",
                    }
                )
                if quote_resp.status_code != 200:
                    continue

                quote = quote_resp.json()
                current_value_sol = int(quote.get("outAmount", 0)) / LAMPORTS_PER_SOL

                # Sprawdź exit
                exit_decision = rm.check_exit(token_address, current_value_sol)

                if exit_decision["action"] == "SELL_ALL":
                    result = trader.sell_token(token_address, balance, pos["name"], 100)
                    if result["success"]:
                        pnl_sol = result["sol_received"] - pos["entry_sol"]
                        pnl_pct = (pnl_sol / pos["entry_sol"]) * 100
                        rm.remove_position(token_address, pnl_sol)
                        await tg.notify_sell(pos["name"], result["sol_received"], exit_decision["reason"], pnl_pct)

                elif exit_decision["action"] == "SELL_PARTIAL":
                    result = trader.sell_token(token_address, balance, pos["name"], 50)
                    if result["success"]:
                        pnl_pct = ((current_value_sol - pos["entry_sol"]) / pos["entry_sol"]) * 100
                        await tg.notify_sell(pos["name"], result["sol_received"], exit_decision["reason"], pnl_pct)

            await asyncio.sleep(15)  # Check co 15 sekund

        except Exception as e:
            log.error(f"Monitor error: {e}")
            await asyncio.sleep(10)


async def scan_and_trade(tg: TelegramBot, scanner: PumpFunScanner, trader: SolanaTrader, rm: RiskManager, wallet: SolanaWallet, config: dict):
    """Główna pętla — skanuj i kupuj."""
    scan_interval = config.get("scanner", {}).get("interval_seconds", 30)

    log.info("=== SOLANA MEMECOIN TRADER URUCHOMIONY ===")

    # Czekaj na /start
    if not tg.chat_id:
        log.info("Czekam na /start z Telegrama...")
        for _ in range(300):
            if tg.chat_id:
                break
            await asyncio.sleep(1)

    if tg.chat_id:
        bal = wallet.get_balance_sol()
        rm.set_capital(bal)
        await tg.send(
            f"🚀 <b>Solana Memecoin Trader uruchomiony!</b>\n\n"
            f"Portfel: <code>{wallet.get_address()[:8]}...</code>\n"
            f"Saldo: {bal:.4f} SOL\n"
            f"Skanowanie Pump.fun co {scan_interval}s...\n"
            f"TP: 5x (50%) / 10x (100%)\n"
            f"SL: -20% | Trailing: -5% od ATH"
        )

    tg.trading_active = True

    while True:
        try:
            if not tg.trading_active:
                await asyncio.sleep(5)
                continue

            log.info("--- Skanowanie nowych tokenów ---")
            tokens = scanner.scan_new_tokens()

            for token in tokens:
                # Sprawdź czy możemy kupić
                bal = wallet.get_balance_sol()
                can, reason = rm.can_buy(bal)
                if not can:
                    log.info(f"Nie można kupić: {reason}")
                    break

                # Filtruj token
                passed, filter_reason = scanner.filter_token(token)
                if not passed:
                    log.debug(f"Odrzucono {token['symbol']}: {filter_reason}")
                    continue

                # Powiadom o okazji
                await tg.notify_opportunity(token)
                tg.add_signal(f"OKAZJA: {token['name']} ({token['symbol']}) - Vol: {token['volume_sol']:.0f} SOL")

                # Kup!
                amount = rm.get_buy_amount(bal)
                log.info(f"KUPUJĘ: {token['name']} za {amount} SOL")

                result = trader.buy_token(token["address"], amount, token["name"])

                if result["success"]:
                    rm.add_position(
                        token["address"],
                        token["name"],
                        amount,
                        result["tokens_received"]
                    )
                    await tg.notify_buy(
                        token["name"],
                        token["symbol"],
                        amount,
                        result.get("tx_hash", "")
                    )
                else:
                    log.warning(f"Nie udało się kupić {token['name']}: {result.get('error')}")

                # Pauza między zakupami
                await asyncio.sleep(3)

            log.info(f"Czekam {scan_interval}s do następnego skanu...")
            await asyncio.sleep(scan_interval)

        except Exception as e:
            log.error(f"Scan loop error: {e}", exc_info=True)
            await asyncio.sleep(10)


async def main():
    config = load_config()

    log.info("Inicjalizacja...")
    wallet = SolanaWallet(config)
    scanner = PumpFunScanner(config)
    rm = RiskManager(config)
    trader = SolanaTrader(wallet, rm, config)
    tg = TelegramBot(config)
    tg.wallet = wallet
    tg.scanner = scanner
    tg.trader = trader
    tg.rm = rm

    # Telegram app
    app = tg.build_app()

    async with app:
        await app.start()
        await app.updater.start_polling(drop_pending_updates=True)
        log.info("Telegram bot uruchomiony. Wyślij /start.")

        # Uruchom obie pętle równolegle
        await asyncio.gather(
            scan_and_trade(tg, scanner, trader, rm, wallet, config),
            monitor_positions(tg, trader, rm),
        )


if __name__ == "__main__":
    print("""
╔═══════════════════════════════════════════════╗
║  🚀 SOLANA MEMECOIN AUTO-TRADER              ║
║  Pump.fun Sniper + Jupiter + Telegram        ║
║  Zero pracy człowieka                        ║
╚═══════════════════════════════════════════════╝
    """)
    asyncio.run(main())
