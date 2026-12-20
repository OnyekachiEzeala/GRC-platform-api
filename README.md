# GRC Platform: Organizational Hierarchy and Tenancy

A multi-tenant backend for a Governance, Risk and Compliance (GRC) platform, built with **Django**, **Django REST Framework** and **PostgreSQL**.

> **Challenge selected: Challenge 1, "Organizational hierarchy and tenancy".**
> This repository implements only that challenge. The other challenges in the exercise were not attempted.

---

## Table of contents

1. [The challenge](#1-the-challenge)
2. [How the brief maps to the code](#2-how-the-brief-maps-to-the-code)
3. [Tech stack](#3-tech-stack)
4. [Why PostgreSQL](#4-why-postgresql)
5. [Project structure](#5-project-structure)
6. [Data model](#6-data-model)
7. [Storing the tree: materialized path](#7-storing-the-tree-materialized-path)
8. [Tenant isolation](#8-tenant-isolation)
9. [The reusable tenant manager](#9-the-reusable-tenant-manager)
10. [Moving a node](#10-moving-a-node)
11. [API reference](#11-api-reference)
12. [Roles and permissions](#12-roles-and-permissions)
13. [Setup and running](#13-setup-and-running)
14. [Trying the API in Swagger](#14-trying-the-api-in-swagger)
15. [Tests](#15-tests)
16. [Design decisions and trade-offs](#16-design-decisions-and-trade-offs)

---

## 1. The challenge

A new customer, **Apex Holdings**, has subsidiaries. Each subsidiary has branches, each branch has divisions, each division has departments, and each department has units. Apex's super admin must be able to create and edit this tree. Every business record in the GRC (risks, controls, audits, incidents) must belong to exactly one node in the tree, and users must never see another tenant's data.

The brief asks for four things:

1. Design the models for the hierarchy, show how the tree is stored, and justify the choice.
2. An endpoint that returns a node and all of its descendants.
3. An endpoint that moves a department from one division to another, rejecting moves that would put a node under itself or into another tenant.
4. A reusable manager that restricts any queryset to the current user's tenant and optionally to a chosen node and its descendants.

---

## 2. How the brief maps to the code

| Requirement                              | Where it lives                                                                                           |
| ---------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| 1. Models and tree storage               | `grc/models.py` (`OrgNode`, `Record`, `Tenant`, `User`) and the migrations in `grc/migrations/`          |
| 2. Node plus descendants endpoint        | `GET /api/nodes/<id>/tree/`: `OrgNodeTreeView` in `grc/views.py`, `build_tree()` in `grc/serializers.py` |
| 3. Move endpoint with rejection rules    | `POST /api/nodes/<id>/move/`: `OrgNodeMoveView` in `grc/views.py`, `move_node()` in `grc/services.py`    |
| 4. Reusable tenant manager               | `grc/managers.py` (`TenantQuerySet`), attached in `grc/models.py`                                        |
| Super admin creates and edits the tree   | `POST /api/nodes/`, `PATCH /api/nodes/<id>/`, `grc/permissions.py`                                       |
| Every record belongs to exactly one node | `Record.node` (non-null FK), `PROTECT`, composite FK, `/api/records/`                                    |
| Users never see another tenant's data    | See [Tenant isolation](#8-tenant-isolation)                                                              |

---

## 3. Tech stack

| Component    | Choice                        |
| ------------ | ----------------------------- |
| Language     | Python 3.10+                  |
| Framework    | Django 6.1.4                  |
| API          | Django REST Framework         |
| API docs     | drf-spectacular (Swagger UI)  |
| Database     | PostgreSQL (`psycopg` driver) |
| Primary keys | UUIDs                         |

---

## 4. Why PostgreSQL

The design leans on database features, not only on application code, so the choice of database matters here.

| Need                                          | How PostgreSQL helps                                                                                                                                                                                                                                                                                                         |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Tenant integrity enforced by the database** | Composite foreign keys such as `(node_id, tenant_id) -> (id, tenant_id)` make it impossible to store a record, or a child node, pointing at another tenant's node, even if application code has a bug. Django's ORM has no composite foreign key field, so these are added in a hand-written migration using PostgreSQL SQL. |
| **Safe concurrent moves**                     | `SELECT ... FOR UPDATE` row locks let `move_node()` serialize competing moves and node creation under the same parent. SQLite ignores row locking, so this safety net only exists on a real server database.                                                                                                                 |
| **Atomic subtree rewrite**                    | Moving a branch rewrites every descendant path in one `UPDATE` inside one transaction. PostgreSQL's MVCC transactions make that all-or-nothing.                                                                                                                                                                              |
| **Partial unique indexes**                    | "One holding per tenant" is a unique constraint with a `WHERE` condition.                                                                                                                                                                                                                                                    |
| **Native `uuid` type**                        | UUID primary keys are stored compactly and indexed efficiently.                                                                                                                                                                                                                                                              |
| **Unbounded `text`**                          | Materialized paths are stored as `text`, with no length limit to hit.                                                                                                                                                                                                                                                        |
| **Prefix index support**                      | A `text_pattern_ops` index makes `path LIKE 'prefix%'` index-friendly.                                                                                                                                                                                                                                                       |
| **Room to grow**                              | Recursive CTEs and the `ltree` extension are available if the tree model ever changes.                                                                                                                                                                                                                                       |

A single-file database such as SQLite would run the application code, but it would silently skip the locking and the composite foreign keys, which are the parts that make the tenancy guarantees real.

---

## 5. Project structure

```
GRC platform/
├── manage.py
├── config/                  # Django project (settings, root urls)
│   ├── settings.py
│   └── urls.py
└── grc/                     # The application
    ├── models.py            # Tenant, User, OrgNode, Record
    ├── managers.py          # TenantQuerySet: the reusable tenant manager
    ├── services.py          # move_node(): the move logic
    ├── permissions.py       # Role and ownership rules
    ├── serializers.py       # Input/output shapes, build_tree()
    ├── views.py             # API endpoints
    ├── urls.py              # Route table
    ├── admin.py             # Django admin registration
    ├── migrations/
    │   ├── 0001_initial.py          # Generated by Django
    │   └── 0002_tenant_integrity.py # Hand-written: composite foreign keys
    ├── tests.py             # Tenant manager tests (also holds make_tree helper)
    ├── tests_api.py         # Descendants endpoint tests
    ├── tests_move.py        # Move service and endpoint tests
    ├── tests_access.py      # Roles, node create/edit, users, /me
    └── tests_records.py     # Records: one-node rule and ownership
```

---

## 6. Database model

```mermaid
erDiagram
    TENANT ||--o{ USER : "has"
    TENANT ||--o{ ORG_NODE : "owns"
    ORG_NODE ||--o{ ORG_NODE : "parent of"
    ORG_NODE ||--o{ RECORD : "holds"
    USER |o--o{ RECORD : "created"

    TENANT { uuid id PK }
    USER { uuid id PK
           uuid tenant_id FK "null for platform staff"
           bool is_super_admin }
    ORG_NODE { uuid id PK
               uuid tenant_id FK
               uuid parent_id FK "null only for the holding"
               string type
               text path }
    RECORD { uuid id PK
             uuid tenant_id FK
             uuid node_id FK "required"
             uuid created_by FK
             string category }
```

### Tables

| Model     | Purpose                            | Key points                                                                                                                                                                                  |
| --------- | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Tenant`  | A customer, such as Apex Holdings  | The unit of data isolation                                                                                                                                                                  |
| `User`    | Extends Django's `AbstractUser`    | Unique email. `tenant` is null only for platform staff. `is_super_admin` marks a tenant administrator. A database check constraint requires a tenant unless the user is a Django superuser. |
| `OrgNode` | One box in the tree                | Single table for all six levels, told apart by `type`                                                                                                                                       |
| `Record`  | A risk, control, audit or incident | One table with a `category` column. Always attached to exactly one node.                                                                                                                    |

### Node types and allowed parents

```
holding  ->  subsidiary  ->  branch  ->  division  ->  department  ->  unit
(root)
```

Each type has exactly one allowed parent type. The holding is the root and has no parent. A tenant has at most one holding. Apex Holdings is both a `Tenant` row (the ownership boundary) and a `holding` node (so records can attach to the top of the tree).

### Constraints on `OrgNode`

| Constraint               | Rule                                                                         |
| ------------------------ | ---------------------------------------------------------------------------- |
| `node_id_tenant_uniq`    | `(id, tenant)` is unique. This is the target for the composite foreign keys. |
| `node_tenant_path_uniq`  | `(tenant, path)` is unique                                                   |
| `one_holding_per_tenant` | Partial unique index: one holding node per tenant                            |
| `only_holding_is_root`   | Check: the holding has no parent, and everything else has one                |

### Example: how the tree is stored

| id   | tenant | parent | type       | name          | path                  |
| ---- | ------ | ------ | ---------- | ------------- | --------------------- |
| `A1` | Apex   | none   | holding    | Apex Holdings | `/A1/`                |
| `B2` | Apex   | `A1`   | subsidiary | Apex Bank     | `/A1/B2/`             |
| `C3` | Apex   | `B2`   | branch     | Lagos Branch  | `/A1/B2/C3/`          |
| `D4` | Apex   | `C3`   | division   | Retail        | `/A1/B2/C3/D4/`       |
| `E5` | Apex   | `D4`   | department | Cards         | `/A1/B2/C3/D4/E5/`    |
| `F6` | Apex   | `E5`   | unit       | Fraud Desk    | `/A1/B2/C3/D4/E5/F6/` |

(In the real database the ids are UUIDs, so each path segment is 36 characters plus a slash.)

---

## 7. Storing the tree: materialized path

Each node stores its own full address: its ancestors' IDs joined by slashes, ending with a trailing slash. A node's `parent` column is the source of truth for the structure, and `path` is a derived column that makes subtree queries fast.

**Finding a node and all its descendants** is one indexed range scan:

```sql
SELECT * FROM grc_orgnode
WHERE tenant_id = :tenant AND path LIKE '/A1/B2/C3/D4/%';
```

### Why not the alternatives

| Approach                            | Reads                                 | Moves                                                   | Why it was not chosen                                                                           |
| ----------------------------------- | ------------------------------------- | ------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| **Adjacency list** (parent id only) | Needs a recursive query for a subtree | One row changes                                         | Subtree reads, the most common query, need recursion                                            |
| **Nested sets**                     | Fast                                  | Renumbers a large part of the table, with heavy locking | Poor write behaviour, painful under concurrency                                                 |
| **Closure table**                   | Fast                                  | Rewrites many rows in a second table                    | Extra table to keep consistent, and move cost grows with subtree size times depth               |
| **`ltree` extension**               | Fast                                  | Single update                                           | Needs the extension enabled, and labels cannot contain hyphens, so UUIDs would need re-encoding |
| **Materialized path** (chosen)      | One indexed prefix scan               | One `UPDATE` rewrites the subtree's paths               | Paths must be rewritten on move, which is handled in one transaction                            |

The hierarchy is fixed at six levels, so paths stay short (at most 6 x 37 = 222 characters). The tree is read far more often than it is restructured, which favours this model.

### Details that make it work

- **Trailing slash.** Paths end with `/`, so `/a/b/` can never accidentally match a sibling such as `/a/bc/`.
- **UUID keys.** The id exists before the insert, so a new node's path is computed in Python and saved in a single query.
- **Parent lock on create.** Creating a node locks its parent row, so the parent cannot be moved while its path is being copied.
- **Structure is protected.** `OrgNode.save()` refuses to change `parent`, `tenant` or `type` on an existing node. Restructuring must go through the move service.

---

## 8. Tenant isolation

Isolation is enforced in layers, so no single bug can leak data.

| Layer                                       | What it does                                                                                                                         |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| **1. Tenant comes from the logged-in user** | The tenant of a new node, record or user is never read from the request body.                                                        |
| **2. The tenant manager**                   | Every API query goes through `.for_user(request.user)`, which filters by the caller's tenant.                                        |
| **3. Tenant-scoped input fields**           | A `parent` or `node` in a request is looked up through the manager, so another tenant's node is rejected.                            |
| **4. Service-level checks**                 | `move_node()` re-checks the tenant itself.                                                                                           |
| **5. Database constraints**                 | Composite foreign keys refuse cross-tenant rows even if all of the above were bypassed.                                              |
| **6. Non-revealing errors**                 | Another tenant's objects return **404**, not 403, so their existence is not revealed.                                                |
| **7. Safe defaults for outsiders**          | Anonymous users, and users with no tenant (platform staff), get empty results from the manager. "No tenant" never means "no filter". |

The Django admin is the one deliberate exception: platform staff can see everything there. Keep those accounts few and protected.

---

## 9. The reusable tenant manager

`grc/managers.py` defines `TenantQuerySet`. Any model with a `tenant` field and a path to a node can use it by setting one attribute:

```python
class OrgNodeQuerySet(TenantQuerySet):
    path_lookup = "path"          # OrgNode stores its own path

class RecordQuerySet(TenantQuerySet):
    path_lookup = "node__path"    # Record reaches the path through its node
```

Usage:

```python
OrgNode.objects.for_user(request.user)                       # the user's whole tenant
OrgNode.objects.for_user(request.user, node=division)        # that node and its descendants
Record.objects.for_user(request.user, node=division).filter(category="risks")
```

Behaviour:

- Always filters by the user's tenant first. The optional subtree filter is added on top.
- A `node` from another tenant matches nothing (an empty result, not an error).
- Anonymous users and users with `tenant = NULL` get `.none()`.
- It returns a normal queryset, so it chains with any other filter.

> **Note:** `Model.objects` is the unrestricted manager, so views must remember to call `.for_user(...)`. This keeps the Django admin and tests simple.

---

## 10. Moving a node

`move_node(node, new_parent)` in `grc/services.py` runs in one transaction:

1. **Lock and re-read** the node and the new parent in a fixed order (sorted by id). This serializes competing moves, avoids deadlocks, and means the checks use the latest paths.
2. **Validate:**
   - A holding cannot be moved.
   - **Cycle check:** if the new parent's path starts with the node's path, the target is the node itself or one of its descendants, so the move is rejected.
   - **Tenant check:** the new parent must be in the same tenant.
   - **Type check:** the new parent must be the correct type (a department needs a division).
3. **No-op** if the node is already under that parent.
4. **Rewrite the paths** with one statement, swapping the old prefix for the new one:

```python
OrgNode.objects.filter(tenant_id=node.tenant_id, path__startswith=old_path).update(
    path=Concat(Value(new_path), Substr("path", len(old_path) + 1), output_field=TextField())
)
```

Records need no change because they reference the node's id, which never changes.

The endpoint is generic: it moves any non-holding node under a parent of the correct type. Moving a department under a division is the case in the brief.

---

## 11. API reference

Interactive docs: **`/api/docs/`** (Swagger UI), schema at `/api/schema/`.

### Endpoints

| Method and URL               | Who                                    | Purpose                                                                                                      |
| ---------------------------- | -------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| `GET /api/me/`               | Any logged-in user                     | Key details of the current user: tenant, role, `can_edit_tree`                                               |
| `POST /api/users/`           | Tenant super admin, platform superuser | Create a user. Tenant admins always create inside their own tenant. A platform superuser must pass `tenant`. |
| `GET /api/nodes/`            | Any logged-in user                     | Flat list of the tenant's nodes (handy for finding ids)                                                      |
| `POST /api/nodes/`           | Tenant super admin                     | Create a node                                                                                                |
| `GET /api/nodes/<id>/`       | Any logged-in user                     | One node                                                                                                     |
| `PATCH /api/nodes/<id>/`     | Tenant super admin                     | Rename a node (only `name` is editable)                                                                      |
| `GET /api/nodes/<id>/tree/`  | Any logged-in user                     | **Challenge 2:** the node and all descendants, nested                                                        |
| `POST /api/nodes/<id>/move/` | Tenant super admin                     | **Challenge 3:** move a node under a new parent                                                              |
| `GET /api/records/`          | Any logged-in user                     | Tenant's records. Filters: `?node=<id>` (node and descendants), `?category=risks`                            |
| `POST /api/records/`         | Any user in a tenant                   | Create a record on exactly one node                                                                          |
| `GET /api/records/<id>/`     | Any logged-in user                     | One record                                                                                                   |
| `PATCH /api/records/<id>/`   | Record creator, or tenant super admin  | Edit a record. Moving it to another node is super admin only.                                                |

## 12. Roles and permissions

| Action                            | Regular user           | Tenant super admin | Platform superuser (no tenant) |
| --------------------------------- | ---------------------- | ------------------ | ------------------------------ |
| Read nodes, trees, records        | Own tenant             | Own tenant         | Nothing through the API        |
| Create, rename or move tree nodes | No                     | Yes                | No                             |
| Create users                      | No                     | In own tenant      | In any tenant (must name it)   |
| Create records                    | Yes                    | Yes                | No                             |
| Edit a record                     | Only ones they created | Any in the tenant  | No                             |
| Move a record to another node     | No                     | Yes                | No                             |
| Django admin (`/admin/`)          | No                     | No                 | Yes                            |

Notes:

- A **platform superuser** is a Django superuser with no tenant, created with `createsuperuser`. It works through the Django admin, not the tenant API.
- Users created through the API never get `is_staff` or `is_superuser`, so they cannot reach the admin, and a tenant admin cannot create a platform superuser.
- Records with no creator (for example created in the admin, or whose creator was later deleted) can only be edited by a tenant super admin.

---

## 13. Setup and running

### Prerequisites

- Python 3.10 or newer
- PostgreSQL installed and running (with a user that can create databases)

### Steps

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install django djangorestframework drf-spectacular "psycopg[binary]"

# 3. Create the database
psql -U postgres -c "CREATE DATABASE grc_platform;"
```

### Settings (`config/settings.py`)

```python
INSTALLED_APPS = [
    # ...Django defaults...
    "rest_framework",
    "drf_spectacular",     # required, or Swagger fails with TemplateDoesNotExist
    "grc",
]

AUTH_USER_MODEL = "grc.User"   # must be set before the first migrate

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "grc_platform",
        "USER": "postgres",
        "PASSWORD": "your-password",
        "HOST": "localhost",
        "PORT": "5432",        # match the port of the server you created the database on
    }
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "GRC Platform API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}
```

For anything beyond local development, read the database password and secret key from environment variables instead of committing them.

### Root URLs (`config/urls.py`)

```python
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/", include("grc.urls")),
]
```

### Migrations

```bash
python manage.py makemigrations grc
python manage.py makemigrations grc --empty -n tenant_integrity
```

Replace the contents of the generated `tenant_integrity` migration with the composite foreign keys, then apply:

```python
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
```

```bash
python manage.py migrate
```

### First run

```bash
python manage.py createsuperuser     # platform staff: no tenant is asked for
python manage.py runserver
```

Then in the Django admin (`/admin/`):

1. Create a **Tenant** (for example "Apex Holdings").
2. Create a **User** in that tenant with **is super admin** ticked. This is the tenant administrator.
3. Use that user, through the API, to build the tree, create regular users and add records.

---

## 14. Trying the API in Swagger

1. Open `http://127.0.0.1:8000/api/docs/`.
2. Click **Authorize**, and under **basicAuth** enter a tenant user's username and password. Do not use `cookieAuth`. Swagger does not send the CSRF token that POST requests need.
3. Call `GET /api/me/` first to confirm which tenant and role you are acting as.
4. Build the tree with `POST /api/nodes/`, then explore `GET /api/nodes/<id>/tree/`, `POST /api/nodes/<id>/move/` and `/api/records/`.

> **Gotcha:** if your browser is also logged in to the Django admin, the admin session cookie wins over the Swagger credentials, and `/api/me/` will show the platform superuser. Log out of the admin, or use a private window. To test several roles at once, use a separate private window per user.

Basic authentication is for development and testing only. A real deployment would use token or JWT authentication over HTTPS.

---

## 15. Tests

| File               | What it covers                                                                                                                                                    |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `tests.py`         | The tenant manager: tenant filtering, subtree filtering, sibling nodes not leaking, other tenants' nodes returning nothing, users without a tenant seeing nothing |
| `tests_api.py`     | The descendants endpoint: nesting, ancestors excluded, 404 across tenants, query count that does not grow with tree size                                          |
| `tests_move.py`    | Moving: paths rewritten for the node and descendants, other nodes untouched, records follow, and the cycle, cross-tenant, wrong-type and holding rejections       |
| `tests_access.py`  | Roles: node creation and renaming, user creation rules, the `/me` endpoint, an end-to-end flow with real logins                                                   |
| `tests_records.py` | The one-node rule, record ownership, admin-only reassignment, and filtering records by subtree and category                                                       |

Run them with:

```bash
python manage.py test grc
```

Django creates a temporary test database, so the PostgreSQL user needs permission to create databases. Run the suite against PostgreSQL so the hand-written constraints migration is exercised.

---

## 16. Design decisions and trade-offs

| Decision                                        | Reasoning                                                                                          | Trade-off                                                                                               |
| ----------------------------------------------- | -------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| **Materialized path**                           | One indexed query for any subtree, and a single `UPDATE` for a move                                | Paths must be rewritten on move, handled atomically                                                     |
| **Single `OrgNode` table**                      | Six levels share one shape, so a type column is simpler than six tables                            | Type rules are enforced in code (`PARENT_TYPE`) rather than by the schema                               |
| **Holding as a real node, plus a `Tenant` row** | Records can attach to the top of the tree, and the tree has one consistent root                    | Two rows represent "Apex", with different jobs: ownership versus structure                              |
| **UUID primary keys**                           | Not guessable, and available before insert so the path needs no second query                       | Larger than integers, and longer paths                                                                  |
| **One `Record` table with a `category`**        | The four record types share their shape, so one table and one endpoint set serve all of them       | Types cannot have their own columns (risk score, audit date). Use separate tables if they will diverge. |
| **Tenant admin as a flag on `User`**            | Simple to reason about                                                                             | No finer-grained roles                                                                                  |
| **404 instead of 403 for other tenants**        | Does not reveal that an object exists                                                              | Slightly less informative errors                                                                        |
| **No default tenant scoping on `objects`**      | Admin and tests need unscoped access                                                               | Views must remember `.for_user(...)`                                                                    |
| **Structure frozen after creation**             | Stops direct edits that would leave stored paths wrong                                             | Restructuring needs the move endpoint                                                                   |
| **Database constraints plus code checks**       | The database enforces the key rules even if code is bypassed (bulk operations, shell, future bugs) | Composite foreign keys need raw SQL in a migration                                                      |
