# Kiểm thử Task 11D

Kiểm thử Windows dùng fixture tổng hợp cho batch, mapping, journal, OOM, resume và schema. Notebook được kiểm tra cấu trúc JSON và cú pháp Python. Chưa chạy inference thật trên Colab và chưa tải trọng số mô hình.

Bộ kiểm thử gồm 11 ca, trong đó có dtype T4 mô phỏng, định dạng chat Gemma, left padding, cắt đầu ra theo chiều rộng đã pad và EOS từng dòng, dừng sau batch, phát hiện chunk thiếu/hỏng, tái dựng CSV, kiểm tra thứ tự ID, ba giai đoạn benchmark, cổng chạy 300 và đối chiếu SHA-256 nguồn/gói ZIP.

Lệnh kiểm thử từ workspace

```powershell
python -B -m unittest discover -s .\11d_colab_optimization -p 'test_*.py' -v
```
