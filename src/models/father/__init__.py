"""Father models package - re-exports all model modules for backward compatibility."""

from src.models.base import Base
from src.models.father.ai_decision_models import (
    AiCostLog,
    AiDecision,
    AiDecisionLog,
    AiInsight,
)
from src.models.father.analytics_audit_models import (
    CrossBotAnalyticsDaily,
    CrossBotAuditLog,
    CrossBotPropagationLog,
    PrivacyControl,
)
from src.models.father.bot_models import (
    BotAnswer,
    BotDeployment,
    BotEvent,
    BotQuestion,
    BotRegistry,
)
from src.models.father.cohort_models import (
    CohortAssignmentTTL,
    CohortDefinition,
    CohortHealth,
    UserCohort,
    UserCohortHistory,
)
from src.models.father.conflict_ml_models import (
    ConflictModelRegistry,
    ConflictResolutionTraining,
)
from src.models.father.cross_bot_kb_models import (
    CrossBotConflict,
    CrossBotExperimentEntry,
    CrossBotKBEntry,
    CrossBotPattern,
    CrossBotQualityGate,
    CrossBotReviewQueue,
    MissingServiceCandidate,
)
from src.models.father.cross_template_models import (
    CrossBotExperiment,
    CrossBotRateLimitState,
    CrossTemplateBridge,
    CrossTemplateBridgeLog,
)
from src.models.father.evaluation_history import EvaluationHistory
from src.models.father.experiment_models import (
    BanditAllocationLog,
    BanditState,
    Experiment,
    ExperimentAssignment,
    ExperimentEvent,
    ExperimentResult,
    ExperimentVariant,
)
from src.models.father.feature_request_models import FeatureRequest
from src.models.father.golden_set_metadata import GoldenSetMetadata
from src.models.father.human_queue_models import (
    HumanTask,
    TaskPriority,
    TaskStatus,
)
from src.models.father.model_discovery_models import (
    ModelCatalogRow,
    ModelDiscoveryRunRow,
    ModelLifecycleEventRow,
)
from src.models.father.optimizer_models import (
    ModelRegistryRow,
    OptimizerChangeProposal,
    OptimizerConfig,
    PromptVersion,
)
from src.models.father.outcome_models import OutcomeMeasurement
from src.models.father.proactive_kb_models import (
    KBQualityGateLog,
    KBReviewAudit,
    KBReviewConfig,
    ProactiveKBConfig,
    ProactiveKBQueue,
    QuestionCounter,
)
from src.models.father.question_log_models import QuestionLog
from src.models.father.reporting_models import (
    AnalyticsAggregate,
    DailyReport,
    ExtensionLog,
    MonthlyReport,
    SupervisorReport,
)
from src.models.father.utils import FATHER_SCHEMA, rebind_father_schema

__all__ = [
    "Base",
    "FATHER_SCHEMA",
    "rebind_father_schema",
    # Bot models
    "BotQuestion",
    "BotAnswer",
    "BotRegistry",
    "BotDeployment",
    "BotEvent",
    # Reporting models
    "DailyReport",
    "AnalyticsAggregate",
    "MonthlyReport",
    "SupervisorReport",
    "ExtensionLog",
    # AI Decision models
    "AiInsight",
    "AiDecision",
    "AiCostLog",
    "AiDecisionLog",
    # Feature request
    "FeatureRequest",
    # Question log
    "QuestionLog",
    # Experiment models
    "Experiment",
    "ExperimentVariant",
    "ExperimentAssignment",
    "ExperimentEvent",
    "ExperimentResult",
    "BanditState",
    "BanditAllocationLog",
    # Proactive KB models
    "QuestionCounter",
    "ProactiveKBQueue",
    "ProactiveKBConfig",
    "KBReviewAudit",
    "KBQualityGateLog",
    "KBReviewConfig",
    # Cross-bot KB models
    "CrossBotPattern",
    "MissingServiceCandidate",
    "CrossBotKBEntry",
    "CrossBotExperimentEntry",
    "CrossBotConflict",
    "CrossBotQualityGate",
    "CrossBotReviewQueue",
    # Cross-template models
    "CrossTemplateBridge",
    "CrossTemplateBridgeLog",
    "CrossBotExperiment",
    "CrossBotRateLimitState",
    # Conflict/ML models
    "ConflictResolutionTraining",
    "ConflictModelRegistry",
    # Analytics/Audit models
    "CrossBotAnalyticsDaily",
    "PrivacyControl",
    "CrossBotPropagationLog",
    "CrossBotAuditLog",
    # Optimizer models
    "PromptVersion",
    "OptimizerConfig",
    "OptimizerChangeProposal",
    "ModelRegistryRow",
    # Model Discovery models (SI-6/7-v1-4)
    "ModelCatalogRow",
    "ModelDiscoveryRunRow",
    "ModelLifecycleEventRow",
    # Golden Set models
    "GoldenSetMetadata",
    # Cohort models
    "CohortDefinition",
    "UserCohort",
    "UserCohortHistory",
    "CohortHealth",
    "CohortAssignmentTTL",
    # Outcome models
    "OutcomeMeasurement",
    # Evaluation history
    "EvaluationHistory",
    # Human Queue models (BotOps Phase 2)
    "HumanTask",
    "TaskPriority",
    "TaskStatus",
]
