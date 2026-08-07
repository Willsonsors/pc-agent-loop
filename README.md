# 🚀 Solana Memecoin Auto-Trader

**Automatyczny sniper memecoinów na Solana — Pump.fun + Jupiter + Phantom + Telegram**

---

## Co robi ten system?

1. **Skanuje Pump.fun** co 30 sekund — szuka nowych tokenów
2. **Filtruje** — wolumen > 20 SOL, holderzy > 100, RugCheck score > 50
3. **Kupuje automatycznie** przez Jupiter Aggregator (0.1-0.5 SOL na token)
4. **Monitoruje pozycje** — trailing stop, TP, SL
5. **Sprzedaje automatycznie** — TP1: 5x (50%), TP2: 10x (reszta), SL: -20%
6. **Powiadamia na Telegram** — każdy trade, okazja, status

---

## Szybki start

### 1. Klonuj i konfiguruj

```bash
git clone https://github.com/Willsonsors/pc-agent-loop.git -b solana-memecoin-trader
cd pc-agent-loop
```

Edytuj `config.json`:
- `wallet.private_key` — Twój klucz prywatny Phantom (base58)
- `telegram.bot_token` — token bota Telegram
- `rpc_url` — opcjonalnie zmień na płatny RPC (Helius/QuickNode) dla szybszych transakcji

### 2. Uruchom (Docker)

```bash
docker-compose up -d
```

### 3. Uruchom (bez Dockera)

```bash
pip install -r requirements.txt
python main.py
```

### 4. Telegram

Wyślij `/start` do swojego bota. Bot zacznie skanować i handlować.

---

## Komendy Telegram

| Komenda | Opis |
|---------|------|
| `/start` | Uruchom trading |
| `/stop` | Zatrzymaj |
| `/status` | Pozycje, PnL, stan |
| `/balance` | Saldo SOL |
| `/signals` | Ostatnie sygnały |

---

## Strategia

- **Sniping**: Kupuj nowe tokeny w pierwszych minutach jeśli spełniają kryteria
- **Take-Profit 1**: 5x (500%) → sprzedaj 50% pozycji
- **Take-Profit 2**: 10x (1000%) → sprzedaj resztę
- **Stop-Loss**: -20% → natychmiastowa sprzedaż
- **Trailing Stop**: -5% od ATH (aktywny po 2x)
- **Dywersyfikacja**: Max 5 pozycji, max 0.5 SOL na token

---

## Bezpieczeństwo

- Używaj ODDZIELNEGO portfela (nie głównego!)
- Nie trzymaj dużych kwot na portfelu bota
- Klucz prywatny nigdy nie opuszcza serwera
- RugCheck sprawdza każdy token przed zakupem

---

## Deploy w chmurze (24/7)

Opcje:
- **Railway.app** — `railway up` (darmowy tier)
- **Render.com** — Docker deploy
- **VPS** (Hetzner/DigitalOcean) — `docker-compose up -d`

Dla najlepszej wydajności użyj płatnego RPC:
- Helius: helius.dev (darmowy plan = 10 RPS)
- QuickNode: quicknode.com

---

## ⚠️ Ostrzeżenie

Handel memecoinami to EKSTREMALNIE wysokie ryzyko. 90%+ tokenów na Pump.fun to scamy. Ten bot to narzędzie — nie gwarancja zysków. Zacznij od małych kwot (0.5-1 SOL).
