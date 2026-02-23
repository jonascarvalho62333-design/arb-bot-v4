# =============================================================================
# config.py — Configurações do Bot de Arbitragem (totalmente independente)
# =============================================================================
# ⚠️  OBRIGATÓRIO: preencha TELEGRAM_TOKEN e TELEGRAM_CHAT_ID antes de rodar.
# Nenhuma outra configuração é necessária para começar.
# =============================================================================

import os

# ─────────────────────────────────────────────────────────────────────────────
# 🔐 TELEGRAM — PREENCHA ESTAS DUAS LINHAS
# ─────────────────────────────────────────────────────────────────────────────

TELEGRAM_TOKEN   = "SEU_TOKEN_AQUI"    # Ex: "7123456789:AAFxxxxxxxx"
TELEGRAM_CHAT_ID = "SEU_CHAT_ID_AQUI"  # Ex: "123456789" ou "-1001234567890"

# ─────────────────────────────────────────────────────────────────────────────
# 📂 Planilha de ativos
# ─────────────────────────────────────────────────────────────────────────────

BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
CSV_PATH  = os.path.join(BASE_DIR, "pares_usdt_kcex.csv")  # planilha de ativos
CSV_SEP   = ";"                                             # separador do CSV

# ─────────────────────────────────────────────────────────────────────────────
# 📂 Diretórios e arquivos
# ─────────────────────────────────────────────────────────────────────────────

DATA_DIR    = os.path.join(BASE_DIR, "data")
LOGS_DIR    = os.path.join(BASE_DIR, "logs")
BACKUPS_DIR = os.path.join(BASE_DIR, "backups")
STATE_DB    = os.path.join(DATA_DIR, "state.db")

# ─────────────────────────────────────────────────────────────────────────────
# 🌐 Poloniex WebSocket
# ─────────────────────────────────────────────────────────────────────────────

POLO_WS_URL            = "wss://ws.poloniex.com/ws/public"
POLO_BOOK_DEPTH        = 20       # Níveis de bid/ask mantidos em memória
POLO_WS_RECONNECT_SEC  = 5        # Espera entre reconexões
POLO_WS_PING_INTERVAL  = 20       # Intervalo de ping para manter conexão viva
POLO_WS_PING_TIMEOUT   = 10       # Timeout do ping

# ─────────────────────────────────────────────────────────────────────────────
# 🔍 DexScreener
# ─────────────────────────────────────────────────────────────────────────────

DEX_SEARCH_URL = "https://api.dexscreener.com/latest/dex/search"
# Endpoint: GET /latest/dex/search?q={contract_address}
# Funciona para qualquer chain sem precisar especificar qual é.
# Usa APENAS a coluna B (CONTRATO) da planilha.

# Rate limit oficial: 300 req/min × 90% = 270 req/min = 4.5 req/s
DEX_RATE_LIMIT_PER_MIN = 300
DEX_SAFE_FACTOR        = 0.90
DEX_SAFE_RPS           = (DEX_RATE_LIMIT_PER_MIN * DEX_SAFE_FACTOR) / 60  # 4.5

# ─────────────────────────────────────────────────────────────────────────────
# 💧 Filtros de qualidade de pool DEX
# ─────────────────────────────────────────────────────────────────────────────

MIN_DEX_LIQUIDITY_USD  = 500.0    # Liquidez mínima em USD para pool ser válida
MIN_DEX_VOLUME_24H_USD = 50.0     # Volume mínimo 24h em USD

# ─────────────────────────────────────────────────────────────────────────────
# 💰 Tabelas de lucro mínimo exigido
# ─────────────────────────────────────────────────────────────────────────────
# Formato de cada entrada: (limite_superior_usdt, lucro_fixo_usdt, lucro_pct)
# Se lucro_pct > 0, usa percentual do valor da operação.
# Se lucro_fixo > 0, usa valor fixo.

# CASO 1 — Compra no DEX (KCEX), Venda na Poloniex
# Taxas da KCEX = 0 (desconsideradas conforme regras do projeto)
PROFIT_TABLE_CASO1 = [
    (10.0,   0.50,  0.0),     # < 10 USDT    → mínimo 0,50 USDT
    (20.0,   0.0,   5.0),     # 10 – 20 USDT → mínimo 5% do valor
    (30.0,   1.00,  0.0),     # 20 – 30 USDT → mínimo 1,00 USDT
    (40.0,   1.50,  0.0),     # 30 – 40 USDT → mínimo 1,50 USDT
    (100.0,  3.50,  0.0),     # 40 – 100 USDT → mínimo 3,50 USDT
    (float("inf"), 0.0, 3.5), # > 100 USDT   → mínimo 3,5% do valor
]

# CASO 2 — Compra na Poloniex, Venda no DEX
# Taxa de saque da Poloniex OBRIGATORIAMENTE descontada antes do cálculo
PROFIT_TABLE_CASO2 = [
    (30.0,   1.00,  0.0),     # 0,01 – 30 USDT  → mínimo 1,00 USDT
    (100.0,  2.00,  0.0),     # 30 – 100 USDT   → mínimo 2,00 USDT
    (float("inf"), 0.0, 3.5), # > 100 USDT      → mínimo 3,5% do valor
]

# ─────────────────────────────────────────────────────────────────────────────
# ⏱ Controle de notificações
# ─────────────────────────────────────────────────────────────────────────────

COOLDOWN_SECONDS    = 30 * 60   # 30 minutos entre notificações do mesmo ativo
MAX_OPERATION_USDT  = 10_000.0  # Tamanho máximo de operação analisado
MIN_OPERATION_USDT  = 0.01      # Tamanho mínimo de operação válido

# ─────────────────────────────────────────────────────────────────────────────
# 🔄 Ciclo de varredura
# ─────────────────────────────────────────────────────────────────────────────

# Intervalo mínimo entre ciclos completos (segundos)
# Com 321 ativos a 4.5 req/s = ~71s por ciclo
SCAN_CYCLE_SECONDS    = 90.0

# Ativos marcados como "sem DEX" são reanalisados após X horas
NO_DEX_RECHECK_HOURS  = 6

# ─────────────────────────────────────────────────────────────────────────────
# 🌐 HTTP
# ─────────────────────────────────────────────────────────────────────────────

HTTP_TIMEOUT_SEC    = 15
HTTP_MAX_RETRIES    = 3
HTTP_RETRY_DELAY    = 2.0   # Delay base para backoff exponencial
HTTP_HEADERS = {
    "Accept":     "application/json",
    "User-Agent": "ArbBot/2.0",
}

# ─────────────────────────────────────────────────────────────────────────────
# 🔘 Status de controle interno
# ─────────────────────────────────────────────────────────────────────────────

STATUS_BLOCKED_PERM = "bloqueado_permanente"
STATUS_FROZEN_TEMP  = "congelado_temporario"

# Prefixos de callback do Telegram
CB_FREEZE = "freeze:"
CB_BLOCK  = "block:"
