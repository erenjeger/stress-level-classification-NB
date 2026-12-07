-- StressCheck: complete MySQL/MariaDB schema
-- Run this file in DBeaver or phpMyAdmin on a fresh installation.
-- Existing installations are migrated by app.py:init_db() when the application starts.

CREATE DATABASE IF NOT EXISTS db_stres_karyawan
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
USE db_stres_karyawan;

CREATE TABLE IF NOT EXISTS employees (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  employee_name VARCHAR(150) NOT NULL COMMENT 'Kolom kompatibilitas lama; aplikasi baru mengisinya dengan ID Number',
  employee_code VARCHAR(100) NULL COMMENT 'ID Number; diwajibkan pada form dan import baru',
  department VARCHAR(150) NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_employees_code (employee_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Registry unik menjaga ID Number baru dari duplikasi tanpa menghapus baris historis.
-- Saat startup, aplikasi mengisi registry ini dari kode-kode lama pada employees.
CREATE TABLE IF NOT EXISTS employee_code_registry (
  employee_code VARCHAR(100) NOT NULL PRIMARY KEY,
  first_seen_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS dataset_import_batches (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  source_filename VARCHAR(255) NOT NULL,
  source_sha256 CHAR(64) NOT NULL,
  total_records INTEGER NOT NULL,
  imported_by VARCHAR(80) NULL,
  import_type VARCHAR(40) NOT NULL DEFAULT 'raw_item_answers',
  imported_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_dataset_sha256 (source_sha256)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS submissions (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  employee_id BIGINT NOT NULL,
  submitted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  total_score INTEGER NOT NULL,
  source_type VARCHAR(20) NOT NULL DEFAULT 'form' COMMENT 'form, dataset, aggregate',
  source_batch_id BIGINT NULL,
  INDEX idx_submissions_source (source_type, source_batch_id),
  INDEX idx_submissions_employee_date (employee_id, submitted_at),
  CONSTRAINT fk_submissions_employee
    FOREIGN KEY (employee_id) REFERENCES employees(id),
  CONSTRAINT fk_submissions_dataset_batch
    FOREIGN KEY (source_batch_id) REFERENCES dataset_import_batches(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS answers (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  submission_id BIGINT NOT NULL,
  question_no SMALLINT NOT NULL,
  answer SMALLINT NOT NULL,
  CONSTRAINT chk_answer_range CHECK (answer BETWEEN 1 AND 7),
  CONSTRAINT uq_submission_question UNIQUE (submission_id, question_no),
  CONSTRAINT fk_answers_submission
    FOREIGN KEY (submission_id) REFERENCES submissions(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS factor_results (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  submission_id BIGINT NOT NULL,
  factor_key VARCHAR(60) NOT NULL,
  factor_name VARCHAR(120) NOT NULL,
  factor_score SMALLINT NOT NULL,
  rule_class VARCHAR(30) NOT NULL,
  training_label VARCHAR(30) NULL,
  predicted_class VARCHAR(30) NULL,
  probabilities JSON NULL,
  model_version VARCHAR(100) NULL,
  CONSTRAINT uq_submission_factor UNIQUE (submission_id, factor_key),
  CONSTRAINT fk_factor_submission
    FOREIGN KEY (submission_id) REFERENCES submissions(id) ON DELETE CASCADE,
  INDEX idx_factor_training_label (factor_key, training_label)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS model_metrics (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  factor_key VARCHAR(60) NOT NULL,
  trained_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  sample_count INTEGER NOT NULL,
  accuracy DECIMAL(7,4) NULL,
  confusion_json JSON NULL,
  report_json JSON NULL,
  model_file VARCHAR(255) NULL,
  INDEX idx_model_metrics_factor_date (factor_key, trained_at, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS admin_users (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(80) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Legacy tables retained for installations that used the earlier aggregate-import flow.
CREATE TABLE IF NOT EXISTS aggregate_import_batches (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  source_filename VARCHAR(255) NOT NULL,
  total_records INTEGER NOT NULL,
  duplicate_code_rows INTEGER NOT NULL DEFAULT 0,
  below_minimum_score_cells INTEGER NOT NULL DEFAULT 0,
  imported_by VARCHAR(80) NULL,
  imported_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS aggregate_factor_scores (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  batch_id BIGINT NOT NULL,
  source_no INTEGER NULL,
  source_excel_row INTEGER NOT NULL,
  employee_code VARCHAR(100) NOT NULL,
  department VARCHAR(150) NULL,
  ketaksaan_peran SMALLINT NOT NULL,
  konflik_peran SMALLINT NOT NULL,
  beban_kuantitatif SMALLINT NOT NULL,
  beban_kualitatif SMALLINT NOT NULL,
  pengembangan_karir SMALLINT NOT NULL,
  tanggung_jawab SMALLINT NOT NULL,
  total_score SMALLINT NOT NULL,
  CONSTRAINT uq_aggregate_batch_row UNIQUE (batch_id, source_excel_row),
  CONSTRAINT fk_aggregate_batch FOREIGN KEY (batch_id)
    REFERENCES aggregate_import_batches(id) ON DELETE CASCADE,
  INDEX idx_aggregate_employee_code (employee_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Existing IDs are not deleted or rewritten. The application syncs distinct existing
-- employee_code values into employee_code_registry during init_db().
