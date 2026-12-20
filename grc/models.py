import uuid

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q

from .managers import OrgNodeQuerySet, RecordQuerySet


class Tenant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)

    def __str__(self):
        return self.name


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    # Null only for platform staff such as the superuser you create with createsuperuser
    tenant = models.ForeignKey(Tenant, null=True, blank=True, on_delete=models.PROTECT)
    is_super_admin = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(tenant__isnull=False) | Q(is_superuser=True),
                name="non_superusers_need_tenant"),
        ]

    def clean(self):
        super().clean()
        if self.tenant_id is None and not self.is_superuser:
            raise ValidationError("Non-superusers must be associated with a tenant.")

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)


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