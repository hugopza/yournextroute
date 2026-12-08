"""Import every model module so ``Base.metadata`` is complete (Alembic, tests)."""

from app.modules.identity import models as identity_models
from app.modules.profile import models as profile_models

__all__ = ["identity_models", "profile_models"]
