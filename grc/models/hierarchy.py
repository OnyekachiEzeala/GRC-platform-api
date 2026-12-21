import uuid

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q

from grc.managers import OrgNodeQuerySet

from .tenancy import Tenant


class NodeType(models.TextChoices):
    HOLDING = "holding"
    SUBSIDIARY = "subsidiary"
    BRANCH = "branch"
    DIVISION = "division"
    DEPARTMENT = "department"
    UNIT = "unit"


# child type -> required parent type (the holding is the root and has no parent)
PARENT_TYPE = dict(zip(NodeType.values[1:], NodeType.values[:-1]))


class OrgNode(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.PROTECT)
    parent = models.ForeignKey("self", null=True, blank=True,
                               on_delete=models.PROTECT, related_name="children")
    name = models.CharField(max_length=255)
    type = models.CharField(max_length=20, choices=NodeType.choices)
    path = models.TextField(editable=False, blank=True)

    objects = OrgNodeQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["id", "tenant"], name="node_id_tenant_uniq"),
            models.UniqueConstraint(fields=["tenant", "path"], name="node_tenant_path_uniq"),
            models.UniqueConstraint(fields=["tenant"], condition=Q(type="holding"),
                                    name="one_holding_per_tenant"),
            models.CheckConstraint(
                condition=(Q(type="holding", parent__isnull=True)
                           | (~Q(type="holding") & Q(parent__isnull=False))),
                name="only_holding_is_root"),
        ]

    def clean(self):
        if self.type == NodeType.HOLDING:
            if self.parent_id:
                raise ValidationError("A holding is the root and cannot have a parent.")
            return
        if not self.parent_id or self.parent.type != PARENT_TYPE[self.type]:
            raise ValidationError("Invalid parent for this node type.")
        if self.parent.tenant_id != self.tenant_id:
            raise ValidationError("Parent belongs to another tenant.")

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self._state.adding:
            if self.parent_id:
                # Lock the parent so a move cannot change its path while we copy it
                self.parent = OrgNode.objects.select_for_update().get(pk=self.parent_id)
            self.clean()
            # The UUID exists before the insert, so the path needs no second query
            base = self.parent.path if self.parent_id else "/"
            self.path = f"{base}{self.id}/"
        else:
            old = OrgNode.objects.get(pk=self.pk)
            if (old.parent_id, old.tenant_id, old.type) != (self.parent_id, self.tenant_id, self.type):
                raise ValidationError("Use the move service to restructure the tree.")
            self.path = old.path
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name
