"""Import every model module so ``Base.metadata`` is complete (Alembic, tests)."""

from app.modules.applications import models as applications_models
from app.modules.companies import models as companies_models
from app.modules.files import models as files_models
from app.modules.identity import models as identity_models
from app.modules.jobs import models as jobs_models
from app.modules.messages import models as messages_models
from app.modules.profile import models as profile_models
from app.modules.resumes import models as resumes_models
from app.modules.sources import models as sources_models

__all__ = [
    "applications_models",
    "companies_models",
    "files_models",
    "identity_models",
    "jobs_models",
    "messages_models",
    "profile_models",
    "resumes_models",
    "sources_models",
]
