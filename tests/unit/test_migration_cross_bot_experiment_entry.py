import os
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command


def test_cross_bot_experiment_entry_migration():
    cfg = Config("alembic.ini")
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "test.db")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
        # The full migration chain has pre-existing SQLite issues (circular deps / table
        # conflicts from the alignment migration), so follow the repo convention used by
        # the other migration tests: stamp at the previous revision, then apply only the
        # migration under test.
        command.stamp(cfg, "005_add_cohort_extensions")
        command.upgrade(cfg, "006_add_cross_bot_experiment_entry")

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        cols = {c["name"] for c in insp.get_columns("f_cross_bot_experiment_entry")}
        expected = {"id", "experiment_id", "crossbot_kb_entry_id", "variant_id",
                    "bucket", "assignment_type", "bridge_id", "template",
                    "propagated_at", "outcome_status", "outcome_measured_at", "created_at"}
        assert expected <= cols, f"Missing: {expected - cols}"

        # Check the two required indexes are present
        idx_cols = {tuple(idx["column_names"]) for idx in insp.get_indexes("f_cross_bot_experiment_entry")}
        assert ("experiment_id",) in idx_cols, "index on experiment_id missing"
        assert ("crossbot_kb_entry_id",) in idx_cols, "index on crossbot_kb_entry_id missing"
