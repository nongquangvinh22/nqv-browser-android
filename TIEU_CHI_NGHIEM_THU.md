# Tiêu chí nghiệm thu NQV Browser 2.0

**Package:** `vn.nongquangvinh.nqvbrowser`  
**Version:** 2.0 · versionCode 8 · Android 10+  
**Toolchain:** JDK 21 · AGP 9.3.1 · Kotlin tích hợp AGP (KGP 2.4.10) · Gradle 9.5.0 · compileSdk 37  
**Bản quyền:** © Nông Quang Vinh

Chỉ đánh dấu **Đạt** khi có log, screenshot hoặc kiểm tra thủ công thực tế. Build thành công không tự động chứng minh tất cả tính năng. Emulator CI dùng fixture HTTPS cục bộ chỉ trong Debug, xác minh trạng thái JS qua tiêu đề tab do WebView cập nhật; bản Release không chứa fixture này. Emulator CI ghi bằng chứng cho các luồng tự động; đăng nhập tài khoản thật và quảng cáo video thực vẫn cần đánh giá thủ công.

| ID | Tiêu chí nghiệm thu | Bằng chứng từ emulator runner | Trạng thái |
|---|---|---|---|
| 01 | Lưới tab có tiêu đề, favicon, tìm kiếm, nút đóng; chạm ô đếm mở lưới; chuyển/đóng tab; vùng chạm chính tối thiểu 48dp | `02-tab-grid.png`, `02-tab-search-ui.txt`, `03-tab-closed.png`, `03-tab-switched.png`, `touch-targets.tsv` | Chưa nghiệm thu |
| 02 | Lịch sử hiển thị title rõ, URL dài cắt gọn, thời gian rõ; không tràn/chồng chữ | `11-history-long-title-url.png`, `11-history-ui.txt` | Chưa nghiệm thu |
| 03 | Cài đặt có công tắc Phát nền; audio tiếp tục khi chuyển app và tắt màn hình; foreground service mediaPlayback và notification có Play/Pause/Stop | `04-background-foreground.png`, `05-background-notification.png`, `05-screen-off-media-service.txt` | Chưa nghiệm thu |
| 04 | Ô khiên/bộ đếm mở nhật ký có domain, URL, loại request, thời gian | `10-ad-block-log.png`, `10-ad-block-log-ui.txt` | Chưa nghiệm thu |
| 05 | Dấu trang lưu/mở/bỏ được ở profile thường; có thể lưu chủ động từ private profile và thấy trong profile thường | `12-bookmarks.png`, `18-private-bookmarks.png`, `19-private-bookmark-visible-in-normal-profile.png`, `19-normal-bookmarks-ui.txt` | Chưa nghiệm thu |
| 06 | Cookie profile thường duy trì qua force-stop/relaunch; cookie profile riêng tư độc lập và dữ liệu không rò vào SharedPreferences/lịch sử thường | `08-cookie-first-load.png`, `09-cookie-persisted.png`, `17-private-cookie-isolated.png`, `18-normal-profile-prefs.txt` | Chưa nghiệm thu |
| 07 | Tải tệp HTTPS qua Android DownloadManager và file thật có trong thư mục Download | `13-download-manager.png`, `13-download-directory.txt` | Chưa nghiệm thu |
| 08 | Logo NQV mới có mặt ở adaptive launcher icon, thanh đầu trang, trang chủ, About và shortcut ghim; ảnh sắc nét, không còn logo xanh lá cũ | `00-launcher-icon.png`, `01-start-page.png`, `07-about-version.png` | Chưa nghiệm thu |
| 09 | Trang web dài: toolbar tự ẩn khi cuộn xuống, hiện lại khi chạm; không che/cắt nội dung | `14-fullscreen-hidden.png`, `15-fullscreen-restored.png` | Chưa nghiệm thu |
| 10 | Menu có Mở cửa sổ ẩn danh; nhãn Ẩn danh; profile riêng; không lưu history/cookie thường; có Đóng phiên ẩn danh | `16-incognito-window.png`, `17-private-cookie-isolated.png`, `18-private-history-not-saved.png`, `18-private-session-closed.png`, `18-normal-profile-prefs.txt` | Chưa nghiệm thu |
| 11 | Giao diện sáng tự nhiên, thanh URL trắng, khiên xanh “Đã chặn N QC”, thanh dưới đủ 5 nút và các vùng chạm có kích thước hợp lý | `01-start-page.png`, `01-start-page-ui.txt`, `touch-targets.tsv` | Chưa nghiệm thu |
| 12 | Brave adblock-rust JNI: network rules, exceptions, redirect/rewrite, cosmetic selectors/scriptlets; EasyList/EasyPrivacy/uBlock/AdGuard tự cập nhật; YouTube helper; có nguồn/giấy phép | `02-cosmetic-engine-ui.txt`, `10-ad-block-log.png`, `20-filter-cache-files.txt`, `20-engine-settings.png`, `06-youtube-page.png`, `06-youtube-ad-watchdog-test.txt`, LICENSES và third-party notices | Chưa nghiệm thu |
| 13 | Menu → Giới thiệu hiển thị chính xác phiên bản 1.3.3 | `07-about-version.png` | Chưa nghiệm thu |
| 14 | Dòng © Nông Quang Vinh hiển thị trong giao diện và About | `01-start-page.png`, `07-about-version.png` | Chưa nghiệm thu |

## Nhận diện thương hiệu 1.3.3

- Nguồn logo: `app/src/main/res/drawable/nqv_logo.png` — ảnh do chủ dự án cung cấp trong repository.
- Manifest dùng `@mipmap/ic_nqv_browser` với adaptive icon XML (Android 10+); cùng bitmap được dùng ở thanh đầu trang, trang chủ WebView, hộp thoại Giới thiệu và shortcut ghim.
- Emulator phải chụp launcher icon, trang chủ và About; accessibility tree phải chứa nhãn logo trang chủ và logo About. Không đánh dấu đạt nếu chỉ nhìn thấy tên ứng dụng.
- UI được viết bằng Android Views/HTML nội bộ của NQV Browser; không chép mã Chromium. Các giấy phép MPL-2.0/GPL-3.0 hiện hữu và thư viện adblock-rust tiếp tục được giữ nguyên.

## Screenshot/evidence từ Emulator UI Verification

- `00-launcher-icon.png` — NQV Browser trong app drawer.
- `01-start-page.png`, `01-start-page-ui.txt` — màn hình chính và accessibility dump.
- `02-tab-preview-page.png`, `02-tab-grid.png`, `02-tab-search-ui.txt` — trang tab mẫu, lưới và kết quả tìm.
- `03-tab-closed.png`, `03-tab-switched.png` — sau khi đóng/chuyển tab.
- `touch-targets.tsv` — kích thước dp của 6 vùng chạm chính.
- `02-cosmetic-engine-ui.txt` — fixture báo COSMETIC_PASS khi selector Rust ẩn phần tử mục tiêu.
- `04-background-foreground.png`, `05-background-notification.png`, `05-screen-off-media-service.txt` — media, notification, service khi màn hình tắt.
- `06-youtube-page.png`, `06-youtube-ad-watchdog-fixture.png`, `06-youtube-ad-watchdog-test.txt`, `06-youtube-ad-watchdog-route.txt` — watchdog synthetic trên fixture HTTPS nội bộ; helper script chạy dưới ngữ cảnh YouTube giả lập chỉ trong debug build.
- `08-cookie-first-load.png`, `09-cookie-persisted.png`, `17-private-cookie-isolated.png` — cookie mới/lưu/riêng tư.
- `10-ad-block-log.png`, `10-ad-block-log-ui.txt` — request fixture bị chặn và nhật ký.
- `11-history-long-title-url.png`, `12-bookmarks.png`, `13-download-manager.png` — lịch sử, dấu trang, tải xuống.
- `14-fullscreen-hidden.png`, `15-fullscreen-restored.png` — toolbar ẩn/hiện.
- `16-incognito-window.png`, `18-private-bookmarks.png`, `18-private-history-not-saved.png`, `18-private-session-closed.png` — quy trình ẩn danh.
- `19-private-bookmark-visible-in-normal-profile.png` — bookmark lưu từ private xuất hiện ở profile thường.
- `20-filter-cache-files.txt`, `20-engine-settings.png` — các cache bộ lọc, số list/rules và attribution.
- `07-about-version.png`, `emulator-android-version.txt`, `acceptance-evidence-index.txt` — phiên bản, Android và bảng đối chiếu evidence.

Artifact thiếu ảnh do job dừng sớm không phải bằng chứng nghiệm thu. Runner quy đổi cử chỉ từ pixel vật lý sang CSS pixel và xác nhận cả log gesture lẫn kích thước player sau khôi phục; native mini-player phải có accessibility bounds cho root và vùng video. Watchdog YouTube synthetic chạy trên fixture HTTPS nội bộ do app phục vụ trong debug build; bài test không chứng minh Google đã phân phát quảng cáo/DRM/video thật. Section 22 vẫn bắt buộc native WebChromeClient callback từ một trusted click. Ở bài YouTube swipe, nếu Chromium từ chối transient user activation, app phải hiện nút `Thu nhỏ video`; người dùng/test chạm nút để gọi requestFullscreen từ trusted click và tiếp tục bắt buộc native callback, native bounds, video surface 16:9, mini sizing và restore. DOM-only CSS shrink không được chấp nhận, và callback native không được giả lập.

## Ma trận CI

| Hạng mục | Điều kiện |
|---|---|
| Unit test | `testDebugUnitTest` SUCCESS |
| Android Lint | `lintDebug` SUCCESS |
| APK | `assembleDebug`, APK khác rỗng, có SHA-256 và artifact tải được |
| API/toolchain | compileSdk 37, AGP 9.3.1, Kotlin tích hợp AGP/KGP 2.4.10, Gradle 9.5.0, JDK 21 |
| KVM/emulator | `/dev/kvm`, `emulator -accel-check`, Android system boot completed |
| App install/launch | `adb install` và `am start` thành công |
| UI test | `.github/scripts/verify-emulator-ui.sh` kết thúc exit code 0 |
| Screenshot artifact | Đủ ảnh tương ứng với các bước đã chạy; script lưu thêm `acceptance-evidence-index.txt` |

## Bổ sung nghiệm thu phiên bản 1.3.3

| ID | Tiêu chí bổ sung | Bằng chứng cần có |
|---|---|---|
| 15 | Cuộn trang dài: toolbar ẩn sau cử chỉ cuộn xuống và hiện lại sau cử chỉ cuộn lên/chạm; không được có nhiều lần `CHROME_HIDDEN/CHROME_SHOWN` cho cùng một cử chỉ do viewport resize. Frame stats và renderer phải được lưu làm chẩn đoán; renderer software/emulation không được dùng làm bằng chứng FPS trên Vivo. | `21-scroll-smoothness-before.png`, `21-scroll-smoothness-after.png`, `21-scroll-smoothness-log.txt`, `21-scroll-chrome-transitions.txt`, `21-scroll-frame-stats.txt`, `21-gpu-renderer-info.txt` |
| 16 | Native mini player HTML5: cửa sổ nổi không quá 35% bề ngang, video 16:9; vuốt xuống thu nhỏ và vuốt lên/Mở lại chuyển cùng custom surface về fullscreen. YouTube helper: vuốt xuống yêu cầu native fullscreen; nếu Chromium từ chối do transient user activation/Permissions Policy, phải hiện nút truy cập được `Thu nhỏ video`; chạm nút gọi `requestFullscreen()` trực tiếp trong trusted click và bắt buộc nhận callback `WebChromeClient.onShowCustomView`, thu nhỏ cùng native surface, có bounds/16:9 và vuốt lên khôi phục. DOM-only CSS shrink không được tính đạt. Không giả lập callback native; fixture không được gọi là YouTube stream thật. | `22-html5-video-fullscreen.png`, `22-html5-miniplayer.png`, `22-html5-native-mini-accessibility.xml`, `22-html5-native-mini-geometry.txt`, `22-html5-native-mini-gesture.txt`, `22-html5-fullscreen-layout.txt`, `22-html5-miniplayer-expanded.png`, `23-youtube-helper-fixture-playing.png`, `23-youtube-helper-fixture-mini.png`, `23-youtube-helper-native-retry-button.png`, `23-youtube-helper-fixture-mini-accessibility.xml`, `23-youtube-helper-fixture-mini-gesture.txt`, `23-youtube-helper-fixture-mini-restore-log.txt`, `23-youtube-helper-fixture-restored.png`, `23-youtube-playback-status.txt` |
| 17 | Lưới tab có thumbnail chụp từ WebView, favicon, tiêu đề, URL, tìm kiếm và nút đóng | `23-tab-thumbnails.png`, `23-tab-thumbnail-capture.txt` |
| 18 | Menu đầy đủ: tab mới, tab ẩn danh, dấu trang, lịch sử, tải xuống, cài đặt, chia sẻ, tìm trong trang, desktop site, ghim trang chủ | `24-full-menu.png` và log từng action |
| 19 | Không có tên/biểu trưng thương hiệu trình duyệt đối thủ trong UI, shortcut hoặc danh sách công cụ tìm kiếm | `25-brand-audit.txt` + quét source/assets |
| 20 | Thanh địa chỉ và thanh công cụ tự ẩn khi cuộn xuống, hiện lại khi cuộn lên/chạm; video fullscreen không bị toolbar che | `26-browser-chrome-hidden.png`, `27-browser-chrome-restored.png`, `28-video-fullscreen.png` |

## Kiểm tra thực tế trên Vivo X200 Pro

1. Cài APK 1.3.3, xác nhận package/version/logo.
2. Mở nhiều tab; tìm, chuyển và đóng tab; kiểm tra vùng chạm.
3. Duyệt trang có title/URL dài, mở lịch sử.
4. Lưu bookmark từ profile thường và private; xác nhận bookmark private có chủ ý vẫn thấy từ thường.
5. Duyệt trong private, xác nhận cookie/history không rò sang thường; đóng phiên và mở lại.
6. Đăng nhập website bằng tài khoản của người dùng, force-stop app rồi mở lại để kiểm tra cookie.
7. Tải tệp thử và xác nhận trong Download.
8. Bật Phát nền, phát audio/video, chuyển app và khóa màn hình; kiểm tra notification controls.
9. Thử trang dài, cuộn xuống/lên và chạm để hiện toolbar.
10. Kiểm tra bộ đếm và nhật ký chặn.
11. Mở About; xác nhận 1.3.3 và © Nông Quang Vinh.
12. Thử website/video thật để đánh giá hành vi YouTube và các giới hạn WebView.


Ghi chú kiểm thử adblock: fixture bắt đầu với bộ đếm 0 và chỉ phát request `doubleclick.net` sau lần nhấn nút rõ ràng; runner lưu logcat đầy đủ cùng dòng `WEBVIEW_REQUEST matched=true` để tránh false positive do request parser-time.


Ghi chú kiểm thử adblock: runner khôi phục thanh trình duyệt bằng thao tác chạm trên vùng chữ không tương tác, rồi xác nhận bộ đếm hiển thị là 0 trước khi phát request thử.

## Giới hạn phải ghi nhận

- NQV Browser dùng Android WebView, không phải Chromium fork.
- Không thể bảo đảm chặn 100% quảng cáo, nhất là quảng cáo first-party, server-side hoặc trong luồng video.
- Watchdog YouTube trong CI là synthetic DOM self-test trên fixture HTTPS nội bộ; debug-only routing cung cấp ngữ cảnh YouTube cho cùng helper script mà không gọi Google/YouTube. Test không mô phỏng máy chủ quảng cáo hoặc DRM thực.
- Khi Google chặn YouTube trên runner, helper được kiểm tra trên route HTML5 Debug độc lập; route này ẩn trang nghiệm thu dài và vuốt trực tiếp trên vùng player, không phủ nút HTML lên bề mặt video native.
- Đăng nhập Google/Gmail/YouTube phụ thuộc chính sách website, CAPTCHA, xác minh thiết bị và cookie.
- Phát nền/tắt màn hình trên Vivo còn phụ thuộc quyền thông báo, foreground service, website, DRM và chính sách pin OriginOS.
- Emulator không thay thế kiểm tra trên Vivo X200 Pro/OriginOS; các tiêu chí thiết bị thật cần nghiệm thu riêng.

**© Nông Quang Vinh**


## Bổ sung nghiệm thu giao diện phiên bản 1.3.3

| ID | Tiêu chí nghiệm thu | Bằng chứng từ emulator runner | Trạng thái |
|---|---|---|---|
| 21 | Menu dạng sheet phong cách Chrome; có năm nút nhanh Quay lại / Tiến tới / Dấu trang / Tải xuống / Làm mới; từng hành động có icon riêng; nhóm menu phân cách bằng đường kẻ. Đầy đủ mục tab mới, ẩn danh, lịch sử, dấu trang, tải xuống, chia sẻ, tìm trong trang, desktop site, ghim, Cài đặt, Giới thiệu, bật/tắt chặn và cập nhật list. | `24-full-menu.png`, `24-full-menu-bottom.png`, `24-full-menu-actions.txt`, `24-menu-hierarchy.txt` | Chưa nghiệm thu |
| 22 | Cài đặt dùng Material Light, chữ chính #202124, chữ phụ #5F6368 trên nền #FFFFFF/#F8F9FA; công tắc, bộ lọc, số quy tắc, giấy phép, phiên bản và copyright đều dễ đọc, cỡ chữ và khoảng cách hợp lý. | `29-settings-high-contrast.png`, `30-settings-engine-details.png`, `29-settings-ui.txt` | Chưa nghiệm thu |
| 23 | History, bookmarks, downloads, ad-block log, tab grid và About dùng typography dễ đọc, tương phản cao; URL dài không tràn và metadata không dùng xám nhạt trên nền tối. | `11-history-long-title-url.png`, `12-bookmarks.png`, `13-download-manager.png`, `10-ad-block-log.png`, `02-tab-grid.png`, `07-about-version.png` | Chưa nghiệm thu |
| 24 | About hiển thị chính xác phiên bản 1.3.3, package vẫn là `vn.nongquangvinh.nqvbrowser`, copyright `© Nông Quang Vinh` còn hiển thị trong app. | `07-about-version.png`, `app-metadata.txt` | Chưa nghiệm thu |

Menu phải được kiểm tra qua accessibility hierarchy cho số nút nhanh, icon và divider, không chỉ kiểm tra chuỗi văn bản. Cài đặt phải có screenshot được xem trực tiếp; build xanh không đủ để xác nhận độ tương phản. Theme token được kiểm tra ở `app/src/main/res/values/styles.xml` và màu view trong `MainActivity.kt`.


## Ma trận nghiệm thu bổ sung 1.3.3

| ID | Tiêu chí bắt buộc | Bằng chứng emulator |
|---|---|---|
| 25 | Nhấn Trang chủ khi đang xem trang phải mở tab mới, tab cũ vẫn còn trong lưới và mở lại được đúng nội dung | `32-home-preserves-tab-grid.png`, `32-home-restored-old-tab.png`, `32-home-tab-retention.txt` |
| 26 | Lịch sử thường ghi bền vững, hiển thị tiêu đề + URL + thời gian; private hiện hộp thoại thông báo không lưu lịch sử | `11-history-long-title-url.png`, `11-history-persist-log.txt`, `18-private-history-not-saved.png` |
| 27 | YouTube desktop: player shell không bị blank do chặn tài nguyên lõi; không có thành phần trang chồng lấn do browser chrome; ad/tracking endpoints đã nhận diện vẫn bị lọc | `33-youtube-desktop-page.png`, `33-youtube-desktop-network.txt`, `33-youtube-desktop-layout.txt` |
| 28 | Bật Phát nền, phát media, đưa app xuống nền và tắt màn hình; foreground service + MediaSession tồn tại, audio tiếp tục phát; kiểm tra riêng trên Vivo | `05-background-foreground.png`, `05-background-notification.png`, `05-screen-off-media-service.txt`, `34-background-playback-log.txt` |
| 29 | Cuộn xuống ngay từ đầu trang ẩn toolbar; chạm/cuộn lên hiện lại; vùng trang được mở rộng không bị toolbar che | `26-browser-chrome-hidden.png`, `27-browser-chrome-restored.png`, `35-fullscreen-layout.txt` |
| 30 | Các nút bo tròn, bề mặt glass bán trong suốt, viền sáng và bóng mềm; chữ/icon đủ tương phản | `36-liquid-glass-controls.png`, `36-liquid-glass-accessibility.txt` |
| 31 | About, Settings và metadata APK báo versionName 1.3.3; package và copyright không đổi | `07-about-version.png`, `31-settings-version-copyright.png`, `app-metadata.txt` |

Không đánh dấu hoàn thành nếu thiếu screenshot thật từ emulator hoặc job emulator không SUCCESS. Kiểm tra phát nền trên emulator không thay thế thử nghiệm tắt màn hình trên Vivo X200 Pro/OriginOS.


## Nghiệm thu bổ sung bắt buộc cho 2.0

| ID | Tiêu chí | Bằng chứng bắt buộc |
|---|---|---|
| 21 | YouTube desktop áp dụng User-Agent máy tính trước request main-frame khi URL có `?app=desktop`; áp dụng layout viewport desktop kiểu Chrome (980 CSS px, cuộn ngang khi cần), không ép 100vw/max-width làm co trang hoặc overflow hidden cắt header; trang có nội dung, không chồng lấn. | `33-youtube-desktop-page.png`, `33-youtube-desktop-layout.txt`, log `DESKTOP_UA_APPLIED` và viewport diagnostic. |
| 22 | Nhấn Trang chủ mở tab mới; tab cũ còn nguyên; bộ đếm tab mở lưới và có thể quay lại tab cũ. | `32-home-preserves-tab-grid.png`, `32-home-restored-old-tab.png`, `32-home-tab-retention.txt`. |
| 23 | Lịch sử profile thường mở được và hiển thị title/URL/thời gian; private history không ghi và có thông báo riêng tư rõ. | `11-history-long-title-url.png`, `11-history-persist-log.txt`, `18-private-history-not-saved.png`. |
| 24 | Media tiếp tục phát khi chuyển app và khóa màn hình; foreground service `mediaPlayback`, MediaSession active, notification có Play/Pause/Stop. | `04-background-foreground.png`, `05-background-notification.png`, `05-screen-off-media-service.txt`, logcat FGS/MediaSession. |
| 25 | Vuốt xuống nội dung ẩn thanh địa chỉ/công cụ; vuốt lên hoặc chạm hiện lại; không có toolbar che trang. | `26-browser-chrome-hidden.png`, `27-browser-chrome-restored.png`. |
| 26 | Nút bo tròn mềm, kính mờ, viền sáng, bóng nhẹ; chữ dễ đọc và vùng chạm tối thiểu 48dp. | `36-liquid-glass-controls.png`, `36-liquid-glass-accessibility.txt`, `touch-targets.tsv`. |
| 27 | About/Cài đặt/README hiển thị version 2.0, versionCode 8; logo và © Nông Quang Vinh còn nguyên; không thiếu engine/thư viện. | `07-about-version.png`, `31-settings-version-copyright.png`, APK dependency report. |

**Quy tắc phát hành:** chỉ đánh dấu hoàn tất khi Android CI và Emulator UI Verification đều SUCCESS trên cùng commit, và artifact có đủ bằng chứng mục 21–27. Nếu YouTube thật bị anti-bot/DRM giới hạn trong CI, phải ghi rõ giới hạn; không dùng ảnh fixture để tuyên bố đã xác minh YouTube thật.
