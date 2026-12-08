# Tiêu chí nghiệm thu NQV Browser 1.1.0

| ID | Hạng mục | Cách kiểm tra | Điều kiện đạt |
|---|---|---|---|
| ENV-01 | Android 10+ | Cài trên API 29 trở lên | Cài, mở, duyệt HTTPS ổn định |
| ENV-02 | Package/version | Xem Gradle/APK | vn.nongquangvinh.nqvbrowser · 1.1.0 |
| TAB-01 | Tab dạng lưới | Mở 5+ tab | Hiển thị thẻ hai cột, nhãn tab hiện tại |
| TAB-02 | Tìm tab | Nhập tên miền/tiêu đề | Lọc chính xác tab theo tên và URL |
| TAB-03 | Đóng/chuyển tab | Đóng một tab không phải tab hiện tại; chuyển tab | Chỉ đóng tab chọn; tab đang hoạt động không bị nhầm |
| HIST-01 | Hiển thị lịch sử | Mở nhiều trang có tiêu đề dài và URL dài | Tiêu đề tối đa hai dòng, URL rút gọn, không chồng/tràn chữ |
| HIST-02 | Thời gian | Duyệt trang rồi mở lịch sử | Có ngày/giờ truy cập |
| MEDIA-01 | Phát nền | Phát audio/video rồi chuyển app | Âm thanh tiếp tục phát khi app khác ở foreground |
| MEDIA-02 | Màn hình tắt | Phát nội dung audio rồi khóa màn hình | Tiếng tiếp tục phát nếu website và hệ thống cho phép |
| MEDIA-03 | Foreground service | Khi media phát, xem thông báo | Có service type mediaPlayback và thông báo nền |
| BLOCK-01 | Mở nhật ký | Chạm vào ô Chặn N | Mở được danh sách request bị chặn |
| BLOCK-02 | Chi tiết chặn | Kiểm tra mỗi bản ghi | Có host, URL, resource type và timestamp |
| BLOCK-03 | Bật/tắt | Tắt/bật trong Settings | Trang reload và trạng thái áp dụng |
| BOOK-01 | Dấu trang thường | Lưu/bỏ trang thường | Lưu và mở lại được |
| BOOK-02 | Dấu trang riêng tư | Lưu trang trong private tab, mở danh sách | Có thể lưu/bỏ và thấy ở danh sách chung |
| BOOK-03 | Cô lập riêng tư | Đóng private tab/process | Lịch sử/cookie riêng tư bị dọn; dấu trang đã chủ động lưu còn lại |
| COOKIE-01 | Lưu cookie | Đăng nhập website cần cookie | Website giữ phiên sau khi tải trang |
| COOKIE-02 | Đóng/mở app | Đăng nhập rồi đóng/mở app | Profile thường giữ cookie hợp lệ |
| COOKIE-03 | Third-party cookies | Kiểm tra API CookieManager | Accept cookie và third-party cookies được bật cho WebView |
| DL-01 | Tải tệp | Chạm link HTTP/HTTPS có cookie/referer | DownloadManager tạo tải, tệp nằm trong Download |
| DL-02 | Trùng tên | Tải hai tệp cùng tên | Tên đích duy nhất, không ghi đè |
| ICON-01 | Logo | Xem launcher icon | Có monogram NQV |
| FULL-01 | Tự ẩn toolbar | Mở website | Website chiếm vùng hiển thị, thanh trình duyệt tự ẩn |
| FULL-02 | Hiện lại toolbar | Chạm nút nổi | Thanh địa chỉ/nút điều hướng hiện lại |
| BRAND-01 | Bản quyền | Màn hình chính/trang bắt đầu/About | Hiển thị **© Nông Quang Vinh** ở đủ vị trí |
| CI-01 | Unit test | GitHub Actions | testDebugUnitTest xanh |
| CI-02 | Android Lint | GitHub Actions | lintDebug xanh |
| CI-03 | APK | GitHub Actions | assembleDebug + kiểm tra file APK xanh |
| CI-04 | Artifact | Mở Actions run | Artifact NQV-Browser-debug-APK tải được |

## Kết quả CI

- Run #24: https://github.com/nongquangvinh22/nqv-browser-android/actions/runs/48045177500
- Commit: 49d04d71b4da5e9217eabf0d008ae75f8f99598a
- Unit test, lint, build APK, kiểm tra và upload artifact: **SUCCESS**.

## Các kiểm tra cần làm trên Vivo X200 Pro

CI không thay thế kiểm thử thiết bị. Cần thử:
1. YouTube: bắt đầu phát, chuyển sang app khác, khóa màn hình và kiểm tra âm thanh.
2. Gmail/YouTube: đăng nhập profile thường, đóng/mở NQV Browser và xác minh phiên.
3. Tải một tệp yêu cầu đăng nhập và kiểm tra trong Download.
4. Tạo/đóng/chuyển nhiều tab, tìm tab; thử URL cực dài trong lịch sử.
5. Chạm ô Chặn N trên vài website và xác minh host/URL/giờ chặn.
6. Lưu dấu trang từ private tab; đóng private session rồi kiểm tra bookmark vẫn có, lịch sử/cookie riêng tư không lưu.
7. Mở website để kiểm tra toàn màn hình và nút hiện lại thanh công cụ.

## Giới hạn

- NQV Browser dùng Android WebView, không phải Chromium fork.
- Foreground service mediaPlayback giúp duy trì tiến trình phát nhưng không buộc website phát nền; website có thể tự dừng khi visibility đổi, DRM/iframe hoặc chính sách Android có thể ngắt.
- Cookie third-party đã bật, nhưng chính sách riêng của website vẫn có thể làm đăng nhập cần xác minh lại.
- DownloadManager phù hợp link HTTP/HTTPS; blob URL và tải tùy biến bằng script có thể không hoạt động.
- Ad blocker không bảo đảm loại bỏ quảng cáo first-party, quảng cáo trong luồng video hoặc mọi cosmetic/scriptlet rule.
- Bộ đếm biểu thị số request chặn, không phải số banner/video quảng cáo nhìn thấy.
