"""partition generations table by created_at (F-PHASE3-02)

Creates monthly range partitions for the generations table to keep the
primary table lean and enable partition pruning on created_at filters.

The generations table tracks LLM call metadata including cost, tokens,
prompt versions, and model/provider info.

Migration ID: phase2_019
Revises: phase2_018
"""
from alembic import op
import datetime


def _partition_name(year: int, month: int) -> str:
    return f"generations_{year}_{month:02d}"


def upgrade() -> None:
    bind = op.get_bind()
    now = datetime.datetime.now(datetime.timezone.utc)
    current_year, current_month = now.year, now.month

    # Calculate next month
    if current_month == 12:
        next_year, next_month = current_year + 1, 1
    else:
        next_year, next_month = current_year, current_month + 1

    # Create current-month partition
    current_partition = _partition_name(current_year, current_month)
    op.execute(
        f"CREATE TABLE IF NOT EXISTS {current_partition} "
        "PARTITION OF generations "
        f"FOR VALUES FROM ('{now.strftime('%Y-%m-01')}') "
        f"TO ('{(datetime.datetime(current_year, current_month % 12 + 1, 1) if current_month < 12 else datetime.datetime(current_year + 1, 1, 1)).strftime('%Y-%m-01')}')"
    )

    # Create next-month partition
    next_partition = _partition_name(next_year, next_month)
    next_dt = datetime.datetime(next_year, next_month, 1, tzinfo=datetime.timezone.utc)
    op.execute(
        f"CREATE TABLE IF NOT EXISTS {next_partition} "
        "PARTITION OF generations "
        f"FOR VALUES FROM ('{next_dt.strftime('%Y-%m-01')}') "
        f"TO ('{(datetime.datetime(next_year, (next_month % 12) + 1, 1) if next_month < 12 else datetime.datetime(next_year + 1, 1, 1)).strftime('%Y-%m-01')}')"
    )

    # Create auto-partition trigger function
    op.execute(
        """
        CREATE OR REPLACE FUNCTION generations.auto_partition()
        RETURNS trigger AS \$\$
        DECLARE
            p_year int;
            p_month int;
            p_name text;
        BEGIN
            p_year := extract(year from NEW.created_at);
            p_month := extract(month from NEW.created_at);
            p_name := 'generations_' || p_year || '_' || lpad(p_month::text, 2, '0');

            -- Check if partition exists; if not, create it
            IF NOT (SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_name = p_name
            )) THEN
                EXECUTE format(
                    'CREATE TABLE %I PARTITION OF generations FOR VALUES FROM (%L) TO (%L)',
                    p_name, p_year || '-' || lpad(p_month::text, 2, '0') || '-01',
                    p_year || '-' || lpad((p_month % 12 + 1)::text, 2, '0') || '-01'
                );
            END IF;

            -- Insert into the correct partition, suppressing the original insert
            EXECUTE format('INSERT INTO %I DEFAULT VALUES', p_name) USING NEW;
            RETURN NULL;
        END;
        \$\$ LANGUAGE plpgsql SECURITY DEFINER;

        CREATE TRIGGER generations_auto_partition
        BEFORE INSERT ON generations
        FOR EACH ROW EXECUTE FUNCTION generations.auto_partition()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS generations_auto_partition ON generations")
    op.execute("DROP FUNCTION IF EXISTS generations.auto_partition()")
