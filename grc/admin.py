from django.contrib import admin

# Register your models here.
# from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import OrgNode, Record, Tenant, User


@admin.register(User)
class GRCUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("GRC", {"fields": ("tenant", "is_super_admin")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        (None, {"fields": ("email", "tenant", "is_super_admin")}),
    )


# @admin.register(OrgNode)
# class OrgNodeAdmin(admin.ModelAdmin):
#     list_display = ("name", "type", "tenant", "parent")
#     list_filter = ("tenant", "type")
#     search_fields = ("name",)

#     def get_readonly_fields(self, request, obj=None):
#         # Structure is set when a node is created. Restructuring goes through the move service.
#         if obj:
#             return ("tenant", "parent", "type", "path")
#         return ()

admin.site.register(Tenant)
admin.site.register(OrgNode)
admin.site.register(Record)