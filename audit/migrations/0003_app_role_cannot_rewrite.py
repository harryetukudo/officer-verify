"""On PostgreSQL, take UPDATE, DELETE and TRUNCATE on the audit table away from the app's
runtime role (DB_APP_ROLE). With the trigger from 0002 this means the running web app cannot
alter history even if it is compromised; only the separate owner role used for migrations could,
and a daily off-server anchor (anchor_audit_chain) would expose that.
"""
from django.conf import settings
from django.db import migrations


def forward(apps, schema_editor):
    role = settings.DB_APP_ROLE
    if schema_editor.connection.vendor != "postgresql" or not role:
        return
    qn = schema_editor.quote_name
    schema_editor.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON audit_auditentry FROM {qn(role)}")
    schema_editor.execute(f"GRANT SELECT, INSERT ON audit_auditentry TO {qn(role)}")


class Migration(migrations.Migration):
    dependencies = [("audit", "0002_append_only_trigger")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
