"""Bronze layer, domain itlr: projected Postgres tables from web/ (the recommender's app DB)."""
from .bronze import _bronze_asset

GROUP = "itlr"
GROUP_NAME = "itlr_bronze"  # tách khỏi group "bronze" -> reload_data (Olist) không đụng vào

ITLR_TABLES = {
    "bronze_itlr_course": ("courses", "item_id, category"),
    "bronze_itlr_enrollment": ("enrollments", "user_id, course_id, status, updated_at"),
    "bronze_itlr_lesson": ("lessons", "id, course_id"),
    "bronze_itlr_lesson_progress": ("lesson_progress", "user_id, lesson_id, completed_at"),
    # users: chứa email (PII), không có downstream nào cần gì ngoài user_id -> bỏ qua
}

globals().update({
    name: _bronze_asset(name, GROUP, table, resource_key="postgres_io_manager", group_name=GROUP_NAME, columns=columns)
    for name, (table, columns) in ITLR_TABLES.items()
})
