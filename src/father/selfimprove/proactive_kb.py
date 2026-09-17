"""Proactive KB core orchestrator facade: counter, queue, cron processing, answer pipeline."""

from __future__ import annotations

from src.father.selfimprove.counter import (
    increment_question_counter as increment_question_counter,
)
from src.father.selfimprove.proactive_kb_generation import (
    _get_business_context as _get_business_context,
)
from src.father.selfimprove.proactive_kb_generation import (
    generate_answer as generate_answer,
)
from src.father.selfimprove.proactive_kb_generation import (
    generate_answer_result as generate_answer_result,
)
from src.father.selfimprove.proactive_kb_generation import (
    strategy_for_item as strategy_for_item,
)
from src.father.selfimprove.proactive_kb_pipeline import (
    enqueue_proactive_kb as enqueue_proactive_kb,
)
from src.father.selfimprove.proactive_kb_pipeline import (
    process_proactive_kb_queue as process_proactive_kb_queue,
)
from src.father.selfimprove.proactive_kb_support import (
    _env_bool as _env_bool,
)
from src.father.selfimprove.proactive_kb_support import (
    _get_auto_threshold as _get_auto_threshold,
)
from src.father.selfimprove.proactive_kb_support import (
    _get_eligible_intents as _get_eligible_intents,
)
from src.father.selfimprove.proactive_kb_support import (
    _get_kb_validity_days as _get_kb_validity_days,
)
from src.father.selfimprove.proactive_kb_support import (
    _get_owner_by_bot_id as _get_owner_by_bot_id,
)
from src.father.selfimprove.proactive_kb_support import (
    _get_owner_id as _get_owner_id,
)
from src.father.selfimprove.proactive_kb_support import (
    _get_queue_ttl_days as _get_queue_ttl_days,
)
from src.father.selfimprove.proactive_kb_support import (
    _get_review_threshold as _get_review_threshold,
)
from src.father.selfimprove.proactive_kb_support import (
    _get_similarity_threshold as _get_similarity_threshold,
)
from src.father.selfimprove.proactive_kb_support import (
    _get_strategy as _get_strategy,
)
from src.father.selfimprove.proactive_kb_support import (
    _get_threshold as _get_threshold,
)
from src.father.selfimprove.proactive_kb_support import (
    _normalize_question_tokenized as _normalize_question_tokenized,
)
from src.father.selfimprove.proactive_kb_support import (
    _quality_gates_enabled as _quality_gates_enabled,
)
from src.father.selfimprove.proactive_kb_support import (
    find_similar_kb as find_similar_kb,
)
from src.father.selfimprove.proactive_kb_support import (
    merge_fields as merge_fields,
)
from src.father.selfimprove.review_ops import (
    _get_bot_config as _get_bot_config,
)
from src.father.selfimprove.review_ops import (
    _get_max_retry_hours as _get_max_retry_hours,
)
from src.father.selfimprove.review_ops import (
    _get_review_ttl_days as _get_review_ttl_days,
)
from src.father.selfimprove.review_ops import (
    _next_retry_delta as _next_retry_delta,
)
from src.father.selfimprove.review_ops import (
    expire_old_reviews as expire_old_reviews,
)

__all__ = [
    "increment_question_counter",
    "enqueue_proactive_kb",
    "process_proactive_kb_queue",
    "generate_answer",
    "generate_answer_result",
    "_get_business_context",
    "find_similar_kb",
    "merge_fields",
    "_normalize_question_tokenized",
    "_get_bot_config",
    "_get_max_retry_hours",
    "_get_review_ttl_days",
    "_next_retry_delta",
    "expire_old_reviews",
]
