# Tiêu chí nghiệm thu NQV Browser 2.0.3

**Package:** `vn.nongquangvinh.nqvbrowser`  
**Version:** 2.0.3 · versionCode 11 · Android 10+  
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
| 07 | Tải tệp qua Android DownloadManager hoặc fallback MediaStore; file công khai phải có đủ payload trong thư mục Download | `13-download-manager.png`, `13-download-directory.txt` | Chưa nghiệm thu |
| 08 | Logo NQV mới có mặt ở adaptive launcher icon, thanh đầu trang, trang chủ, About và shortcut ghim; ảnh sắc nét, không còn logo xanh lá cũ | `00-launcher-icon.png`, `01-start-page.png`, `07-about-version.png` | Chưa nghiệm thu |
| 09 | Trang web dài: toolbar tự ẩn khi cuộn xuống, hiện lại khi chạm; không che/cắt nội dung | `14-fullscreen-hidden.png`, `15-fullscreen-restored.png` | Chưa nghiệm thu |
| 10 | Menu có Mở cửa sổ ẩn danh; nhãn Ẩn danh; profile riêng; không lưu history/cookie thường; có Đóng phiên ẩn danh | `16-incognito-window.png`, `17-private-cookie-isolated.png`, `18-private-history-not-saved.png`, `18-private-session-closed.png`, `18-normal-profile-prefs.txt` | Chưa nghiệm thu |
| 11 | Kính đa lớp: blur 40/saturate 1.8; Sáng rgba(255,255,255,.65), Tối rgba(28,28,35,.60), cạnh trên bắt sáng hai lớp; mesh pastel/#0A0A0C; dock viên thuốc cố định đáy cao 64dp, bo32, lề trái/phải/dưới16dp, thứ tự Quay lại/Tiến tới/Khiên/Địa chỉ/Tải lại/Tab/Menu; không có island khiên hay nút trăng phía trên; icon36dp, vùng chạm48dp; thanh video52dp cách dock12dp khi bật; phần cuối trang chừa108dp | `01-start-page.png`, `45-bottom-glass-dock.png`, `45-top-overlay-free.png`, `14-bottom-dock-viewport-measurements.txt`, `touch-targets.tsv` | Chưa nghiệm thu |
| 12 | Brave adblock-rust JNI dùng network rules/exceptions và cosmetic selectors tương thích; duy nhất subscription 1Hosts Lite MPL-2.0; resource GPL scriptlet/redirect không đóng gói; YouTube helper được nghiệm thu riêng và không tuyên bố chặn mọi in-stream ads | `02-cosmetic-engine-ui.txt`, `10-ad-block-log.png`, `20-filter-cache-files.txt`, `20-engine-settings.png`, `06-youtube-page.png`, `06-youtube-ad-watchdog-test.txt`, LICENSES và third-party notices | Chưa nghiệm thu |
| 13 | Menu → Giới thiệu hiển thị chính xác phiên bản 2.0.3, nguồn/giấy phép và © Nông Quang Vinh | `07-about-version.png`, `07-third-party-licenses.png` | Chưa nghiệm thu |
| 14 | Dòng © Nông Quang Vinh hiển thị trong giao diện và About | `01-start-page.png`, `07-about-version.png` | Chưa nghiệm thu |

## Nhận diện thương hiệu 1.3.3

- Nguồn logo: `app/src/main/res/drawable/nqv_logo.png` — ảnh do chủ dự án cung cấp trong repository.
- Manifest dùng `@mipmap/ic_nqv_browser` với adaptive icon XML (Android 10+); cùng bitmap được dùng trong viên khiên NQV nhỏ, trang chủ WebView, hộp thoại Giới thiệu và shortcut ghim.
- Emulator phải chụp launcher icon, trang chủ và About; accessibility tree phải chứa nhãn logo trang chủ và logo About. Không đánh dấu đạt nếu chỉ nhìn thấy tên ứng dụng.
- UI được viết bằng Android Views/HTML nội bộ của NQV Browser; không chép mã Chromium. Engine wrapper MPL-2.0 giữ nguyên; subscription 1Hosts Lite MPL-2.0. Resource GPL-3.0 đi kèm AAR bị overlay bằng resource catalog [] và phải được CI kiểm tra trong APK.

## Screenshot/evidence từ Emulator UI Verification

- `00-launcher-icon.png` — NQV Browser trong app drawer.
- `01-start-page.png`, `01-start-page-ui.txt` — màn hình chính Liquid Glass Kính Sáng và accessibility dump.
- `45-bottom-glass-dock.png`, `45-top-overlay-free.png`, `45-bottom-dock-ui.xml` — dock kính đáy 64dp và xác minh không có lớp phủ khiên phía trên.
- `02-tab-preview-page.png`, `02-tab-grid.png`, `02-tab-search-ui.txt` — trang tab mẫu, lưới và kết quả tìm.
- `03-tab-closed.png`, `03-tab-switched.png` — sau khi đóng/chuyển tab.
- `touch-targets.tsv` — kích thước dp của 6 vùng chạm chính.
- `02-cosmetic-engine-ui.txt` — fixture báo COSMETIC_PASS khi selector Rust ẩn phần tử mục tiêu.
- `04-background-foreground.png`, `05-background-notification.png`, `05-screen-off-media-service.txt` — media, notification, service khi màn hình tắt.
- `06-youtube-page.png`, `06-youtube-ad-watchdog-fixture.png`, `06-youtube-ad-watchdog-test.txt`, `06-youtube-ad-watchdog-route.txt` — watchdog synthetic trên fixture HTTPS nội bộ; helper script chạy dưới ngữ cảnh YouTube giả lập chỉ trong debug build.
- `08-cookie-first-load.png`, `09-cookie-persisted.png`, `17-private-cookie-isolated.png` — cookie mới/lưu/riêng tư.
- `10-ad-block-log.png`, `10-ad-block-log-ui.txt` — request fixture bị chặn và nhật ký.
- `11-history-long-title-url.png`, `12-bookmarks.png`, `13-download-manager.png` — lịch sử, dấu trang, tải xuống.
- `14-bottom-glass-dock-visible-before-scroll.png`, `14-bottom-glass-dock-hidden-after-scroll.png`, `14-bottom-dock-viewport-measurements.txt/json` — số đo dock 64dp, lề trái/phải/dưới16dp, viewport WebView full bleed và trạng thái ẩn/hiện.
- `14-fullscreen-hidden.png`, `15-fullscreen-restored.png` — dock ẩn/hiện qua cuộn và chạm mép trên.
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
| 15 | Cuộn trang dài: toolbar ẩn sau cử chỉ cuộn xuống và hiện lại sau cử chỉ cuộn lên/chạm; không được có nhiều lần `CHROME_HIDDEN/CHROME_SHOWN` cho cùng một cử chỉ do viewport resize. Frame stats và renderer phải được lưu làm chẩn đoán; renderer software/emulation không được dùng làm bằng chứng FPS trên Vivo. | `21-scroll-smoothness-before.png`, `21-scroll-smoothness-after.png`, `21-scroll-smoothness-log.txt`, `21-scroll-smoothness-log.txt`, `21-scroll-frame-stats.txt`, `21-gpu-renderer-info.txt` |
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


## Nghiệm thu bổ sung cho 2.0 (lịch sử)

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
## Ma trận nghiệm thu phát hành 2.0.1

**Nguyên tắc:** CI và emulator xác minh logic, trạng thái dịch vụ, layout và ảnh chụp trong môi trường mô phỏng. Chúng không được ghi thay cho bài test Vivo X200 Pro/OriginOS; các mục có gắn nhãn thiết bị thật chỉ được xác nhận sau khi cài APK 2.0.1 trên Vivo và lưu log/screenshot tương ứng.

| ID | Tiêu chí bắt buộc 2.0.1 | Bằng chứng emulator/CI | Kiểm chứng thiết bị thật |
|---|---|---|---|
| 32 | Phát nền: bật toggle, bắt đầu HTML5 audio/video do người dùng khởi chạy, Home, màn hình tắt; service mediaPlayback còn foreground, MediaSession active, Android audio-focus stack do Chromium AudioFocusDelegate nắm giữ, notification có Play/Pause/Stop, âm thanh fixture tiếp tục. Service không được tạo AudioFocusRequest thứ hai cạnh tranh với WebView. | 40-background-home.png, 05-background-notification.png, 05-screen-off-media-service.txt, 42-background-audio-focus.txt, 43-background-task-lifecycle.txt, 44-media-notification.png, dumpsys audio có AudioFocusDelegate và không có log AUDIO_FOCUS_REQUEST từ service. | Bắt buộc: Vivo phát thực tế khi chuyển app, khóa màn hình, quay lại; kiểm tra Pin/Quản lý nền OriginOS. Ghi rõ nếu OriginOS cưỡng chế dừng. Emulator PASS không thay thế mục này. |
| 33 | Điều khiển trình duyệt chỉ ở đầu trang: back/forward/home/tab/menu nằm phía trên WebView; không có toolbar đáy hoặc copyright footer riêng; WebView chiếm toàn bộ phần còn lại; không chồng mini-player. | 01-start-page.png, 45-top-toolbar.png, 46-page-viewport.png, 45-top-toolbar-ui.xml, bounds của toolbar và WebView. | Đối chiếu trên Vivo với ảnh YouTube 22:53 làm mốc. |
| 34 | Desktop site công tắc có trong menu và Cài đặt; bật đổi UA desktop trước main-frame request, bật wide viewport; tắt khôi phục UA mobile; lựa chọn tồn tại khi đổi tab. | 47-desktop-site-off.png, 48-desktop-site-on.png, 49-desktop-site-toggle.txt, log DESKTOP_UA_APPLIED enabled=true/false. | Mở cùng website trên Vivo, so sánh layout desktop/mobile. |
| 35 | Cửa hàng tiện ích NQV mở được; cài userscript HTTPS có metadata, bật/tắt/gỡ; script chạy đúng trang @match và không inject lên host không khớp; lỗi URL/metadata/redirect HTTP được từ chối. Mô tả rõ Chrome Web Store và API chrome.* không được hỗ trợ bởi Android WebView. | 50-extension-store.png, 51-userscript-installed.png, 52-userscript-reader-tool-injected.png, 53-userscript-disabled.png, 54-userscript-install-log.txt. | Thử một userscript do chủ ứng dụng chọn, có @match rõ ràng. Không tuyên bố cài extension Chrome Web Store. |
| 36 | Liquid Glass áp dụng nhất quán cho menu, Cài đặt, Lịch sử, Dấu trang, Tải xuống, lưới tab, nhật ký chặn, Giới thiệu, tìm kiếm và cài userscript; nền translucent/blur, viền sáng, bo tròn, chữ tương phản. | 55-glass-menu.png, 56-glass-settings.png, 57-glass-history.png, 58-glass-bookmarks.png, 59-glass-downloads.png, 60-glass-tabs.png, 61-glass-adblock-log.png, 62-glass-about.png, 63-glass-extension-store.png, accessibility dumps. | So sánh với ảnh tham chiếu menu 22:56 và chỉnh Settings theo cùng ngôn ngữ thị giác. |
| 37 | Đo cuộn bằng frame metrics trên chuỗi swipe cùng khoảng cách/tốc độ; ghi tổng frame, janky frame và p50/p90/p95 frame time. Không được kết luận mượt nếu chỉ kiểm tra app không crash. | 64-scroll-frame-metrics.txt, 65-scroll-after.png, 66-scroll-gfxinfo.txt; ghi rõ emulator model, density, refresh rate và số vòng test. | Bắt buộc đo trên Vivo X200 Pro/OriginOS ở cùng trang dài và cùng thao tác; báo số frame thực tế và so sánh trước/sau. Không suy rộng từ emulator. |
| 38 | Không mất tính năng 2.0: Brave adblock-rust/JNI + filter resources, mini-player native callback, thumbnail tab, private profile/cookie, history/bookmark, DownloadManager, fullscreen, YouTube helper diagnostics và © Nông Quang Vinh. | Evidence index đủ các ảnh và log từ mục 01–31, APK dependency/report không bỏ thư viện. | Mở các luồng chính trên Vivo; YouTube thực phải ghi rõ anti-bot/DRM nếu provider hạn chế. |
| 39 | Release metadata: package không đổi; versionName 2.0.1, versionCode 9; About, Settings, README và APK metadata cùng phiên bản; copyright còn nguyên. | 07-about-version.png, 31-settings-version-copyright.png, app-metadata.txt, README. | About hiển thị 2.0.1 trên Vivo. |

**Không được gắn PASS cho phát nền thật hoặc cuộn mượt trên Vivo chỉ bằng emulator.** Báo cáo cuối phải chia rõ CI/emulator PASS, đã thử trên Vivo, và còn cần chủ thiết bị xác nhận. Chỉ merge sau khi cả Android CI và Emulator UI Verification SUCCESS trên cùng commit; artifact phải có đầy đủ ảnh/log 40–66 theo những bài đã chạy. Không dùng synthetic YouTube fixture để tuyên bố đã xem/quảng cáo YouTube thật.


## Ma trận nghiệm thu phát hành 2.0.2

| ID | Tiêu chí bắt buộc | Bằng chứng emulator/CI | Giới hạn phải ghi nhận |
|---|---|---|---|
| 40 | Toolbar web một hàng: logo/khiên + omnibox + số tab + Menu; back/forward/home nằm trong menu. Trang tab mới có một thanh tìm kiếm, không trùng omnibox native. | `45-top-toolbar.png`, `45-top-toolbar-ui.xml`, `46-page-viewport.png`, `24-full-menu.png`, `24-full-menu-actions.txt` | Kiểm tra vùng chạm trên Vivo riêng. |
| 41 | Cuộn xuống/lên làm chrome ẩn/hiện mà không đổi kích thước đo của WebView; không có scroll jank tại ranh giới. | `21-scroll-smoothness-before.png`, `21-scroll-smoothness-after.png`, `21-scroll-smoothness-log.txt`, `64-scroll-frame-metrics.txt`, `66-scroll-gfxinfo.txt` | Frame metrics emulator không đại diện GPU/120 Hz của Vivo; cần đo lại trên thiết bị thật. |
| 42 | Khung WebView bo tròn theo outline Liquid Glass, nội dung được clip ở góc; không làm mất thao tác cuộn hoặc native fullscreen. | `01-start-page.png`, `36-liquid-glass-controls.png`, `28-video-fullscreen.png` | Đối chiếu trực quan trên Vivo. |
| 43 | Menu + Cài đặt có dịch trang tiếng Việt; mô hình ML Kit được tải theo nhu cầu, giữ bản gốc và có thể khôi phục; cài đặt tồn tại khi mở lại. | `24-full-menu-actions.txt`, `29-settings-high-contrast.png`, `29-settings-ui.txt`, logcat `NQV-Translate` khi chạy bài dịch. | Văn bản canvas/ảnh và nội dung động mới tải không tự dịch; tối đa 2.000 text node mỗi lượt, xử lý theo lô 40 đoạn. |
| 44 | Fresh install mặc định bật phát nền; lựa chọn OFF do người dùng lưu được giữ sau khi mở lại; bật lại cho phép FGS và notification hoạt động. | `04-background-default-preference.txt`, `04-media-service-diagnostics.txt`, `05-background-notification.png` | Emulator chỉ chứng minh service/lifecycle và trạng thái; âm thanh khi màn hình tắt phải kiểm tra trên Vivo. |
| 45 | Sau thao tác Play của người dùng, MediaPlaybackService sống qua HOME + màn hình tắt; MediaSession PLAYING, notification Pause/Stop, Chromium AudioFocusDelegate giữ focus; service không tự dừng vì probe paused tạm thời. | `04-background-foreground.png`, `40-background-home.png`, `05-background-notification.png`, `05-screen-off-media-service.txt`, `42-background-audio-focus.txt`, `43-background-task-lifecycle.txt` | Chưa được gọi là PASS âm thanh thật trên Vivo nếu chưa thử trên thiết bị đó. OriginOS có thể áp dụng giới hạn pin riêng. |
| 46 | YouTube title/metadata không bị cắt dòng; mini-player fixed/sticky có chỗ trống cuối trang; không che nội dung phía dưới. | `33-youtube-desktop-page.png`, `33-youtube-desktop-layout.txt`, `23-youtube-helper-fixture-playing.png`, `23-youtube-helper-fixture-mini.png` | Fixture/helper không thay thế video YouTube thật; Google có thể giới hạn truy cập CI. |
| 47 | Video toolbar xuất hiện trên player có bốn nút Tải video, Nghe nền, Ghim video, Phim ảnh; nghiệm thu phải thấy AlertDialog hướng dẫn thật ở lần đầu, kiểm tra đủ nội dung và nút native `android:id/button1`, bấm `TÔI ĐÃ HIỂU` bằng bounds mới, xác nhận dialog đóng và preference `video_toolbar_guide_shown=true`; điều hướng lại fixture phải chứng minh guide không xuất hiện lần hai. Cinema bật/tắt được; PiP có callback trạng thái native. | `23-video-tools-first-run-guide.png/.txt/.xml`, `23-video-tools-guide-dismissed.png/.txt`, `23-video-tools-guide-not-repeated.png/.txt`, `23-video-tools-four-actions.png`, `23-video-cinema-toggle-log.txt`, `23-youtube-helper-fixture-playing.png`, `23-youtube-helper-fixture-mini.png` | Download chỉ khả dụng với URL HTTP(S) media trực tiếp; blob/HLS/DASH/DRM không được tuyên bố tải offline thành công.
| 48 | Trang tab mới bố cục thoáng: logo NQV, một tìm kiếm, shortcut tròn, Tiếp tục duyệt, tin tức, © Nông Quang Vinh. | `01-start-page.png`, `01-start-page-ui.txt`, `32-home-preserves-tab-grid.png` | Thử cỡ màn hình nhỏ và Vivo. |
| 49 | Giữ mọi tính năng 2.0.1 và xác minh versionName 2.0.2/versionCode 10/package/copyright. | `07-about-version.png`, `31-settings-version-copyright.png`, `app-metadata.txt`, APK dependency report, các evidence cũ 01–39. | Không xóa adblock-rust, assets, filter lists, userscript, cookie/private, download, tabs/thumbnails hoặc mini-player. |

**Quy tắc phát hành:** PR #11 chỉ được merge khi Android CI và Emulator UI Verification đều SUCCESS trên commit đầu PR. Sau merge phải xác minh lại hai workflow SUCCESS trên cùng merge commit main, APK 2.0.2 và screenshot/evidence artifact đã upload. Mọi bài test phát nền trên emulator chỉ là mô phỏng app background/screen-off; bài thử nhạc thật trên Vivo X200 Pro/OriginOS phải được ghi riêng, không được suy diễn emulator PASS thành Vivo PASS.


### Bổ sung kiểm tra vòng đời trang tab mới và toolbar 2.0.2

| ID | Tiêu chí bắt buộc | Bằng chứng emulator |
|---|---|---|
| 50 | Trang tab mới được dựng từ HTML nội bộ theo từng tab phải hiển thị lại chính xác sau reload/khôi phục WebView; URL nền `start.nqv.local` không được rơi ra DNS mạng hoặc làm mất ô tìm kiếm. Hàm nhập URL phải phân biệt DOM trang chủ với omnibox native; chỉ khôi phục toolbar khi log xác nhận đang ẩn và chờ accessibility bounds trước khi gõ. | `01-start-page.png`, `50-settings-dismissed-before-url.png`, `enter-url-input-state-failed.txt` nếu lỗi, logcat `NQV-StartPage DOCUMENT_STORED/RELOAD_INTERCEPTED/PAGE_FINISHED`. |
| 51 | Ẩn toolbar bằng cuộn xuống trên trang fixture, sau đó chạm điểm không tương tác nằm trong WebView; Activity phải ghi `TOUCH_UP_OBSERVED insideWeb=true`, `TOUCH_REVEAL`, `CHROME_SHOWN`; native address field phải xuất hiện lại sau animation. | `26-browser-chrome-hidden.png`, `27-browser-chrome-restored-by-page-tap.png`, `27-browser-chrome-restored-by-page-tap.txt`, `27-browser-chrome-restored-ui.txt`. |


### Điều phối native toolbar trong nghiệm thu 2.0.2

| ID | Tiêu chí bắt buộc | Bằng chứng emulator |
|---|---|---|
| 52 | Mọi thao tác native toolbar phải lấy accessibility bounds mới trước khi bấm. Nếu node vắng và log xác nhận CHROME_HIDDEN, runner dùng một điểm không tương tác nằm trong WebView, chờ TOUCH_UP_OBSERVED → TOUCH_REVEAL → CHROME_SHOWN rồi chờ đúng node xuất hiện; nếu log không xác nhận hidden, phải lưu UI/XML và fail. Không dùng tap tọa độ cố định. Các hành động như Trang chủ phải mở Menu trước. | `02-tab-grid.png`, `32-home-preserves-tab-grid.png`, `10-ad-probe-toolbar-baseline.txt`, `15-fullscreen-touch-log.txt`, `26-browser-chrome-hidden.png`, `27-browser-chrome-restored-by-page-tap.png`. |


## Bổ sung nghiệm thu khắc phục 2.0.2 — điều hướng và phục hồi media

| ID | Tiêu chí nghiệm thu | Bằng chứng bắt buộc | Trạng thái |
|---|---|---|---|
| 52 | Menu là thao tác idempotent: nếu sheet đang mở thì dùng lại; nếu đóng thì chỉ mở sau khi xác nhận toolbar hiện diện. Mỗi mục được tìm trong cây accessibility mới, hỗ trợ cuộn lên/xuống và xác nhận menu đóng/screen đích sau thao tác. Nếu đã ở trang chủ/tab đích thì không tạo thao tác điều hướng trùng. Không bỏ bất kỳ ca tab, lịch sử, ẩn danh, cài đặt hoặc YouTube nào. | `24-menu-idempotency.txt`, `32-home-tab-retention.txt`, `acceptance-evidence-index.txt`, log `[acceptance][state]` / `[acceptance][menu-tap]` | PASS · Emulator #396 |
| 53 | Dịch trang thực tế: tải fixture tiếng Anh, kiểm tra `TRANSLATION_APPLIED source=en`, xác nhận câu tiếng Anh đổi thành tiếng Việt; công tắc Cài đặt phản ánh ON; tắt dịch phải khôi phục nguyên văn tiếng Anh. | `67-translation-source-english.png`, `67-translation-page-vietnamese.png`, `67-translation-settings-enabled.png`, `67-translation-original-restored.png`, `67-translation-page-result.txt` | PASS · Emulator #396; ML Kit nhận diện en, dịch 7/7 node và khôi phục |
| 54 | Phục hồi FGS: khi HTML audio, Activity và WebView vẫn còn, gửi explicit broadcast tới Debug-only receiver; receiver tạm suppress riêng callback JS `NQV_MEDIA_PLAYING` mà không pause WebView media hoặc thay AudioFocus, rồi yêu cầu MediaPlaybackService tự `stopForeground/stopSelf` để buộc Activity monitor đi vào nhánh `FGS_RECOVERY_REQUIRED`. Chứng minh receiver nhận lệnh, service `onDestroy` thực sự chạy với `foregroundActiveBeforeReset=true`, foreground/session/reference được reset, WebView media vẫn báo `jsResult=true`, Activity monitor ghi `FGS_RECOVERY_REQUIRED` sau `onDestroy`, rồi log theo đúng thứ tự `MEDIA_OWNER_VERIFIED` cho foreground service mới, MediaSession PLAYING mới và probe WebView tiếp theo vẫn `jsResult=true` và notification Pause/Stop trước HOME/khóa màn hình. Không dùng Activity `singleTop` intent, `am stopservice` hoặc `force-stop` để tạo tình huống. Process kill toàn app là tình huống khác: WebView decoder cũng bị hủy nên không thể giữ nguyên HTMLMediaElement đang phát sau khi process chết. | `04-background-service-self-stop-failed.png` khi lỗi, `04-background-service-recovered.png`, `04-background-service-recovery.txt`, `05-background-notification.png`, `05-screen-off-media-service.txt` | PASS · Emulator #396; service-only stop/recovery trong cùng tiến trình, không đại diện force-kill/Vivo |

**Phân biệt giới hạn thiết bị:** ca service-only stop kiểm tra nhánh phục hồi trong cùng tiến trình Activity/WebView trên emulator. Nó không mô phỏng việc OriginOS cưỡng chế kill cả tiến trình hoặc chứng minh âm thanh thực còn phát trên Vivo. Phải thử trực tiếp trên Vivo X200 Pro/OriginOS trước khi tuyên bố đã nghiệm thu thiết bị thật.


| ID | Tiêu chí | Bằng chứng | Trạng thái |
|---|---|---|---|

| 55 | Trang tab mới sau khi đóng Cài đặt/Menu hoặc tạo lại tab: accessibility phải phơi bày trường tìm kiếm duy nhất với nhãn NQV Browser home search field; runner lấy bounds thực từ EditText hoặc nhãn label for q, chạm và xác nhận URL đầy đủ được nhập trước khi gửi. Không dùng native omnibox thứ hai hoặc tọa độ đoán. | 01-start-page.png, 01-start-page-ui.txt, 01-home-search-url-entry.png, 01-home-search-url-entry.txt, 01-home-search-dom-check.txt, enter-url-no-input-visible.txt nếu thất bại | PASS · Emulator #396 |

| 56 | Điều hướng URL được quyết định bằng snapshot tươi từ receiver cùng tiến trình với Activity foreground (`MainActivity` hoặc `PrivateActivity` trong `:private`) (active tab ID, WebView URL, loại trang home/website, trạng thái chrome/omnibox/modal và bounds native) sau mỗi lần tab switch, modal dismiss, cold relaunch hoặc logcat clear. Trang chủ chỉ dùng input HTML `#q` đã được xác minh bằng accessibility label hoặc DOMRect từ WebView active, quy đổi theo bounds View + CSS viewport + DPR; website chỉ dùng native EditText `Thanh địa chỉ và tìm kiếm` có `getGlobalVisibleRect` thật. Modal video guide/Menu/Downloads/Cài đặt/tab grid phải được nhận diện và xử lý qua control thật; khi rời Android Downloads chỉ Back sau khi xác nhận đúng Downloads Activity. Website khi `CHROME_HIDDEN` chỉ reverse-scroll/page-touch sau khi snapshot báo chrome ẩn và phải xác nhận `TOUCH_UP_OBSERVED` → `TOUCH_REVEAL` → `CHROME_SHOWN`. Không dùng PAGE_STARTED cũ, ACTIVE_TAB_SELECTED cũ, logcat ring hoặc UI tree chập chờn làm nguồn active-state. Trước tap phải lấy snapshot + bounds mới lần cuối; sau nhập xác minh input echo, sau Enter xác minh PAGE_STARTED mới đúng URL hoặc ADDRESS_SUBMIT_RECEIVED + NATIVE_DOWNLOAD_DISPATCHED mới đúng URL và payload Download công khai, byte-for-byte; backend được ghi rõ là Android DownloadManager hoặc MediaStore fallback; không bỏ bài test hay fallback tọa độ đoán. | `01-home-search-url-entry.png/.txt`, `01-native-omnibox-url-entry.txt`, `01-url-navigation-started.txt`, `01-native-download-dispatched.txt`, `navigation-state-snapshot.txt`, `navigation-home-domrect.txt`, `enter-url-input-state-failed.png/.txt`, `enter-url-modal-state-failed.txt` khi lỗi | PASS · Emulator #396; snapshot mới, URL echo/readback, native omnibox và DOMRect Trang chủ |
| 57 | HTML5 mini-player: nút fixture phải có đúng một accessibility node đang hiển thị; tap point phải đúng tâm bounds vật lý và nằm trong display; sau thao tác người dùng phải thấy `NQV_MINI_PLAY_CLICK` + `NQV_MINI_VIDEO_PLAYING` từ `NQV-WebConsole` và `HTML5_FULLSCREEN_SHOWN` từ `NQV-MiniPlayer`. Tiếp tục giữ nguyên bài tạo mini-player native, kiểm tra bề mặt video 16:9, drag/reposition, expand/close và video-toolbar actions. | `22-html5-fixture-button-accessibility.txt`, `22-html5-miniplayer-console-log.txt`, `22-html5-miniplayer-native-log.txt`, `22-html5-video-fullscreen.png`, `22-html5-native-mini-accessibility.xml` | PASS · Emulator #396; native fullscreen, mini-player 16:9, expand/close và video actions |


### Kết quả nghiệm thu 2.0.2 — 8 nhóm

**Kết quả workflow trên commit mã ứng dụng `39ee117`:** Android CI #449 SUCCESS và Emulator UI Verification #396 SUCCESS. Artifact Emulator `NQV-Browser-2.0.2-APK-and-Emulator-Screenshots` gồm APK debug và 218 tệp ảnh/log/Accessibility evidence.

| Điểm | Kết quả | Bằng chứng ảnh chính trong artifact |
|---|---|---|
| 1. Nhập URL / điều hướng / redirect | PASS Emulator; kiểm tra input Trang chủ, omnibox native, URL đầy đủ và state snapshot sau Enter. | `01-native-omnibox-url-entry.png`, `01-home-search-url-entry.png`, `01-url-navigation-started.txt` |
| 2. Tabs / private / cookie / history / bookmark | PASS Emulator; kiểm tra grid, tìm/chuyển/đóng tab, cookie profile và lịch sử ẩn danh không lưu. | `02-tab-grid.png`, `03-tab-switched.png`, `17-private-cookie-isolated.png`, `18-private-history-not-saved.png`, `12-bookmarks.png` |
| 3. Adblock-rust / YouTube | PASS cho engine fixture/log chặn và WebView embed layout. Lần embed CI nhận YouTube error 150/sign-in verification; không chứng minh phát video stream thật. Synthetic ad watchdog chỉ là DOM self-test. | `10-ad-block-log.png`, `33-youtube-desktop-page.png`, `23-youtube-embed-ui.txt`, `06-youtube-ad-watchdog-test.txt` |
| 4. Tải xuống | PASS Emulator; tệp fixture tải xong, byte count và nội dung được xác minh. | `13-download-manager.png`, `13-download-content.txt`, `13-download-directory.txt` |
| 5. Phát nền / phục hồi service | PASS Emulator cho service lifecycle, MediaSession/notification, screen-off state và service-only recovery. Chưa được suy ra âm thanh thật hoạt động trên Vivo. | `04-background-service-recovered.png`, `05-background-notification.png`, `05-screen-off-media-service.txt`, `42-background-audio-focus.txt` |
| 6. Mini-player / video tools / cinema | PASS Emulator cho HTML5 native mini-player, kích thước 16:9, expand, bốn nút và cinema ON/OFF. PiP thật còn tùy thiết bị/quyền Android. | `22-html5-miniplayer.png`, `22-html5-miniplayer-expanded.png`, `23-video-tools-four-actions.png`, `23-video-cinema-toggle-log.txt` |
| 7. Dịch trang ML Kit | PASS Emulator; nguồn English được nhận diện, mô hình en→vi sẵn sàng, 7/7 node được dịch vào DOM và khi tắt dịch khôi phục nguyên văn. | `67-translation-page-vietnamese.png`, `67-translation-original-restored.png`, `67-translation-page-result.txt` |
| 8. Version / About / copyright / UI | PASS; versionName 2.0.2, versionCode 10, package đúng; About hiển thị Phiên bản 2.0.2 và © Nông Quang Vinh. | `07-about-version.png`, `31-settings-version-copyright.png`, `45-top-toolbar.png`, `36-liquid-glass-controls.png`, `app-metadata.txt` |

**Giới hạn thiết bị:** Emulator không thể chứng minh âm thanh media thật tiếp tục phát trên Vivo X200 Pro khi khóa màn hình hoặc khi OriginOS áp dụng chính sách pin. Cần kiểm tra trực tiếp trên Vivo và ghi riêng kết quả. YouTube embed/desktop có thể bị Google chặn bởi xác minh bot; video YouTube thật không được coi là đã phát nếu trang hiển thị error 150.


## Nghiệm thu bổ sung 2.0.3 — bốn lỗi Vivo

| ID | Tiêu chí bắt buộc | Bằng chứng emulator bắt buộc | Điều kiện máy thật |
|---|---|---|---|
| 2.0.3-01 | Toolbar compact một hàng; logo, địa chỉ, khiên, tab và menu không chồng/cắt; WebView/home logo không nằm dưới toolbar; URL percent-encoded hiển thị dễ đọc nhưng URL điều hướng gốc không đổi. | 70-compact-toolbar.png, 70-toolbar-bounds.txt, 70-home-safe-area.png, 70-url-display-decoding.txt | Kiểm tra trên Vivo ở nhiều cỡ chữ/mật độ hiển thị. |
| 2.0.3-02 | Google Suggest cập nhật sau debounce cho ô địa chỉ và ô tìm kiếm trang chủ; tối đa 7 gợi ý; chạm gợi ý điều hướng đúng; Enter và điều hướng URL vẫn hoạt động. | 71-google-suggestions-home.png, 71-google-suggestions-omnibox.png, 71-google-suggestions-result.txt | Cần mạng thật; xác minh endpoint không bị DNS/nhà mạng chặn. |
| 2.0.3-03 | Thanh video có nút Thu gọn, tự ẩn sau 4,2 giây, chạm video hiện lại, lưu trạng thái ẩn/hiện; đủ bốn chức năng cũ. | 72-video-tools-visible.png, 72-video-tools-hidden.png, 72-video-tools-restored.png, 72-video-tools-state.txt | Thử YouTube thật và ít nhất một trang HTML5 video khác. |
| 2.0.3-04 | Chẩn đoán hiển thị service/foreground, notification permission/notification đang hiện, MediaSession, wake lock, WebView renderer, power saver/battery optimization, Android process-exit reason và lý do dừng gần nhất; không tạo AudioFocusRequest cạnh tranh Chromium. | 73-background-diagnostics.png, 73-background-service-recovery.txt, 73-background-screen-off-emulator.txt | Bắt buộc Vivo X200 Pro/OriginOS: phát audio thật → chuyển app → khóa màn hình; xác nhận âm thanh còn phát, notification còn hiện, service sống; thử lại sau khi hệ thống thu hồi service. Emulator không được kết luận PASS máy thật. |
| 2.0.3-05 | Mục Giới thiệu có trang Nguồn & giấy phép; phân biệt thư viện/tài nguyên được đóng gói với dự án chỉ tham khảo; công khai MPL-2.0, GPL-3.0 asset upstream và Apache-2.0. | 74-open-source-licenses.png, 74-open-source-licenses.txt | Nguồn tham khảo không đồng nghĩa đã tích hợp mã; không chép source GPL-3.0. |

### Quy tắc báo cáo phát nền

- Tách bốn trạng thái: lệnh start được chấp nhận, service thực sự foreground, MediaSession/notification đang hoạt động, và HTML media thực sự còn phát âm thanh. Không suy diễn trạng thái cuối từ ba trạng thái đầu.
- Audio focus của HTMLMediaElement thuộc Chromium WebView; NQV Browser chỉ ghi nhận/hiển thị giới hạn quan sát được, không tự request focus thứ hai.
- Emulator mô phỏng Activity background, screen-off, service self-stop và phục hồi. Đây không mô phỏng đầy đủ bộ quản lý pin/auto-start của Vivo OriginOS.
- Nếu Vivo vẫn không phát tiếng, chẩn đoán phải ghi lại thời điểm mất tiếng, service state, notification, session, wake lock, renderer và stop reason; không được ghi PASS.

### Nguồn mã nguồn mở đã đánh giá cho 2.0.3

- AndroidX Media3 — Apache-2.0: tham khảo chuẩn MediaSessionService/notification/FGS. Không thay WebView HTML media bằng ExoPlayer vì đây là pipeline khác, không tự giải quyết việc Chromium giữ audio focus.
- SiLu Browser — Apache-2.0: tham khảo bố cục browser WebView native; không sao chép mã.
- SimpleMediaPlayer — Apache-2.0: tham khảo Media3 background playback; không sao chép mã.
- Solipsism Browser — MPL-2.0: tham khảo browser Kotlin/WebView còn có phát hành gần đây; không sao chép mã.
- Không chép mã nguồn GPL-3.0 từ dự án trình duyệt khác. Thành phần/tài nguyên GPL-3.0 đang được kéo theo từ dependency hiện hữu phải khai báo minh bạch trong THIRD_PARTY_NOTICES và rà soát riêng; không được gắn nhãn MIT/Apache.

## Bổ sung nghiệm thu mẫu Gemini Liquid Glass

| ID | Kiểm tra bổ sung | Bằng chứng emulator bắt buộc |
|---|---|---|
| 21 | Trang chủ Kính Sáng: hero “Không gian Kính Lỏng”, ngày, Xin chào/Khám phá ngay, tìm kiếm, bốn yêu thích, báo cáo quyền riêng tư, đề xuất, logo NQV và copyright | `01-start-page.png`, `01-home-search-dom-check.txt`, `01-start-page-ui.txt` |
| 22 | Trang chủ Kính Tối dùng nền navy và card kính xám/chữ sáng; công tắc mặt trăng/mặt trời đổi theme, lưu qua khởi động lại | `72-home-glass-dark.png`, `72-home-glass-theme-state.txt`, `73-home-glass-light-restored.png` |
| 23 | Dock kính nổi ở đáy có sáu control; viên bảo vệ nhỏ ở đỉnh; các control cùng một hàng và vùng chạm tối thiểu 48dp | `45-bottom-glass-dock.png`, `45-top-protection-island.png`, `touch-targets.tsv` |
| 24 | Chạm viên khiên mở Khiên NQV; blocked/tracker counters phải khớp các record thực tế, không dựng MB tiết kiệm hay phần trăm tăng tốc nếu thiếu dữ liệu | `74-nqv-shield-panel.png`, `74-shield-real-counters.txt` |
| 25 | Menu kính nổi nằm phía trên dock, gồm Chế độ đọc, Thêm dấu trang, Chặn quảng cáo/Chặn theo dõi, Tải lại và Cài đặt NQV; chia sẻ liên kết có khi ở trang web | `47-native-toolbar-menu-open.png`, `75-glass-menu-ui.txt` |
| 26 | Màn hình tab nền kính tối mờ có thumbnail, nút đóng từng tab, Thẻ mới và Xong | `02-tab-grid.png`, `76-tabs-glass-dark.png`, `02-tab-search-ui.txt` |
| 27 | Trang web công khai (không phải fixture nội bộ) được mở trong WebView; dock không chồng hoặc cắt nội dung; có thể ẩn để tăng viewport và hiện lại bằng chạm mép trên | `77-public-website.png`, `14-bottom-dock-viewport-measurements.txt`, `27-browser-chrome-restored.png` |
| 28 | Nguồn subscription được xác minh giấy phép trước khi tải/cache; legacy GPL/CC-BY-SA cache không được nạp; validator, privacy counter và bộ lọc có unit test | `78-filter-license-validation.txt`, `78-filter-cache-files.txt`, `testDebugUnitTest` report |
