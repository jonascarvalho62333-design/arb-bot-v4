# =============================================================================
# modules/state_db.py — Persistência de estado (bloqueios e cache)
# =============================================================================

import os
import sqlite3
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Set

import config
from modules.logger import get_logger


class StateDB:
    """
    Banco de dados SQLite para persistir:
      - blocked_assets:  ativos bloqueados permanentemente (via Telegram)
      - no_dex_assets:   ativos sem pool DEX válida (recheck automático)
    """

    def __init__(self):
        self.logger = get_logger()
        os.makedirs(config.DATA_DIR, exist_ok=True)
        self.db = config.STATE_DB
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db)
        c.row_factory = sqlite3.Row
        return c

    def _init_schema(self) -> None:
        c = self._conn()
        c.executescript("""
            CREATE TABLE IF NOT EXISTS blocked_assets (
                key        TEXT PRIMARY KEY,   -- ex: AAVE_USDT::0xabc
                par_raw    TEXT,
                base_coin  TEXT,
                chain      TEXT,
                blocked_at TEXT,
                reason     TEXT DEFAULT 'telegram'
            );

            CREATE TABLE IF NOT EXISTS no_dex_assets (
                key           TEXT PRIMARY KEY,
                par_raw       TEXT,
                base_coin     TEXT,
                contract      TEXT,
                chain         TEXT,
                marked_at     TEXT,
                recheck_after TEXT
            );
        """)
        c.commit()
        c.close()

    # ─────────────────────────────────────────────────────────────────────────
    # Chave única por ativo
    # ─────────────────────────────────────────────────────────────────────────

    @staticmethod
    def make_key(asset: Dict) -> str:
        """Gera chave única: symbol_polo::contract_lower"""
        return f"{asset['symbol_polo']}::{asset['contract'].lower()}"

    # ─────────────────────────────────────────────────────────────────────────
    # Bloqueio permanente
    # ─────────────────────────────────────────────────────────────────────────

    def block(self, asset: Dict, reason: str = "telegram") -> None:
        key = self.make_key(asset)
        now = datetime.now(tz=timezone.utc).isoformat()
        c = self._conn()
        with c:
            c.execute("""
                INSERT OR REPLACE INTO blocked_assets
                    (key, par_raw, base_coin, chain, blocked_at, reason)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (key, asset["par_raw"], asset["base_coin"],
                  asset["chain_display"], now, reason))
        c.close()
        self.logger.info(f"🔒 Bloqueado permanentemente: {key}")

    def is_blocked(self, asset: Dict) -> bool:
        key = self.make_key(asset)
        c   = self._conn()
        row = c.execute(
            "SELECT 1 FROM blocked_assets WHERE key=?", (key,)
        ).fetchone()
        c.close()
        return row is not None

    def get_all_blocked_keys(self) -> Set[str]:
        c   = self._conn()
        rows = c.execute("SELECT key FROM blocked_assets").fetchall()
        c.close()
        return {r["key"] for r in rows}

    # ─────────────────────────────────────────────────────────────────────────
    # Sem pool DEX
    # ─────────────────────────────────────────────────────────────────────────

    def mark_no_dex(self, asset: Dict) -> None:
        key = self.make_key(asset)
        now = datetime.now(tz=timezone.utc)
        recheck = (now + timedelta(hours=config.NO_DEX_RECHECK_HOURS)).isoformat()
        c = self._conn()
        with c:
            c.execute("""
                INSERT OR REPLACE INTO no_dex_assets
                    (key, par_raw, base_coin, contract, chain, marked_at, recheck_after)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (key, asset["par_raw"], asset["base_coin"],
                  asset["contract"], asset["chain_display"],
                  now.isoformat(), recheck))
        c.close()

    def is_no_dex(self, asset: Dict) -> bool:
        """True se está marcado como sem DEX E o recheck ainda não chegou."""
        key = self.make_key(asset)
        c   = self._conn()
        row = c.execute(
            "SELECT recheck_after FROM no_dex_assets WHERE key=?", (key,)
        ).fetchone()
        c.close()
        if row is None:
            return False
        try:
            recheck = datetime.fromisoformat(row["recheck_after"])
            if recheck.tzinfo is None:
                recheck = recheck.replace(tzinfo=timezone.utc)
            return datetime.now(tz=timezone.utc) < recheck
        except Exception:
            return False

    def get_no_dex_count(self) -> int:
        c = self._conn()
        n = c.execute("SELECT COUNT(*) FROM no_dex_assets").fetchone()[0]
        c.close()
        return n

    def clear_no_dex(self, asset: Dict) -> None:
        """Remove um ativo da lista de sem-DEX (quando pool for encontrada)."""
        key = self.make_key(asset)
        c   = self._conn()
        with c:
            c.execute("DELETE FROM no_dex_assets WHERE key=?", (key,))
        c.close()
