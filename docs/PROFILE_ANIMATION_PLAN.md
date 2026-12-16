# Implementation plan untuk animasi profil GitHub

## Keputusan desain

Kembalikan kartu Activity archive dari `57e5a76`. Pertahankan grafik bulanan yang naik berurutan, dua angka utama, dan warna kertas serta tinta biru dari arrete.me. Pertahankan README pendek dengan "I use Arch btw." sebagai satu baris. Detail tiap repo tetap bisa dijelajahi lewat profil GitHub.

Tambahan berikutnya adalah **Pull requests opened**, sebuah jalur enam bulan yang menyatu dengan kartu lama. Pengunjung langsung melihat kapan Rei aktif membuka PR. Bulan berjalan diberi label *to date*.

| Konsep | Kelebihan | Keputusan |
|---|---|---|
| Jalur PR bulanan | Urutan gerak mengikuti waktu, titik punya arti, dan warna dapat memakai palet yang sudah ada | Pilih |
| Riwayat PR terbaru | Bisa menampilkan peristiwa nyata, tetapi judul dan nama repo memperpanjang profil dan mempersempit ruang di ponsel | Simpan untuk halaman GitHub |
| Contribution snake | Contoh SVG yang bisa hidup di README, tetapi geraknya membacakan ulang grafik kontribusi dan menambah tinggi halaman | Referensi kelayakan teknis |

## Riset terfokus

Pada 16 Desember 2026, pencarian tentang GitHub GraphQL contribution counts, SVG dalam elemen gambar, dan animated contribution README menghasilkan tiga batas desain.

- GitHub menyediakan `totalPullRequestContributions` untuk PR yang dibuka pada interval tertentu. Dua kueri dengan akses CLI mengembalikan 1 untuk November 2026 dan 6 untuk 1–16 Desember 2026. Ini bukti bidangnya tersedia, bukan jumlah yang perlu di-hardcode. Cakupan token Actions dapat berbeda. [GitHub GraphQL Users](https://docs.github.com/en/graphql/reference/users#contributionscollection)
- SVG yang dimuat sebagai gambar punya batas pada skrip, interaksi, dan aset eksternal. CSS deklaratif tetap cocok untuk animasi yang berjalan saat gambar dimuat. Perilaku yang harus diuji adalah lewat gambar dalam README, termasuk pengaturan gerak perangkat. [MDN SVG as an image](https://developer.mozilla.org/en-US/docs/Web/SVG/Guides/SVG_as_an_image) · [MDN reduced motion](https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion)
- Platane menunjukkan model distribusi yang berjalan dengan SVG dan GitHub Actions. Untuk profil ini, satu jalur yang menjelaskan aktivitas PR lebih dekat dengan tampilan arsip arrete.me. Referensi warna lokal ada di `MaverickWeb/src/styles/global.css`. [Platane/snk](https://github.com/Platane/snk)

## Urutan implementasi

1. **Data.** Di `scripts/update_stats.py`, tambahkan enam titik `(bulan, jumlah PR dibuka)` ke snapshot. Kirim enam alias bulanan dalam kueri GraphQL yang sama dengan statistik sekarang. Pakai awal bulan UTC dan akhir interval sebelum bulan berikutnya. Bulan berjalan berakhir pada akhir hari pengambilan data UTC. Tampilkan nol yang valid sebagai nol. Jika kueri gagal, pertahankan gambar yang terakhir berhasil diterbitkan. Publikasikan agregat saja.
2. **Tata letak.** Gunakan kolom README GitHub yang sekarang, dengan jalur PR di bawah grafik utama. Sejajarkan tepi kiri dan kanan dengan grafik. Tampilkan enam posisi yang berjarak sama, dengan titik kosong untuk nol dan jumlah tetap terbaca. Pertahankan kertas `#f9f5e8`, tinta `#1d3a63`, biru `#4a68a0`, dan merah `#9b3a2b` untuk bulan dengan PR terbanyak. Pakai Georgia untuk judul dan sans serif untuk label.
3. **Gerak.** Tujuannya memperlihatkan urutan aktivitas dari bulan terlama ke terbaru. Setelah batang bulanan mulai naik, garis PR tersingkap satu kali dari kiri dengan `scaleX` selama 280 ms. Titik aktif muncul berurutan menggunakan opacity dan skala ringan selama 180 ms, jeda 40 ms per titik, dan kurva `cubic-bezier(.23, 1, .32, 1)`. Angka dan label tetap diam. Versi reduced motion dan versi tanpa CSS langsung memperlihatkan hasil akhir.
4. **Cek sebelum push.** Buat pratinjau pada desktop dan pada lebar 390 px, termasuk kolom gambar sekitar 308 px. Periksa teks pada frame awal dan akhir, kontras, nol PR, pergantian tahun, dan bulan yang belum selesai. Bandingkan enam angka dengan GraphQL dan pastikan update identik tidak menghasilkan diff. Kartu menjadi tautan biasa ke daftar PR publik Rei. Setelah push, tunggu Actions sukses dan rekam dua frame di profil GitHub agar animasi dalam gambar benar-benar terverifikasi.

Kriteria selesai mencakup grafik lama yang tetap bergerak, jalur PR yang terbaca dan berjalan sekali, dua angka utama konsisten dengan snapshot yang sama, serta README tanpa tabel atau daftar repo tambahan.
