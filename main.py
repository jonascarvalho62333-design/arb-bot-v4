#!/usr/bin/env python3
# =============================================================================
# main.py — Bot de Arbitragem Poloniex × DEX
# =============================================================================
# EXECUTE ESTE ARQUIVO:
#   python main.py
#
# PRÉ-REQUISITOS:
#   1. Preencha TELEGRAM_TOKEN e TELEGRAM_CHAT_ID em config.py
#   2. Mantenha pares_usdt_kcex.csv na mesma pasta
#   3. Execute: pip install -r requirements.txt
#
# FONTE DE DADOS ÚNICA:
#   A planilha pares_usdt_kcex.csv é a única fonte de configuração.
#   - Coluna A (PAR_USDT)  → Poloniex WebSocket
#   - Coluna B (CONTRATO)  → DexScreener API
#   - Coluna C (CHAIN)     → Exibição no Telegram (não usada nas APIs)
#
# ARQUITETURA ASSÍNCRONA (3 tasks paralelas):
#   Task 1: PoloWebSocket  — mantém order books em tempo real
#   Task 2: Monitor        — ciclos de análise (DEX + Polo simultâneos)
#   Task 3: TelegramBot    — polling para callbacks dos botões
# =============================================================================

import asyncio
import os
import signal
import sys
from datetime import datetime

# Garante que o diretório raiz esteja no path de importação
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


# ─────────────────────────────────────────────────────────────────────────────
# Validação de configuração (antes de qualquer importação pesada)
# ─────────────────────────────────────────────────────────────────────────────

def validate_config() -> None:
    """Para o bot imediatamente com mensagem clara se a config estiver incompleta."""
    import config as c

    errors = []

    if not c.TELEGRAM_TOKEN or "SEU_TOKEN" in c.TELEGRAM_TOKEN:
        errors.append(
            "TELEGRAM_TOKEN não configurado.\n"
            "  → Crie um bot via @BotFather e cole o token em config.py"
        )
    if not c.TELEGRAM_CHAT_ID or "SEU_CHAT" in c.TELEGRAM_CHAT_ID:
        errors.append(
            "TELEGRAM_CHAT_ID não configurado.\n"
            "  → Envie /start ao @userinfobot no Telegram para descobrir seu ID"
        )
    if not os.path.exists(c.CSV_PATH):
        errors.append(
            f"Planilha não encontrada: {c.CSV_PATH}\n"
            "  → Coloque pares_usdt_kcex.csv na mesma pasta do bot"
        )

    if errors:
        print()
        print("=" * 60)
        print("  ❌ CONFIGURAÇÃO INCOMPLETA — Bot não pode iniciar")
        print("=" * 60)
        for i, err in enumerate(errors, 1):
            print(f"\n  {i}. {err}")
        print()
        print("  Edite config.py e tente novamente.")
        print("=" * 60)
        sys.exit(1)


def print_banner() -> None:
    print()
    print("╔" + "═" * 58 + "╗")
    print("║   BOT DE ARBITRAGEM  Poloniex × DEX                      ║")
    print("║   Fonte de dados: pares_usdt_kcex.csv                     ║")
    print("╚" + "═" * 58 + "╝")
    print(f"   {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    print()


# ─────────────────────────────────────────────────────────────────────────────
# Aplicação principal assíncrona
# ─────────────────────────────────────────────────────────────────────────────

async def run() -> None:
    import config as c
    from modules.logger       import setup_logger, get_logger
    from modules.csv_loader   import load_assets, get_all_polo_symbols
    from modules.rate_limiter import RateLimiter
    from modules.dex_client   import DexClient
    from modules.polo_ws      import PoloWebSocket
    from modules.state_db     import StateDB
    from modules.state_manager import StateManager
    from modules.telegram_bot import TelegramBot
    from modules.notifier     import Notifier
    from modules.monitor      import Monitor

    run_ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    logger = setup_logger(run_ts)
    logger.info(f"=== Bot iniciando [{run_ts}] ===")

    # Cria diretórios necessários
    for d in [c.DATA_DIR, c.LOGS_DIR, c.BACKUPS_DIR]:
        os.makedirs(d, exist_ok=True)

    # ── Pré-carrega a planilha para obter os símbolos do WebSocket ────────
    logger.info("📋 Carregando planilha...")
    assets  = load_assets()
    symbols = get_all_polo_symbols(assets)
    logger.info(f"   {len(assets)} ativos | {len(symbols)} símbolos únicos para o WebSocket")

    # ── Inicializa componentes ────────────────────────────────────────────
    logger.info("🔧 Inicializando componentes...")
    rate_limiter = RateLimiter()
    dex_client   = DexClient(rate_limiter)
    polo_ws      = PoloWebSocket()
    state_db     = StateDB()
    state_mgr    = StateManager(state_db)
    tg_bot       = TelegramBot()

    # ── Inicia sessão HTTP do DexClient ───────────────────────────────────
    await dex_client.start()

    # ── Inicia bot Telegram e obtém objeto Bot ────────────────────────────
    logger.info("🤖 Conectando ao Telegram...")
    bot      = await tg_bot.start()
    notifier = Notifier(bot)

    # ── Cria monitor e injeta dependências ────────────────────────────────
    monitor = Monitor(
        dex      = dex_client,
        polo_ws  = polo_ws,
        sm       = state_mgr,
        db       = state_db,
        notifier = notifier,
    )
    tg_bot.inject(state_mgr, monitor)

    # ── TASKS PARALELAS ───────────────────────────────────────────────────
    # Task 1: WebSocket Poloniex (roda em loop com reconexão automática)
    # Task 2: Monitor (ciclos de análise DEX + Polo)
    # Task 3: Telegram polling (callbacks dos botões)
    logger.info("🚀 Iniciando tasks paralelas...")

    ws_task      = asyncio.create_task(polo_ws.start(symbols), name="polo_ws")
    monitor_task = asyncio.create_task(monitor.start(),        name="monitor")
    tg_task      = asyncio.create_task(tg_bot.run_polling(),   name="telegram")

    logger.info("✅ Bot totalmente operacional. CTRL+C para encerrar.")

    # ── Aguarda encerramento ──────────────────────────────────────────────
    stop_event = asyncio.Event()

    def _on_signal():
        logger.info("🛑 Sinal de encerramento recebido.")
        stop_event.set()

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _on_signal)
        except (NotImplementedError, RuntimeError):
            pass  # Windows não suporta add_signal_handler

    try:
        # Aguarda a primeira task que termine (por erro ou encerramento)
        done, pending = await asyncio.wait(
            [ws_task, monitor_task, tg_task],
            return_when=asyncio.FIRST_EXCEPTION,
        )
        for task in done:
            exc = task.exception()
            if exc:
                logger.error(
                    f"Task '{task.get_name()}' terminou com erro: {exc}",
                    exc_info=exc,
                )
    except asyncio.CancelledError:
        logger.info("Tasks canceladas.")
    finally:
        logger.info("🔄 Encerrando componentes...")

        for task in [monitor_task, ws_task, tg_task]:
            task.cancel()

        await asyncio.gather(
            monitor.stop(),
            polo_ws.stop(),
            tg_bot.stop(),
            dex_client.stop(),
            return_exceptions=True,
        )
        logger.info(f"=== Bot encerrado [{run_ts}] ===")


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    validate_config()
    print_banner()

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\n\n⚠️  Encerrado pelo usuário (CTRL+C).")
    except Exception as e:
        print()
        print("=" * 60)
        print("  ❌ ERRO FATAL")
        print("=" * 60)
        print(f"  {type(e).__name__}: {e}")
        print()
        print("  Veja o arquivo de log na pasta logs/ para detalhes.")
        print("=" * 60)
        sys.exit(1)


if __name__ == "__main__":
    main()
