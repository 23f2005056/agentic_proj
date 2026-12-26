"""One backend at a time may start agents on a database (API_CONTRACT.md §11.3).

A PostgreSQL session-level advisory lock, held on its own connection. PostgreSQL
releases it by itself when that connection ends, so a crashed backend never blocks
the next one. It needs a direct or session-mode connection: a transaction-mode
pooler does not keep the session. SQLite (tests only) has no such lock.
"""

from __future__ import annotations

import logging
import threading

from sqlalchemy import Connection, Engine, text

logger = logging.getLogger(__name__)

_KEY = "hashtext('tribunal_execution_backend')"


class ExecutionLockHeldError(RuntimeError):
    """Another backend holds the lock, so this one must not start."""


class ExecutionLockLostError(RuntimeError):
    """This backend no longer holds the lock, so it must not start agent work."""


class ExecutionLock:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._connection: Connection | None = None
        self._released = False
        self._mutex = threading.Lock()  # a connection serves one thread at a time

    def acquire(self) -> bool:
        """Take the lock without waiting. False if another backend holds it."""
        with self._mutex:
            return self._acquire()

    def ensure_held(self) -> None:
        """Raise ExecutionLockLostError unless this backend holds the lock now.

        After a lost connection the lock is taken again if it is free. That is safe:
        a backend that held it meanwhile has settled every unfinished attempt, and a
        settled attempt is never executed.
        """
        with self._mutex:
            if self._is_alive():
                return
            self._drop()
            try:
                if not self._released and self._acquire():
                    logger.warning("The execution lock was lost and has been taken again.")
                    return
            except Exception as exc:
                logger.error("The execution lock could not be checked: %s", type(exc).__name__)
        raise ExecutionLockLostError("This backend no longer holds the execution lock.")

    def release(self) -> None:
        """Give the lock up for good. Safe to call twice, or without holding it."""
        with self._mutex:
            self._released = True
            if self._connection is not None and self._engine.dialect.name == "postgresql":
                try:
                    self._connection.execute(text(f"SELECT pg_advisory_unlock({_KEY})"))
                except Exception as exc:
                    # The connection is closed next, which releases the lock as well.
                    logger.warning("Releasing the execution lock failed: %s", type(exc).__name__)
            self._drop()

    # ---- the caller holds the mutex ----

    def _acquire(self) -> bool:
        # AUTOCOMMIT: the connection must not sit idle inside a transaction.
        connection = self._engine.connect()
        try:
            if self._engine.dialect.name == "postgresql":
                connection = connection.execution_options(isolation_level="AUTOCOMMIT")
                if not connection.scalar(text(f"SELECT pg_try_advisory_lock({_KEY})")):
                    connection.close()
                    return False
        except BaseException:
            connection.invalidate()
            connection.close()
            raise
        self._connection = connection
        return True

    def _is_alive(self) -> bool:
        if self._connection is None:
            return False
        if self._engine.dialect.name != "postgresql":
            return True
        try:
            self._connection.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    def _drop(self) -> None:
        connection, self._connection = self._connection, None
        if connection is not None:
            try:
                connection.invalidate()  # closed, never reused by the pool
            finally:
                connection.close()
