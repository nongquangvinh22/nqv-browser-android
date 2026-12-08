# Tiêu chí nghiệm thu NQV Browser 1.2.0

| ID | Hạng mục | Cách kiểm tra | Điều kiện đạt |
|---|---|---|---|
| ENV-01 | Android 10+ | Cài trên API 29 trở lên | Cài, mở, duyệt HTTPS ổn định |
| ENV-02 | Package/version | Xem Gradle/APK | vn.nongquangvinh.nqvbrowser · 1.2.0 |
| UI-01 | Giao diện trình duyệt | Mở trang bắt đầu và website | Nền sáng tự nhiên, thanh địa chỉ rõ, nút gọn, chữ dễ đọc |
| UI-02 | Thanh trạng thái | Mở app trên Android 10+ | Status/navigation bar sáng, biểu tượng hệ thống tối dễ nhìn |
| TAB-01 | Tab dạng lưới | Mở 5+ tab | Hiển thị thẻ hai cột, nhãn tab hiện tại |
| TAB-02 | Tìm tab | Nhập tên miền/tiêu đề | Lọc chính xác tab theo tên và URL |
| TAB-03 | Đóng/chuyển tab | Đóng một tab không phải tab hiện tại; chuyển tab | Chỉ đóng tab chọn; tab đang hoạt động không bị nhầm |
| PRIV-01 | Mở ẩn danh | Menu → Mở cửa sổ ẩn danh | Mở Activity/profile riêng tư tách biệt |
| PRIV-02 | Nhận biết ẩn danh | Quan sát thanh trên | Nhãn “Ẩn danh” nền tối rõ ràng |
| PRIV-03 | Chuyển profile | Chạm nhãn Ẩn danh/Thường hoặc menu | Chuyển qua lại; phiên ẩn danh không tự đóng khi chuyển về thường |
| PRIV-04 | Lịch sử riêng tư | Truy cập trang trong ẩn danh rồi mở lịch sử | Trang riêng tư không xuất hiện trong lịch sử thường |
| PRIV-05 | Cô lập cookie | Đăng nhập trong ẩn danh, chuyển sang thường | Cookie không xuất hiện trong profile thường |
| PRIV-06 | Xóa phiên | Đóng phiên ẩn danh rồi mở lại | Cookie/cache/WebStorage phiên cũ bị xóa; profile mới sạch |
| PRIV-07 | Khôi phục sau crash | Buộc tiến trình :private khởi động mới | NQVBApplication xóa profile riêng trước khi tạo WebView |
| HIST-01 | Hiển thị lịch sử | Mở nhiều trang có tiêu đề dài và URL dài | Tiêu đề tối đa hai dòng, URL rút gọn, không chồng/tràn chữ |
| HIST-02 | Thời gian | Duyệt trang rồi mở lịch sử | Có ngày/giờ truy cập |
| MEDIA-01 | Phát nền | Phát audio/video rồi chuyển app | Âm thanh tiếp tục phát khi app khác ở foreground nếu website cho phép |
| MEDIA-02 | Màn hình tắt | Phát nội dung audio rồi khóa màn hình | Tiếng tiếp tục phát nếu website và hệ thống cho phép |
| MEDIA-03 | Foreground service | Khi media phát, xem thông báo | Có service type mediaPlayback và thông báo nền |
| BLOCK-01 | Mở nhật ký | Chạm vào ô Chặn N | Mở được danh sách request bị chặn |
| BLOCK-02 | Chi tiết chặn | Kiểm tra mỗi bản ghi | Có host, URL, resource type và timestamp |
| BOOK-01 | Dấu trang thường | Lưu/bỏ trang thường | Lưu và mở lại được |
| BOOK-02 | Dấu trang riêng tư | Lưu trang trong private tab, mở danh sách | Có thể lưu/bỏ và thấy ở danh sách chung |
| COOKIE-01 | Lưu cookie thường | Đăng nhập website cần cookie | Website giữ phiên trên profile thường |
| COOKIE-02 | Third-party cookies | Kiểm tra API CookieManager | Accept cookie và third-party cookies bật cho WebView |
| DL-01 | Tải tệp | Chạm link HTTP/HTTPS có cookie/referer | DownloadManager tạo tải, tệp nằm trong Download |
| BRAND-01 | Bản quyền | Màn hình chính/trang bắt đầu/About | Hiển thị **© Nông Quang Vinh** ở đủ vị trí |
| CI-01 | Unit test | GitHub Actions | testDebugUnitTest xanh |
| CI-02 | Android Lint | GitHub Actions | lintDebug xanh |
| CI-03 | APK | GitHub Actions | assembleDebug + kiểm tra file APK xanh |
| CI-04 | Artifact | Mở Actions run | Artifact NQV-Browser-debug-APK tải được |

## Kiểm tra trên Vivo X200 Pro

1. Duyệt thường, chạm nhãn **Thường** để mở ẩn danh.
2. Kiểm tra nhãn **Ẩn danh** nền tối; mở 2–3 tab ẩn danh và thử tìm kiếm/chuyển tab.
3. Đăng nhập một website trong ẩn danh, chuyển sang thường và kiểm tra website không nhận phiên đăng nhập đó.
4. Chuyển trở lại ẩn danh; phiên đang mở cần còn hiệu lực khi chỉ chuyển profile.
5. Chọn **Đóng phiên ẩn danh**, mở lại ẩn danh và xác nhận website yêu cầu đăng nhập lại.
6. Mở lịch sử thường và xác nhận trang đã truy cập trong ẩn danh không xuất hiện.
7. Thử thêm các chức năng tab, lịch sử, nhật ký quảng cáo, tải xuống, phát nền và toàn màn hình đã có từ 1.1.0.
8. Xác nhận chữ **© Nông Quang Vinh** ở màn hình chính, trang bắt đầu và About.

## Giới hạn

- NQV Browser dùng Android WebView, không phải Chromium fork.
- Cookie trong profile ẩn danh được dùng trong thời gian phiên đang mở để website có thể đăng nhập; khi đóng phiên, cookie/cache/WebStorage được xóa. Nếu tiến trình bị hệ thống giết bất thường, profile sẽ được xóa khi tiến trình riêng tư được tạo lại.
- Dấu trang là thao tác lưu có chủ ý và vẫn dùng chung giữa profile thường/ẩn danh; lịch sử/cookie không dùng chung.
- Phát nền, đăng nhập và tải xuống vẫn chịu chính sách của website/Android.
