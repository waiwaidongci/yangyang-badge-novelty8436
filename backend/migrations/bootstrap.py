from sqlalchemy import inspect, text

from src.config.database import Base, engine
from src.models import account, audit, dataset, handover_order, range_finding, review, run  # noqa: F401


def _ensure_columns():
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    additions = {
        'reviews': {
            'snapshot': 'JSON',
            'handover_snapshot': 'JSON',
            'signed_disposition': 'JSON',
            'post_sign_basis': 'JSON',
        },
        'analysis_runs': {
            'progress': 'JSON',
            'checkpoint': 'JSON',
            'claim_token': 'VARCHAR(64)',
        },
    }
    is_sqlite = engine.dialect.name == 'sqlite'
    with engine.begin() as connection:
        for table, columns in additions.items():
            if table not in existing_tables:
                continue
            present = {column['name'] for column in inspector.get_columns(table)}
            for name, column_type in columns.items():
                if name in present:
                    continue
                declared = column_type
                if is_sqlite and column_type == 'JSON':
                    declared = 'JSON'
                connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {declared}'))


def bootstrap():
    Base.metadata.create_all(engine)
    _ensure_columns()
