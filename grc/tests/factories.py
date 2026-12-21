"""Shared helpers for building test data."""
from grc.models import OrgNode


def make_tree(tenant, prefix):
    chain, parent = {}, None
    for t in ["holding", "subsidiary", "branch", "division", "department", "unit"]:
        parent = OrgNode.objects.create(tenant=tenant, type=t, name=f"{prefix}-{t}", parent=parent)
        chain[t] = parent
    return chain
