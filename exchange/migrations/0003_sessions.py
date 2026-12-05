"""Rename the old live ``Run`` concept to a session and add replay fields.

This migration deliberately *renames* the existing tables and foreign keys
instead of deleting and recreating them, so orders and trades from earlier
runs are preserved.  Those old runs have no replay timeline, so they are
marked FAILED (the session list still shows them with a clear message) rather
than pretending they can be played.
"""

from django.db import migrations, models
from django.db.models import F


def mark_legacy_runs(apps, schema_editor):
    Session = apps.get_model("exchange", "Session")
    Session.objects.update(
        order_count=F("processed_rows"),
        status="FAILED",
        stage="legacy",
        progress=0,
        message="Legacy live run. Upload a workbook to create a playable session.",
        error="This run predates the session replay format. Upload the workbook again.",
    )


def unmark_legacy_runs(apps, schema_editor):
    # No safe inverse: the old statuses cannot be reconstructed reliably.
    pass


# (index name, table, column list). The tables and foreign-key columns have
# already been renamed to their session names when these helpers run.
_OLD_INDEXES = [
    ("exchange_or_run_id_c003f8_idx", "exchange_order", "session_id, status"),
    (
        "exchange_or_resourc_bec5b8_idx",
        "exchange_order",
        "resource_id, side, status",
    ),
    ("exchange_tr_run_id_ac9a10_idx", "exchange_trade", "session_id"),
    ("exchange_tr_resourc_c2c24f_idx", "exchange_trade", "resource_id"),
    (
        "exchange_te_run_id_090e40_idx",
        "exchange_telemetrysample",
        "session_id, sampled_at",
    ),
]

_NEW_INDEXES = [
    ("exchange_session_status_idx", "exchange_session", "status, started_at"),
    (
        "exchange_order_sess_status_idx",
        "exchange_order",
        "session_id, status",
    ),
    (
        "exchange_order_session_seq_idx",
        "exchange_order",
        "session_id, sequence",
    ),
    (
        "exchange_order_book_idx",
        "exchange_order",
        "resource_id, side, status",
    ),
    ("exchange_trade_session_idx", "exchange_trade", "session_id"),
    ("exchange_trade_resource_idx", "exchange_trade", "resource_id"),
    (
        "exchange_sample_session_idx",
        "exchange_telemetrysample",
        "session_id, sampled_at",
    ),
]


def _swap_indexes(schema_editor, add, drop):
    """Replace indexes with the right syntax for the active database.

    MySQL needs the replacement index to exist before the old one is dropped,
    because an index serving a foreign key cannot simply disappear.  SQLite and
    PostgreSQL accept the portable ``DROP INDEX`` / ``CREATE INDEX`` forms and
    do not require this dependency ordering.
    """
    vendor = schema_editor.connection.vendor
    if vendor == "mysql":
        for name, table, columns in add:
            schema_editor.execute(
                f"ALTER TABLE {table} ADD INDEX {name} ({columns})"
            )
        for name, table, _columns in drop:
            schema_editor.execute(f"ALTER TABLE {table} DROP INDEX {name}")
    else:
        for name, _table, _columns in drop:
            schema_editor.execute(f"DROP INDEX IF EXISTS {name}")
        for name, table, columns in add:
            schema_editor.execute(
                f"CREATE INDEX {name} ON {table} ({columns})"
            )


def apply_portable_indexes(apps, schema_editor):
    _swap_indexes(schema_editor, _NEW_INDEXES, _OLD_INDEXES)


def reverse_portable_indexes(apps, schema_editor):
    _swap_indexes(schema_editor, _OLD_INDEXES, _NEW_INDEXES)


class Migration(migrations.Migration):

    dependencies = [
        ("exchange", "0002_telemetrysample"),
    ]

    operations = [
        # Remove the old index definitions from migration state *before* the
        # field rename.  SQLite rebuilds a table when a field is renamed, and
        # it would otherwise try to recreate an index whose field is still
        # called ``run``.  The real indexes stay in the database and are
        # replaced by the vendor-aware step below.
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.RemoveIndex(
                    model_name="order", name="exchange_or_run_id_c003f8_idx"
                ),
                migrations.RemoveIndex(
                    model_name="order", name="exchange_or_resourc_bec5b8_idx"
                ),
                migrations.RemoveIndex(
                    model_name="trade", name="exchange_tr_run_id_ac9a10_idx"
                ),
                migrations.RemoveIndex(
                    model_name="trade", name="exchange_tr_resourc_c2c24f_idx"
                ),
                migrations.RemoveIndex(
                    model_name="telemetrysample",
                    name="exchange_te_run_id_090e40_idx",
                ),
            ],
        ),
        # -- preserve history: rename instead of drop/create ----------------
        migrations.RenameModel(old_name="Run", new_name="Session"),
        migrations.RenameField(
            model_name="order", old_name="run", new_name="session"
        ),
        migrations.RenameField(
            model_name="trade", old_name="run", new_name="session"
        ),
        migrations.RenameField(
            model_name="telemetrysample", old_name="run", new_name="session"
        ),
        # -- new session metadata ------------------------------------------
        migrations.AddField(
            model_name="session",
            name="name",
            field=models.CharField(blank=True, max_length=140),
        ),
        migrations.AddField(
            model_name="session",
            name="sheet_name",
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.AddField(
            model_name="session",
            name="source_kind",
            field=models.CharField(default="upload", max_length=20),
        ),
        migrations.AddField(
            model_name="session",
            name="stage",
            field=models.CharField(default="queued", max_length=20),
        ),
        migrations.AddField(
            model_name="session",
            name="progress",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="session",
            name="message",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="session",
            name="order_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="session",
            name="trade_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="session",
            name="resource_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="session",
            name="duration_seconds",
            field=models.FloatField(default=0),
        ),
        migrations.AddField(
            model_name="session",
            name="summary",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="session",
            name="error",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="session",
            name="error_details",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="session",
            name="processing_started_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="session",
            name="file_name",
            field=models.CharField(max_length=255),
        ),
        migrations.AlterField(
            model_name="session",
            name="status",
            field=models.CharField(
                choices=[
                    ("PROCESSING", "Processing"),
                    ("READY", "Ready"),
                    ("FAILED", "Failed"),
                ],
                default="PROCESSING",
                max_length=20,
            ),
        ),
        # -- replay order sequence -----------------------------------------
        migrations.AddField(
            model_name="order",
            name="sequence",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AlterModelOptions(
            name="order",
            options={"ordering": ["session", "sequence"]},
        ),
        migrations.AlterModelOptions(
            name="trade",
            options={"ordering": ["id"]},
        ),
        # -- replace old run-named indexes with session-named indexes ------
        #
        # Django's MySQL schema editor tries to recreate a foreign-key index
        # after every RemoveIndex, using the index's old field list.  After a
        # RenameField that list can still say ``run`` and the editor raises
        # ``FieldDoesNotExist``.  Raw DDL avoids that path; the state
        # operations below keep Django's model graph in sync.
        migrations.SeparateDatabaseAndState(
            database_operations=[
                # Vendor-aware because MySQL needs add-before-drop while
                # SQLite/PostgreSQL use portable CREATE/DROP INDEX syntax.
                migrations.RunPython(
                    apply_portable_indexes,
                    reverse_portable_indexes,
                    atomic=False,
                )
            ],
            state_operations=[
                migrations.AddIndex(
                    model_name="session",
                    index=models.Index(
                        fields=["status", "started_at"],
                        name="exchange_session_status_idx",
                    ),
                ),
                migrations.AddIndex(
                    model_name="order",
                    index=models.Index(
                        fields=["session", "status"],
                        name="exchange_order_sess_status_idx",
                    ),
                ),
                migrations.AddIndex(
                    model_name="order",
                    index=models.Index(
                        fields=["session", "sequence"],
                        name="exchange_order_session_seq_idx",
                    ),
                ),
                migrations.AddIndex(
                    model_name="order",
                    index=models.Index(
                        fields=["resource", "side", "status"],
                        name="exchange_order_book_idx",
                    ),
                ),
                migrations.AddIndex(
                    model_name="trade",
                    index=models.Index(
                        fields=["session"], name="exchange_trade_session_idx"
                    ),
                ),
                migrations.AddIndex(
                    model_name="trade",
                    index=models.Index(
                        fields=["resource"], name="exchange_trade_resource_idx"
                    ),
                ),
                migrations.AddIndex(
                    model_name="telemetrysample",
                    index=models.Index(
                        fields=["session", "sampled_at"],
                        name="exchange_sample_session_idx",
                    ),
                ),
            ],
        ),
        # -- old runs cannot be replayed ------------------------------------
        migrations.RunPython(mark_legacy_runs, unmark_legacy_runs),
        migrations.RemoveField(model_name="session", name="processed_rows"),
    ]
