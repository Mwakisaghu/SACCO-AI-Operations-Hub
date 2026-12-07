"""ORM models. Importing this package registers every table on Base.metadata."""

from app.platform.models.ai import AIAnalysis
from app.platform.models.audit import AuditLog
from app.platform.models.deliverables import GeneratedReport
from app.platform.models.identity import (
    PasswordResetToken,
    Permission,
    Role,
    UserSession,
    role_permissions,
)
from app.platform.models.ingestion import ImportBatch, ImportProfile, ImportRow, OrganisationAgent, UploadedFile
from app.platform.models.operations import OperationRun
from app.platform.models.organisation import Organisation, SystemSetting
from app.platform.models.user import User, UserOrganisation

__all__ = [
    "AIAnalysis",
    "AuditLog",
    "GeneratedReport",
    "ImportBatch",
    "ImportProfile",
    "ImportRow",
    "OperationRun",
    "Organisation",
    "OrganisationAgent",
    "PasswordResetToken",
    "Permission",
    "Role",
    "SystemSetting",
    "UploadedFile",
    "User",
    "UserOrganisation",
    "UserSession",
    "role_permissions",
]
