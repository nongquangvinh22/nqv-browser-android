# NQV Browser 1.3.0

**Trình duyệt Android tiếng Việt với WebView, đa tab, chế độ riêng tư, phát nền và engine chặn quảng cáo Brave adblock-rust.**

- **Package:** vn.nongquangvinh.nqvbrowser
- **Phiên bản:** 1.3.0 (versionCode 5)
- **Android tối thiểu:** Android 10 (API 29)
- **Build:** Kotlin · Android WebView · Gradle 9.3.1 · Android Gradle Plugin 9.1.1 · Kotlin Gradle Plugin 2.4.20 · JDK 21 · compileSdk 37
- **Bản quyền ứng dụng:** **© Nông Quang Vinh**

## Tính năng

- Giao diện tiếng Việt sáng, thanh địa chỉ trắng, khiên xanh đếm request bị chặn và thanh công cụ dưới gồm Quay lại, Tiến tới, Trang chủ, Tab, Menu.
- Nhiều tab WebView; lưới tab có tiêu đề, favicon, thao tác mở/chuyển/đóng và tìm tab.
- Lịch sử duyệt web có tiêu đề, URL rút gọn và thời gian truy cập; dấu trang lưu bằng SQLite, có thể được lưu chủ động từ profile ẩn danh.
- Phiên ẩn danh chạy trong Android process riêng và WebView data directory riêng; không ghi lịch sử thường; khi đóng phiên sẽ xóa cookie, cache và WebStorage.
- Cookie profile thường dùng CookieManager và được flush xuống WebView store để duy trì phiên website.
- Tải tệp HTTP/HTTPS qua Android DownloadManager, kèm User-Agent, cookie và Referer khi website cung cấp.
- Phát nền tuỳ chọn bằng foreground service loại mediaPlayback và thông báo hệ thống có điều khiển media.
- Website toàn màn hình: thanh công cụ tự ẩn khi cuộn xuống, hiện lại khi cuộn lên hoặc chạm.
- Mục Giới thiệu hiển thị Phiên bản 1.3.0 và © Nông Quang Vinh.

## Engine chặn quảng cáo

NQV Browser 1.3.0 tích hợp **Brave adblock-rust** qua wrapper Kotlin/JNI **io.github.mlm-games:adblock:0.1.3**. Wrapper cung cấp kiểm tra request mạng, quyết định ngoại lệ, redirect/rewrite, cosmetic selectors và scriptlet. Ứng dụng kết nối quyết định lọc vào WebViewClient.shouldInterceptRequest và nạp cosmetic resources vào trang.

### Danh sách bộ lọc

| Nguồn | Danh sách |
|---|---|
| EasyList | Quảng cáo tổng quát |
| EasyPrivacy | Tracker và quyền riêng tư |
| uBlock Origin uAssets | Filters và Privacy |
| AdGuard Filters | Base, Tracking Protection, Mobile Ads |

WorkManager xếp hàng lần tải đầu tiên khi có kết nối và làm mới định kỳ mỗi 24 giờ. Các tệp tải được kiểm tra trước khi thay thế cache cũ. Bộ quy tắc tích hợp cơ bản vẫn hoạt động trước lần đồng bộ danh sách đầu tiên; danh sách đã lưu tiếp tục dùng được khi offline.

**YouTube:** ứng dụng có helper trong trang để nhận diện một số trạng thái quảng cáo/overlay và tương tác với nút bỏ qua khi website cung cấp. Đây không phải cam kết loại bỏ mọi quảng cáo video: quảng cáo server-side, quảng cáo trong luồng, thay đổi player, DRM hoặc cập nhật giao diện YouTube có thể không được xử lý. Watchdog DOM tổng hợp chỉ xác nhận logic helper, không chứng minh quảng cáo thật đã được phân phối trong phiên kiểm tra.

### Nguồn và giấy phép

- Wrapper JNI: mlm-games/adblock-rs-kt-wrapper — MPL-2.0: https://github.com/mlm-games/adblock-rs-kt-wrapper
- Engine Brave adblock-rust: https://github.com/brave/adblock-rust
- EasyList và EasyPrivacy: https://easylist.to/ — áp dụng điều khoản/giấy phép do dự án EasyList công bố.
- uBlock Origin uAssets: https://github.com/uBlockOrigin/uAssets — kiểm tra LICENSE ở repository upstream trước khi phân phối các bản sửa đổi.
- AdGuard Filters: https://github.com/AdguardTeam/Filters — kiểm tra LICENSE và điều khoản cụ thể của repository/list upstream.
- NQV Browser: © Nông Quang Vinh.

NQV Browser không tuyên bố chặn 100% quảng cáo. Bộ đếm phản ánh số request bị chặn trong tab, không phải số quảng cáo nhìn thấy. Nhật ký có host, URL, loại tài nguyên và thời điểm của các request được ghi nhận.

## Phát nền

Bật **Menu → Cài đặt → Phát nền**. Khi WebView đang phát audio/video, ứng dụng theo dõi trạng thái media và khởi chạy MediaPlaybackService loại mediaPlayback. Android hiển thị thông báo điều khiển phát/tạm dừng và dừng. Android 13 trở lên có thể yêu cầu quyền thông báo. Website, DRM, Android và chính sách tiết kiệm pin của nhà sản xuất vẫn có thể tạm dừng nội dung.

## Cookie và quyền riêng tư

Profile thường và profile ẩn danh chạy trong process/WebView data directory riêng. Cookie profile thường được lưu bởi WebView CookieManager. Cookie phiên riêng tư không được flush vào profile thường và được dọn khi đóng phiên. Dấu trang là hành động lưu có chủ ý nên có thể dùng chung giữa hai profile.

Đăng nhập Google/Gmail/YouTube vẫn phụ thuộc chính sách của website, CAPTCHA, xác minh thiết bị và hỗ trợ WebView. Không thể bảo đảm mọi tài khoản hoặc mọi phiên đăng nhập đều được chấp nhận.

## Build

Yêu cầu JDK 21, Android SDK Platform 37, Build Tools 36.0.0, Android Gradle Plugin 9.1.1, Kotlin Gradle Plugin 2.4.20 và Gradle 9.3.1.

APK Debug được tạo tại app/build/outputs/apk/debug/app-debug.apk.

## GitHub Actions

- **NQV Browser Android CI:** unit tests, Android Lint, assembleDebug, kiểm tra APK và upload artifact NQV-Browser-debug-APK.
- **NQV Browser 1.3.0 Emulator UI Verification:** boot Android emulator x86_64 bằng KVM, cài APK, chạy kiểm thử UI/tab/phát nền/YouTube helper và upload APK + screenshots.
- Mở tab Actions, chọn run thành công và tải artifact tương ứng.

## Trạng thái nghiệm thu

Build xanh xác nhận mã nguồn biên dịch, unit tests và Lint đạt; không tự động xác nhận mọi chức năng người dùng. Screenshot chỉ chứng minh các bước tương ứng đã chạy trên emulator. Đăng nhập Google/YouTube, duy trì cookie thật sau khi đóng app, phát khi khóa màn hình trên Vivo X200 Pro và quảng cáo video thực cần kiểm tra riêng trên thiết bị/tài khoản hợp lệ.

Xem TIEU_CHI_NGHIEM_THU.md để biết 14 điểm, bằng chứng cần thu và trạng thái. Không đánh dấu Đạt nếu chưa có log, screenshot hoặc kiểm tra thủ công.

## Bản quyền

**© Nông Quang Vinh**
