"""T-037: integration tests using real PostgreSQL and the existing db_session.
Run against DEV/TEST only. Writes are flushed and rolled back, never committed.
No SMS or actual OTP hashing flow is exercised.
"""
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import hashlib
import pytest
import sqlalchemy as sa
from app.models.db_models import OtpRequest, OtpPurpose

EXPECTED = {'id','phone_number','otp_hash','purpose','attempt_count','expires_at','consumed_at','created_at'}

def test_model_contract():
    table = OtpRequest.__table__
    assert table.name == 'otp_request'
    assert set(table.columns.keys()) == EXPECTED
    assert table.c.id.primary_key
    assert table.c.phone_number.type.length == 20
    assert table.c.otp_hash.type.length == 255
    assert table.c.purpose.type.length == 20
    assert {x.value for x in OtpPurpose} == {'REGISTER','LOGIN'}
    assert {c.name for c in table.columns if c.nullable} == {'consumed_at'}

def test_actual_database_schema(db_session):
    inspector = sa.inspect(db_session.connection())
    columns = {c['name']:c for c in inspector.get_columns('otp_request')}
    assert set(columns) == EXPECTED
    assert inspector.get_pk_constraint('otp_request')['constrained_columns'] == ['id']
    assert isinstance(columns['id']['type'], sa.UUID)
    for name, length in [('phone_number',20),('otp_hash',255),('purpose',20)]:
        assert isinstance(columns[name]['type'],sa.String) and columns[name]['type'].length == length
    assert {name for name,c in columns.items() if c['nullable']} == {'consumed_at'}
    assert isinstance(columns['attempt_count']['type'],sa.Integer)
    for name in ['expires_at','consumed_at','created_at']:
        assert isinstance(columns[name]['type'],sa.TIMESTAMP) and columns[name]['type'].timezone
    indexes = db_session.execute(sa.text("SELECT indexdef FROM pg_indexes WHERE schemaname = current_schema() AND tablename = 'otp_request'")).scalars().all()
    assert any('idx_otp_request_phone_created' in i and '(phone_number, created_at DESC)' in i for i in indexes)

def test_migration_revision_applied(db_session):
    # In this snapshot T-037 is the head; initial migration created the table.
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from alembic.runtime.migration import MigrationContext
    script = ScriptDirectory.from_config(Config('alembic.ini'))
    current = MigrationContext.configure(db_session.connection()).get_current_heads()
    applied = {rev.revision for rev in script.walk_revisions(base='base',head=current[0])} if len(current)==1 else set()
    assert 'b00ba742bb5e' in applied

@pytest.mark.parametrize('purpose',['REGISTER','LOGIN'])
def test_otp_insert_defaults_and_update(db_session,purpose):
    # Dummy hash only: no SMS, no production OTP hashing algorithm tested.
    value = hashlib.sha256(uuid4().bytes).hexdigest()
    now = datetime.now(timezone.utc)
    obj = OtpRequest(phone_number='+849'+f'{uuid4().int % 10**8:08d}', otp_hash=value, purpose=purpose, expires_at=now+timedelta(minutes=5))
    try:
        db_session.add(obj)
        db_session.flush()
        db_session.refresh(obj)
        assert isinstance(obj.id,UUID)
        assert obj.otp_hash == value and obj.purpose == purpose
        assert obj.attempt_count == 0 and obj.consumed_at is None and obj.created_at is not None
        obj.attempt_count += 1
        obj.consumed_at = now
        db_session.flush()
        db_session.refresh(obj)
        assert obj.attempt_count == 1 and obj.consumed_at == now
    finally:
        db_session.rollback()

@pytest.mark.parametrize('field',['phone_number','otp_hash','purpose','expires_at'])
def test_required_fields(db_session,field):
    values = dict(phone_number='+84900000001',otp_hash='dummy-hash',purpose='LOGIN',expires_at=datetime.now(timezone.utc)+timedelta(minutes=5))
    values[field] = None
    try:
        db_session.add(OtpRequest(**values))
        with pytest.raises(sa.exc.IntegrityError):
            db_session.flush()
    finally:
        db_session.rollback()
