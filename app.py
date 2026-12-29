from __future__ import annotations

import io
import json
import hashlib
import logging
import math
import os
import re
import socket
import unicodedata
import uuid
from contextlib import contextmanager
from functools import wraps
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pymysql
from dotenv import load_dotenv
from flask import (
    Flask, abort, flash, redirect, render_template, request,
    send_file, session, url_for
)
from flask_wtf.csrf import CSRFProtect
from pymysql.cursors import DictCursor
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.naive_bayes import CategoricalNB
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
UPLOAD_DIR = INSTANCE_DIR / "uploads"
MODEL_DIR = INSTANCE_DIR / "models"
for folder in (INSTANCE_DIR, UPLOAD_DIR, MODEL_DIR):
    folder.mkdir(parents=True, exist_ok=True)

load_dotenv(BASE_DIR / ".env")

CLASSES = ["Stres Ringan", "Stres Sedang", "Stres Berat"]
FACTORS = [
    {"key": "ketaksaan_peran", "name": "Ketaksaan Peran", "questions": [1, 7, 13, 19, 25], "label": "label_ketaksaan_peran"},
    {"key": "konflik_peran", "name": "Konflik Peran", "questions": [2, 8, 14, 20, 26], "label": "label_konflik_peran"},
    {"key": "beban_kuantitatif", "name": "Beban Berlebih Kuantitatif", "questions": [3, 9, 15, 21, 27], "label": "label_beban_kuantitatif"},
    {"key": "beban_kualitatif", "name": "Beban Berlebih Kualitatif", "questions": [4, 10, 16, 22, 28], "label": "label_beban_kualitatif"},
    {"key": "pengembangan_karir", "name": "Pengembangan Karir", "questions": [5, 11, 17, 23, 29], "label": "label_pengembangan_karir"},
    {"key": "tanggung_jawab", "name": "Tanggung Jawab terhadap Orang Lain", "questions": [6, 12, 18, 24, 30], "label": "label_tanggung_jawab"},
]

QUESTIONS = [
    "Tujuan tugas-tugas dan pekerjaan saya tidak jelas",
    "Saya mengerjakan tugas-tugas atau proyek-proyek tidak perlu",
    "Saya harus membawa pulang pekerjaan agar dapat mengejar waktu",
    "Tuntutan mutu pekerjaan terhadap saya terasa keterlaluan",
    "Saya tidak mempunyai kesempatan memadai untuk maju dalam organisasi",
    "Saya bertanggung jawab untuk pengembangan karyawan lain",
    "Saya tidak jelas kepada siapa harus melapor dan/atau siapa yang melapor kepada saya",
    "Saya terjepit di tengah-tengah antara atasan dan bawahan",
    "Saya menghabiskan terlalu banyak waktu untuk pertemuan yang tidak penting",
    "Tugas-tugas yang diberikan terlalu sulit dan/atau kompleks",
    "Kalau ingin naik pangkat, saya harus mencari pekerjaan pada satuan kerja lain",
    "Saya bertanggung jawab membimbing dan/atau membantu bawahan",
    "Saya tidak mempunyai wewenang untuk melaksanakan tanggung jawab pekerjaan",
    "Jalur perintah formal tidak dipatuhi",
    "Saya bertanggung jawab atas banyak proyek dalam waktu bersamaan",
    "Tugas-tugas tampaknya makin hari menjadi makin kompleks",
    "Saya merugikan kemajuan karir dengan menetap pada organisasi ini",
    "Saya membuat keputusan yang mempengaruhi keselamatan dan kesejahteraan orang lain",
    "Saya tidak mengerti sepenuhnya apa yang diharapkan dari saya",
    "Saya melakukan pekerjaan yang diterima satu orang tetapi tidak diterima orang lain",
    "Saya mempunyai pekerjaan lebih banyak daripada yang biasanya dapat dikerjakan sehari",
    "Organisasi mengharapkan saya melebihi keterampilan dan/atau kemampuan",
    "Saya hanya mempunyai sedikit kesempatan untuk berkembang dan belajar",
    "Tanggung jawab saya lebih mengenai orang daripada barang",
    "Saya tidak mengerti bagian pekerjaan saya dalam memenuhi tujuan organisasi",
    "Saya menerima permintaan yang saling bertentangan",
    "Saya tidak punya waktu untuk istirahat berkala",
    "Saya kurang terlatih dan/atau kurang pengalaman untuk tugas mandiri",
    "Saya merasa karir saya tidak berkembang",
    "Saya bertanggung jawab atas hari depan (karir) orang lain",
]
QUESTION_FACTOR = {
    question_no: factor["name"]
    for factor in FACTORS
    for question_no in factor["questions"]
}

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("FLASK_SECRET_KEY", "dev-only-change-this-secret-key"),
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)
csrf = CSRFProtect(app)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def get_local_network_ip():
    """Return this computer's LAN IPv4 address, or use FLASK_LAN_HOST override."""
    bind_host = os.getenv("FLASK_HOST", "0.0.0.0").strip().lower()
    if bind_host in {"127.0.0.1", "localhost"}:
        raise RuntimeError(
            "FLASK_HOST masih mengarah ke localhost. Ubah menjadi 0.0.0.0 pada file .env "
            "agar HP dapat mengakses aplikasi melalui Wi-Fi."
        )

    configured_host = os.getenv("FLASK_LAN_HOST", "").strip()
    if configured_host:
        return configured_host

    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # UDP connect selects the active network interface; it does not send payload data.
        try:
            probe.connect(("8.8.8.8", 80))
            lan_ip = probe.getsockname()[0]
            if lan_ip and not lan_ip.startswith("127."):
                return lan_ip
        except OSError:
            pass
    finally:
        probe.close()

    for address in socket.gethostbyname_ex(socket.gethostname())[2]:
        if address and not address.startswith("127."):
            return address
    raise RuntimeError(
        "Alamat IP jaringan lokal tidak ditemukan. Isi FLASK_LAN_HOST pada file .env."
    )


def build_local_questionnaire_url():
    lan_ip = get_local_network_ip()
    port = int(os.getenv("FLASK_PORT", "5000"))
    return f"http://{lan_ip}:{port}/"


@contextmanager
def db_connection():
    """Buka koneksi MySQL/MariaDB dan selalu tutup setelah digunakan."""
    conn = pymysql.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "db_stres_karyawan"),
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=10,
    )
    try:
        yield conn
    finally:
        conn.close()


def init_db():
    """Create application tables and migrate existing installations safely."""
    statements = [
        """
        CREATE TABLE IF NOT EXISTS employees (
            id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            employee_name VARCHAR(150) NOT NULL,
            employee_code VARCHAR(100) NULL,
            department VARCHAR(150) NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_employees_code (employee_code)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS employee_code_registry (
            employee_code VARCHAR(100) NOT NULL PRIMARY KEY,
            first_seen_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """,
        """
        CREATE TABLE IF NOT EXISTS dataset_import_batches (
            id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            source_filename VARCHAR(255) NOT NULL,
            source_sha256 CHAR(64) NOT NULL,
            total_records INTEGER NOT NULL,
            imported_by VARCHAR(80) NULL,
            import_type VARCHAR(40) NOT NULL DEFAULT 'raw_item_answers',
            imported_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_dataset_sha256 (source_sha256)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS submissions (
            id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            employee_id BIGINT NOT NULL,
            submitted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            total_score INTEGER NOT NULL,
            source_type VARCHAR(20) NOT NULL DEFAULT 'form',
            source_batch_id BIGINT NULL,
            INDEX idx_submissions_source (source_type, source_batch_id),
            INDEX idx_submissions_employee_date (employee_id, submitted_at),
            CONSTRAINT fk_submissions_employee
                FOREIGN KEY (employee_id) REFERENCES employees(id),
            CONSTRAINT fk_submissions_dataset_batch
                FOREIGN KEY (source_batch_id) REFERENCES dataset_import_batches(id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS answers (
            id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            submission_id BIGINT NOT NULL,
            question_no SMALLINT NOT NULL,
            answer SMALLINT NOT NULL,
            CONSTRAINT chk_answer_range CHECK (answer BETWEEN 1 AND 7),
            CONSTRAINT uq_submission_question UNIQUE (submission_id, question_no),
            CONSTRAINT fk_answers_submission
                FOREIGN KEY (submission_id) REFERENCES submissions(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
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
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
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
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS admin_users (
            id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(80) NOT NULL UNIQUE,
            password_hash VARCHAR(255) NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        # Legacy aggregate tables are retained so existing imported data is not deleted.
        """
        CREATE TABLE IF NOT EXISTS aggregate_import_batches (
            id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            source_filename VARCHAR(255) NOT NULL,
            total_records INTEGER NOT NULL,
            duplicate_code_rows INTEGER NOT NULL DEFAULT 0,
            below_minimum_score_cells INTEGER NOT NULL DEFAULT 0,
            imported_by VARCHAR(80) NULL,
            imported_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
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
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
    ]
    with db_connection() as conn:
        try:
            with conn.cursor() as cur:
                for statement in statements:
                    cur.execute(statement)

                # Migrate databases created by earlier application versions.
                migrations = [
                    ("employees", "employee_code", "ALTER TABLE employees ADD COLUMN employee_code VARCHAR(100) NULL"),
                    ("submissions", "source_type", "ALTER TABLE submissions ADD COLUMN source_type VARCHAR(20) NOT NULL DEFAULT 'form'"),
                    ("submissions", "source_batch_id", "ALTER TABLE submissions ADD COLUMN source_batch_id BIGINT NULL"),
                    ("factor_results", "training_label", "ALTER TABLE factor_results ADD COLUMN training_label VARCHAR(30) NULL"),
                    ("dataset_import_batches", "import_type", "ALTER TABLE dataset_import_batches ADD COLUMN import_type VARCHAR(40) NOT NULL DEFAULT 'raw_item_answers'"),
                ]
                for table_name, column_name, alter_sql in migrations:
                    cur.execute(f"SHOW COLUMNS FROM {table_name} LIKE %s", (column_name,))
                    if not cur.fetchone():
                        cur.execute(alter_sql)

                # Imported training rows have a target label but no model prediction.
                cur.execute("ALTER TABLE factor_results MODIFY predicted_class VARCHAR(30) NULL")

                for table_name, index_name, alter_sql in [
                    ("submissions", "idx_submissions_source",
                     "ALTER TABLE submissions ADD INDEX idx_submissions_source (source_type, source_batch_id)"),
                    ("submissions", "idx_submissions_employee_date",
                     "ALTER TABLE submissions ADD INDEX idx_submissions_employee_date (employee_id, submitted_at)"),
                    ("factor_results", "idx_factor_training_label",
                     "ALTER TABLE factor_results ADD INDEX idx_factor_training_label (factor_key, training_label)"),
                    ("model_metrics", "idx_model_metrics_factor_date",
                     "ALTER TABLE model_metrics ADD INDEX idx_model_metrics_factor_date (factor_key, trained_at, id)"),
                ]:
                    cur.execute(
                        "SHOW INDEX FROM " + table_name + " WHERE Key_name=%s",
                        (index_name,),
                    )
                    if not cur.fetchone():
                        cur.execute(alter_sql)

                # Reserve each legacy ID once. This keeps historical rows intact while
                # preventing future forms/imports from reusing an existing employee code.
                cur.execute("""
                    INSERT IGNORE INTO employee_code_registry(employee_code)
                    SELECT UPPER(TRIM(employee_code))
                    FROM employees
                    WHERE employee_code IS NOT NULL AND TRIM(employee_code) <> ''
                    GROUP BY UPPER(TRIM(employee_code))
                """)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

def ensure_admin_user():
    """Buat akun admin pertama dari environment variable bila belum ada."""
    username = os.getenv("ADMIN_USERNAME", "").strip()
    password = os.getenv("ADMIN_PASSWORD", "")
    if not username or not password:
        logger.warning(
            "ADMIN_USERNAME/ADMIN_PASSWORD belum diatur. "
            "Tambahkan keduanya ke file .env sebelum login admin."
        )
        return
    with db_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM admin_users WHERE username=%s", (username,))
                exists = cur.fetchone()
                if not exists:
                    cur.execute(
                        "INSERT INTO admin_users(username, password_hash) VALUES(%s, %s)",
                        (username, generate_password_hash(password)),
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin_id"):
            flash("Silakan login sebagai admin terlebih dahulu.", "warning")
            return redirect(url_for("admin_login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def rule_class(score: int) -> str:
    """Aturan skor per faktor sesuai implementasi awal; validasi ambang di metodologi."""
    if score <= 9:
        return CLASSES[0]
    if score <= 24:
        return CLASSES[1]
    return CLASSES[2]


def model_path(factor: dict) -> Path:
    return MODEL_DIR / f"{factor['key']}.joblib"


def load_model(factor: dict):
    path = model_path(factor)
    if not path.exists():
        return None
    try:
        return joblib.load(path)
    except Exception:
        logger.exception("Model %s gagal dimuat.", factor["key"])
        return None


def category_code(label: str) -> int:
    """Encode kategori stres menjadi fitur kategorikal 0, 1, atau 2."""
    return CLASSES.index(label)


def normalize_aggregate_header(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]", "", text)


AGGREGATE_HEADER_ALIASES = {
    "idnumber": "employee_code",
    "idkaryawan": "employee_code",
    "kodekaryawan": "employee_code",
    "bagian": "department",
    "departemen": "department",
    "department": "department",
    "cek": "employee_name",
    "nama": "employee_name",
    "namakaryawan": "employee_name",
    "no": "source_no",
    "nomor": "source_no",
    "total": "source_total",
    "ketaksanperan": "ketaksaan_peran",
    "ketaksaanperan": "ketaksaan_peran",
    "konflikperan": "konflik_peran",
    "bebanberlebihkuantitatif": "beban_kuantitatif",
    "bebanberlebihkualitatif": "beban_kualitatif",
    "pengembangankarir": "pengembangan_karir",
    "tanggungjawabkepad aoranglain": "tanggung_jawab",
    "tanggungjawabkepadaoranglain": "tanggung_jawab",
    "tanggungjawabterhadaporanglain": "tanggung_jawab",
    "tanggungjawab": "tanggung_jawab",
}


def read_factor_aggregate_workbook(path: Path):
    """Detect and read the source workbook containing six aggregate factor scores."""
    try:
        workbook = pd.ExcelFile(path)
    except Exception:
        return None

    required_factors = [factor["key"] for factor in FACTORS]
    for sheet_name in workbook.sheet_names:
        raw = pd.read_excel(path, sheet_name=sheet_name, header=None, dtype=object)
        header_index = None
        header_map = {}
        for row_index in range(min(len(raw), 15)):
            candidate = {}
            for column_index, value in enumerate(raw.iloc[row_index].tolist()):
                if pd.isna(value):
                    continue
                canonical = AGGREGATE_HEADER_ALIASES.get(normalize_aggregate_header(value))
                if canonical and canonical not in candidate:
                    candidate[canonical] = column_index
            if all(key in candidate for key in required_factors):
                header_index = row_index
                header_map = candidate
                break

        if header_index is None:
            continue

        records = raw.iloc[header_index + 1:].copy()
        columns = raw.iloc[header_index].tolist()
        records.columns = [
            str(value).strip() if not pd.isna(value) else f"kolom_{index}"
            for index, value in enumerate(columns)
        ]
        selected = {}
        for canonical, column_index in header_map.items():
            if canonical in required_factors or canonical in {
                "employee_code", "employee_name", "department", "source_total", "source_no"
            }:
                selected[canonical] = records.iloc[:, column_index]
        dataframe = pd.DataFrame(selected)
        dataframe = dataframe.dropna(subset=required_factors, how="all")
        if not dataframe.empty:
            dataframe.reset_index(drop=True, inplace=True)
            return dataframe

    return None


def clean_optional_text(value):
    if pd.isna(value):
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "#name?", "#n/a"}:
        return None
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    return text


def normalize_employee_code(value):
    """Normalize the employee's ID Number for reliable duplicate detection."""
    text = clean_optional_text(value)
    return text.upper() if text else None


def validate_employee_codes(dataframe: pd.DataFrame):
    """Require non-empty, unique ID Numbers within an uploaded file."""
    if "employee_code" not in dataframe.columns:
        raise ValueError("Kolom ID Number wajib tersedia. Gunakan template dataset yang disediakan.")
    codes = dataframe["employee_code"].apply(normalize_employee_code)
    if codes.isna().any():
        rows = (np.flatnonzero(codes.isna().to_numpy()) + 2).tolist()[:10]
        raise ValueError("ID Number kosong pada baris data: " + ", ".join(map(str, rows)))
    duplicates = codes[codes.duplicated(keep=False)].drop_duplicates().tolist()
    if duplicates:
        shown = ", ".join(duplicates[:10])
        suffix = " dan lainnya" if len(duplicates) > 10 else ""
        raise ValueError(f"ID Number harus unik. Ditemukan duplikat: {shown}{suffix}.")
    dataframe["employee_code"] = codes
    return dataframe


def prepare_aggregate_dataframe(dataframe: pd.DataFrame):
    """Validate six factor scores and derive categories without fabricating item answers."""
    dataframe = dataframe.copy()
    factor_keys = [factor["key"] for factor in FACTORS]
    if dataframe.empty:
        raise ValueError("Workbook tidak memiliki baris responden.")

    missing = [key for key in factor_keys if key not in dataframe.columns]
    if missing:
        raise ValueError("Kolom skor faktor tidak ditemukan: " + ", ".join(missing))

    for factor in FACTORS:
        key = factor["key"]
        numeric = pd.to_numeric(dataframe[key], errors="coerce")
        if numeric.isna().any() or not np.equal(
            numeric.to_numpy(dtype=float), np.floor(numeric.to_numpy(dtype=float))
        ).all():
            raise ValueError(f"Skor faktor {factor['name']} harus berupa bilangan bulat dan tidak boleh kosong.")
        if not numeric.between(0, 35).all():
            raise ValueError(f"Skor faktor {factor['name']} harus berada pada rentang 0–35.")
        dataframe[key] = numeric.astype(int)

    if "department" not in dataframe.columns:
        dataframe["department"] = None
    dataframe["department"] = dataframe["department"].apply(clean_optional_text)
    dataframe = validate_employee_codes(dataframe)
    # Do not retain or display employee names; the ID Number is the respondent identity.
    dataframe["employee_name"] = dataframe["employee_code"]
    dataframe["total_score"] = dataframe[factor_keys].sum(axis=1)

    warnings = []
    below_minimum = int((dataframe[factor_keys] < 5).sum().sum())
    if below_minimum:
        warnings.append(
            f"Ada {below_minimum} nilai skor faktor di bawah 5. Nilai sumber dipertahankan apa adanya dan tidak direkonstruksi."
        )

    if "source_total" in dataframe.columns:
        source_total = pd.to_numeric(dataframe["source_total"], errors="coerce")
        mismatches = source_total.notna() & (source_total != dataframe["total_score"])
        if mismatches.any():
            rows = (np.flatnonzero(mismatches.to_numpy()) + 1).tolist()[:10]
            raise ValueError(
                "Kolom Total tidak sama dengan penjumlahan enam skor faktor pada baris responden "
                + ", ".join(map(str, rows))
                + ". Periksa workbook sumber."
            )

    # Kategori target diturunkan dari skor faktor memakai ambang yang telah dipakai aplikasi.
    for factor in FACTORS:
        dataframe[factor["label"]] = dataframe[factor["key"]].apply(rule_class)

    for factor in FACTORS:
        labels = dataframe[factor["label"]]
        if labels.nunique() < 2:
            raise ValueError(
                f"{factor['name']}: hanya ditemukan satu kategori. Naive Bayes membutuhkan minimal dua kelas target."
            )
        missing_classes = [label for label in CLASSES if label not in set(labels)]
        if missing_classes:
            warnings.append(
                f"{factor['name']}: kategori {', '.join(missing_classes)} tidak ditemukan pada data training."
            )
        rare_classes = [
            f"{label} ({int(count)} sampel)"
            for label, count in labels.value_counts().items()
            if int(count) < 5
        ]
        if rare_classes:
            warnings.append(
                f"{factor['name']}: kelas dengan sampel sangat sedikit: {', '.join(rare_classes)}."
            )

    return dataframe, warnings


def predict_factor(factor: dict, answers: dict, factor_scores: dict | None = None):
    score = sum(answers[q] for q in factor["questions"])
    model_bundle = load_model(factor)
    if model_bundle is None:
        # Fallback ini adalah aturan skor, bukan prediksi Naive Bayes.
        return score, rule_class(score), None, None, "Aturan skor (model belum tersedia)"

    if isinstance(model_bundle, dict) and "estimator" in model_bundle:
        estimator = model_bundle["estimator"]
        feature_type = model_bundle.get("feature_type", "raw_answers")
        if feature_type == "factor_category_codes":
            current_scores = factor_scores or {
                item["key"]: sum(answers[q] for q in item["questions"])
                for item in FACTORS
            }
            feature_keys = model_bundle.get("feature_factor_keys", [])
            features = np.array([[
                category_code(rule_class(int(current_scores[key])))
                for key in feature_keys
            ]], dtype=int)
            method = "Categorical Naive Bayes (kategori lima faktor lain)"
        else:
            questions = model_bundle.get("feature_question_numbers", factor["questions"])
            features = np.array([[answers[q] - 1 for q in questions]], dtype=int)
            method = "Categorical Naive Bayes (jawaban item)"
    else:
        # Backward compatibility untuk model joblib versi sebelumnya.
        estimator = model_bundle
        features = np.array(
            [[answers[q] - 1 for q in factor["questions"]]],
            dtype=int,
        )
        method = "Categorical Naive Bayes (model versi lama)"

    predicted = str(estimator.predict(features)[0])
    probabilities = {
        str(label): round(float(probability) * 100, 2)
        for label, probability in zip(estimator.classes_, estimator.predict_proba(features)[0])
    }
    return score, rule_class(score), predicted, probabilities, method


@app.context_processor
def inject_globals():
    return {"classes": CLASSES}


@app.errorhandler(413)
def file_too_large(_error):
    flash("Ukuran file terlalu besar. Maksimal 10 MB.", "danger")
    return redirect(url_for("training"))


@app.route("/")
def home():
    return render_template(
        "index.html",
        factors=FACTORS,
        questions=QUESTIONS,
        question_factor=QUESTION_FACTOR,
    )


@app.route("/submit", methods=["POST"])
def submit():
    employee_code = normalize_employee_code(request.form.get("employee_code", ""))
    department = request.form.get("department", "").strip()
    if not employee_code:
        flash("ID Number wajib diisi.", "danger")
        return redirect(url_for("home"))

    try:
        answers = {
            number: int(request.form.get(f"q{number}", ""))
            for number in range(1, 31)
        }
        if any(value < 1 or value > 7 for value in answers.values()):
            raise ValueError
    except (TypeError, ValueError):
        flash("Semua 30 pertanyaan wajib dijawab dengan angka 1 sampai 7.", "danger")
        return redirect(url_for("home"))

    factor_scores = {
        factor["key"]: sum(answers[q] for q in factor["questions"])
        for factor in FACTORS
    }
    outputs = []
    for factor in FACTORS:
        score, rule, predicted, probabilities, version = predict_factor(
            factor, answers, factor_scores
        )
        outputs.append((factor, score, rule, predicted, probabilities, version))

    conn = None
    try:
        conn = pymysql.connect(
            host=os.getenv("DB_HOST", "localhost"),
            port=int(os.getenv("DB_PORT", "3306")),
            user=os.getenv("DB_USER", "root"),
            password=os.getenv("DB_PASSWORD", ""),
            database=os.getenv("DB_NAME", "db_stres_karyawan"),
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=False,
            connect_timeout=10,
        )
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO employee_code_registry(employee_code) VALUES(%s)",
                (employee_code,),
            )
            cur.execute(
                "INSERT INTO employees(employee_name, employee_code, department) VALUES(%s, %s, %s)",
                (employee_code, employee_code, department or None),
            )
            employee_id = cur.lastrowid
            cur.execute(
                "INSERT INTO submissions(employee_id, total_score) VALUES(%s, %s)",
                (employee_id, sum(answers.values())),
            )
            submission_id = cur.lastrowid
            cur.executemany(
                "INSERT INTO answers(submission_id, question_no, answer) VALUES(%s, %s, %s)",
                [(submission_id, number, answers[number]) for number in range(1, 31)],
            )
            for factor, score, rule, predicted, probabilities, version in outputs:
                cur.execute(
                    """
                    INSERT INTO factor_results
                    (submission_id, factor_key, factor_name, factor_score,
                     rule_class, predicted_class, probabilities, model_version)
                    VALUES(%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        submission_id, factor["key"], factor["name"], score,
                        rule, predicted,
                        json.dumps(probabilities, ensure_ascii=False) if probabilities else None,
                        version,
                    ),
                )
        conn.commit()
    except pymysql.err.IntegrityError:
        if conn:
            conn.rollback()
        flash("ID Number tersebut sudah pernah terdaftar. Periksa kembali ID Number Anda.", "danger")
        return redirect(url_for("home"))
    except Exception:
        if conn:
            conn.rollback()
        logger.exception("Gagal menyimpan pengisian kuesioner.")
        flash("Data belum berhasil disimpan. Periksa koneksi database atau hubungi admin.", "danger")
        return redirect(url_for("home"))
    finally:
        if conn:
            conn.close()

    results = [
        {
            "name": factor["name"],
            "score": score,
            "rule": rule,
            "pred": predicted or rule,
            "probs": probabilities,
            "version": version,
        }
        for factor, score, rule, predicted, probabilities, version in outputs
    ]
    return render_template(
        "result.html",
        employee_code=employee_code,
        department=department,
        results=results,
        submission_id=submission_id,
    )


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if session.get("admin_id"):
        return redirect(url_for("admin_dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        try:
            with db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT id, username, password_hash FROM admin_users WHERE username=%s",
                        (username,),
                    )
                    admin = cur.fetchone()
        except Exception:
            logger.exception("Tidak dapat memeriksa akun admin.")
            flash("Database belum siap. Periksa konfigurasi dan jalankan ulang aplikasi.", "danger")
            return render_template("admin_login.html")

        if admin and check_password_hash(admin["password_hash"], password):
            session.clear()
            session["admin_id"] = admin["id"]
            session["admin_username"] = admin["username"]
            session.permanent = True
            next_url = request.args.get("next", "")
            if not next_url.startswith("/") or next_url.startswith("//"):
                next_url = url_for("admin_dashboard")
            return redirect(next_url)

        flash("Username atau password tidak sesuai.", "danger")
    return render_template("admin_login.html")


@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():
    session.clear()
    flash("Anda telah logout.", "success")
    return redirect(url_for("admin_login"))


@app.route("/admin/questionnaire-qr.png")
@admin_required
def questionnaire_qr():
    """Generate an offline/local-network QR code for the public questionnaire."""
    try:
        import qrcode
    except ImportError:
        abort(503, description="Paket qrcode belum terpasang. Jalankan pip install -r requirements.txt.")

    try:
        questionnaire_url = build_local_questionnaire_url()
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=9,
            border=4,
        )
        qr.add_data(questionnaire_url)
        qr.make(fit=True)
        image = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        output = io.BytesIO()
        image.save(output, format="PNG")
        output.seek(0)
        response = send_file(output, mimetype="image/png", max_age=0)
        response.headers["Cache-Control"] = "no-store"
        return response
    except Exception as error:
        logger.exception("QR kuesioner gagal dibuat.")
        abort(503, description=f"QR Code tidak dapat dibuat: {error}")


@app.route("/admin")
@admin_required
def admin_dashboard():
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.id, e.employee_code, e.department, s.submitted_at, s.total_score
                FROM submissions s
                JOIN employees e ON e.id=s.employee_id
                ORDER BY s.id DESC LIMIT 25
                """
            )
            rows = cur.fetchall()
            cur.execute("SELECT COUNT(*) AS total FROM submissions")
            total = cur.fetchone()["total"]
            cur.execute(
                """
                SELECT factor_name,
                       COALESCE(training_label, predicted_class, rule_class) AS result_class,
                       COUNT(*) AS jumlah
                FROM factor_results
                GROUP BY factor_name, result_class
                ORDER BY factor_name, result_class
                """
            )
            distribution = cur.fetchall()
            cur.execute(
                """
                SELECT mm.factor_key, mm.trained_at, mm.sample_count, mm.accuracy
                FROM model_metrics mm
                WHERE NOT EXISTS (
                    SELECT 1 FROM model_metrics newer
                    WHERE newer.factor_key=mm.factor_key
                      AND (newer.trained_at > mm.trained_at
                           OR (newer.trained_at = mm.trained_at AND newer.id > mm.id))
                )
                ORDER BY mm.factor_key
                """
            )
            metrics = cur.fetchall()

    try:
        questionnaire_url = build_local_questionnaire_url()
        qr_available = True
        qr_error = None
    except Exception as error:
        logger.exception("Alamat jaringan lokal untuk QR tidak ditemukan.")
        questionnaire_url = None
        qr_available = False
        qr_error = str(error)

    return render_template(
        "admin_dashboard.html",
        rows=rows,
        total=total,
        distribution=distribution,
        metrics=metrics,
        factors=FACTORS,
        questionnaire_url=questionnaire_url,
        qr_available=qr_available,
        qr_error=qr_error,
    )


def make_training_template(template_type: str):
    output = io.BytesIO()
    if template_type == "aggregate":
        headers = [
            "ID NUMBER", "BAGIAN",
            "Ketaksan Peran", "Konflik Peran",
            "Beban Berlebih Kuantitatif", "Beban Berlebih Kualitatif",
            "Pengembangan Karir", "Tanggung Jawab Kepada Orang Lain", "Total",
        ]
        instructions = [
            ["Petunjuk Template Rekap Skor Faktor"],
            ["Isi satu baris untuk setiap ID Number. ID Number wajib dan tidak boleh duplikat."],
            ["Isi keenam kolom skor dengan bilangan bulat. Rentang aplikasi saat ini 0–35; nilai di bawah 5 akan diberi peringatan."],
            ["Kolom Total opsional, tetapi jika diisi harus sama dengan penjumlahan keenam skor faktor."],
            ["Jangan mengubah nama header pada sheet Data."],
            ["Sheet data utama harus bernama Data."],
        ]
        filename = "template_rekap_skor_faktor.xlsx"
        sheet_name = "Data"
    else:
        headers = (
            ["employee_code", "department"]
            + [f"answer_{number}" for number in range(1, 31)]
            + [factor["label"] for factor in FACTORS]
        )
        instructions = [
            ["Petunjuk Template Dataset Jawaban Item"],
            ["employee_code adalah ID Number wajib dan harus unik untuk setiap baris."],
            ["department bersifat opsional."],
            ["answer_1 sampai answer_30 wajib diisi bilangan bulat 1 sampai 7."],
            ["Enam label wajib diisi dengan salah satu nilai persis: Stres Ringan, Stres Sedang, Stres Berat."],
            ["Nama kolom pada sheet Dataset harus dipertahankan persis seperti template."],
            ["Jangan mengisi employee_name/nama karyawan. Gunakan employee_code sebagai identitas."],
        ]
        filename = "template_dataset_jawaban_item.xlsx"
        sheet_name = "Dataset"

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        pd.DataFrame(columns=headers).to_excel(writer, index=False, sheet_name=sheet_name)
        pd.DataFrame(instructions).to_excel(writer, index=False, header=False, sheet_name="Petunjuk")
        worksheet = writer.book[sheet_name]
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = worksheet.dimensions
        for column_cells in worksheet.columns:
            max_length = max(len(str(cell.value or "")) for cell in column_cells[:100])
            worksheet.column_dimensions[column_cells[0].column_letter].width = min(max(max_length + 2, 14), 34)
        help_sheet = writer.book["Petunjuk"]
        help_sheet.column_dimensions["A"].width = 110
        help_sheet.freeze_panes = "A2"

    output.seek(0)
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/admin/training/template-items.xlsx")
@admin_required
def training_template_items():
    return make_training_template("raw_items")


@app.route("/admin/training/template-aggregate.xlsx")
@admin_required
def training_template_aggregate():
    return make_training_template("aggregate")


def retrain_models_from_database():
    """Retrain all six models from uploaded datasets, aggregate rows, and direct form submissions."""
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT s.id AS submission_id, s.source_type,
                       fr.factor_key, fr.factor_score,
                       CASE
                           WHEN s.source_type='form' THEN fr.rule_class
                           ELSE fr.training_label
                       END AS effective_training_label
                FROM submissions s
                JOIN factor_results fr ON fr.submission_id=s.id
                WHERE s.source_type IN ('dataset', 'aggregate', 'form')
                  AND (
                      (s.source_type='form' AND fr.rule_class IS NOT NULL)
                      OR
                      (s.source_type IN ('dataset', 'aggregate') AND fr.training_label IS NOT NULL)
                  )
                ORDER BY s.id, fr.factor_key
            """)
            records = cur.fetchall()

    grouped = {}
    for record in records:
        sample = grouped.setdefault(record["submission_id"], {
            "_source_type": record["source_type"],
        })
        sample[record["factor_key"]] = {
            "score": int(record["factor_score"]),
            "label": record["effective_training_label"],
        }

    usable = {
        submission_id: factor_map
        for submission_id, factor_map in grouped.items()
        if all(factor["key"] in factor_map for factor in FACTORS)
    }
    if len(usable) < 2:
        raise ValueError("Database belum memiliki minimal dua submission training dengan enam faktor lengkap.")

    staged_models = []
    summaries = []
    try:
        for factor in FACTORS:
            factor_key = factor["key"]
            feature_factor_keys = [
                other["key"] for other in FACTORS if other["key"] != factor_key
            ]
            samples = [
                factor_map for factor_map in usable.values()
                if factor_map[factor_key]["label"] in CLASSES
            ]
            labels = pd.Series([sample[factor_key]["label"] for sample in samples], dtype="object")
            features = np.asarray([
                [
                    category_code(rule_class(int(sample[key]["score"])))
                    for key in feature_factor_keys
                ]
                for sample in samples
            ], dtype=int)

            class_counts = labels.value_counts()
            if labels.nunique() < 2:
                raise ValueError(
                    f"{factor['name']}: seluruh label training hanya memiliki satu kelas. "
                    "Model tidak dapat dilatih ulang sampai ada minimal dua kelas."
                )

            accuracy = None
            matrix = None
            report = {"note": "Jumlah sampel per kelas belum mencukupi untuk evaluasi holdout yang layak."}
            number_of_classes = labels.nunique()
            test_size = math.ceil(len(labels) * 0.25)
            train_size = len(labels) - test_size
            can_evaluate = (
                len(class_counts) >= 2
                and class_counts.min() >= 2
                and test_size >= number_of_classes
                and train_size >= number_of_classes
            )
            if can_evaluate:
                x_train, x_test, y_train, y_test = train_test_split(
                    features, labels, test_size=0.25, random_state=42, stratify=labels
                )
                evaluation_model = CategoricalNB(min_categories=len(CLASSES), alpha=1.0)
                evaluation_model.fit(x_train, y_train)
                predicted_test = evaluation_model.predict(x_test)
                accuracy = float(accuracy_score(y_test, predicted_test))
                matrix = confusion_matrix(y_test, predicted_test, labels=CLASSES).tolist()
                report = classification_report(
                    y_test, predicted_test, labels=CLASSES, target_names=CLASSES,
                    output_dict=True, zero_division=0,
                )

            source_counts = {
                "dataset": sum(1 for sample in samples if sample.get("_source_type") == "dataset"),
                "aggregate": sum(1 for sample in samples if sample.get("_source_type") == "aggregate"),
                "form": sum(1 for sample in samples if sample.get("_source_type") == "form"),
            }
            report["_evaluation"] = {
                "total_count": len(samples),
                "train_count": train_size if can_evaluate else None,
                "test_count": test_size if can_evaluate else None,
                "train_percent": 75,
                "test_percent": 25,
                "split_method": "stratified",
                "evaluated": bool(can_evaluate),
                "source_counts": source_counts,
                "form_label_basis": "rule_class",
            }

            final_model = CategoricalNB(min_categories=len(CLASSES), alpha=1.0)
            final_model.fit(features, labels)
            model_bundle = {
                "estimator": final_model,
                "feature_type": "factor_category_codes",
                "feature_factor_keys": feature_factor_keys,
                "feature_question_numbers": [],
                "training_mode": "all_database_training_rows",
            }
            final_path = model_path(factor)
            temporary_path = MODEL_DIR / f"{factor_key}.{uuid.uuid4().hex}.joblib.tmp"
            joblib.dump(model_bundle, temporary_path)
            staged_models.append({
                "factor": factor,
                "temporary_path": temporary_path,
                "final_path": final_path,
                "accuracy": accuracy,
                "matrix": matrix,
                "report": report,
                "sample_count": len(samples),
            })
            summaries.append({
                "factor": factor["name"],
                "samples": len(samples),
                "accuracy": round(accuracy * 100, 2) if accuracy is not None else None,
                "class_counts": class_counts.to_dict(),
                "source_counts": source_counts,
            })

        with db_connection() as conn:
            try:
                with conn.cursor() as cur:
                    for item in staged_models:
                        cur.execute("""
                            INSERT INTO model_metrics
                            (factor_key, sample_count, accuracy, confusion_json, report_json, model_file)
                            VALUES(%s, %s, %s, %s, %s, %s)
                        """, (
                            item["factor"]["key"],
                            item["sample_count"],
                            item["accuracy"],
                            json.dumps(item["matrix"]) if item["matrix"] is not None else None,
                            json.dumps(item["report"], ensure_ascii=False),
                            str(item["final_path"].relative_to(BASE_DIR)),
                        ))
                conn.commit()
            except Exception:
                conn.rollback()
                raise

        for item in staged_models:
            os.replace(item["temporary_path"], item["final_path"])
        return summaries
    finally:
        for item in staged_models:
            item["temporary_path"].unlink(missing_ok=True)


@app.route("/admin/training/retrain", methods=["POST"])
@admin_required
def retrain_all_training_data():
    try:
        summaries = retrain_models_from_database()
        total_samples = min(item["samples"] for item in summaries) if summaries else 0
        source_counts = summaries[0].get("source_counts", {}) if summaries else {}
        flash(
            "Training ulang selesai. Data yang digunakan: "
            f"{source_counts.get('dataset', 0)} dataset jawaban item, "
            f"{source_counts.get('aggregate', 0)} rekap skor, dan "
            f"{source_counts.get('form', 0)} kuesioner langsung "
            f"({total_samples} submission lengkap per model).",
            "success",
        )
    except Exception as error:
        logger.exception("Training ulang seluruh data database gagal.")
        flash(f"Training ulang gagal: {error}", "danger")
    return redirect(url_for("confusion"))


@app.route("/admin/training/template.csv")
@admin_required
def training_template():
    headers = ["employee_code", "department"]
    headers += [f"answer_{number}" for number in range(1, 31)]
    headers += [factor["label"] for factor in FACTORS]
    output = io.StringIO()
    output.write(",".join(headers) + "\n")
    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        mimetype="text/csv",
        as_attachment=True,
        download_name="template_dataset_training.csv",
    )


@app.route("/admin/training", methods=["GET", "POST"])
@admin_required
def training():
    if request.method == "GET":
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT id, source_filename, total_records, import_type, imported_by, imported_at
                    FROM dataset_import_batches ORDER BY id DESC LIMIT 10
                """)
                batches = cur.fetchall()
        return render_template("training.html", factors=FACTORS, classes=CLASSES, batches=batches)

    uploaded = request.files.get("dataset")
    if not uploaded or not uploaded.filename:
        flash("Pilih file dataset training terlebih dahulu. Template rekap faktor dan jawaban item tersedia di halaman ini.", "danger")
        return redirect(url_for("training"))

    original_name = secure_filename(uploaded.filename)
    extension = Path(original_name).suffix.lower()
    if extension not in {".xlsx", ".xls", ".csv"}:
        flash("Format file harus .xlsx, .xls, atau .csv.", "danger")
        return redirect(url_for("training"))

    saved_path = UPLOAD_DIR / f"{uuid.uuid4().hex}_{original_name}"
    uploaded.save(saved_path)
    staged_models = []
    try:
        source_digest = hashlib.sha256(saved_path.read_bytes()).hexdigest()

        # Prioritas utama: format rekap skor faktor dari perusahaan. Parser mencari header
        # pada beberapa baris pertama, jadi judul/metadata di atas tabel diperbolehkan.
        dataframe = read_factor_aggregate_workbook(saved_path) if extension in {".xlsx", ".xls"} else None
        import_mode = "aggregate" if dataframe is not None else "raw_items"
        warnings = []

        if import_mode == "aggregate":
            dataframe, warnings = prepare_aggregate_dataframe(dataframe)
            feature_type = "factor_category_codes"
            import_type = "aggregate_factor_scores"
            source_type = "aggregate"
        else:
            if extension == ".csv":
                dataframe = pd.read_csv(saved_path, encoding="utf-8-sig")
            else:
                dataframe = pd.read_excel(saved_path)

            dataframe.columns = [str(column).strip() for column in dataframe.columns]
            answer_columns = [f"answer_{number}" for number in range(1, 31)]
            label_columns = [factor["label"] for factor in FACTORS]
            required = answer_columns + label_columns
            missing = [column for column in required if column not in dataframe.columns]
            if missing:
                raise ValueError(
                    "Workbook bukan format rekap skor faktor yang dikenali dan kolom template jawaban juga tidak lengkap. "
                    "Kolom yang belum ada: " + ", ".join(missing)
                )
            if dataframe.empty:
                raise ValueError("Dataset tidak memiliki baris data.")

            if "employee_code" not in dataframe.columns:
                raise ValueError(
                    "Kolom employee_code (ID Number) wajib tersedia. Unduh Template Dataset Jawaban Item di halaman ini."
                )
            optional_columns = ["employee_code"]
            if "department" in dataframe.columns:
                optional_columns.append("department")
            dataframe = dataframe[optional_columns + required].copy()
            dataframe = validate_employee_codes(dataframe)
            dataframe["employee_name"] = dataframe["employee_code"]
            if dataframe[required].isna().any().any():
                missing_columns = dataframe[required].columns[
                    dataframe[required].isna().any()
                ].tolist()
                raise ValueError(
                    "Ada nilai kosong pada kolom wajib: " + ", ".join(missing_columns)
                )

            for column in answer_columns:
                numeric = pd.to_numeric(dataframe[column], errors="coerce")
                if numeric.isna().any() or not np.equal(
                    numeric.to_numpy(), np.floor(numeric.to_numpy())
                ).all():
                    raise ValueError(f"Kolom {column} harus berisi bilangan bulat.")
                dataframe[column] = numeric.astype(int)
                if not dataframe[column].between(1, 7).all():
                    raise ValueError(f"Nilai {column} harus berada pada rentang 1 sampai 7.")

            if "department" in dataframe.columns:
                dataframe["department"] = dataframe["department"].apply(clean_optional_text)

            labels_by_factor = {}
            for factor in FACTORS:
                label_column = factor["label"]
                labels = dataframe[label_column].astype(str).str.strip()
                invalid = sorted(set(labels) - set(CLASSES))
                if invalid:
                    raise ValueError(
                        f"Label {label_column} tidak valid: {invalid}. "
                        f"Gunakan salah satu dari: {', '.join(CLASSES)}."
                    )
                if labels.nunique() < 2:
                    raise ValueError(f"{factor['name']}: dataset harus memiliki minimal dua kelas.")
                labels_by_factor[factor["key"]] = labels

            feature_type = "raw_answers"
            import_type = "raw_item_answers"
            source_type = "dataset"

        # Siapkan dan evaluasi enam model sebelum ada transaksi penyimpanan.
        summaries = []
        for factor in FACTORS:
            if import_mode == "aggregate":
                labels = dataframe[factor["label"]].astype(str)
                feature_factor_keys = [
                    other["key"] for other in FACTORS if other["key"] != factor["key"]
                ]
                features = np.array([[
                    category_code(rule_class(int(value)))
                    for value in row
                ] for row in dataframe[feature_factor_keys].to_numpy(dtype=int)], dtype=int)
                min_categories = len(CLASSES)
            else:
                labels = labels_by_factor[factor["key"]]
                feature_factor_keys = []
                feature_columns = [f"answer_{number}" for number in factor["questions"]]
                features = dataframe[feature_columns].to_numpy(dtype=int) - 1
                min_categories = 7

            class_counts = labels.value_counts()
            accuracy = None
            matrix = None
            report = {
                "note": "Jumlah sampel per kelas belum mencukupi untuk evaluasi holdout yang layak."
            }

            number_of_classes = labels.nunique()
            test_size = math.ceil(len(dataframe) * 0.25)
            train_size = len(dataframe) - test_size
            can_evaluate = (
                class_counts.min() >= 2
                and test_size >= number_of_classes
                and train_size >= number_of_classes
            )
            if can_evaluate:
                x_train, x_test, y_train, y_test = train_test_split(
                    features, labels, test_size=0.25, random_state=42, stratify=labels
                )
                evaluation_model = CategoricalNB(min_categories=min_categories, alpha=1.0)
                evaluation_model.fit(x_train, y_train)
                predicted_test = evaluation_model.predict(x_test)
                accuracy = float(accuracy_score(y_test, predicted_test))
                matrix = confusion_matrix(y_test, predicted_test, labels=CLASSES).tolist()
                report = classification_report(
                    y_test, predicted_test, labels=CLASSES, target_names=CLASSES,
                    output_dict=True, zero_division=0,
                )

            report["_evaluation"] = {
                "total_count": len(dataframe),
                "train_count": train_size if can_evaluate else None,
                "test_count": test_size if can_evaluate else None,
                "train_percent": 75,
                "test_percent": 25,
                "split_method": "stratified",
                "evaluated": bool(can_evaluate),
                "source_counts": {
                    "dataset": len(dataframe) if source_type == "dataset" else 0,
                    "aggregate": len(dataframe) if source_type == "aggregate" else 0,
                    "form": 0,
                },
            }

            final_model = CategoricalNB(min_categories=min_categories, alpha=1.0)
            final_model.fit(features, labels)
            model_bundle = {
                "estimator": final_model,
                "feature_type": feature_type,
                "feature_factor_keys": feature_factor_keys,
                "feature_question_numbers": factor["questions"] if feature_type == "raw_answers" else [],
                "training_mode": import_mode,
            }
            final_path = model_path(factor)
            temporary_path = MODEL_DIR / f"{factor['key']}.{uuid.uuid4().hex}.joblib.tmp"
            joblib.dump(model_bundle, temporary_path)
            staged_models.append({
                "factor": factor,
                "temporary_path": temporary_path,
                "final_path": final_path,
                "accuracy": accuracy,
                "matrix": matrix,
                "report": report,
                "sample_count": len(dataframe),
            })
            summaries.append({
                "factor": factor["name"],
                "samples": len(dataframe),
                "accuracy": round(accuracy * 100, 2) if accuracy is not None else None,
                "confusion": matrix,
                "class_counts": labels.value_counts().to_dict(),
            })

        with db_connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT id FROM dataset_import_batches WHERE source_sha256=%s",
                        (source_digest,),
                    )
                    if cur.fetchone():
                        raise ValueError(
                            "File ini persis sama dengan batch yang pernah diimpor. "
                            "Unggah hanya data baru agar submission tidak terduplikasi. "
                            "Nama kolom boleh sama; yang harus berbeda adalah isi datanya dan setiap ID Number harus unik."
                        )

                    employee_codes = dataframe["employee_code"].tolist()
                    placeholders = ", ".join(["%s"] * len(employee_codes))
                    cur.execute(
                        f"SELECT employee_code FROM employee_code_registry WHERE employee_code IN ({placeholders})",
                        employee_codes,
                    )
                    existing_codes = [row["employee_code"] for row in cur.fetchall()]
                    if existing_codes:
                        shown = ", ".join(existing_codes[:10])
                        suffix = " dan lainnya" if len(existing_codes) > 10 else ""
                        raise ValueError(
                            f"ID Number sudah pernah tersimpan di database: {shown}{suffix}. "
                            "Gunakan hanya ID Number baru."
                        )

                    cur.execute("""
                        INSERT INTO dataset_import_batches
                        (source_filename, source_sha256, total_records, imported_by, import_type)
                        VALUES(%s, %s, %s, %s, %s)
                    """, (
                        original_name, source_digest, len(dataframe),
                        session.get("admin_username"), import_type,
                    ))
                    batch_id = cur.lastrowid

                    for row_index, row in dataframe.reset_index(drop=True).iterrows():
                        employee_code = normalize_employee_code(row.get("employee_code"))
                        department = row.get("department")

                        cur.execute(
                            "INSERT INTO employee_code_registry(employee_code) VALUES(%s)",
                            (employee_code,),
                        )
                        cur.execute(
                            """
                            INSERT INTO employees(employee_name, employee_code, department)
                            VALUES(%s, %s, %s)
                            """,
                            (employee_code, employee_code, department),
                        )
                        employee_id = cur.lastrowid
                        if import_mode == "aggregate":
                            total_score = int(row["total_score"])
                        else:
                            answers = {
                                number: int(row[f"answer_{number}"])
                                for number in range(1, 31)
                            }
                            total_score = sum(answers.values())

                        cur.execute(
                            """
                            INSERT INTO submissions
                            (employee_id, total_score, source_type, source_batch_id)
                            VALUES(%s, %s, %s, %s)
                            """,
                            (employee_id, total_score, source_type, batch_id),
                        )
                        submission_id = cur.lastrowid

                        if import_mode == "raw_items":
                            cur.executemany(
                                """
                                INSERT INTO answers(submission_id, question_no, answer)
                                VALUES(%s, %s, %s)
                                """,
                                [
                                    (submission_id, question_no, answers[question_no])
                                    for question_no in range(1, 31)
                                ],
                            )

                        factor_result_rows = []
                        for factor in FACTORS:
                            if import_mode == "aggregate":
                                factor_score = int(row[factor["key"]])
                                training_label = str(row[factor["label"]])
                                model_version = "Naive Bayes · fitur kategori lima faktor lain"
                            else:
                                factor_score = sum(answers[q] for q in factor["questions"])
                                training_label = str(labels_by_factor[factor["key"]].iloc[row_index])
                                model_version = "Label dataset (belum merupakan prediksi model)"

                            factor_result_rows.append((
                                submission_id,
                                factor["key"],
                                factor["name"],
                                factor_score,
                                rule_class(factor_score),
                                training_label,
                                None,
                                None,
                                model_version,
                            ))
                        cur.executemany(
                            """
                            INSERT INTO factor_results
                            (submission_id, factor_key, factor_name, factor_score,
                             rule_class, training_label, predicted_class, probabilities, model_version)
                            VALUES(%s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            factor_result_rows,
                        )

                    for item in staged_models:
                        factor = item["factor"]
                        cur.execute(
                            """
                            INSERT INTO model_metrics
                            (factor_key, sample_count, accuracy, confusion_json, report_json, model_file)
                            VALUES(%s, %s, %s, %s, %s, %s)
                            """,
                            (
                                factor["key"],
                                item["sample_count"],
                                item["accuracy"],
                                json.dumps(item["matrix"]) if item["matrix"] is not None else None,
                                json.dumps(item["report"], ensure_ascii=False),
                                str(item["final_path"].relative_to(BASE_DIR)),
                            ),
                        )
                conn.commit()
            except Exception:
                conn.rollback()
                raise

        for item in staged_models:
            os.replace(item["temporary_path"], item["final_path"])

        if import_mode == "aggregate":
            flash(
                f"Berhasil mengimpor {len(dataframe)} responden dari rekap skor faktor "
                f"sebagai batch #{batch_id} dan melatih enam model Naive Bayes.",
                "success",
            )
            feature_note = (
                "Fitur model: kategori lima faktor lainnya. Target tiap model: kategori faktor yang diprediksi."
            )
            method_note = (
                "Workbook hanya berisi skor agregat enam faktor. Kategori target diturunkan dari skor dengan aturan "
                "≤ 9 Ringan, 10–24 Sedang, dan > 24 Berat. Tidak ada jawaban 30 item yang dibuat atau direkonstruksi."
            )
        else:
            flash(
                f"Berhasil mengimpor {len(dataframe)} responden sebagai submission batch #{batch_id} "
                "dan melatih enam model Naive Bayes.",
                "success",
            )
            feature_note = "Fitur model: lima jawaban item pada faktor masing-masing."
            method_note = "Label target diambil dari kolom label pada dataset template."

        return render_template(
            "training_result.html",
            summaries=summaries,
            classes=CLASSES,
            imported_count=len(dataframe),
            batch_id=batch_id,
            import_mode=import_mode,
            warnings=warnings,
            feature_note=feature_note,
            method_note=method_note,
        )

    except pymysql.err.IntegrityError:
        logger.exception("Pelanggaran keunikan ID Number saat import.")
        flash(
            "Import dibatalkan karena ada ID Number yang sudah terdaftar. "
            "Periksa duplikasi di dalam file dan terhadap database.",
            "danger",
        )
        return redirect(url_for("training"))
    except Exception as error:
        logger.exception("Import dataset/training gagal.")
        flash(f"Import dan training gagal: {error}", "danger")
        return redirect(url_for("training"))
    finally:
        for item in staged_models:
            try:
                item["temporary_path"].unlink(missing_ok=True)
            except OSError:
                logger.warning("Tidak dapat menghapus model sementara: %s", item["temporary_path"])
        try:
            saved_path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Tidak dapat menghapus file upload sementara: %s", saved_path)


@app.route("/admin/history/<int:submission_id>")
@admin_required
def history(submission_id):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT e.employee_code, e.department, s.id,
                       s.submitted_at, s.total_score, s.source_type, s.source_batch_id
                FROM submissions s
                JOIN employees e ON e.id=s.employee_id
                WHERE s.id=%s
                """,
                (submission_id,),
            )
            person = cur.fetchone()
            if not person:
                abort(404)
            cur.execute(
                "SELECT * FROM factor_results WHERE submission_id=%s ORDER BY id",
                (submission_id,),
            )
            results = cur.fetchall()
            cur.execute(
                "SELECT question_no, answer FROM answers WHERE submission_id=%s ORDER BY question_no",
                (submission_id,),
            )
            answers = cur.fetchall()
    return render_template(
        "history.html",
        person=person,
        results=results,
        answers=answers,
        questions=QUESTIONS,
        question_factor=QUESTION_FACTOR,
    )


@app.route("/admin/export.xlsx")
@admin_required
def export_excel():
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.id AS submission_id, e.employee_code, e.department,
                       s.submitted_at, s.total_score, s.source_type, s.source_batch_id
                FROM submissions s
                JOIN employees e ON e.id=s.employee_id
                ORDER BY s.id
                """
            )
            submissions = cur.fetchall()
            cur.execute(
                """
                SELECT submission_id, factor_name, factor_score, rule_class,
                       training_label, predicted_class, probabilities, model_version
                FROM factor_results ORDER BY submission_id, id
                """
            )
            factors = cur.fetchall()
            cur.execute(
                """
                SELECT submission_id, question_no, answer
                FROM answers ORDER BY submission_id, question_no
                """
            )
            answers = cur.fetchall()

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        pd.DataFrame(submissions).to_excel(writer, index=False, sheet_name="Pengisian")
        pd.DataFrame(factors).to_excel(writer, index=False, sheet_name="Hasil 6 Faktor")
        pd.DataFrame(answers).to_excel(writer, index=False, sheet_name="Jawaban Mentah")
    buffer.seek(0)
    return send_file(
        buffer,
        as_attachment=True,
        download_name="data_stres_karyawan.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


AGGREGATE_FACTOR_FIELDS = [
    {"key": "ketaksaan_peran", "name": "Ketaksaan Peran", "column": "ketaksaan_peran"},
    {"key": "konflik_peran", "name": "Konflik Peran", "column": "konflik_peran"},
    {"key": "beban_kuantitatif", "name": "Beban Berlebih Kuantitatif", "column": "beban_kuantitatif"},
    {"key": "beban_kualitatif", "name": "Beban Berlebih Kualitatif", "column": "beban_kualitatif"},
    {"key": "pengembangan_karir", "name": "Pengembangan Karir", "column": "pengembangan_karir"},
    {"key": "tanggung_jawab", "name": "Tanggung Jawab terhadap Orang Lain", "column": "tanggung_jawab"},
]


def get_submission_factor_rows(source_filter="all", department=None, batch_id=None, search=None):
    query = """
        SELECT s.id AS submission_id, s.submitted_at, s.total_score,
               s.source_type, s.source_batch_id,
               e.employee_code, e.department,
               fr.factor_key, fr.factor_name, fr.factor_score,
               fr.rule_class, fr.training_label, fr.predicted_class, fr.model_version,
               COALESCE(fr.training_label, fr.predicted_class, fr.rule_class) AS category_label,
               CASE
                   WHEN fr.training_label IS NOT NULL AND s.source_type='aggregate'
                        THEN 'Kategori turunan skor agregat'
                   WHEN fr.training_label IS NOT NULL THEN 'Label dataset'
                   WHEN fr.predicted_class IS NOT NULL
                        AND fr.model_version LIKE '%%Naive Bayes%%' THEN 'Prediksi Naive Bayes'
                   ELSE 'Aturan skor (fallback)'
               END AS category_basis
        FROM submissions s
        JOIN employees e ON e.id=s.employee_id
        JOIN factor_results fr ON fr.submission_id=s.id
        WHERE 1=1
    """
    params = []
    if source_filter in ("dataset", "aggregate", "form"):
        query += " AND s.source_type=%s"
        params.append(source_filter)
    if department:
        query += " AND e.department=%s"
        params.append(department)
    if batch_id:
        query += " AND s.source_batch_id=%s"
        params.append(batch_id)
    if search:
        query += " AND (e.employee_code LIKE %s OR CAST(s.id AS CHAR) LIKE %s)"
        params.extend([f"%{search}%", f"%{search}%"])
    query += " ORDER BY s.id DESC, fr.factor_key"

    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.fetchall()


def build_submission_aggregate_report(factor_rows):
    grouped_submissions = {}
    factor_summaries = []
    for factor in AGGREGATE_FACTOR_FIELDS:
        subset = [row for row in factor_rows if row["factor_key"] == factor["key"]]
        scores = [int(row["factor_score"]) for row in subset]
        class_counts = {label: 0 for label in CLASSES}
        basis_counts = {
            "Kategori turunan skor agregat": 0,
            "Label dataset": 0,
            "Prediksi Naive Bayes": 0,
            "Aturan skor (fallback)": 0,
        }
        for row in subset:
            label = row.get("category_label") or "Tidak tersedia"
            if label in class_counts:
                class_counts[label] += 1
            basis = row.get("category_basis")
            if basis in basis_counts:
                basis_counts[basis] += 1
        factor_summaries.append({
            "key": factor["key"],
            "name": factor["name"],
            "column": factor["column"],
            "average": round(sum(scores) / len(scores), 2) if scores else 0,
            "minimum": min(scores) if scores else 0,
            "maximum": max(scores) if scores else 0,
            "counts": class_counts,
            "basis_counts": basis_counts,
            "count": len(scores),
        })

    for row in factor_rows:
        submission_id = row["submission_id"]
        if submission_id not in grouped_submissions:
            grouped_submissions[submission_id] = {
                "submission_id": submission_id,
                "employee_code": row.get("employee_code"),
                "department": row.get("department"),
                "submitted_at": row["submitted_at"],
                "total_score": row["total_score"],
                "source_type": row["source_type"],
                "source_batch_id": row.get("source_batch_id"),
                "scores": {},
                "categories": {},
            }
        grouped_submissions[submission_id]["scores"][row["factor_key"]] = row["factor_score"]
        grouped_submissions[submission_id]["categories"][row["factor_key"]] = row.get("category_label")

    submissions = list(grouped_submissions.values())
    by_department = {}
    for item in submissions:
        department_name = (item.get("department") or "Tidak diisi").strip() or "Tidak diisi"
        by_department.setdefault(department_name, []).append(item)

    department_summaries = []
    for name, department_submissions in sorted(by_department.items(), key=lambda pair: pair[0].lower()):
        department_summaries.append({
            "name": name,
            "count": len(department_submissions),
            "average_total": round(
                sum(int(item["total_score"]) for item in department_submissions)
                / len(department_submissions), 2
            ),
            "averages": {
                factor["key"]: round(
                    sum(int(item["scores"].get(factor["key"]) or 0)
                        for item in department_submissions)
                    / len(department_submissions), 2
                )
                for factor in AGGREGATE_FACTOR_FIELDS
            },
        })

    total_scores = [int(item["total_score"]) for item in submissions]
    unique_employees = len({
        str(item.get("employee_code")).strip()
        for item in submissions
        if item.get("employee_code")
    })
    return {
        "factors": factor_summaries,
        "departments": department_summaries,
        "respondents": len(submissions),
        "unique_employees": unique_employees,
        "average_total": round(sum(total_scores) / len(total_scores), 2) if total_scores else 0,
    }, submissions


@app.route("/admin/import-aggregate")
@admin_required
def import_aggregate():
    """Dashboard statistik berdasarkan submissions dan factor_results."""
    source_filter = request.args.get("source", "all").strip().lower()
    if source_filter not in ("all", "dataset", "aggregate", "form"):
        source_filter = "all"
    department_filter = request.args.get("department", "").strip()
    search_query = request.args.get("search", "").strip()
    batch_id = request.args.get("batch_id", type=int)

    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT DISTINCT e.department
                FROM submissions s JOIN employees e ON e.id=s.employee_id
                WHERE e.department IS NOT NULL AND e.department <> ''
                ORDER BY e.department
            """)
            departments = [row["department"] for row in cur.fetchall()]
            cur.execute("""
                SELECT id, source_filename, total_records, import_type, imported_by, imported_at
                FROM dataset_import_batches ORDER BY id DESC LIMIT 50
            """)
            batches = cur.fetchall()

    if source_filter == "form":
        batch_id = None

    # Summary cards/charts follow the source, batch, and department filters.
    # The ID search is intentionally limited to the Data Submission table below.
    factor_rows = get_submission_factor_rows(
        source_filter=source_filter,
        department=department_filter or None,
        batch_id=batch_id,
    )
    report, _ = build_submission_aggregate_report(factor_rows)

    table_factor_rows = get_submission_factor_rows(
        source_filter=source_filter,
        department=department_filter or None,
        batch_id=batch_id,
        search=search_query or None,
    )
    _, submission_rows = build_submission_aggregate_report(table_factor_rows)

    page_size = 25
    total_filtered = len(submission_rows)
    total_pages = max(1, math.ceil(total_filtered / page_size))
    page_number = request.args.get("page", default=1, type=int) or 1
    page_number = min(max(page_number, 1), total_pages)
    offset = (page_number - 1) * page_size
    page_rows = submission_rows[offset:offset + page_size]

    selected_batch = next((item for item in batches if item["id"] == batch_id), None)
    return render_template(
        "aggregate_import.html",
        batches=batches,
        selected_batch=selected_batch,
        source_filter=source_filter,
        batch_id=batch_id,
        departments=departments,
        department_filter=department_filter,
        search_query=search_query,
        report=report,
        rows=page_rows,
        page=page_number,
        total_pages=total_pages,
        total_filtered=total_filtered,
    )


@app.route("/admin/import-aggregate/export.xlsx")
@admin_required
def export_aggregate_excel():
    source_filter = request.args.get("source", "all").strip().lower()
    if source_filter not in ("all", "dataset", "aggregate", "form"):
        source_filter = "all"
    department = request.args.get("department", "").strip()
    batch_id = request.args.get("batch_id", type=int)
    search_query = request.args.get("search", "").strip()
    factor_rows = get_submission_factor_rows(
        source_filter=source_filter,
        department=department or None,
        batch_id=batch_id,
        search=search_query or None,
    )
    report, submissions = build_submission_aggregate_report(factor_rows)

    detail_records = []
    for item in submissions:
        record = {
            "Submission ID": item["submission_id"],
            "ID Number": item.get("employee_code"),
            "Departemen": item.get("department"),
            "Sumber data": item["source_type"],
            "Batch import": item.get("source_batch_id"),
            "Waktu pengisian": item["submitted_at"],
            "Total skor enam faktor": item["total_score"],
        }
        for factor in AGGREGATE_FACTOR_FIELDS:
            record[f"Skor {factor['name']}"] = item["scores"].get(factor["key"])
            record[f"Kategori {factor['name']}"] = item["categories"].get(factor["key"])
        detail_records.append(record)

    summary = pd.DataFrame([
        {
            "Faktor": item["name"],
            "Rata-rata skor": item["average"],
            "Skor minimum": item["minimum"],
            "Skor maksimum": item["maximum"],
            "Jumlah submission": item["count"],
        }
        for item in report["factors"]
    ])
    distribution = pd.DataFrame([
        {
            "Faktor": item["name"],
            "Ringan": item["counts"][CLASSES[0]],
            "Sedang": item["counts"][CLASSES[1]],
            "Berat": item["counts"][CLASSES[2]],
        }
        for item in report["factors"]
    ])
    department_rows = []
    for item in report["departments"]:
        record = {
            "Departemen": item["name"],
            "Jumlah submission": item["count"],
            "Rata-rata total": item["average_total"],
        }
        for factor in AGGREGATE_FACTOR_FIELDS:
            record[f"Rata-rata {factor['name']}"] = item["averages"][factor["key"]]
        department_rows.append(record)

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        summary.to_excel(writer, index=False, sheet_name="Ringkasan")
        distribution.to_excel(writer, index=False, sheet_name="Distribusi")
        pd.DataFrame(department_rows).to_excel(writer, index=False, sheet_name="Per Departemen")
        pd.DataFrame(detail_records).to_excel(writer, index=False, sheet_name="Detail Submission")
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name="analisis_submission_stres_karyawan.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/admin/reset-data", methods=["POST"])
@admin_required
def reset_all_data():
    """Delete research/test data and trained model files while preserving admin accounts."""
    if request.form.get("confirmation") != "HAPUS SEMUA DATA":
        flash("Reset dibatalkan karena konfirmasi tidak valid.", "warning")
        return redirect(url_for("import_aggregate"))

    try:
        with db_connection() as conn:
            try:
                with conn.cursor() as cur:
                    # Delete child rows first to respect foreign-key relationships.
                    for table_name in (
                        "factor_results",
                        "answers",
                        "submissions",
                        "aggregate_factor_scores",
                        "aggregate_import_batches",
                        "dataset_import_batches",
                        "employees",
                        "employee_code_registry",
                        "model_metrics",
                    ):
                        cur.execute(f"DELETE FROM {table_name}")
                conn.commit()
            except Exception:
                conn.rollback()
                raise

        deleted_models = 0
        for factor in FACTORS:
            path = model_path(factor)
            try:
                if path.exists():
                    path.unlink()
                    deleted_models += 1
            except OSError:
                logger.exception("Tidak dapat menghapus file model %s saat reset.", path)

        flash(
            "Seluruh data submission, jawaban, hasil faktor, riwayat import, dan evaluasi telah dihapus. "
            f"{deleted_models} file model dihapus. Akun administrator tetap tersimpan.",
            "success",
        )
    except Exception:
        logger.exception("Reset seluruh data StressCheck gagal.")
        flash("Reset gagal. Tidak semua data dihapus; periksa log aplikasi dan database.", "danger")

    return redirect(url_for("import_aggregate"))


@app.route("/admin/confusion")
@admin_required
def confusion():
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT mm.factor_key, mm.trained_at, mm.sample_count, mm.accuracy,
                       mm.confusion_json, mm.report_json
                FROM model_metrics mm
                WHERE NOT EXISTS (
                    SELECT 1 FROM model_metrics newer
                    WHERE newer.factor_key=mm.factor_key
                      AND (newer.trained_at > mm.trained_at
                           OR (newer.trained_at = mm.trained_at AND newer.id > mm.id))
                )
                ORDER BY mm.factor_key
            """)
            metric_rows = cur.fetchall()

            # Recalculate live model-vs-rule agreement every time this page opens.
            # Each newly saved questionnaire therefore appears without retraining.
            cur.execute("""
                SELECT fr.factor_key, fr.rule_class AS reference_class,
                       fr.predicted_class
                FROM submissions s
                JOIN factor_results fr ON fr.submission_id=s.id
                WHERE s.source_type='form'
                  AND fr.predicted_class IS NOT NULL
                  AND fr.model_version LIKE '%%Naive Bayes%%'
            """)
            live_rows = cur.fetchall()

    latest_by_factor = {row["factor_key"]: row for row in metric_rows}
    live_by_factor = {}
    for row in live_rows:
        if row["reference_class"] not in CLASSES or row["predicted_class"] not in CLASSES:
            continue
        group = live_by_factor.setdefault(row["factor_key"], {"actual": [], "predicted": []})
        group["actual"].append(row["reference_class"])
        group["predicted"].append(row["predicted_class"])

    rows = []
    for factor in FACTORS:
        row = latest_by_factor.get(factor["key"], {
            "factor_key": factor["key"],
            "trained_at": None,
            "sample_count": 0,
            "accuracy": None,
            "confusion_json": None,
            "report_json": None,
        })
        for column in ("confusion_json", "report_json"):
            value = row.get(column)
            if isinstance(value, str):
                try:
                    row[column] = json.loads(value)
                except json.JSONDecodeError:
                    row[column] = None

        report_data = row.get("report_json") or {}
        evaluation_info = report_data.get("_evaluation", {}) if isinstance(report_data, dict) else {}
        # Backward compatibility for earlier records using the same 75:25 split.
        if row.get("accuracy") is not None and not evaluation_info and row.get("sample_count"):
            old_test_count = math.ceil(int(row["sample_count"]) * 0.25)
            evaluation_info = {
                "total_count": int(row["sample_count"]),
                "train_count": int(row["sample_count"]) - old_test_count,
                "test_count": old_test_count,
                "train_percent": 75,
                "test_percent": 25,
                "split_method": "stratified",
                "evaluated": True,
            }
        row["evaluation_info"] = evaluation_info

        live = live_by_factor.get(factor["key"], {"actual": [], "predicted": []})
        row["live_count"] = len(live["actual"])
        row["live_accuracy"] = None
        row["live_confusion"] = None
        row["live_report"] = None
        if row["live_count"]:
            row["live_accuracy"] = float(
                accuracy_score(live["actual"], live["predicted"])
            )
            row["live_confusion"] = confusion_matrix(
                live["actual"], live["predicted"], labels=CLASSES
            ).tolist()
            row["live_report"] = classification_report(
                live["actual"], live["predicted"],
                labels=CLASSES, target_names=CLASSES,
                output_dict=True, zero_division=0,
            )
        rows.append(row)

    has_training = any(row["trained_at"] for row in rows)
    has_live = any(row["live_count"] for row in rows)
    return render_template(
        "confusion.html",
        rows=rows,
        factors=FACTORS,
        classes=CLASSES,
        has_training=has_training,
        has_live=has_live,
    )


@app.route("/health")
def health():
    try:
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 AS ok")
                cur.fetchone()
        return {"status": "ok", "database": "connected"}, 200
    except Exception:
        logger.exception("Health check database gagal.")
        return {"status": "error", "database": "unavailable"}, 503


if __name__ == "__main__":
    try:
        init_db()
        ensure_admin_user()
    except Exception as exc:
        logger.exception("Inisialisasi gagal. Pastikan database sudah dibuat: %s", exc)
        raise SystemExit(
            "Gagal menginisialisasi database. Buat db_stres_karyawan di MySQL "
            "dan periksa pengaturan pada file .env."
        )
    app.run(
        host=os.getenv("FLASK_HOST", "0.0.0.0"),
        port=int(os.getenv("FLASK_PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "false").lower() == "true",
    )
