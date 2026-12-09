# Task 11E trên Windows

Chạy từ `F:\XuLy\11e_high_throughput_annotation` hoặc thư mục ZIP đã giải nén. Python 3.12 x64 là lựa chọn khuyến nghị. Tạo venv riêng và dùng wheel CUDA 12.6 đã ghim. Driver phải hỗ trợ runtime CUDA của wheel. Không cần cài CUDA Toolkit riêng cho cấu hình này. [PyTorch wheel](https://pytorch.org/get-started/previous-versions/), [BitsAndBytes 0.47.0](https://pypi.org/project/bitsandbytes/0.47.0/)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements_windows.txt
.\.venv\Scripts\python.exe local_runner.py doctor
```

Ví dụ với Python trong venv, sau khi xác minh quyền dữ liệu và riêng tư

```powershell
python local_runner.py benchmark --quick --confirm-rights --confirm-privacy --allow-download
python local_runner.py benchmark --quick --confirm-rights --confirm-privacy
python local_runner.py status
python local_runner.py benchmark --confirm --confirm-rights --confirm-privacy
python local_runner.py annotate --limit 300 --approve-annotate --confirm-rights --confirm-privacy --mode logits --prompt ultra --batch 4
python local_runner.py resume --run-id RUN_ID --limit 48 --approve-annotate --confirm-rights --confirm-privacy
```

Chỉ thêm `--allow-download` nếu chấp thuận tải snapshot được cố định. Mặc định loader chỉ đọc cache. Đặt `--cache F:\XuLy\model_cache` và `--output F:\XuLy\11e_outputs` trước subcommand nếu muốn đổi vị trí. Giữ cùng đường dẫn kết quả khi resume. Có thể dùng `benchmark --smoke` hoặc `benchmark --diagnostic`. Sau Stage B, `benchmark --confirm --full-control` đo thêm một lượt Full 36 mẫu.

RTX 3060 thử FP16 trước. Đặt `--dtype native` dưới tag riêng để đo BF16 phần cứng. Khi bỏ `--batch`, annotation chọn batch khởi điểm theo VRAM rảnh. Chạy từng model. Gemma cần `--model gemma --revision COMMIT_SHA --accept-gemma-terms` và tài khoản được cấp quyền. Cấp `HF_TOKEN` qua môi trường riêng khi cần. Nếu Gemma không đủ VRAM, giảm batch hoặc dùng môi trường phù hợp.
