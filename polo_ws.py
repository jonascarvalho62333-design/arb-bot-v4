# =============================================================================
# modules/state_manager.py — Gerenciamento de estado de notificações
# =============================================================================
# Três camadas de controle:
#   1. BLOQUEIO PERMANENTE (SQLite) — persiste após restart
#   2. FREEZE TEMPORÁRIO (memória)  — limpo ao reiniciar
#   3. COOLDOWN 30 MIN (memória)    — limpo ao reiniciar
# =============================================================================

import time
from typing import Dict, Set

import config
from modules.state_db import StateDB
from modules.logger import get_logger


class StateManager:
    """Controla quando um ativo pode ou não ser notificado."""

    def __init__(self, db: StateDB):
        self.db     = db
        self.logger = get_logger()

        # Cache em memória dos bloqueios permanentes
        self._blocked: Set[str] = db.get_all_blocked_keys()

        # Freeze temporário: {asset_key}
        self._frozen: Set[str] = set()

        # Cooldown: {asset_key: monotonic_timestamp_da_ultima_notificacao}
        self._cooldown: Dict[str, float] = {}

        self.logger.info(
            f"StateManager: {len(self._blocked)} bloqueios permanentes carregados"
        )

    def asset_key(self, asset: Dict) -> str:
        return self.db.make_key(asset)

    # ─────────────────────────────────────────────────────────────────────────
    # Verificação de elegibilidade
    # ─────────────────────────────────────────────────────────────────────────

    def can_notify(self, asset: Dict) -> bool:
        """True se o ativo pode ser notificado agora."""
        key = self.asset_key(asset)
        if key in self._blocked:
            return False
        if key in self._frozen:
            return False
        if self._in_cooldown(key):
            return False
        return True

    def is_blocked_or_frozen(self, asset: Dict) -> bool:
        """True se o ativo está bloqueado permanentemente OU congelado."""
        key = self.asset_key(asset)
        return key in self._blocked or key in self._frozen

    def get_status(self, asset: Dict) -> str:
        key = self.asset_key(asset)
        if key in self._blocked:
            return "bloqueado_permanente"
        if key in self._frozen:
            return "congelado_temporario"
        rem = self._cooldown_remaining(key)
        if rem > 0:
            return f"cooldown_{int(rem//60)}min"
        return "elegivel"

    # ─────────────────────────────────────────────────────────────────────────
    # Ações dos botões Telegram
    # ─────────────────────────────────────────────────────────────────────────

    def freeze(self, asset_key: str) -> None:
        """Congela temporariamente (memória). Botão ❄️."""
        self._frozen.add(asset_key)
        self.logger.info(f"❄️  Congelado: {asset_key}")

    def unfreeze(self, asset_key: str) -> None:
        self._frozen.discard(asset_key)
        self.logger.info(f"🔓 Descongelado: {asset_key}")

    def block(self, asset: Dict) -> None:
        """Bloqueia permanentemente (SQLite). Botão 🚫."""
        key = self.asset_key(asset)
        self._blocked.add(key)
        self.db.block(asset)

    def register_notification(self, asset: Dict) -> None:
        """Inicia o cooldown de 30 minutos após enviar uma notificação."""
        key = self.asset_key(asset)
        self._cooldown[key] = time.monotonic()

    # ─────────────────────────────────────────────────────────────────────────
    # Contadores para /status
    # ─────────────────────────────────────────────────────────────────────────

    def count_blocked(self) -> int:
        return len(self._blocked)

    def count_frozen(self) -> int:
        return len(self._frozen)

    def count_cooldown(self) -> int:
        return sum(1 for k in self._cooldown if self._in_cooldown(k))

    # ─────────────────────────────────────────────────────────────────────────
    # Internos
    # ─────────────────────────────────────────────────────────────────────────

    def _in_cooldown(self, key: str) -> bool:
        last = self._cooldown.get(key)
        if last is None:
            return False
        return (time.monotonic() - last) < config.COOLDOWN_SECONDS

    def _cooldown_remaining(self, key: str) -> float:
        last = self._cooldown.get(key)
        if last is None:
            return 0.0
        return max(0.0, config.COOLDOWN_SECONDS - (time.monotonic() - last))
