# =============================================================================
# modules/polo_ws.py — Order Book em tempo real via WebSocket da Poloniex
# =============================================================================
# CORREÇÃO v3: websockets >= 11 usa 'ClientConnection' que não possui .closed
# Todas as verificações de estado usam try/except — compatível com v10/11/12+
# =============================================================================

import asyncio
import json
import time
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

import websockets
import config
from modules.logger import get_logger


class OrderBook:
    __slots__ = ["bids", "asks", "last_update_id", "ts"]

    def __init__(self):
        self.bids: Dict[float, float] = {}
        self.asks: Dict[float, float] = {}
        self.last_update_id: int = 0
        self.ts: float = 0.0

    def apply_snapshot(self, data: dict) -> None:
        self.bids = {}
        self.asks = {}
        for e in data.get("bids", []):
            p, q = float(e[0]), float(e[1])
            if q > 0:
                self.bids[p] = q
        for e in data.get("asks", []):
            p, q = float(e[0]), float(e[1])
            if q > 0:
                self.asks[p] = q
        self.last_update_id = data.get("id", 0)
        self.ts = time.monotonic()

    def apply_update(self, data: dict) -> None:
        for e in data.get("bids", []):
            p, q = float(e[0]), float(e[1])
            self.bids.pop(p, None) if q == 0 else self.bids.update({p: q})
        for e in data.get("asks", []):
            p, q = float(e[0]), float(e[1])
            self.asks.pop(p, None) if q == 0 else self.asks.update({p: q})
        self.last_update_id = data.get("id", self.last_update_id)
        self.ts = time.monotonic()

    @property
    def best_bid(self) -> Optional[float]:
        return max(self.bids) if self.bids else None

    @property
    def best_ask(self) -> Optional[float]:
        return min(self.asks) if self.asks else None

    def bids_sorted(self) -> List[Tuple[float, float]]:
        return sorted(self.bids.items(), reverse=True)

    def asks_sorted(self) -> List[Tuple[float, float]]:
        return sorted(self.asks.items())

    def is_valid(self) -> bool:
        return bool(self.bids) and bool(self.asks)


class PoloWebSocket:
    """
    WebSocket Poloniex — compatível com websockets v10, v11, v12+.
    Nenhuma verificação de .closed — tudo via try/except.
    """

    def __init__(self):
        self.logger = get_logger()
        self._books: Dict[str, OrderBook] = defaultdict(OrderBook)
        self._symbols: set = set()
        self._running = False
        self._ws = None
        self._lock = asyncio.Lock()
        self._connected = asyncio.Event()

    async def start(self, symbols: List[str]) -> None:
        self._symbols = set(s.upper() for s in symbols)
        self._running = True
        self.logger.info(f"🔌 PoloWS: iniciando para {len(self._symbols)} símbolos...")
        await self._run_loop()

    async def stop(self) -> None:
        self._running = False
        ws = self._ws
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                pass
        self.logger.info("PoloWS: encerrado")

    async def add_symbols(self, new_symbols: List[str]) -> None:
        to_add = {s.upper() for s in new_symbols} - self._symbols
        if not to_add:
            return
        self._symbols.update(to_add)
        if self._ws is not None:
            await self._subscribe(list(to_add))

    # ── Loop de reconexão ─────────────────────────────────────────────────

    async def _run_loop(self) -> None:
        while self._running:
            self._connected.clear()
            self._ws = None
            try:
                await self._connect_and_listen()
            except websockets.ConnectionClosed as e:
                if not self._running:
                    break
                self.logger.warning(
                    f"⚡ WS desconectado: {e}. "
                    f"Reconectando em {config.POLO_WS_RECONNECT_SEC}s..."
                )
            except Exception as e:
                if not self._running:
                    break
                self.logger.error(
                    f"❌ WS erro ({type(e).__name__}): {e}. "
                    f"Reconectando em {config.POLO_WS_RECONNECT_SEC}s..."
                )
            finally:
                self._ws = None

            if self._running:
                await asyncio.sleep(config.POLO_WS_RECONNECT_SEC)

    async def _connect_and_listen(self) -> None:
        self.logger.info(f"Conectando: {config.POLO_WS_URL}")

        async with websockets.connect(
            config.POLO_WS_URL,
            ping_interval=config.POLO_WS_PING_INTERVAL,
            ping_timeout=config.POLO_WS_PING_TIMEOUT,
            open_timeout=20,
        ) as ws:
            self._ws = ws
            self.logger.info("✅ WebSocket Poloniex conectado")

            # Subscreve todos os símbolos
            await self._subscribe(list(self._symbols))

            # Sinaliza que está conectado
            self._connected.set()

            # Escuta mensagens até a conexão ser encerrada
            async for raw in ws:
                if not self._running:
                    break
                try:
                    await self._handle_message(raw)
                except Exception as e:
                    self.logger.debug(f"handle_message error: {e}")

    # ── Subscrição ────────────────────────────────────────────────────────

    async def _subscribe(self, symbols: List[str]) -> None:
        ws = self._ws
        if ws is None:
            return

        BATCH = 100
        for i in range(0, len(symbols), BATCH):
            batch = symbols[i:i+BATCH]
            msg = json.dumps({
                "event":   "subscribe",
                "channel": ["book"],
                "symbols": batch,
                "depth":   config.POLO_BOOK_DEPTH,
            })
            try:
                await ws.send(msg)
            except Exception as e:
                self.logger.debug(f"subscribe send error (ignorado): {e}")
                return
            await asyncio.sleep(0.05)

    # ── Processamento de mensagens ─────────────────────────────────────────

    async def _handle_message(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return

        channel = msg.get("channel")
        event   = msg.get("event")

        if event == "subscribe":
            n = len(msg.get("symbols", []))
            if n > 0:
                self.logger.debug(f"WS subscrição confirmada: {n} símbolos")
            return

        if event == "error":
            self.logger.warning(f"WS erro do servidor: {msg}")
            return

        if channel == "book":
            await self._process_book_msg(msg)

    async def _process_book_msg(self, msg: dict) -> None:
        data_list = msg.get("data", [])
        symbols   = msg.get("symbols", [])

        for sym, data in zip(symbols, data_list):
            sym    = sym.upper()
            action = data.get("action", "")
            async with self._lock:
                book = self._books[sym]
                if action == "snapshot":
                    book.apply_snapshot(data)
                elif action == "update":
                    book.apply_update(data)

    # ── Consultas públicas ─────────────────────────────────────────────────

    async def get_book(self, symbol: str) -> Optional[OrderBook]:
        sym = symbol.upper()
        async with self._lock:
            book = self._books.get(sym)
        if book and book.is_valid():
            return book
        return None

    def get_active_symbols(self) -> List[str]:
        return [s for s, b in self._books.items() if b.is_valid()]

    async def wait_connected(self, timeout: float = 30.0) -> bool:
        try:
            await asyncio.wait_for(self._connected.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False
