# Tiêu chí nghiệm thu NQV Browser 1.0.0

Các tiêu chí dưới đây là checklist kiểm thử phát hành. Trạng thái chỉ được chuyển sang **Đạt** sau khi chạy trên thiết bị/emulator hoặc trong GitHub Actions; chưa kiểm thử thực tế không được xem là đạt.

| ID | Hạng mục | Cách kiểm tra | Điều kiện đạt |
|---|---|---|---|
| ENV-01 | Tương thích Android | Cài APK trên Android 10 và Android mới hơn | Cài đặt, mở ứng dụng và duyệt HTTPS bình thường |
| ENV-02 | Package | Kiểm tra application ID trong APK | `vn.nongquangvinh.nqvbrowser` |
| NAV-01 | Thanh địa chỉ | Nhập HTTPS, tên miền và từ khóa tìm kiếm | Mở đúng trang hoặc kết quả tìm kiếm |
| NAV-02 | Điều hướng | Mở nhiều trang rồi thử quay lại/tiến tới/tải lại | Điều hướng đúng lịch sử WebView |
| TAB-01 | Nhiều tab | Mở tối thiểu 5 tab, chuyển qua lại, đóng tab | Không hiển thị nhầm trang; ứng dụng không crash |
| DATA-01 | Lịch sử | Mở website, đóng/mở lại ứng dụng | Lịch sử thường được lưu và mở lại được |
| DATA-02 | Dấu trang | Lưu, bỏ lưu và mở lại dấu trang | Trạng thái lưu được giữ sau khi mở lại ứng dụng |
| DATA-03 | Tải xuống | Tải một tệp thử nghiệm hợp pháp | Tệp xuất hiện trong Download và mở được |
| PRIV-01 | Phiên riêng tư | Mở website trong cửa sổ riêng tư | Không thêm vào lịch sử/dấu trang thường |
| PRIV-02 | Cô lập dữ liệu web | Đăng nhập thử trong phiên riêng tư, đóng rồi mở phiên mới | Cookie/storage của profile riêng tư không còn |
| SEARCH-01 | Công cụ tìm kiếm | Chọn lần lượt từng engine và tìm kiếm | URL tìm kiếm đúng engine được chọn |
| BLOCK-01 | Host rule | Chạy unit test hostname rule | Request phù hợp bị chặn |
| BLOCK-02 | Ngoại lệ | Chạy unit test `@@` | Request khớp ngoại lệ được cho qua |
| BLOCK-03 | Third-party/domain/type | Chạy unit test tùy chọn | Chỉ request thỏa điều kiện bị chặn |
| BLOCK-04 | Bộ đếm | Mở trang thử có request khớp danh sách | Số request bị chặn tăng trên trang hiện tại |
| BLOCK-05 | Bật/tắt | Tắt chặn, tải lại; bật chặn, tải lại | Trạng thái mới được áp dụng |
| FILTER-01 | Cập nhật danh sách | Nhấn cập nhật khi có mạng | Danh sách tải thành công hoặc giữ bản cache khi lỗi |
| UI-01 | Tiếng Việt | Duyệt các màn hình chính/menu/cài đặt | Nội dung giao diện do ứng dụng cung cấp bằng tiếng Việt |
| UI-02 | Kính lỏng | Kiểm tra trên màn OLED và LCD | Bề mặt trong mờ đẹp, chữ/nút đủ tương phản |
| BRAND-01 | Bản quyền | Kiểm tra màn hình chính, trang bắt đầu và Menu → Giới thiệu | Hiển thị rõ `© Nông Quang Vinh` ở cả ba vị trí |
| CI-01 | Unit test | Chạy `testDebugUnitTest` | Tất cả test xanh |
| CI-02 | Android Lint | Chạy `lintDebug` | Không có lỗi Lint mức fatal/error |
| CI-03 | APK | Chạy `assembleDebug` | Tạo `app-debug.apk` không rỗng |
| CI-04 | Artifact | Mở artifact trong Actions run | Tải được APK Debug cài đặt được |

## Ghi chú phạm vi

- Chỉ tiêu chặn quảng cáo đánh giá dựa trên request trong phạm vi engine hỗ trợ; không dùng tuyên bố “chặn 100% quảng cáo”.
- Quảng cáo phát cùng luồng video, nội dung quảng cáo first-party hoặc cơ chế chống chặn của website cần bộ kiểm thử riêng và có thể không bị loại bỏ.
- Bộ đếm là số request bị chặn, không phải số banner/video quảng cáo.
- Hiệu năng cần đo trên thiết bị thật (bao gồm Vivo X200 Pro) bằng cùng bộ trang thử, cùng mạng và cùng trạng thái cache; không đưa ra số liệu tốc độ khi chưa đo.
