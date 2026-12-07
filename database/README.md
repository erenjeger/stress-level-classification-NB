# Struktur Database StressCheck

Database utama: `db_stres_karyawan`

Gunakan `schema.sql` untuk menyiapkan database dan tabel pada instalasi baru. Untuk database yang sudah berjalan, jangan menghapus atau membuat ulang database. Jalankan aplikasi dengan `python app.py`; fungsi `init_db()` akan membuat tabel yang belum ada dan menambahkan kolom/indeks/registry yang dibutuhkan tanpa menghapus submission lama.

## Relasi tabel

```mermaid
erDiagram
    EMPLOYEES ||--o{ SUBMISSIONS : has
    DATASET_IMPORT_BATCHES ||--o{ SUBMISSIONS : imports
    SUBMISSIONS ||--o{ ANSWERS : contains
    SUBMISSIONS ||--o{ FACTOR_RESULTS : calculates
    EMPLOYEES {
        bigint id PK
        varchar employee_code
        varchar department
    }
    EMPLOYEE_CODE_REGISTRY {
        varchar employee_code PK
    }
    DATASET_IMPORT_BATCHES {
        bigint id PK
        char source_sha256 UK
        varchar import_type
        int total_records
    }
    SUBMISSIONS {
        bigint id PK
        bigint employee_id FK
        bigint source_batch_id FK
        varchar source_type
        int total_score
    }
    ANSWERS {
        bigint id PK
        bigint submission_id FK
        smallint question_no
        smallint answer
    }
    FACTOR_RESULTS {
        bigint id PK
        bigint submission_id FK
        varchar factor_key
        smallint factor_score
        varchar rule_class
        varchar training_label
        varchar predicted_class
        json probabilities
    }
    MODEL_METRICS {
        bigint id PK
        varchar factor_key
        datetime trained_at
        int sample_count
        decimal accuracy
    }
    ADMIN_USERS {
        bigint id PK
        varchar username UK
        varchar password_hash
    }
```

## Tabel dan kegunaannya

| Tabel | Kegunaan |
|---|---|
| `employees` | Profil teknis responden, ID Number, dan departemen. Kolom `employee_name` dipertahankan untuk kompatibilitas database lama; aplikasi baru mengisi placeholder ID dan tidak menampilkan nama. |
| `employee_code_registry` | Registry ID Number unik. Primary key mencegah ID dipakai ulang pada pengisian form dan upload baru. |
| `dataset_import_batches` | Metadata file upload: nama file, SHA-256, jumlah baris, jenis dataset, pengunggah, dan waktu. |
| `submissions` | Satu baris untuk setiap pengisian kuesioner atau baris dataset. Menyimpan sumber data dan batch asal. |
| `answers` | Menyimpan jawaban 30 butir jika jawaban mentah tersedia. Workbook rekap agregat tidak menghasilkan baris pada tabel ini. |
| `factor_results` | Menyimpan skor dan kategori enam faktor, label training, prediksi model, probabilitas, dan versi/metode. |
| `model_metrics` | Riwayat evaluasi holdout per faktor saat training. |
| `admin_users` | Akun administrator dan password hash. |
| `aggregate_import_batches`, `aggregate_factor_scores` | Tabel kompatibilitas untuk alur impor agregat versi lama; dipertahankan agar data historis tidak hilang. |

## Jenis sumber pada `submissions.source_type`

- `form`: isian kuesioner langsung; menyimpan 30 jawaban dan enam hasil faktor.
- `dataset`: upload dataset jawaban 30 item; menyimpan 30 jawaban dan enam label training.
- `aggregate`: upload rekap skor enam faktor; menyimpan enam skor dan label turunan, tanpa membuat jawaban mentah.

## Aturan ID Number

- ID Number wajib diisi di form dan pada kedua jenis template upload.
- ID dinormalisasi dengan menghapus spasi tepi dan mengubah huruf menjadi kapital.
- ID kosong atau duplikat dalam satu file akan menolak upload.
- ID yang sudah tercatat di registry database akan ditolak untuk pengisian form atau upload baru.
- Data historis dengan ID duplikat tidak dihapus otomatis; registry hanya menyimpan satu entri untuk setiap kode lama yang berbeda.

## Catatan evaluasi

Evaluasi holdout tersimpan di `model_metrics`. Pengisian form langsung tidak memiliki label ground-truth independen. Karena itu, ringkasan live pada halaman Evaluasi membandingkan hasil Naive Bayes dengan kategori aturan skor dan harus dibaca sebagai kesesuaian terhadap aturan, bukan akurasi independen.

