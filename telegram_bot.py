# -*- coding: utf-8 -*-
"""Bot Telegram — powiadomienia i kontrola Solana memecoin tradera."""

import asyncio
import json
import logging
from datetime import datetime
from telegram import Update, Bot
from telegram.ext import Application, CommandHandler, ContextTypes

log = logging.getLogger("telegram_bot")


class TelegramBot:
    def __init__(self, config: dict):
        self.token = config["telegram"]["bot_token"]
        self.chat_id = config["telegram"].get("chat_id")
        self.bot = Bot(token=self.token)
        self.trading_active = False
        self.signals_log = []
        self.app = None

        # References (set after init)
        self.wallet = None
        self.scanner = None
        self.trader = None
        self.rm = None

    async def send(self, text: str):
        """Wyślij wiadomość."""
        if not self.chat_id:
            return
        try:
            await self.bot.send_message(chat_id=self.chat_id, text=text, parse_mode="HTML")
        except Exception as e:
            log.error(f"Telegram send error: {e}")

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Komenda /start."""
        self.chat_id = update.effective_chat.id
        self.trading_active = True
        # Save chat_id
        self._save_chat_id()
        await update.message.reply_text(
            "🚀 <b>Solana Memecoin Trader</b> aktywny!\n\n"
            "Bot skanuje Pump.fun i automatycznie handluje.\n\n"
            "Komendy:\n"
            "/status — stan bota i pozycje\n"
            "/signals — ostatnie sygnały\n"
            "/balance — saldo portfela\n"
            "/stop — zatrzymaj trading\n"
            "/start — wznów trading",
            parse_mode="HTML"
        )

    async def cmd_stop(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Komenda /stop."""
        self.trading_active = False
        await update.message.reply_text("⛔ Trading zatrzymany.")

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Komenda /status."""
        status = self.rm.get_status() if self.rm else {}
        bal = self.wallet.get_balance_sol() if self.wallet else 0

        pos_text = ""
        positions = status.get("positions", {})
        if positions:
            for addr, p in positions.items():
                pos_text += f"• {p['name']}: {p['entry_sol']} SOL\n"
        else:
            pos_text = "Brak otwartych pozycji"

        msg = (
            f"📊 <b>Status</b>\n\n"
            f"Trading: {'✅ Aktywny' if self.trading_active else '⛔ Stop'}\n"
            f"Saldo: {bal:.4f} SOL\n"
            f"Pozycje: {status.get('open_positions', 0)}/{status.get('max_positions', 5)}\n"
            f"Dzienny PnL: {status.get('daily_pnl_sol', 0):+.4f} SOL\n\n"
            f"<b>Pozycje:</b>\n{pos_text}"
        )
        await update.message.reply_text(msg, parse_mode="HTML")

    async def cmd_balance(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Komenda /balance."""
        bal = self.wallet.get_balance_sol() if self.wallet else 0
        addr = self.wallet.get_address() if self.wallet else "?"
        await update.message.reply_text(
            f"💰 <b>Portfel Solana</b>\n\n"
            f"Adres: <code>{addr[:8]}...{addr[-6:]}</code>\n"
            f"Saldo: {bal:.4f} SOL (~${bal * 150:.2f})",
            parse_mode="HTML"
        )

    async def cmd_signals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Komenda /signals."""
        if not self.signals_log:
            await update.message.reply_text("Brak sygnałów. Bot skanuje...")
            return
        msg = "🧠 <b>Ostatnie sygnały:</b>\n\n"
        for sig in self.signals_log[-5:]:
            msg += f"• {sig}\n"
        await update.message.reply_text(msg, parse_mode="HTML")

    def add_signal(self, text: str):
        """Dodaj sygnał do logu."""
        ts = datetime.now().strftime("%H:%M")
        self.signals_log.append(f"[{ts}] {text}")
        if len(self.signals_log) > 50:
            self.signals_log = self.signals_log[-50:]

    async def notify_buy(self, token_name: str, symbol: str, amount_sol: float, tx_hash: str):
        """Powiadom o kupnie."""
        msg = (
            f"🟢 <b>KUPIONO</b>\n\n"
            f"Token: {token_name} ({symbol})\n"
            f"Kwota: {amount_sol} SOL\n"
            f"TX: <a href='https://solscan.io/tx/{tx_hash}'>{tx_hash[:12]}...</a>"
        )
        await self.send(msg)
        self.add_signal(f"BUY {symbol} za {amount_sol} SOL")

    async def notify_sell(self, token_name: str, sol_received: float, reason: str, pnl_pct: float):
        """Powiadom o sprzedaży."""
        emoji = "✅" if pnl_pct >= 0 else "❌"
        msg = (
            f"{emoji} <b>SPRZEDANO</b>\n\n"
            f"Token: {token_name}\n"
            f"Otrzymano: {sol_received:.4f} SOL\n"
            f"PnL: {pnl_pct:+.1f}%\n"
            f"Powód: {reason}"
        )
        await self.send(msg)
        self.add_signal(f"SELL {token_name} | {pnl_pct:+.1f}% | {reason}")

    async def notify_opportunity(self, token: dict):
        """Powiadom o nowej okazji."""
        msg = (
            f"🔍 <b>Nowa okazja</b>\n\n"
            f"Token: {token['name']} ({token['symbol']})\n"
            f"Wolumen: {token['volume_sol']:.1f} SOL\n"
            f"Likwidność: ${token['liquidity_usd']:.0f}\n"
            f"Źródło: {token['source']}\n"
            f"<a href='{token['url']}'>Link</a>"
        )
        await self.send(msg)

    def _save_chat_id(self):
        """Zapisz chat_id do config."""
        try:
            with open("/home/ubuntu/solana-memecoin-trader/config.json", "r") as f:
                cfg = json.load(f)
            cfg["telegram"]["chat_id"] = self.chat_id
            with open("/home/ubuntu/solana-memecoin-trader/config.json", "w") as f:
                json.dump(cfg, f, indent=4)
        except:
            pass

    def build_app(self) -> Application:
        """Zbuduj aplikację Telegram."""
        self.app = Application.builder().token(self.token).build()
        self.app.add_handler(CommandHandler("start", self.cmd_start))
        self.app.add_handler(CommandHandler("stop", self.cmd_stop))
        self.app.add_handler(CommandHandler("status", self.cmd_status))
        self.app.add_handler(CommandHandler("balance", self.cmd_balance))
        self.app.add_handler(CommandHandler("signals", self.cmd_signals))
        return self.app
