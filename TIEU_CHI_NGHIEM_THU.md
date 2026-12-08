# Tiêu chí nghiệm thu NQV Browser 1.3.0

**Package:** vn.nongquangvinh.nqvbrowser · **versionCode:** 5 · **versionName:** 1.3.0 · **© Nông Quang Vinh**

| ID | Hạng mục | Cách kiểm tra | Điều kiện đạt |
|---|---|---|---|
| UI-01 | Bố cục kiểu Cốc Cốc | Ảnh emulator trang bắt đầu và trang web | Nền sáng, URL trắng, khiên xanh “Đã chặn N QC”, thanh dưới đúng 5 nút; không gradient tím/xanh |
| UI-02 | Vùng chạm | Bounds UIAutomator | Tab, đóng tab, điều hướng và hành động chính tối thiểu 48dp |
| UI-03 | Toàn màn hình | Cuộn trang dài rồi chạm lại | Toolbar tự ẩn/hiện; không nút nổi che trang, không cắt tiêu đề NQV Browser |
| TAB-01 | Lưới tab | Tạo ít nhất 2 tab | Tiêu đề, favicon, URL, nút đóng riêng từng tab |
| TAB-02 | Chuyển/đóng tab | Mở một tab khác rồi đóng tab đó | Chọn tab được ngay, tab còn lại giữ nguyên, bộ đếm đúng |
| HIST-01 | Lịch sử | Mở trang có title/URL rất dài | Title tối đa hai dòng, URL rút gọn, thời gian rõ; không tràn/chồng |
| MEDIA-01 | Bật Phát nền | Cài đặt → Phát nền, phát audio fixture | Media foreground service khởi chạy và có thông báo điều khiển |
| MEDIA-02 | App nền/tắt màn hình | HOME, tắt màn hình emulator rồi bật lại | Service tiếp tục tồn tại; media tiếp tục nếu WebView/website cho phép |
| BLOCK-01 | Matcher Rust | Gọi matcher với rule EasyList đã tải | adblock-rust trả matched=true cho URL/rule thử cụ thể |
| BLOCK-02 | Nhật ký chặn | Tạo request khớp rule và chạm khiên | Hiện domain/URL, loại tài nguyên và thời gian |
| BLOCK-03 | YouTube helper | YouTube debug synthetic-ad test | Helper xác minh DOM test, nút Skip/mute/seek; ghi rõ đây là DOM giả lập |
| BOOK-01 | Bookmark private | Lưu bookmark trong tab private, mở bookmark list | Bookmark lưu chủ động và xuất hiện trong danh sách chung |
| COOKIE-01 | Cookie thường | Set cookie, force-stop app, mở lại và đọc cookie | Cookie profile thường còn sau khởi động lại |
| PRIV-01 | Mở ẩn danh | Menu thường → Mở cửa sổ ẩn danh | Tiến trình/profile WebView riêng, nhãn “Ẩn danh” |
| PRIV-02 | Cô lập cookie | Set cookie private, kiểm tra profile thường | Cookie không xuất hiện ở profile còn lại |
| PRIV-03 | Không lưu lịch sử | Duyệt URL private, mở history thường | URL private không được lưu vào lịch sử thường |
| PRIV-04 | Đóng phiên | Menu private → Đóng phiên rồi mở lại | Cookie/cache/WebStorage private được dọn; phiên mới sạch |
| DL-01 | DownloadManager | Tải file attachment từ test server | DownloadManager nhận, hoàn tất và lưu tệp |
| BRAND-01 | Logo/bản quyền | Ảnh trang bắt đầu và About | Logo NQV rõ, có © Nông Quang Vinh |
| VER-01 | Phiên bản | Menu → Giới thiệu | Hiển thị rõ Phiên bản 1.3.0 |
| CI-01 | Unit test/Lint/APK | Android CI workflow | Unit test, lint, assembleDebug, APK check SUCCESS |
| CI-02 | Emulator | Emulator UI Verification | Job SUCCESS; artifact có ảnh ADB và log test tương ứng |

## Trạng thái bằng chứng

- CI build được đánh giá theo commit và run mới nhất trên GitHub.
- Emulator chỉ được đánh dấu đạt sau khi job kết thúc SUCCESS, artifacts có ảnh adb screencap và ảnh được mở/kiểm tra.
- Kết quả emulator không thay thế kiểm thử trên Vivo X200 Pro/OriginOS.

## Chặn quảng cáo và giấy phép

Engine: io.github.mlm-games:adblock:0.1.3, Brave adblock-rust 0.13.x qua JNI, MPL-2.0. EasyList, EasyPrivacy, uBlock Origin và AdGuard được tải động, cache và cập nhật định kỳ. Asset scriptlet GPL-3.0 tùy chọn của wrapper bị loại khỏi APK; không sao chép mã GPL-3.0 từ Prosto/VIn-Android. Nguồn và giấy phép upstream trong THIRD_PARTY_NOTICES.md.

Bộ đếm hiển thị request bị block, không phải số quảng cáo nhìn thấy. YouTube synthetic-ad test xác minh logic DOM test, không phải quảng cáo YouTube thật do Google phân phát.

**© Nông Quang Vinh**
