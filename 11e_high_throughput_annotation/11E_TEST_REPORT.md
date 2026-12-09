# Kiểm thử Task 11E

```powershell
python -B -m unittest discover -s .\11e_high_throughput_annotation -p 'test_*.py' -v
```

Kiểm tra dùng fixture tổng hợp cho inference, schema, mapping, token hóa ứng viên, OOM, checkpoint và trạng thái benchmark. GPU thực tế, trọng số và dự đoán nghiên cứu nằm ngoài lần kiểm thử này.

9/9 kiểm thử đạt trên Windows. Hai notebook đạt kiểm tra cấu trúc và biên dịch code cell. Kiểm tra lại SHA-256 của 22 mục bàn giao 11C và 25 mục bàn giao 11D. CLI `status` chạy từ thư mục ngoài gói.

CLI `doctor` phát hiện Windows 11, Python 3.12.10, RTX 3060 với compute capability 8.6, driver 610.88, 12.288 MiB VRAM tổng và 9.119 MiB rảnh tại thời điểm kiểm tra. Còn khoảng 1.266 MiB RAM khả dụng. Python hệ thống chưa có PyTorch nên kiểm tra CUDA qua PyTorch chưa thực hiện được. Để thử local, dùng venv từ README và đo lại RAM rảnh trước khi nạp model.
