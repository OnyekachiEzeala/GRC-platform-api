from django.db import transaction
from django.db.models import TextField, Value
from django.db.models.functions import Concat, Substr

from .models import PARENT_TYPE, NodeType, OrgNode


class MoveNotAllowed(Exception):
    pass


@transaction.atomic
def move_node(node, new_parent):
    """
    Move `node` (and everything under it) beneath `new_parent`.

    Raises MoveNotAllowed if the move would create a cycle, cross tenants,
    or put the node under a parent of the wrong type. Runs in one transaction,
    so a failure leaves the tree untouched.
    """
    # Lock both rows in a fixed order (avoids deadlocks), and re-read them so
    # the checks below use the latest paths, not ones another move just changed.
    locked = {n.pk: n for n in
              OrgNode.objects.select_for_update().filter(pk__in=[node.pk, new_parent.pk]).order_by("pk")}
    node, new_parent = locked[node.pk], locked[new_parent.pk]

    if node.type == NodeType.HOLDING:
        raise MoveNotAllowed("A holding is the root and cannot be moved.")
    if new_parent.path.startswith(node.path):  # also true when new_parent is node itself
        raise MoveNotAllowed("A node cannot be moved under itself or its own descendants.")
    if new_parent.tenant_id != node.tenant_id:
        raise MoveNotAllowed("A node cannot be moved into another tenant.")
    if new_parent.type != PARENT_TYPE[node.type]:
        raise MoveNotAllowed(f"A {node.type} can only sit under a {PARENT_TYPE[node.type]}.")
    if node.parent_id == new_parent.pk:
        return node  # already there, nothing to do

    old_path = node.path
    new_path = f"{new_parent.path}{node.pk}/"

    OrgNode.objects.filter(pk=node.pk).update(parent=new_parent)
    # One statement rewrites the node and every descendant: swap the old prefix for the new one.
    OrgNode.objects.filter(tenant_id=node.tenant_id, path__startswith=old_path).update(
        path=Concat(Value(new_path), Substr("path", len(old_path) + 1), output_field=TextField())
    )
    node.refresh_from_db()
    return node