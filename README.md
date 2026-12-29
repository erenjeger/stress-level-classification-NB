# Stress Level Classification — Naive Bayes

Aplikasi Flask untuk pengolahan data stres kerja karyawan dengan enam faktor, Categorical Naive Bayes, dashboard admin, evaluasi model, riwayat submission, dan ekspor Excel.

> Aplikasi ini adalah alat bantu pengolahan data penelitian, bukan alat diagnosis medis atau psikologis.

## Fitur

- Form publik tanpa login untuk 30 pernyataan skala 1–7; identitas menggunakan ID Number, bukan nama karyawan.
- ID Number wajib dan dicek unik pada form serta upload dataset menggunakan tabel registry database.
- Pencarian data submission berdasarkan ID Number atau nomor submission, ditambah filter sumber, batch, dan departemen.
- Dua template upload yang dapat diunduh: rekap skor agregat dan dataset jawaban 30 item.
- Tombol training ulang membaca seluruh submission training berlabel dari database, bukan hanya batch upload terakhir.
- Evaluasi langsung diperbarui dari submission form yang memiliki prediksi model.
- Import workbook rekap skor agregat enam faktor dari perusahaan, tanpa membutuhkan jawaban per butir.
- Deteksi otomatis baris header workbook pada beberapa baris pertama sheet Excel.
- Pembuatan kategori target dari skor faktor dengan ambang yang dikonfigurasi pada aplikasi.
- Training enam model Categorical Naive Bayes; setiap model memprediksi kategori satu faktor dari kategori lima faktor lainnya.
- Prediksi pada kuesioner publik menggunakan kategori skor lima faktor lain sebagai fitur jika model agregat tersedia.
- Kompatibilitas dengan dataset lama yang berisi jawaban_1–jawaban_30 dan enam kolom label.
- Login admin, dashboard, riwayat, confusion matrix, classification report, dan ekspor Excel.
- Analisis submission dengan filter sumber, batch, dan departemen.
- Label target, prediksi Naive Bayes, dan fallback aturan skor ditampilkan sebagai sumber hasil yang berbeda.
- MySQL/MariaDB melalui PyMySQL.

## Teknologi

Python, Flask, Flask-WTF (CSRF), MySQL/MariaDB, PyMySQL, pandas, NumPy, scikit-learn, joblib, openpyxl, dan xlrd.

## Persyaratan

- Python 3.10 atau lebih baru.
- XAMPP dengan MySQL/MariaDB aktif.
- MySQL 8+ atau MariaDB yang mendukung tipe JSON dan fungsi SQL yang digunakan.
- DBeaver opsional untuk mengelola database.

## Instalasi Windows + XAMPP

### 1. Buat database

Jalankan MySQL pada XAMPP. Di DBeaver, phpMyAdmin, atau MySQL console jalankan:

```sql
CREATE DATABASE db_stres_karyawan
CHARACTER SET utf8mb4
COLLATE utf8mb4_unicode_ci;
```

Aplikasi membuat tabel saat pertama dijalankan. Database harus sudah ada.

### 2. Siapkan Python environment

Buka terminal pada folder repository:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Jika PowerShell memblokir aktivasi environment, gunakan terminal CMD atau jalankan Python dari environment sesuai kebijakan komputer Anda.

### 3. Konfigurasi environment

Salin file contoh:

```powershell
Copy-Item .env.example .env
```

Buka `.env` lalu atur:
- `DB_HOST=localhost`
- `DB_PORT=3306`
- `DB_USER=root`
- `DB_PASSWORD=` (kosong jika root XAMPP Anda memang tanpa password)
- `DB_NAME=db_stres_karyawan`
- Ganti `FLASK_SECRET_KEY` dengan nilai acak yang panjang.
- Atur `ADMIN_USERNAME` dan `ADMIN_PASSWORD` yang kuat.

Jangan commit file `.env` ke GitHub.

### 4. Jalankan aplikasi

```powershell
python app.py
```

Buka:
- Kuesioner: http://127.0.0.1:5000/
- Login admin: http://127.0.0.1:5000/admin/login
- Health check: http://127.0.0.1:5000/health

Tabel dibuat otomatis. Akun admin pertama dibuat dari `ADMIN_USERNAME` dan `ADMIN_PASSWORD` saat aplikasi mulai, jika username tersebut belum ada.

Jika variabel admin diubah setelah akun sudah dibuat, password lama tidak otomatis diganti.

### Kuesioner melalui QR Code tanpa hosting

Dashboard admin menyediakan QR Code untuk membuka formulir kuesioner dari HP. Fitur ini menggunakan jaringan lokal; tidak memerlukan hosting atau domain publik.

1. Pastikan komputer yang menjalankan Flask dan HP terhubung ke Wi-Fi yang sama (hindari Guest Wi-Fi atau jaringan dengan client isolation).
2. Pada file `.env` lokal, ubah `FLASK_HOST=127.0.0.1` menjadi `FLASK_HOST=0.0.0.0`. Contoh konfigurasi baru sudah menggunakan nilai tersebut.
3. Jalankan `pip install -r requirements.txt` agar paket pembuat QR Code terpasang.
4. Restart aplikasi dengan `python app.py`, lalu login admin dan buka Dashboard.
5. Pindai QR Code pada bagian **Bagikan kuesioner** menggunakan kamera HP. Link akan menuju alamat IPv4 lokal komputer.
6. Jika Windows Defender Firewall meminta izin, izinkan Python pada jaringan **Private**. Jangan membuka port MySQL ke jaringan.
7. Jika alamat otomatis tidak tepat (misalnya komputer memakai beberapa adapter Wi-Fi/VPN), atur `FLASK_LAN_HOST=192.168.x.x` pada `.env` menggunakan alamat IPv4 komputer yang benar, lalu restart Flask.

Form di HP tetap mengirim jawaban ke Flask di komputer dan disimpan oleh koneksi MySQL lokal komputer tersebut. Komputer harus tetap menyala dan Flask tetap berjalan selama pengisian. Akses tidak tersedia dari luar Wi-Fi/jaringan lokal; untuk akses lintas lokasi memang diperlukan hosting atau VPN yang dikonfigurasi khusus.

## Alur import workbook rekap skor faktor

Menu **Training Model** kini memprioritaskan workbook Excel rekap dari perusahaan, misalnya `Psikologi 1(1).xlsx`. Parser mencari header pada 15 baris pertama di setiap sheet. Workbook sumber yang sudah diperiksa memiliki header pada baris ke-4 di sheet `Yang dikirim`.

Kolom yang dikenali:
- `ID NUMBER`: identitas wajib dan harus unik.
- `BAGIAN`: departemen/bagian (opsional).
- Kolom nama/identitas personal tidak diperlukan; aplikasi menampilkan ID Number saja.
- `Ketaksan Peran`
- `Konflik Peran`
- `Beban Berlebih Kuantitatif`
- `Beban Berlebih Kualitatif`
- `Pengembangan Karir`
- `Tanggung Jawab Kepada Orang Lain`
- `Total` (opsional; jika tersedia dibandingkan dengan penjumlahan enam skor faktor).

Proses import:
1. Membaca enam skor numerik agregat dari setiap baris responden.
2. Memeriksa bahwa skor berupa bilangan bulat dalam rentang 0–35. Nilai di bawah 5 tetap disimpan apa adanya dan diberi peringatan, tidak dikoreksi otomatis.
3. Menghasilkan target kategori untuk masing-masing faktor berdasarkan aturan skor aplikasi.
4. Melatih enam model Categorical Naive Bayes. Untuk model faktor tertentu, fitur yang digunakan adalah kategori dari lima faktor lainnya; kategori faktor yang menjadi target tidak dimasukkan sebagai fitur model itu.
5. Menyimpan satu submission dan enam hasil faktor per baris workbook. Tidak ada baris yang dimasukkan ke tabel `answers`, karena jawaban item mentah memang tidak tersedia.
6. Menyimpan hasil evaluasi holdout stratified dan file model.

Setiap file dengan SHA-256 yang sama hanya dapat diimpor sekali untuk mencegah batch yang sama masuk dua kali. Nama kolom boleh sama pada file yang berbeda; yang perlu berbeda adalah isi data dan ID Number-nya. ID Number wajib, tidak boleh kosong, tidak boleh duplikat dalam satu file, dan tidak boleh sudah terdaftar di database. Jika file sumber lama memiliki ID duplikat, perbaiki baris duplikat sebelum mengimpor ulang. Data historis yang sudah tersimpan tidak dihapus oleh validasi ini.

### Catatan metodologis penting

Workbook rekap yang diperiksa berisi **skor agregat**, bukan kolom kategori teks. Karena itu, kategori target dibentuk oleh aplikasi menggunakan ambang yang saat ini dipakai:
- Skor ≤ 9: Stres Ringan
- Skor 10–24: Stres Sedang
- Skor > 24: Stres Berat

Ambang ini harus diverifikasi terhadap instrumen dan pedoman resmi penelitian sebelum hasil digunakan. Karena label target diturunkan dari skor menggunakan aturan tersebut, akurasi holdout bukan validasi independen atas kategori atau bukti bahwa Naive Bayes lebih unggul daripada aturan skor. Untuk workbook rekap, model mempelajari pola hubungan kategori antarfaktor. Kategori "Berat" yang tidak ada pada faktor tertentu juga tidak dapat dipelajari oleh model untuk faktor tersebut.

Saat kuesioner publik diisi, aplikasi menghitung enam skor dari 30 jawaban, mengubah lima faktor lain menjadi kategori fitur, lalu meminta model memprediksi kategori faktor target. Kategori aturan skor tetap ditampilkan sebagai pembanding. Jika model agregat belum tersedia, aplikasi menggunakan fallback aturan skor.

## Format dataset jawaban item

Dataset jawaban item tersedia melalui tombol **Unduh template jawaban 30 item** (XLSX) atau **Unduh CSV jawaban item** pada halaman Training Model. Format wajib:

- `employee_code`: ID Number wajib dan unik.
- `department`: opsional.
- `answer_1` sampai `answer_30`: bilangan bulat 1–7.
- Enam label target: `label_ketaksaan_peran`, `label_konflik_peran`, `label_beban_kuantitatif`, `label_beban_kualitatif`, `label_pengembangan_karir`, dan `label_tanggung_jawab`. Nilai label harus persis salah satu dari `Stres Ringan`, `Stres Sedang`, `Stres Berat`.

Format Excel dan CSV untuk dataset jawaban item didukung. Kolom `employee_name` tidak lagi diperlukan dan tidak ditampilkan; file lama yang masih memilikinya akan mengabaikan kolom nama. Dataset jawaban item disimpan dengan `source_type='dataset'`; workbook rekap skor faktor disimpan sebagai `source_type='aggregate'`; kuesioner publik memakai `source_type='form'`.

File yang sama persis (SHA-256 identik) ditolak untuk mencegah duplikasi batch. File baru dengan header yang sama tetap bisa diunggah selama datanya baru dan seluruh ID Number berbeda dari ID di database.

## Analisis Submission

Menu **Analisis Submission** membaca data dari `submissions` dan `factor_results`, dengan:
- Pencarian ID Number atau nomor submission berada di bagian **Data submission**, bukan di filter ringkasan di bagian atas.
- Tombol **Reset seluruh data** tersedia untuk admin. Tombol meminta konfirmasi dengan mengetik `HAPUS SEMUA DATA`; tindakan ini menghapus seluruh submission, jawaban, hasil faktor, riwayat import, registry ID, metrik evaluasi, dan enam file model. Akun administrator serta struktur tabel tetap dipertahankan.
- Pencarian berdasarkan ID Number atau nomor submission, serta filter sumber, batch, dan departemen.
- Jumlah submission, identitas responden, rerata skor faktor, dan jumlah departemen.
- Rerata, minimum, maksimum, dan distribusi kategori enam faktor.
- Perbandingan departemen, tabel detail dengan pagination, dan ekspor Excel.
- Keterangan apakah kategori berasal dari skor agregat, label dataset, prediksi Naive Bayes, atau fallback aturan skor.

### Training ulang dan evaluasi kuesioner langsung

Tombol **Training ulang dari seluruh data** pada halaman Evaluasi membaca seluruh submission dari tiga sumber:
- `dataset`: dataset jawaban item, memakai enam `training_label`.
- `aggregate`: rekap enam skor faktor, memakai enam `training_label`.
- `form`: kuesioner langsung, memakai `rule_class` (kategori yang diturunkan dari skor faktor) sebagai label training.

Dengan demikian, setiap kuesioner langsung yang sudah tersimpan dan memiliki enam faktor lengkap ikut dimasukkan ketika tombol Training Ulang ditekan. Aplikasi menampilkan jumlah data dari masing-masing sumber pada halaman Evaluasi. Training ulang membentuk fitur dari kategori lima faktor lain agar seluruh sumber menggunakan representasi fitur yang sama.

Label kuesioner langsung berasal dari aturan skor aplikasi, bukan penilaian ahli yang independen. Karena itu, metrik holdout setelah sumber `form` dimasukkan mengukur kemampuan model mempelajari label turunan aturan skor; metrik tersebut tidak boleh ditafsirkan sebagai validasi independen terhadap tingkat stres karyawan.

Bagian **Prediksi saat kuesioner diisi** tetap merupakan perbandingan historis antara `predicted_class` yang tersimpan ketika responden mengirim form dan `rule_class` saat itu, bukan evaluasi holdout model hasil training ulang terbaru.

Tabel `aggregate_import_batches` dan `aggregate_factor_scores` dari versi impor lama tetap dipertahankan untuk menjaga data historis. Dashboard saat ini berpusat pada tabel submission.

## Struktur utama

```text
app.py
templates/
  base.html
  index.html
  result.html
  admin_login.html
  admin_dashboard.html
  training.html
  training_result.html
  history.html
  confusion.html
static/
  css/style.css
docs/PRD.md
requirements.txt
.env.example
```

## Struktur database

File SQL lengkap tersedia pada `database/schema.sql`, sedangkan penjelasan relasi tabel tersedia pada `database/README.md`. Jalankan file SQL tersebut pada koneksi MySQL/MariaDB melalui DBeaver untuk instalasi baru. Untuk database lama, aplikasi menjalankan migrasi kolom, indeks, dan registry pada startup tanpa menghapus submission historis.

Tabel utama:

- `employees`: identitas karyawan dan departemen. `employee_name` dipertahankan sebagai kolom kompatibilitas lama; data baru menyimpan ID Number sebagai placeholder dan tampilan tidak lagi menampilkan nama.
- `employee_code_registry`: daftar ID Number unik; primary key mencegah ID digunakan ulang pada form dan upload baru.
- `dataset_import_batches`: metadata file, hash SHA-256, jenis dan waktu import.
- `submissions`: satu catatan pengisian atau baris dataset; terhubung dengan karyawan dan batch.
- `answers`: jawaban mentah 30 item (hanya untuk kuesioner form dan dataset item).
- `factor_results`: skor, kategori aturan, label training, prediksi, dan probabilitas per faktor.
- `model_metrics`: riwayat evaluasi holdout setiap kali model dilatih.
- `admin_users`: akun admin dan password hash.
- `aggregate_import_batches`, `aggregate_factor_scores`: tabel legacy yang tetap dipertahankan.

## Security notes

- Admin routes dilindungi session login.
- Password admin disimpan sebagai password hash.
- Form POST dilindungi CSRF.
- Ukuran upload dibatasi 10 MB dan nama file diamankan.
- Untuk deployment publik, gunakan HTTPS, secret key unik, password DB yang kuat, backup teratur, dan server WSGI production. Jangan aktifkan debug mode di server publik.

## Status

Perubahan alur rekap skor faktor berada pada branch pengembangan `feature/aggregate-score-dashboard`. Lakukan pengujian fungsional di lingkungan lokal XAMPP sebelum digunakan untuk analisis penelitian.
