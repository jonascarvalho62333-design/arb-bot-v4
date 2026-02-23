# =============================================================================
# modules/arbitrage.py — Motor de cálculo de arbitragem
# =============================================================================
# CASO 1: Compra no DEX (executada manualmente via KCEX) → Vende na Poloniex
#   - Compra ao preço DEX
#   - Vende percorrendo os bids da Poloniex acima do preço DEX
#   - Taxas da KCEX = 0 (desconsideradas)
#
# CASO 2: Compra na Poloniex → Vende no DEX
#   - Compra percorrendo os asks da Poloniex abaixo do preço DEX
#   - Vende ao preço DEX
#   - Taxa de saque da Poloniex OBRIGATORIAMENTE descontada
# =============================================================================

from dataclasses import dataclass
from typing import Dict, List, Optional

import config
from modules.polo_ws import OrderBook
from modules.dex_client import DexData
from modules.logger import get_logger


@dataclass
class Opportunity:
    """Oportunidade de arbitragem detectada."""
    caso:              int
    # Identificação
    symbol_polo:       str
    base_coin:         str
    chain_display:     str   # Coluna C — apenas para exibição no Telegram
    contract:          str
    par_raw:           str
    # Preços
    dex_price:         float
    polo_price:        float   # best_bid (caso 1) ou best_ask (caso 2)
    # Financeiro
    operation_usdt:    float
    gross_profit:      float
    withdraw_fee_usdt: float
    net_profit:        float
    profit_pct:        float
    min_profit_usdt:   float
    # DEX
    liquidity_usd:     float
    volume_24h:        float
    dex_id:            str
    dex_url:           str
    # Indicadores
    spread_pct:        float


class ArbitrageEngine:
    """
    Detecta oportunidades de arbitragem nos dois casos definidos no projeto.
    As tabelas de lucro mínimo são lidas diretamente do config.py.
    """

    def __init__(self):
        self.logger = get_logger()

    def analyze(
        self,
        asset: Dict,
        book: OrderBook,
        dex: DexData,
    ) -> List[Opportunity]:
        """
        Analisa um ativo e retorna todas as oportunidades válidas.

        Args:
            asset: Dict da planilha {symbol_polo, contract, chain_display, base_coin, par_raw}
            book:  OrderBook atualizado da Poloniex (via WebSocket)
            dex:   DexData com preço e liquidez do DexScreener

        Returns:
            Lista de Opportunity (0, 1 ou 2 itens)
        """
        results = []

        if not dex.found or dex.price_usd <= 0:
            return results
        if not book or not book.is_valid():
            return results

        opp1 = self._caso1(asset, book, dex)
        if opp1:
            results.append(opp1)

        opp2 = self._caso2(asset, book, dex)
        if opp2:
            results.append(opp2)

        return results

    # ─────────────────────────────────────────────────────────────────────────
    # CASO 1 — Compra DEX → Vende Poloniex
    # ─────────────────────────────────────────────────────────────────────────

    def _caso1(
        self, asset: Dict, book: OrderBook, dex: DexData
    ) -> Optional[Opportunity]:
        """
        Percorre os bids da Poloniex acima do preço DEX.
        Oportunidade = comprar barato no DEX e vender nas ordens de compra da Poloniex.
        """
        dex_price = dex.price_usd
        bids = book.bids_sorted()

        if not bids or bids[0][0] <= dex_price:
            return None

        best_bid   = bids[0][0]
        spread_pct = (best_bid - dex_price) / dex_price * 100

        # Calcula volume aproveitável
        qty_tokens     = 0.0
        sell_usdt      = 0.0   # recebido na Poloniex
        cost_usdt      = 0.0   # gasto no DEX

        for bid_price, bid_qty in bids:
            if bid_price <= dex_price:
                break
            remaining = config.MAX_OPERATION_USDT - sell_usdt
            if remaining <= 0:
                break
            usdt_this_level = bid_price * bid_qty
            if usdt_this_level > remaining:
                qty = remaining / bid_price
                sell = remaining
            else:
                qty  = bid_qty
                sell = usdt_this_level
            cost = qty * dex_price
            qty_tokens += qty
            sell_usdt  += sell
            cost_usdt  += cost

        if qty_tokens == 0 or cost_usdt < config.MIN_OPERATION_USDT:
            return None

        gross    = sell_usdt - cost_usdt
        op_usdt  = cost_usdt
        min_prof = self._min_profit(op_usdt, config.PROFIT_TABLE_CASO1)

        if gross < min_prof:
            self.logger.debug(
                f"C1 {asset['base_coin']}: lucro={gross:.4f} < min={min_prof:.4f}"
            )
            return None

        return Opportunity(
            caso=1,
            symbol_polo=asset["symbol_polo"],
            base_coin=asset["base_coin"],
            chain_display=asset["chain_display"],
            contract=asset["contract"],
            par_raw=asset["par_raw"],
            dex_price=dex_price,
            polo_price=best_bid,
            operation_usdt=op_usdt,
            gross_profit=gross,
            withdraw_fee_usdt=0.0,
            net_profit=gross,
            profit_pct=(gross / op_usdt * 100) if op_usdt > 0 else 0,
            min_profit_usdt=min_prof,
            liquidity_usd=dex.liquidity_usd,
            volume_24h=dex.volume_24h,
            dex_id=dex.dex_id,
            dex_url=dex.dex_url,
            spread_pct=spread_pct,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # CASO 2 — Compra Poloniex → Vende DEX
    # ─────────────────────────────────────────────────────────────────────────

    def _caso2(
        self, asset: Dict, book: OrderBook, dex: DexData
    ) -> Optional[Opportunity]:
        """
        Percorre os asks da Poloniex abaixo do preço DEX.
        Oportunidade = comprar barato na Poloniex e vender ao preço DEX.
        Taxa de saque Poloniex OBRIGATORIAMENTE descontada.
        """
        dex_price = dex.price_usd
        asks = book.asks_sorted()

        if not asks or asks[0][0] >= dex_price:
            return None

        best_ask   = asks[0][0]
        spread_pct = (dex_price - best_ask) / best_ask * 100

        qty_tokens     = 0.0
        buy_usdt       = 0.0   # gasto na Poloniex
        revenue_usdt   = 0.0   # recebido no DEX

        for ask_price, ask_qty in asks:
            if ask_price >= dex_price:
                break
            remaining = config.MAX_OPERATION_USDT - buy_usdt
            if remaining <= 0:
                break
            usdt_this_level = ask_price * ask_qty
            if usdt_this_level > remaining:
                qty     = remaining / ask_price
                buy     = remaining
            else:
                qty     = ask_qty
                buy     = usdt_this_level
            revenue  = qty * dex_price
            qty_tokens   += qty
            buy_usdt     += buy
            revenue_usdt += revenue

        if qty_tokens == 0 or buy_usdt < config.MIN_OPERATION_USDT:
            return None

        # Taxa de saque: campo 'withdraw_fee' não existe neste bot
        # (planilha não tem esse dado — assume 0)
        withdraw_fee = 0.0

        gross   = revenue_usdt - buy_usdt
        net     = gross - withdraw_fee
        op_usdt = buy_usdt
        min_prof = self._min_profit(op_usdt, config.PROFIT_TABLE_CASO2)

        if net < min_prof:
            self.logger.debug(
                f"C2 {asset['base_coin']}: lucro_net={net:.4f} < min={min_prof:.4f}"
            )
            return None

        return Opportunity(
            caso=2,
            symbol_polo=asset["symbol_polo"],
            base_coin=asset["base_coin"],
            chain_display=asset["chain_display"],
            contract=asset["contract"],
            par_raw=asset["par_raw"],
            dex_price=dex_price,
            polo_price=best_ask,
            operation_usdt=op_usdt,
            gross_profit=gross,
            withdraw_fee_usdt=withdraw_fee,
            net_profit=net,
            profit_pct=(net / op_usdt * 100) if op_usdt > 0 else 0,
            min_profit_usdt=min_prof,
            liquidity_usd=dex.liquidity_usd,
            volume_24h=dex.volume_24h,
            dex_id=dex.dex_id,
            dex_url=dex.dex_url,
            spread_pct=spread_pct,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Tabela de lucro mínimo
    # ─────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _min_profit(operation_usdt: float, table: list) -> float:
        """
        Retorna o lucro mínimo exigido para o tamanho de operação informado.
        Percorre a tabela em ordem crescente de limite superior.
        """
        for upper, fixed, pct in table:
            if operation_usdt < upper:
                return operation_usdt * (pct / 100.0) if pct > 0 else fixed
        # Fallback para o último nível (não deve ocorrer se a tabela terminar em inf)
        return operation_usdt * 0.035
