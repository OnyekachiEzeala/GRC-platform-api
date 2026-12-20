from django.db import migrations

SQL = """
ALTER TABLE grc_orgnode ADD CONSTRAINT orgnode_parent_same_tenant
  FOREIGN KEY (parent_id, tenant_id) REFERENCES grc_orgnode (id, tenant_id);
ALTER TABLE grc_record ADD CONSTRAINT record_node_same_tenant
  FOREIGN KEY (node_id, tenant_id) REFERENCES grc_orgnode (id, tenant_id);
"""

REVERSE = """
ALTER TABLE grc_orgnode DROP CONSTRAINT orgnode_parent_same_tenant;
ALTER TABLE grc_record DROP CONSTRAINT record_node_same_tenant;
"""


class Migration(migrations.Migration):
    dependencies = [("grc", "0001_initial")]
    operations = [migrations.RunSQL(SQL, REVERSE)]