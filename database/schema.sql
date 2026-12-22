-- Initial logical SQLite schema. Evolve through Alembic migrations.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS courses (
 id TEXT PRIMARY KEY, course_code TEXT, title TEXT NOT NULL,
 institution TEXT NOT NULL DEFAULT 'Massachusetts Institute of Technology',
 edition TEXT, academic_year TEXT, original_url TEXT NOT NULL,
 description TEXT, imported_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS syllabus_items (
 id TEXT PRIMARY KEY, course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
 parent_id TEXT REFERENCES syllabus_items(id) ON DELETE CASCADE,
 item_type TEXT NOT NULL, title TEXT NOT NULL, description TEXT,
 sequence_number INTEGER, source_url TEXT, original_deadline TEXT,
 personal_scheduled_date TEXT, completion_status TEXT NOT NULL DEFAULT 'not_started',
 source_metadata_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assignments (
 id TEXT PRIMARY KEY, course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
 syllabus_item_id TEXT REFERENCES syllabus_items(id) ON DELETE SET NULL,
 title TEXT NOT NULL, instructions TEXT, sequence_number INTEGER,
 original_deadline TEXT, personal_deadline TEXT, rubric_resource_id TEXT,
 solution_resource_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resources (
 id TEXT PRIMARY KEY, course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
 syllabus_item_id TEXT REFERENCES syllabus_items(id) ON DELETE SET NULL,
 assignment_id TEXT REFERENCES assignments(id) ON DELETE SET NULL,
 title TEXT NOT NULL, resource_type TEXT NOT NULL, original_url TEXT,
 local_relative_path TEXT, mime_type TEXT, size_bytes INTEGER, sha256 TEXT,
 download_status TEXT NOT NULL DEFAULT 'discovered', license_name TEXT,
 license_url TEXT, attribution_text TEXT, license_notice_source_url TEXT,
 retrieved_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS submissions (
 id TEXT PRIMARY KEY, assignment_id TEXT NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
 original_filename TEXT NOT NULL, local_relative_path TEXT NOT NULL,
 mime_type TEXT, size_bytes INTEGER, submitted_at TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'submitted', extracted_text_path TEXT, notes TEXT
);

-- AI-assisted evaluations (migration 0009, docs/specs/grading.md section 5). Immutable
-- records; a reassessment is a new row that points to the one it replaces. RESTRICT keys
-- (decision G10): evaluations are never erased by a cascade. The `submissions` table above
-- is the original draft; the migrated table is in migration 0005.
CREATE TABLE IF NOT EXISTS evaluations (
 id TEXT PRIMARY KEY, submission_id TEXT NOT NULL REFERENCES submissions(id) ON DELETE RESTRICT,
 state TEXT NOT NULL CHECK (state IN ('completed', 'failed')),
 mode TEXT NOT NULL CHECK (mode IN ('rubric_based', 'provisional')),
 basis_rubric INTEGER NOT NULL, basis_solution INTEGER NOT NULL, basis_independent INTEGER NOT NULL,
 provisional INTEGER NOT NULL, provisional_reasons_json TEXT NOT NULL, notes_json TEXT NOT NULL,
 source_confidence TEXT, model_confidence TEXT, confidence TEXT,
 total_marks REAL, max_marks REAL,
 verdict_summary_json TEXT, summary_md TEXT, strengths_json TEXT NOT NULL, improvements_json TEXT NOT NULL,
 structure_json TEXT NOT NULL, structure_source TEXT NOT NULL, inputs_json TEXT NOT NULL, packet_hash TEXT,
 context_note TEXT, supersedes_evaluation_id TEXT REFERENCES evaluations(id) ON DELETE RESTRICT,
 reassessment_reason TEXT, prompt_version TEXT NOT NULL, provider_kind TEXT, model TEXT,
 operation_ids_json TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER,
 error_code TEXT, error_message TEXT, validation_errors_json TEXT, raw_output TEXT,
 created_at TEXT NOT NULL,
 CHECK (total_marks IS NULL OR (total_marks >= 0 AND max_marks IS NOT NULL AND total_marks <= max_marks))
);

CREATE TABLE IF NOT EXISTS evaluation_items (
 id TEXT PRIMARY KEY, evaluation_id TEXT NOT NULL REFERENCES evaluations(id) ON DELETE RESTRICT,
 sequence INTEGER NOT NULL, key TEXT NOT NULL, question_key TEXT NOT NULL, part_key TEXT,
 level TEXT NOT NULL CHECK (level IN ('question', 'part')), graded INTEGER NOT NULL,
 verdict TEXT, marks REAL, max_marks REAL, answer_found INTEGER, rationale_md TEXT,
 correct_aspects_json TEXT NOT NULL, issues_json TEXT NOT NULL, criteria_json TEXT NOT NULL,
 solution_comparison TEXT, references_json TEXT NOT NULL,
 strengths_json TEXT NOT NULL, improvements_json TEXT NOT NULL,
 model_confidence TEXT, uncertainty_md TEXT, ambiguous_question INTEGER NOT NULL,
 suspected_instructions INTEGER NOT NULL, alternative_method INTEGER NOT NULL,
 operation_id TEXT, attempts INTEGER,
 CHECK (marks IS NULL OR (marks >= 0 AND max_marks IS NOT NULL AND marks <= max_marks))
);

-- Append-only review actions on evaluations (migration 0010). A review never changes
-- the evaluation; its state is the latest action. RESTRICT key (decision G10).
CREATE TABLE IF NOT EXISTS evaluation_reviews (
 id TEXT PRIMARY KEY, evaluation_id TEXT NOT NULL REFERENCES evaluations(id) ON DELETE RESTRICT,
 sequence INTEGER NOT NULL UNIQUE,
 action TEXT NOT NULL CHECK (action IN ('accepted', 'challenged', 'dismissed')),
 previous_state TEXT NOT NULL CHECK (previous_state IN ('unreviewed', 'accepted', 'challenged', 'dismissed')),
 comment TEXT, item_challenges_json TEXT NOT NULL, created_at TEXT NOT NULL
);

-- Shared FileStore (#29, migration 0002). resources.local_relative_path/mime_type/sha256
-- and submissions.local_relative_path above are superseded by a file_id that points here
-- (docs/specs/file-ingestion.md section 4); they change when those features are built.
CREATE TABLE IF NOT EXISTS stored_files (
 id TEXT PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE CHECK (length(sha256) = 64),
 size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0), detected_mime TEXT,
 detected_kind TEXT NOT NULL, storage_relpath TEXT NOT NULL, created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS file_references (
 id TEXT PRIMARY KEY, file_id TEXT NOT NULL REFERENCES stored_files(id) ON DELETE RESTRICT,
 owner_type TEXT NOT NULL, owner_id TEXT NOT NULL, original_filename TEXT, declared_mime TEXT,
 created_at TEXT NOT NULL, UNIQUE (file_id, owner_type, owner_id)
);

CREATE TABLE IF NOT EXISTS audit_events (
 id TEXT PRIMARY KEY, event_type TEXT NOT NULL, entity_type TEXT, entity_id TEXT,
 event_data_json TEXT, created_at TEXT NOT NULL
);

-- Metadata only: never prompts, documents, generated text or keys (docs/AI.md).
CREATE TABLE IF NOT EXISTS ai_operations (
 id TEXT PRIMARY KEY, task TEXT NOT NULL, feature_ref TEXT, provider_kind TEXT, is_local INTEGER,
 model_requested TEXT, model_served TEXT, settings_json TEXT NOT NULL,
 started_at TEXT NOT NULL, finished_at TEXT NOT NULL, latency_ms INTEGER,
 outcome TEXT NOT NULL CHECK (outcome IN ('succeeded', 'failed')), error_kind TEXT, error_message TEXT,
 stop_reason TEXT, stop_reason_raw TEXT, provider_request_id TEXT,
 input_tokens INTEGER, output_tokens INTEGER, usage_json TEXT,
 cost_estimate REAL, cost_currency TEXT, price_table_version TEXT
);

-- Generated summaries, stored apart from the material; regeneration adds rows.
CREATE TABLE IF NOT EXISTS resource_summaries (
 id TEXT PRIMARY KEY, resource_id TEXT NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
 extraction_id TEXT REFERENCES extractions(id) ON DELETE SET NULL, extraction_status TEXT NOT NULL,
 source_partial INTEGER NOT NULL, source_char_count INTEGER NOT NULL,
 chunk_count INTEGER NOT NULL CHECK (chunk_count >= 1), text TEXT NOT NULL CHECK (length(text) > 0),
 prompt_version TEXT NOT NULL, provider_kind TEXT NOT NULL, model TEXT NOT NULL,
 operation_ids_json TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER,
 created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_syllabus_course_sequence ON syllabus_items(course_id, sequence_number);
CREATE INDEX IF NOT EXISTS idx_assignments_course ON assignments(course_id);
CREATE INDEX IF NOT EXISTS idx_resources_course_type ON resources(course_id, resource_type);
CREATE INDEX IF NOT EXISTS idx_submissions_assignment ON submissions(assignment_id, submitted_at);
CREATE INDEX IF NOT EXISTS idx_evaluations_submission_created ON evaluations(submission_id, created_at);
CREATE INDEX IF NOT EXISTS idx_evaluation_items_evaluation ON evaluation_items(evaluation_id, sequence);
CREATE INDEX IF NOT EXISTS idx_evaluation_reviews_evaluation ON evaluation_reviews(evaluation_id, sequence);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_events(created_at);
CREATE INDEX IF NOT EXISTS idx_resource_summaries_resource_created ON resource_summaries(resource_id, created_at);
CREATE INDEX IF NOT EXISTS idx_ai_operations_started ON ai_operations(started_at);
CREATE INDEX IF NOT EXISTS idx_ai_operations_task_started ON ai_operations(task, started_at);
CREATE INDEX IF NOT EXISTS ix_file_references_file_id ON file_references(file_id);
CREATE INDEX IF NOT EXISTS idx_file_references_owner ON file_references(owner_type, owner_id);
