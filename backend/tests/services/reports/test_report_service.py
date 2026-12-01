import uuid

import pytest
from sqlalchemy.orm import Session

from app.models.db_models import AppUser, BlacklistEntity, EntityType, ScamReport
from app.services.reports.report_service import create_report
from app.services.reports.report_validator import ValidatedReportEntity


@pytest.fixture
def report_data(db_session: Session):
    """Create isolated users/entity; explicitly clean committed rows."""
    entity = ValidatedReportEntity(
        entity_type=EntityType.DOMAIN,
        normalized_value=f"t031-{uuid.uuid4().hex}.example",
    )
    user_ids = []
    try:
        for _ in range(2):
            user = AppUser(phone_number=f"+8490{uuid.uuid4().int % 10_000_000:07d}")
            db_session.add(user)
            db_session.flush()
            user_ids.append(user.id)
        db_session.commit()
        yield user_ids, entity
    finally:
        db_session.rollback()
        if user_ids:
            db_session.query(ScamReport).filter(
                ScamReport.user_id.in_(user_ids),
                ScamReport.entity_type == entity.entity_type,
                ScamReport.normalized_value == entity.normalized_value,
            ).delete(synchronize_session=False)
        db_session.query(BlacklistEntity).filter(
            BlacklistEntity.entity_type == entity.entity_type,
            BlacklistEntity.normalized_value == entity.normalized_value,
        ).delete(synchronize_session=False)
        if user_ids:
            db_session.query(AppUser).filter(AppUser.id.in_(user_ids)).delete(
                synchronize_session=False
            )
        db_session.commit()


def _reports(db, entity):
    return db.query(ScamReport).filter(
        ScamReport.entity_type == entity.entity_type,
        ScamReport.normalized_value == entity.normalized_value,
    )


def _blacklist(db, entity):
    db.expire_all()
    return db.query(BlacklistEntity).filter(
        BlacklistEntity.entity_type == entity.entity_type,
        BlacklistEntity.normalized_value == entity.normalized_value,
    ).one()


class TestCreateReportFirstTime:
    def test_creates_new_report_when_not_exists(self, db_session, report_data):
        users, entity = report_data
        assert _reports(db_session, entity).count() == 0
        result = create_report(db_session, users[0], entity, description="T031 test")
        assert result.is_duplicate is False
        assert result.status == "PENDING"
        db_session.expire_all()
        row = _reports(db_session, entity).one()
        assert row.id == result.report_id
        assert row.user_id == users[0]
        assert row.status.value == "PENDING"
        assert row.description == "T031 test"
        assert _blacklist(db_session, entity).report_count == 1


class TestCreateReportDuplicate:
    def test_returns_existing_when_already_reported(self, db_session, report_data):
        users, entity = report_data
        first = create_report(db_session, users[0], entity, description="first")
        second = create_report(db_session, users[0], entity, description="duplicate")
        assert first.is_duplicate is False
        assert second.is_duplicate is True
        assert second.report_id == first.report_id
        assert second.status == first.status == "PENDING"
        db_session.expire_all()
        row = _reports(db_session, entity).one()
        assert row.id == first.report_id
        assert row.description == "first"
        assert _blacklist(db_session, entity).report_count == 1

    def test_different_users_are_independent(self, db_session, report_data):
        users, entity = report_data
        first = create_report(db_session, users[0], entity)
        second = create_report(db_session, users[1], entity)
        assert first.is_duplicate is False
        assert second.is_duplicate is False
        assert first.report_id != second.report_id
        db_session.expire_all()
        rows = _reports(db_session, entity).all()
        assert len(rows) == 2
        assert {row.user_id for row in rows} == set(users)
        assert _blacklist(db_session, entity).report_count == 2
