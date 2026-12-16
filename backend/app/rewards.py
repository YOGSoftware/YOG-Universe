"""Atomic, capped education credits with an independently reconcilable journal.

These are application credits, not KnowledgeGold, cryptocurrency, a claim of
scientific validity, or a redeemable liability. Callers own the outer transaction
and must establish eligibility before calling ``award``.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import DomainError
from app.models import RewardDailyBudget, RewardPolicy, RewardPosting, RewardTransaction

POLICY_ID = "education-v1"
REWARD_AMOUNTS = {"learning": 10, "teaching": 5, "contribution": 50}


def _now() -> int:
    return int(time.time())


def _error(code: str, message: str, status: int = 409) -> DomainError:
    return DomainError(status, code, message)


def _details(value: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _error("invalid_reward", "Reward details must be a JSON object", 422)
    try:
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(encoded.encode("utf-8")) > 16_384:
            raise ValueError("oversized details")
        return json.loads(encoded)
    except (TypeError, ValueError, RecursionError) as exc:
        raise _error("invalid_reward", "Reward details must be finite JSON under 16 KiB", 422) from exc


def _same_award(existing: RewardTransaction, beneficiary_id: str, kind: str, amount: int, details: dict[str, Any]) -> RewardTransaction:
    if (
        existing.beneficiary_id != beneficiary_id
        or existing.kind != kind
        or existing.amount != amount
        or existing.policy_id != POLICY_ID
        or existing.details != details
    ):
        raise _error("reward_source_conflict", "This reward source was already used with different details")
    return existing


def award(
    session: Session,
    *,
    source_key: str,
    beneficiary_id: str,
    kind: str,
    amount: int,
    metadata: dict[str, Any],
) -> RewardTransaction:
    """Issue one fixed award exactly once, or fail without partial issuance.

    ``source_key`` is a server-derived business identity, never a random client
    retry key. Examples: learning:{learner}:{lesson_revision}, teaching:{attempt},
    contribution:{approved_contribution}. No commit occurs here. A rollback of
    the outer domain operation also rolls back its award and both counters.
    """
    if not isinstance(source_key, str) or not source_key.strip() or len(source_key) > 250:
        raise _error("invalid_reward", "A bounded reward source identity is required", 422)
    if type(amount) is not int or not isinstance(kind, str) or kind not in REWARD_AMOUNTS or amount != REWARD_AMOUNTS[kind]:
        raise _error("invalid_reward", "Reward must match the immutable education-v1 schedule", 422)
    details = _details(metadata)
    existing = session.scalar(select(RewardTransaction).where(RewardTransaction.source_key == source_key))
    if existing is not None:
        return _same_award(existing, beneficiary_id, kind, amount, details)
    now = _now()
    day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
    try:
        # The unique business identity serializes concurrent retries before any
        # issuance counters change. The savepoint also restores counters on a
        # daily-cap failure without requiring a caller to discard unrelated work.
        with session.begin_nested():
            policy = session.get(RewardPolicy, POLICY_ID)
            if policy is None:
                raise _error("reward_policy_missing", "Run database migrations and initialization before issuing rewards", 503)
            transaction = RewardTransaction(
                source_key=source_key, beneficiary_id=beneficiary_id, kind=kind,
                amount=amount, policy_id=POLICY_ID, details=details, created_at=now,
            )
            session.add(transaction)
            session.flush()
            total_update = session.execute(
                update(RewardPolicy)
                .where(RewardPolicy.id == POLICY_ID, RewardPolicy.issued <= RewardPolicy.total_cap - amount)
                .values(issued=RewardPolicy.issued + amount)
                .execution_options(synchronize_session=False)
            )
            if total_update.rowcount != 1:
                raise _error("reward_supply_exhausted", "The education credit lifetime cap has been reached")
            dialect = session.get_bind().dialect.name
            if dialect == "postgresql":
                insert = pg_insert
            elif dialect == "sqlite":
                insert = sqlite_insert
            else:
                raise _error("unsupported_reward_database", "Rewards require PostgreSQL or SQLite", 503)
            session.execute(
                insert(RewardDailyBudget).values(day=day, issued=0)
                .on_conflict_do_nothing(index_elements=["day"])
            )
            daily_update = session.execute(
                update(RewardDailyBudget)
                .where(RewardDailyBudget.day == day, RewardDailyBudget.issued <= policy.daily_cap - amount)
                .values(issued=RewardDailyBudget.issued + amount)
                .execution_options(synchronize_session=False)
            )
            if daily_update.rowcount != 1:
                raise _error("reward_daily_limit", "The UTC daily education credit budget has been reached")
            session.add_all([
                RewardPosting(transaction_id=transaction.id, account="issuance", amount=-amount),
                RewardPosting(transaction_id=transaction.id, account=f"user:{beneficiary_id}", amount=amount),
            ])
            session.flush()
            session.expire(policy, ["issued"])
    except IntegrityError as exc:
        # PostgreSQL READ COMMITTED observes the winner after its unique insert
        # unblocks. SQLite local writers are serialized by BEGIN IMMEDIATE.
        existing = session.scalar(select(RewardTransaction).where(RewardTransaction.source_key == source_key))
        if existing is None:
            raise _error("reward_integrity_conflict", "Reward could not be recorded consistently") from exc
        return _same_award(existing, beneficiary_id, kind, amount, details)
    return transaction


def balance(session: Session, user_id: str) -> int:
    """Derive the balance from immutable postings; no cached wallet total."""
    return int(session.scalar(
        select(func.coalesce(func.sum(RewardPosting.amount), 0))
        .where(RewardPosting.account == f"user:{user_id}")
    ) or 0)


def audit_ledger(session: Session) -> dict[str, Any]:
    """Reconcile every posting, policy counter and UTC daily allocation.

    This maintenance operation locks policy rows before reading the journal so
    concurrent issuance cannot produce a false mismatch under READ COMMITTED.
    It intentionally scans the full ledger and briefly blocks awards. At large
    scale use a repeatable-read replica export instead. It detects inconsistent
    bookkeeping, not an administrator rewriting all records.
    """
    policies = {policy.id: policy for policy in session.scalars(
        # FOR NO KEY UPDATE blocks issuance's counter UPDATE without conflicting
        # with the FK KEY SHARE held by an inserted, still-uncommitted reward.
        # FOR UPDATE here would introduce an unnecessary lock-upgrade cycle.
        select(RewardPolicy).order_by(RewardPolicy.id).with_for_update(key_share=True).execution_options(populate_existing=True)
    )}
    transactions = list(session.scalars(select(RewardTransaction)))
    postings = list(session.scalars(select(RewardPosting)))
    budgets = {budget.day: budget.issued for budget in session.scalars(select(RewardDailyBudget))}
    grouped: dict[str, list[RewardPosting]] = defaultdict(list)
    for posting in postings:
        grouped[posting.transaction_id].append(posting)
    errors: list[str] = []
    policy_totals: dict[str, int] = defaultdict(int)
    daily_totals: dict[str, int] = defaultdict(int)
    accounts: dict[str, int] = defaultdict(int)
    for posting in postings:
        accounts[posting.account] += posting.amount
    for transaction in transactions:
        rows = grouped.pop(transaction.id, [])
        expected = sorted([("issuance", -transaction.amount), (f"user:{transaction.beneficiary_id}", transaction.amount)])
        if sorted((row.account, row.amount) for row in rows) != expected:
            errors.append(f"Invalid balanced postings for {transaction.id}")
        if transaction.policy_id != POLICY_ID or transaction.amount != REWARD_AMOUNTS.get(transaction.kind):
            errors.append(f"Invalid reward schedule for {transaction.id}")
        policy_totals[transaction.policy_id] += transaction.amount
        daily_totals[datetime.fromtimestamp(transaction.created_at, timezone.utc).date().isoformat()] += transaction.amount
    if grouped:
        errors.append("Orphan reward postings exist")
    if sum(accounts.values()) != 0:
        errors.append("Global postings do not balance")
    if any(value < 0 for account, value in accounts.items() if account != "issuance"):
        errors.append("A beneficiary has a negative balance")
    for identity in set(policies) | set(policy_totals):
        policy = policies.get(identity)
        if policy is None or policy_totals[identity] != policy.issued:
            errors.append(f"Issuance counter mismatch for {identity}")
        elif not 0 <= policy.issued <= policy.total_cap:
            errors.append(f"Lifetime issuance cap violated for {identity}")
    for day in set(budgets) | set(daily_totals):
        if budgets.get(day, 0) != daily_totals.get(day, 0):
            errors.append(f"Daily issuance counter mismatch for {day}")
        if POLICY_ID in policies and not 0 <= budgets.get(day, 0) <= policies[POLICY_ID].daily_cap:
            errors.append(f"Daily issuance cap violated for {day}")
    return {
        "ok": not errors, "policy": POLICY_ID,
        "transactions": len(transactions), "postings": len(postings),
        "issued": sum(policy_totals.values()), "posting_sum": sum(accounts.values()),
        "errors": errors,
        "unit": "nonredeemable in-app education credit",
    }
