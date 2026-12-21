import uuid

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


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
