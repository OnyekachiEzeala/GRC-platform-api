import uuid

from django.db import models

from grc.managers import RecordQuerySet

from .hierarchy import OrgNode
from .tenancy import Tenant, User


class Category(models.TextChoices):
    RISKS = "risks"
    CONTROLS = "controls"
    AUDITS = "audits"
    INCIDENTS = "incidents"


class Record(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.PROTECT, editable=False)
    node = models.ForeignKey(OrgNode, on_delete=models.PROTECT, related_name="records")
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    category = models.CharField(max_length=20, choices=Category.choices)
    title = models.CharField(max_length=255)

    objects = RecordQuerySet.as_manager()

    class Meta:
        indexes = [
            models.Index(fields=["tenant", "node"]),
            models.Index(fields=["tenant", "category"]),
        ]

    def save(self, *args, **kwargs):
        self.tenant_id = self.node.tenant_id
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title
