"""
Transaction DB schema checks: init.sql is safe to run again, the idempotency key is unique, and the
three accounts that had no Ledger row keep their seeded balance after a ledger rebuild.

Needs the local stack (`skaffold dev`) with the Transaction service on localhost:5001 and the MSSQL
port reachable on localhost:1433 (for example `kubectl port-forward -n relibank svc/mssql 1433:1433`).
Tests skip when the database is not reachable.
"""

import os
import re
import uuid
from pathlib import Path

import pyodbc
import pytest
import requests

TRANSACTION_SERVICE_URL = os.getenv("TRANSACTION_SERVICE_URL", "http://localhost:5001")
DB_SERVER = os.getenv("DB_SERVER", "localhost")
DB_DATABASE = os.getenv("DB_DATABASE", "RelibankDB")
DB_USERNAME = os.getenv("DB_USERNAME", "SA")
DB_PASSWORD = os.getenv("DB_PASSWORD", "YourStrong@Password!")
CONNECTION_STRING = (
    f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER={DB_SERVER};DATABASE={DB_DATABASE};"
    f"UID={DB_USERNAME};PWD={DB_PASSWORD};TrustServerCertificate=yes"
)

INIT_SQL = Path(__file__).resolve().parent.parent / "transaction_service" / "mssql" / "init.sql"
SEEDED = {54321: 2500.75, 98766: 3200.00, 67891: 1500.00}
TEST_ACCOUNT = 40001  # test id range; never a seeded account


@pytest.fixture
def db():
    try:
        conn = pyodbc.connect(CONNECTION_STRING, autocommit=True, timeout=5)
    except pyodbc.Error as exc:
        pytest.skip(f"Transaction DB not reachable ({exc})")
    yield conn
    conn.close()


def scalar(conn, sql, *params):
    return conn.cursor().execute(sql, *params).fetchone()[0]


def snapshot(conn):
    """What init.sql must leave unchanged when it runs again."""
    cur = conn.cursor()
    return {
        # Which accounts have a Ledger row, not their balances: the rebuild job moves balances every 5 minutes.
        "ledger_accounts": [r[0] for r in cur.execute("SELECT AccountID FROM Ledger ORDER BY AccountID")],
        "seed_rows": scalar(conn, "SELECT COUNT(*) FROM Transactions WHERE EventType = 'InitialSeedBalance'"),
        "columns": sorted(r[0] for r in cur.execute(
            "SELECT name FROM sys.columns WHERE object_id = OBJECT_ID('Transactions')")),
        "indexes": sorted(r[0] for r in cur.execute(
            "SELECT name FROM sys.indexes WHERE object_id = OBJECT_ID('Transactions') AND name IS NOT NULL")),
    }


def run_init_sql(conn):
    """Run init.sql from `USE RelibankDB` on, batch by batch, the way sqlcmd does (the SA password
    step before it is left out). Raises on any SQL error."""
    text = INIT_SQL.read_text()
    text = text[text.index("USE RelibankDB;"):]
    for batch in re.split(r"^\s*GO\s*$", text, flags=re.MULTILINE | re.IGNORECASE):
        if batch.strip():
            conn.cursor().execute(batch)


@pytest.fixture
def cleanup(db):
    yield
    db.cursor().execute("DELETE FROM Transactions WHERE AccountID = ? AND BillID LIKE 'TEST-IDEMP-%'", TEST_ACCOUNT)


def insert_row(conn, key, bill_id):
    # Direction is NULL on purpose: sp_RebuildAccountLedgerBalance skips rows with no Direction, so these
    # rows can never create a Ledger row for the test account or move a balance.
    conn.cursor().execute(
        "INSERT INTO Transactions (EventType, BillID, Amount, Currency, AccountID, Timestamp, Direction, IdempotencyKey) "
        "VALUES ('TestPayment', ?, 1.00, 'USD', ?, 0, NULL, ?)",
        bill_id, TEST_ACCOUNT, key,
    )


def test_new_columns_and_indexes_exist(db):
    snap = snapshot(db)
    assert {"IdempotencyKey", "TransferGroupId"} <= set(snap["columns"])
    assert {"IX_Transactions_IdempotencyKey", "IX_Transactions_AccountID_Timestamp"} <= set(snap["indexes"])


def test_running_init_sql_again_changes_nothing(db):
    before = snapshot(db)
    run_init_sql(db)
    run_init_sql(db)
    assert snapshot(db) == before


def test_duplicate_idempotency_key_is_rejected_and_rows_without_a_key_are_not(db, cleanup):
    key = f"test-{uuid.uuid4()}"
    insert_row(db, key, "TEST-IDEMP-1")
    with pytest.raises(pyodbc.IntegrityError):
        insert_row(db, key, "TEST-IDEMP-2")
    # Rows with no key are unaffected: any number of them may share NULL.
    insert_row(db, None, "TEST-IDEMP-3")
    insert_row(db, None, "TEST-IDEMP-4")
    assert scalar(db, "SELECT COUNT(*) FROM Transactions WHERE BillID LIKE 'TEST-IDEMP-%'") == 3


@pytest.mark.parametrize("account_id,balance", SEEDED.items())
def test_seeded_accounts_keep_their_balance_after_a_rebuild(account_id, balance):
    # HTTP only, so it also runs against a remote environment where the database port is not reachable.
    def ledger():
        r = requests.get(f"{TRANSACTION_SERVICE_URL}/transaction-service/ledger/{account_id}", timeout=10)
        assert r.status_code == 200, r.text
        return r.json()["current_balance"]

    assert ledger() == pytest.approx(balance)
    rebuild = requests.post(f"{TRANSACTION_SERVICE_URL}/transaction-service/ledger/0/rebuild", timeout=60)
    assert rebuild.status_code == 200, rebuild.text
    assert ledger() == pytest.approx(balance)
