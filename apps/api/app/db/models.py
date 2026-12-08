"""Import every model module so ``Base.metadata`` is complete (Alembic, tests)."""

from app.modules.applications import models as applications_models
from app.modules.companies import models as companies_models
from app.modules.identity import models as identity_models
from app.modules.jobs import models as jobs_models
from app.modules.profile import models as profile_models
from app.modules.sources import models as sources_models

__all__ = [
    "applications_models",
    "companies_models",
    "identity_models",
    "jobs_models",
    "profile_models",
    "sources_models",
]
