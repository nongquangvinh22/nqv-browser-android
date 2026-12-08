# Tiêu chí nghiệm thu NQV Browser 1.3.0

**Package:** vn.nongquangvinh.nqvbrowser  
**Phiên bản:** 1.3.0 · versionCode 5 · Android 10+  
**Quy tắc:** chỉ đánh dấu Đạt khi có log/screenshot hoặc kiểm tra thủ công. CI build thành công không chứng minh mọi chức năng.

| ID | Tiêu chí | Bằng chứng | Cách xác minh | Trạng thái |
|---|---|---|---|---|
| 01 | Lưới tab có tiêu đề, favicon, nút đóng; chạm ô đếm mở lưới; chuyển và đóng tab; hit target ít nhất 48dp | Screenshot tab grid, screenshot sau chuyển tab, accessibility dump/bounds | Mở nhiều tab, chuyển và đóng tab; đo vùng chạm | Chưa nghiệm thu |
| 02 | Lịch sử: title rõ, URL dài rút gọn; không tràn/chồng chữ | Screenshot lịch sử với title/URL dài | Tải trang test có title/URL dài, mở Lịch sử | Chưa nghiệm thu |
| 03 | Có nút cài đặt Phát nền; audio/video tiếp tục khi chuyển app và tắt màn hình; service foreground mediaPlayback và thông báo có điều khiển | Screenshot media và notification, service/notification dump | Chạy audio fixture, chuyển app, khóa màn hình; thử website thực | Chưa nghiệm thu |
| 04 | Ô đếm quảng cáo mở nhật ký: domain, URL, loại resource, thời gian | Screenshot nhật ký sau request bị chặn | Duyệt trang test có request khớp filter rồi mở nhật ký | Chưa nghiệm thu |
| 05 | Dấu trang dùng được; lưu chủ động được từ phiên riêng tư | Screenshot danh sách và thao tác mở dấu trang | Lưu, mở và bỏ dấu trang trong cả hai profile | Chưa nghiệm thu |
| 06 | Cookie profile thường duy trì đăng nhập sau khi đóng/mở app; cookie không dùng chung ẩn danh | Bằng chứng login trước/sau force-stop/relaunch và kiểm tra cookie tách biệt | Đăng nhập bằng tài khoản của người dùng, đóng hẳn app và mở lại | Cần kiểm tra thủ công |
| 07 | Tải HTTP/HTTPS bằng Android DownloadManager | Screenshot Download notification/list và file trong Download | Tải fixture HTTP/HTTPS | Chưa nghiệm thu |
| 08 | Logo NQV chuyên nghiệp, nhất quán ở launcher và UI | Screenshot launcher, màn hình chính và About | Kiểm tra icon drawable + logo trên emulator/Vivo | Chưa nghiệm thu |
| 09 | Website toàn màn: toolbar tự ẩn khi cuộn, hiện lại khi chạm; không che/cắt nội dung | Screenshot trước/sau cuộn và UI bounds | Dùng trang dài, cuộn xuống/lên, chạm để hiện lại toolbar | Chưa nghiệm thu |
| 10 | Menu có Mở cửa sổ ẩn danh; nhãn Ẩn danh; profile riêng; không lưu history/cookie thường; có Đóng phiên ẩn danh | Screenshot menu/nhãn, kiểm tra WebView profile, history và cookie | Duyệt trong private, chuyển sang thường, đóng phiên rồi mở lại | Chưa nghiệm thu |
| 11 | UI sáng tự nhiên, thanh địa chỉ trắng, khiên xanh Đã chặn N QC, thanh dưới 5 nút; không gradient tím/xanh kiểu AI | Screenshot màn hình chính/website | So màu, bố cục, text, touch target | Chưa nghiệm thu |
| 12 | Brave adblock-rust qua JNI; EasyList/EasyPrivacy/uBlock/AdGuard tự cập nhật; hỗ trợ redirect, cosmetic/scriptlet và YouTube helper; công bố nguồn/giấy phép | Dependency, ABI, filter cache, request log, screenshot/log helper | Kiểm tra JNI, tải các filter, test request fixture; test quảng cáo thật riêng | Chưa nghiệm thu |
| 13 | About hiện rõ phiên bản 1.3.0 | Screenshot About và UI dump | Menu → Giới thiệu | Chưa nghiệm thu |
| 14 | Có © Nông Quang Vinh trong app | Screenshot About, màn hình chính/trang bắt đầu | Kiểm tra chuỗi bản quyền ở các vị trí | Chưa nghiệm thu |

## Screenshot trong emulator workflow

Workflow NQV Browser 1.3.0 Emulator UI Verification dùng Android API 35 x86_64 và KVM. Artifact hiện được cấu hình gồm:

- 01-start-page.png — giao diện chính.
- 02-tab-grid.png — lưới tab.
- 03-tab-switched.png — sau khi chuyển tab.
- 04-background-foreground.png — media đang phát trong app.
- 05-background-notification.png — thông báo sau khi chuyển app.
- 06-youtube-page.png và 06-youtube-ad-watchdog-test.txt — YouTube và watchdog tổng hợp.
- 07-about-version.png — phiên bản và bản quyền.
- emulator-android-version.txt — phiên bản Android.

Nếu job dừng trước bước kiểm thử, artifact có thể chỉ có APK; không coi artifact thiếu screenshot là bằng chứng nghiệm thu.

## Ma trận CI

| Check | Điều kiện |
|---|---|
| Unit tests | testDebugUnitTest thành công |
| Android Lint | lintDebug thành công |
| APK | assembleDebug, APK khác rỗng và được upload |
| KVM/emulator | /dev/kvm, emulator -accel-check, sys.boot_completed=1 |
| Cài/chạy app | adb install và am start thành công |
| UI test | Script kết thúc exit code 0 |
| Screenshot artifact | Có ảnh tương ứng với từng hành vi được xác minh |

## Kiểm thử thực tế trên Vivo X200 Pro

1. Cài APK 1.3.0; kiểm tra package, version và logo.
2. Mở ít nhất 5 tab; thử tìm, chuyển và đóng tab.
3. Mở trang có title/URL dài và kiểm tra lịch sử.
4. Lưu dấu trang ở profile thường và private.
5. Duyệt trong private, chuyển sang thường để kiểm tra cookie/history không rò; đóng private session và mở lại.
6. Đăng nhập website bằng tài khoản của người dùng trong profile thường; force-stop app rồi mở lại để kiểm tra cookie.
7. Tải file thử nghiệm và xác nhận file trong Download.
8. Bật Phát nền, phát audio/video, chuyển app và khóa màn hình; kiểm tra notification/media controls.
9. Thử trang dài, cuộn xuống/lên và chạm để hiện toolbar.
10. Kiểm tra bộ đếm và nhật ký request bị chặn.
11. Mở About; xác nhận 1.3.0 và © Nông Quang Vinh.

## Giới hạn phải ghi nhận

- NQV Browser dùng Android WebView, không phải Chromium fork.
- Không thể cam kết chặn mọi quảng cáo, nhất là quảng cáo first-party, server-side và quảng cáo trong luồng video.
- Watchdog YouTube tổng hợp kiểm tra helper được inject, không chứng minh Google đã phân phối quảng cáo thật.
- Đăng nhập Google/Gmail/YouTube phụ thuộc chính sách website, xác minh thiết bị, CAPTCHA và cookie.
- Phát nền và màn hình tắt phụ thuộc quyền thông báo, foreground service, website, DRM và chính sách pin Android/OEM.

## Bản quyền

**© Nông Quang Vinh**
