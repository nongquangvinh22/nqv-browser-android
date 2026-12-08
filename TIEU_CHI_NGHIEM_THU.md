# Tiêu chí nghiệm thu NQV Browser 1.3.0

**Package:** `vn.nongquangvinh.nqvbrowser`  
**Version:** 1.3.0 · versionCode 5 · Android 10+  
**Toolchain:** JDK 21 · AGP 9.3.1 · built-in Kotlin (KGP 2.2.10) · Gradle 9.5.0 · compileSdk 37  
**Bản quyền:** © Nông Quang Vinh

Chỉ đánh dấu **Đạt** khi có log, screenshot hoặc kiểm tra thủ công thực tế. Build thành công không tự động chứng minh tất cả tính năng.

| ID | Tiêu chí nghiệm thu | Bằng chứng tối thiểu | Trạng thái |
|---|---|---|---|
| 01 | Lưới tab có tiêu đề, favicon, nút đóng; chạm ô đếm mở lưới; chuyển và đóng tab; vùng chạm chính ít nhất 48dp | Ảnh lưới tab, ảnh sau chuyển/đóng tab, UIAutomator dump và bounds dp | Chưa nghiệm thu |
| 02 | Lịch sử hiển thị title rõ, URL dài cắt gọn, thời gian rõ; không tràn/chồng chữ | Screenshot history với title/URL dài, accessibility dump | Chưa nghiệm thu |
| 03 | Cài đặt có công tắc Phát nền; audio/video tiếp tục khi chuyển app và tắt màn hình; foreground service mediaPlayback và notification có Play/Pause/Stop | Screenshot media/notification, dumpsys service/notification, thử screen-off | Chưa nghiệm thu |
| 04 | Ô khiên/bộ đếm chạm được và mở nhật ký có domain, URL, loại request, thời gian | Screenshot nhật ký sau khi chặn request thật từ filter fixture | Chưa nghiệm thu |
| 05 | Dấu trang lưu/mở/bỏ được ở profile thường và lưu có chủ ý từ private profile | Screenshot danh sách sau khi lưu từ hai profile, thao tác mở bookmark | Chưa nghiệm thu |
| 06 | Cookie profile thường duy trì đăng nhập qua force-stop/relaunch; cookie không chia sẻ với private profile | Bằng chứng login trước/sau force-stop/relaunch và kiểm tra tách cookie | Cần kiểm tra thủ công |
| 07 | Tải tệp HTTP/HTTPS bằng Android DownloadManager | Screenshot notification/list DownloadManager và tệp thực trong Download | Chưa nghiệm thu |
| 08 | Logo NQV mới, sắc nét và nhất quán ở launcher, màn hình chính và About | Screenshot launcher/màn hình chính/About trên emulator và Vivo | Chưa nghiệm thu |
| 09 | Trang web toàn màn: toolbar tự ẩn khi cuộn xuống, hiện lại khi chạm/cuộn lên; không che/cắt nội dung hay nút | Screenshot trước/sau cuộn trên trang test dài, UI bounds | Chưa nghiệm thu |
| 10 | Menu có “Mở cửa sổ ẩn danh”; nhãn “Ẩn danh”; profile riêng; không lưu history/cookie thường; có “Đóng phiên ẩn danh” | Screenshot menu/nhãn, history/cookie checks trước và sau khi đóng phiên | Chưa nghiệm thu |
| 11 | Giao diện sáng tự nhiên, thanh URL trắng, khiên xanh “Đã chặn N QC”, thanh dưới đủ 5 nút; không gradient tím/xanh kiểu AI | Screenshot màn hình chính/trang web, đo bounds và kiểm tra trực quan | Chưa nghiệm thu |
| 12 | Brave adblock-rust JNI đầy đủ: network rules, exceptions, redirects/rewrites, cosmetic selectors, scriptlets; EasyList/EasyPrivacy/uBlock/AdGuard tự cập nhật; YouTube helper; công bố nguồn/giấy phép | Dependency/ABI, log matcher Rust, filter cache, redirect/cosmetic fixture, YouTube helper screenshot/log, LICENSES notices | Chưa nghiệm thu |
| 13 | Menu → Giới thiệu hiển thị chính xác phiên bản 1.3.0 | Screenshot About và UI dump có “Phiên bản 1.3.0” | Chưa nghiệm thu |
| 14 | Giữ nguyên dòng © Nông Quang Vinh trong app | Screenshot màn hình chính/trang bắt đầu và About | Chưa nghiệm thu |

## Screenshot dự kiến từ Emulator UI Verification

- `01-start-page.png` — màn hình chính.
- `02-tab-grid.png` — lưới tab.
- `03-tab-switched.png` — sau khi chuyển tab.
- `04-background-foreground.png` — fixture âm thanh đang phát trong app.
- `05-background-notification.png` — notification khi app ở nền.
- `06-youtube-page.png` + `06-youtube-ad-watchdog-test.txt` — YouTube helper và watchdog tổng hợp.
- `07-about-version.png` — phiên bản và bản quyền.
- `emulator-android-version.txt` — Android version.

Artifact thiếu ảnh do job dừng sớm không phải bằng chứng nghiệm thu. Watchdog YouTube synthetic chỉ kiểm tra DOM helper, không chứng minh Google đã phân phát quảng cáo thật.

## Ma trận CI

| Hạng mục | Điều kiện |
|---|---|
| Unit test | `testDebugUnitTest` SUCCESS |
| Android Lint | `lintDebug` SUCCESS |
| APK | `assembleDebug`, APK khác rỗng và artifact tải được |
| API/toolchain | API 37, AGP 9.1.1, Gradle 9.5.0, JDK 21 |
| KVM/emulator | `/dev/kvm`, `emulator -accel-check`, `sys.boot_completed=1` |
| App install/launch | `adb install` và `am start` thành công |
| UI test | Test script kết thúc exit code 0 |
| Screenshot artifact | Có ảnh thật từ `adb screencap` cho từng bước đã chạy |

## Kiểm tra thực tế trên Vivo X200 Pro

1. Cài APK 1.3.0, xác nhận package/version/logo.
2. Mở ít nhất 5 tab; tìm, chuyển, đóng tab và kiểm tra vùng chạm.
3. Duyệt trang có title/URL dài, mở lịch sử.
4. Lưu bookmark từ thường và private.
5. Duyệt trong private, xác nhận cookie/history không rò sang thường; đóng phiên và mở lại.
6. Đăng nhập website bằng tài khoản của người dùng, force-stop app rồi mở lại để kiểm tra cookie.
7. Tải tệp thử và xác nhận trong Download.
8. Bật Phát nền, phát media, chuyển app và khóa màn hình; kiểm tra notification controls.
9. Thử trang dài, cuộn xuống/lên và chạm để hiện toolbar.
10. Kiểm tra bộ đếm và nhật ký chặn.
11. Kiểm tra About hiển thị 1.3.0 và © Nông Quang Vinh.

## Giới hạn phải ghi nhận

- NQV Browser dùng Android WebView, không phải Chromium fork.
- Không thể bảo đảm chặn 100% quảng cáo, nhất là quảng cáo first-party, server-side hoặc trong luồng video.
- Đăng nhập Google/Gmail/YouTube phụ thuộc website, CAPTCHA, xác minh thiết bị và cookie.
- Phát nền/tắt màn hình phụ thuộc quyền thông báo, foreground service, website, DRM và chính sách pin Android/OEM.
- Emulator không thay thế kiểm tra trên Vivo X200 Pro/OriginOS.

**© Nông Quang Vinh**
