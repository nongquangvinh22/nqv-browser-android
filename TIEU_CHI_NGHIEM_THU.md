# Tiêu chí nghiệm thu NQV Browser 2.0.1

**Package:** `vn.nongquangvinh.nqvbrowser`  
**Version:** 2.0.1 · versionCode 9 · Android 10+  
**Toolchain:** JDK 21 · AGP 9.3.1 · KGP 2.4.10 · Gradle 9.5.0 · compileSdk 37  
**Bản quyền:** © Nông Quang Vinh

## Quy tắc nghiệm thu

Không đánh dấu một mục là đạt chỉ vì APK build thành công hoặc vì emulator khởi chạy được. Mỗi mục phải có log/screenshot cho hành vi thực tế tương ứng. Bằng chứng emulator xác minh logic Android/WebView và thao tác mô phỏng; nó **không thay thế phép thử trên Vivo X200 Pro/OriginOS** đối với chính sách pin, giữ tiến trình và độ mượt trên GPU của thiết bị thật.

Chrome Web Store/CRX của Chrome desktop không được Android System WebView hỗ trợ. Phạm vi 2.0.1 là kho userscript nội bộ, có cài/gỡ và chạy trong WebView; không được ghi nhận là đã hỗ trợ extension Chrome.

| ID | Tiêu chí | Bằng chứng emulator bắt buộc | Bổ sung trên Vivo X200 Pro | Trạng thái |
|---|---|---|---|---|
| 01 | Phát nền: toggle bật khởi chạy media foreground service khi Activity còn foreground; notification có Play/Pause/Stop; MediaSession active; audio focus được cấp; wake lock chỉ giữ trong thời gian phát | `04-background-foreground.png`, `05-background-notification.png`, `05-screen-off-media-service.txt`, log `AUDIO_FOCUS_REQUEST granted=true`, `MEDIA_SESSION_STATE_PUBLISHED state=3` | Phát audio/video thật, nhấn Home, khóa màn hình, mở lại app, thử vuốt app khỏi Recents; xác minh OriginOS không kết thúc service | Chưa xác minh Vivo |
| 02 | WebView đang phát được service giữ lại khi Activity bị kết thúc; không gọi destroy() lên WebView đó; service tự dừng khi media kết thúc hoặc người dùng bấm Dừng | Log `ACTIVITY_DESTROY_RETAINING_MEDIA_WEBVIEW`, `TASK_REMOVED_KEEP_MEDIA_FGS`, `BACKGROUND_MEDIA_ENDED_STOPPING_SERVICE` | Kiểm tra âm thanh không ngắt khi rời app và khi khóa màn hình | Chưa xác minh Vivo |
| 03 | Thanh địa chỉ và đủ 5 nút điều hướng/tab/menu ở phía trên; không còn thanh điều hướng cố định ở đáy; vùng WebView chiếm phần còn lại | `01-start-page.png`, `01-start-page-ui.txt`, `toolbar-geometry.tsv`, các nút có vùng chạm tối thiểu 48dp | Xác nhận không che nội dung YouTube và mini player | Chưa xác minh Vivo |
| 04 | Desktop site có công tắc trong menu và Cài đặt; bật/tắt cập nhật User-Agent, wide viewport trước khi tải lại | `30-desktop-site-enabled.png`, `30-desktop-site-disabled.png`, log `DESKTOP_SITE_ENABLED`, `DESKTOP_UA_APPLIED` | Xác nhận website desktop/mobile thực tế phù hợp | Chưa xác minh Vivo |
| 05 | Cửa hàng tiện ích nói rõ giới hạn Chrome Web Store; cài/gỡ userscript; script được thực thi trên trang đang mở và sau điều hướng | `37-extension-store.png`, `37-userscript-install.txt`, log `STORE_INSTALL`, `RUN_RESULT` | Mở và xác nhận từng công cụ mẫu không phá vỡ trang phổ biến | Chưa xác minh Vivo |
| 06 | Liquid Glass đồng nhất ở Menu, Cài đặt, Lịch sử, Dấu trang, Tải xuống, lưới tab, nhật ký chặn, Giới thiệu; nền bán trong suốt, viền sáng, bo tròn; chữ rõ | `24-full-menu.png`, `29-settings-high-contrast.png`, `30-settings-engine-details.png`, `31-settings-version-copyright.png`, `02-tab-grid.png`, `10-ad-block-log.png`, các screenshot history/bookmarks/download/About | Đối chiếu với ảnh tham chiếu Vivo 22:56 trong `docs/vivo-test-2.0/` | Chưa xác minh Vivo |
| 07 | Đo frame trong cửa sổ Activity và gfxinfo; báo số frame, frame >16.67ms, frame >33.33ms, không khẳng định “mượt” chỉ từ emulator | `21-scroll-smoothness-before.png`, `21-scroll-smoothness-after.png`, `21-scroll-frame-stats.txt`, `21-frame-metrics.txt`, log `NQV-FrameMetrics` | Lướt các trang dài thực tế, quay video màn hình; so sánh hiện tượng khựng với 2.0 | Chưa xác minh Vivo |
| 08 | Lưới tab thumbnail/tìm/đổi/đóng tab; giữ tab khi mở Trang chủ; vùng chạm tối thiểu 48dp | `02-tab-grid.png`, `02-tab-preview-page.png`, `03-tab-closed.png`, `03-tab-switched.png`, `32-home-preserves-tab-grid.png` | Xác minh cảm ứng, animation và giữ trạng thái tab | Chưa xác minh Vivo |
| 09 | Lịch sử/dấu trang và cookie profile thường; profile ẩn danh tách cookie/cache/History | `11-history-long-title-url.png`, `11-history-persist-log.txt`, `12-bookmarks.png`, `17-private-cookie-isolated.png`, `18-normal-profile-prefs.txt` | Đăng nhập thử trên trang do người dùng sở hữu; xác nhận không mất phiên ngoài ý muốn | Chưa xác minh Vivo |
| 10 | Tải xuống qua DownloadManager; mini player/fullscreen; adblock-rust, bộ lọc và nhật ký chặn giữ nguyên | `13-download-manager.png`, `22-html5-video-fullscreen.png`, `23-youtube-helper-fixture-playing.png`, `10-ad-block-log.png`, `20-engine-settings.png` | Kiểm tra file tải được, video/audio thực, trang YouTube và trang thường | Chưa xác minh Vivo |
| 11 | Giới thiệu và giao diện chính hiển thị phiên bản 2.0.1 và © Nông Quang Vinh | `01-start-page.png`, `07-about-version.png`, `31-settings-version-copyright.png` | Kiểm tra bản cài thực trên Vivo | Chưa xác minh Vivo |

## Ràng buộc kỹ thuật phát nền

- Foreground service khai báo `foregroundServiceType="mediaPlayback"` và quyền `FOREGROUND_SERVICE_MEDIA_PLAYBACK`.
- Service nắm giữ WebView đang phát; Activity không hủy WebView đó khi đóng task trong lúc phát nền được bật.
- MediaSession và notification phản ánh trạng thái, cung cấp Play/Pause/Stop; audio focus được yêu cầu và nhả đúng lúc.
- Wake lock dạng partial chỉ được giữ trong trạng thái phát. Service có bộ dò nền để kết thúc session khi audio/video không còn chạy.
- Emulator kiểm chứng service, MediaSession, notification, màn hình tắt và luồng Activity kết thúc. Chỉ Vivo/OriginOS mới xác minh được chính sách OEM và hành vi thực tế khi thoát app.

## Ràng buộc công cụ mở rộng

- Không nhận file CRX/XPI hoặc giả lập Chrome Web Store.
- Userscript tích hợp được lưu theo danh sách bật/tắt; việc cài/gỡ phải cập nhật hành vi của WebView đang mở và sau điều hướng.
- Mã script chỉ gồm công cụ tích hợp sẵn đã kiểm tra, không tự động thực thi mã tùy ý từ URL bên ngoài.

## Ràng buộc hiệu năng cuộn

- WebView dùng hardware acceleration; media monitor không được thăm dò dày đặc gây tranh chấp luồng UI.
- Bằng chứng cần có FrameMetrics và Android gfxinfo. Báo cáo phải nêu số frame, số frame vượt 16.67ms/33.33ms và ghi rõ đây là số đo môi trường emulator.
- Chỉ được kết luận đạt yêu cầu trên thiết bị thật sau khi lướt trang dài trên Vivo và xác nhận không còn khựng có thể tái hiện.

## Giới hạn và tuyên bố

- Emulator không mô phỏng đầy đủ quản lý pin/protected background của OriginOS.
- Bộ kiểm tra YouTube tổng hợp chỉ xác minh helper và request policy, không chứng minh mọi quảng cáo video thật đều bị chặn.
- Trang web có thể không cung cấp desktop layout hoặc có thể chặn User-Agent máy tính.
- Chrome Web Store extensions không được hỗ trợ; userscript tích hợp là phạm vi thay thế thực thi được trong Android WebView.
- Không gỡ engine, thư viện, bộ lọc hoặc tài nguyên hiện có để làm APK nhỏ hơn.

**© Nông Quang Vinh**
