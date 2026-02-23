# =============================================================================
# modules/notifier.py — Construção e envio das notificações Telegram
# =============================================================================
# Cada notificação inclui obrigatoriamente:
#   - Dados completos da oportunidade (par, lucro, rede, preço DEX, liquidez)
#   - Botão 1: "📋 Copiar Contrato"    — CopyTextButton nativo
#   - Botão 2: "❄️ Congelar (temp.)"  — callback: freeze temporário
#   - Botão 3: "🚫 Bloquear (perm.)"  — callback: bloqueio permanente
# =============================================================================

import html
from datetime import datetime, timezone
from typing import Optional

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode

import config
from modules.arbitrage import Opportunity
from modules.logger import get_logger


class Notifier:
    """Formata e envia as mensagens de arbitragem para o Telegram."""

    def __init__(self, bot: Bot):
        self.bot    = bot
        self.logger = get_logger()

    async def send_opportunity(self, opp: Opportunity) -> Optional[int]:
        """
        Envia uma notificação de oportunidade.
        Retorna o message_id da mensagem enviada, ou None em erro.
        """
        text     = self._build_text(opp)
        keyboard = self._build_keyboard(opp)

        try:
            msg = await self.bot.send_message(
                chat_id              = config.TELEGRAM_CHAT_ID,
                text                 = text,
                parse_mode           = ParseMode.HTML,
                reply_markup         = keyboard,
                disable_web_page_preview = True,
            )
            self.logger.info(
                f"📱 [{opp.symbol_polo}] CASO {opp.caso} | "
                f"lucro={opp.net_profit:.4f} USDT | "
                f"msg_id={msg.message_id}"
            )
            return msg.message_id
        except Exception as e:
            self.logger.error(f"❌ Erro ao enviar notificação: {e}")
            return None

    async def send_text(self, text: str) -> None:
        """Envia uma mensagem simples de texto."""
        try:
            await self.bot.send_message(
                chat_id              = config.TELEGRAM_CHAT_ID,
                text                 = text,
                parse_mode           = ParseMode.HTML,
                disable_web_page_preview = True,
            )
        except Exception as e:
            self.logger.error(f"Erro ao enviar texto: {e}")

    # ─────────────────────────────────────────────────────────────────────────
    # Formatação da mensagem
    # ─────────────────────────────────────────────────────────────────────────

    def _build_text(self, opp: Opportunity) -> str:
        now = datetime.now(tz=timezone.utc).strftime("%d/%m/%Y %H:%M:%S UTC")

        # Emoji e rótulo do caso
        if opp.caso == 1:
            emoji_caso  = "🟢"
            desc_caso   = "Compra DEX (KCEX) → Venda Poloniex"
            polo_label  = "Melhor Bid Poloniex"
            fee_line    = ""
        else:
            emoji_caso  = "🔵"
            desc_caso   = "Compra Poloniex → Venda DEX (KCEX)"
            polo_label  = "Melhor Ask Poloniex"
            fee_line    = (
                f"\n├ 💸 <b>Taxa de saque:</b> -{opp.withdraw_fee_usdt:.6f} USDT"
                if opp.withdraw_fee_usdt > 0 else ""
            )

        # DEX source
        dex_src = opp.dex_id.upper() if opp.dex_id else "DEX"

        # Formatações numéricas
        liq_fmt = _fmt_usdt(opp.liquidity_usd)
        vol_fmt = _fmt_usdt(opp.volume_24h)

        # Link do DexScreener (se disponível)
        dex_link = ""
        if opp.dex_url:
            dex_link = f'\n└ 🔗 <a href="{opp.dex_url}">Ver pool no DexScreener</a>'

        text = (
            f"{emoji_caso} <b>ARBITRAGEM — CASO {opp.caso}</b>\n"
            f"<i>{desc_caso}</i>\n"
            f"\n"
            f"🪙 <b>Token:</b> {html.escape(opp.base_coin)}\n"
            f"📑 <b>Par Poloniex:</b> <code>{html.escape(opp.symbol_polo)}</code>\n"
            f"🌐 <b>Rede:</b> {html.escape(opp.chain_display)}\n"
            f"\n"
            f"<b>━━━━━━━ PREÇOS ━━━━━━━</b>\n"
            f"├ 🔍 <b>Preço {html.escape(dex_src)}:</b> ${opp.dex_price:.8g} USDT\n"
            f"└ 📊 <b>{polo_label}:</b> ${opp.polo_price:.8g} USDT\n"
            f"\n"
            f"<b>━━━━━━━ FINANCEIRO ━━━━━━━</b>\n"
            f"├ 📈 <b>Spread:</b> {opp.spread_pct:.2f}%\n"
            f"├ 💼 <b>Tamanho da operação:</b> {opp.operation_usdt:.4f} USDT\n"
            f"├ 💰 <b>Lucro bruto:</b> +{opp.gross_profit:.6f} USDT"
            f"{fee_line}\n"
            f"└ ✅ <b>Lucro LÍQUIDO: +{opp.net_profit:.6f} USDT "
            f"({opp.profit_pct:.2f}%)</b>\n"
            f"\n"
            f"<b>━━━━━━━ LIQUIDEZ DEX ━━━━━━━</b>\n"
            f"├ 💧 <b>Liquidez:</b> {liq_fmt}\n"
            f"├ 📊 <b>Volume 24h:</b> {vol_fmt}\n"
            f"├ 🏦 <b>DEX:</b> {html.escape(dex_src)}"
            f"{dex_link}\n"
            f"\n"
            f"<b>━━━━━━━ CONTRATO ━━━━━━━</b>\n"
            f"<code>{html.escape(opp.contract)}</code>\n"
            f"\n"
            f"🕐 <i>{now}</i>"
        )
        return text

    # ─────────────────────────────────────────────────────────────────────────
    # Teclado inline
    # ─────────────────────────────────────────────────────────────────────────

    def _build_keyboard(self, opp: Opportunity) -> InlineKeyboardMarkup:
        """
        3 botões obrigatórios:
          [📋 Copiar Contrato]                 ← linha 1 (CopyTextButton nativo)
          [❄️ Congelar (temp.)] [🚫 Bloquear]  ← linha 2
        """
        # Codifica os dados necessários para os callbacks
        # Formato freeze: "freeze:SYMBOL::CONTRACT_LOWER"
        # Formato block:  "block:SYMBOL::CONTRACT_LOWER::BASE::CHAIN"
        contract_lower = opp.contract.lower()
        freeze_cb = f"{config.CB_FREEZE}{opp.symbol_polo}::{contract_lower}"
        block_cb  = (
            f"{config.CB_BLOCK}{opp.symbol_polo}::{contract_lower}"
            f"::{opp.base_coin}::{opp.chain_display}"
        )

        # Botão de copiar (tenta CopyTextButton nativo; fallback para callback)
        try:
            from telegram import CopyTextButton
            btn_copy = InlineKeyboardButton(
                text      = "📋 Copiar Contrato",
                copy_text = CopyTextButton(text=opp.contract),
            )
        except (ImportError, TypeError):
            # Fallback: envia contrato como resposta ao callback
            btn_copy = InlineKeyboardButton(
                text          = "📋 Copiar Contrato",
                callback_data = f"copy::{contract_lower}",
            )

        btn_freeze = InlineKeyboardButton(
            text          = "❄️ Congelar (temp.)",
            callback_data = freeze_cb[:64],   # Telegram limita a 64 bytes
        )
        btn_block = InlineKeyboardButton(
            text          = "🚫 Bloquear (perm.)",
            callback_data = block_cb[:64],
        )

        return InlineKeyboardMarkup([
            [btn_copy],
            [btn_freeze, btn_block],
        ])


# ─────────────────────────────────────────────────────────────────────────────
# Utilitários de formatação
# ─────────────────────────────────────────────────────────────────────────────

def _fmt_usdt(val: float) -> str:
    if val is None:
        return "N/A"
    if val >= 1_000_000:
        return f"${val/1_000_000:.2f}M"
    if val >= 1_000:
        return f"${val/1_000:.1f}K"
    return f"${val:.2f}"
