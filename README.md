# NQV Browser 1.3.0

**Trình duyệt Android tiếng Việt, giao diện sáng theo phong cách Cốc Cốc Mobile, quản lý tab, ẩn danh, chặn quảng cáo bằng Brave adblock-rust và hỗ trợ phát nền.**

- Package: vn.nongquangvinh.nqvbrowser
- Phiên bản: **1.3.0** (versionCode 5)
- Android tối thiểu: Android 10 (API 29)
- Build: Kotlin · Android WebView · Gradle 8.9 · Android Gradle Plugin 8.7.3
- Bản quyền ứng dụng: **© Nông Quang Vinh**

## Giao diện

Nền sáng xanh-trắng dịu, thanh địa chỉ trắng, khiên xanh **“Đã chặn N QC”** đặt trước URL và thanh điều hướng dưới cùng gồm **Quay lại / Tiến tới / Trang chủ / Tab / Menu**. Trang bắt đầu có tìm kiếm, truy cập nhanh và ba mục **Tất cả / Âm nhạc / Tin tức**. Logo NQV là vector Android. Khi cuộn trang xuống, thanh trình duyệt được ẩn để nhường chỗ cho nội dung; chạm vào trang sẽ hiện lại thanh.

## Tính năng

- Nhiều tab; lưới hai cột có tiêu đề, favicon, URL, nút mở và nút đóng.
- Lịch sử có tiêu đề, URL rút gọn và thời điểm truy cập.
- Dấu trang lưu SQLite; người dùng có thể lưu bookmark có chủ đích trong cả tab thường và ẩn danh.
- Tải tệp HTTP/HTTPS thông qua Android DownloadManager.
- Profile ẩn danh ở tiến trình :private với WebView data directory riêng; lịch sử riêng không ghi vào lịch sử thường; cookie/cache/WebStorage riêng bị xóa khi đóng phiên.
- Công tắc **Phát nền** trong Cài đặt; foreground media-playback service hiển thị thông báo điều khiển Play/Pause và Stop.
- Khiên mở nhật ký các request bị chặn với host, URL, loại tài nguyên và thời điểm.
- Engine **Brave adblock-rust 0.13.x** qua JNI, gói io.github.mlm-games:adblock:0.1.3 (MPL-2.0). Danh sách EasyList, EasyPrivacy, uBlock Origin và AdGuard được tải HTTPS, cache nội bộ và cập nhật nền mỗi ngày.
- Helper YouTube riêng phát hiện DOM quảng cáo, ẩn lớp phủ phổ biến và thử bấm nút bỏ qua; đây là hỗ trợ trong trang, không phải bảo đảm loại bỏ mọi quảng cáo video.
- Mục Giới thiệu hiển thị **1.3.0** và **© Nông Quang Vinh**.

## Ẩn danh và dữ liệu

Menu profile thường có **Mở cửa sổ ẩn danh**. Nhãn **Ẩn danh** trên thanh đầu trang thể hiện profile riêng; menu private có **Tab ẩn danh mới**, **Chuyển sang tab thường** và **Đóng phiên ẩn danh**. Cookie profile thường và private không dùng chung. Bookmark là thao tác lưu chủ động và được lưu chung, không có nghĩa cookie/lịch sử được chia sẻ.

## Phát nền

Bật **Menu → Cài đặt → Phát nền**, sau đó phát audio/video HTML. Khi phát hiện media đang chạy, foreground service đăng thông báo điều khiển và giữ tiến trình ở mức ưu tiên media. Website, DRM, WebView và chính sách hệ thống vẫn có thể hạn chế một số nội dung phát nền.

## Engine chặn quảng cáo và giấy phép

NQV dùng io.github.mlm-games:adblock:0.1.3, wrapper Kotlin/JNI của Brave **adblock-rust 0.13.x**, giấy phép **MPL-2.0**. Các filter lists được tải động từ publisher: EasyList, EasyPrivacy, uBlock Origin filters/privacy, AdGuard Base/Tracking/Mobile. WorkManager xếp lịch cập nhật khi có mạng; các bản đã tải được cache để dùng ngoại tuyến.

NQV không sao chép mã nguồn GPL-3.0 từ Prosto hoặc VIn-Android. Asset tùy chọn adblock/resources.json của wrapper (có nội dung GPL-3.0) được loại khỏi APK và không được nạp; engine khởi tạo với resources rỗng. Helper YouTube trong ứng dụng là mã riêng của NQV.

Xem THIRD_PARTY_NOTICES.md và LICENSES/MPL-2.0.txt để biết nguồn, giấy phép và đường dẫn mã nguồn thư viện.

**Giới hạn:** không thể bảo đảm chặn 100% quảng cáo; quảng cáo first-party, video cùng host phân phối nội dung, quảng cáo do website dựng động hoặc rule ngoại lệ có thể vẫn xuất hiện. Bộ đếm là số request engine đã chặn, không phải số quảng cáo nhìn thấy. Bài test YouTube synthetic trên emulator chỉ kiểm tra helper với DOM quảng cáo giả lập, không chứng minh Google đã phân phát quảng cáo thật.

## Build

Yêu cầu JDK 21, Android SDK Platform 37, Build Tools 36.0.0, AGP 9.3.1 và Gradle 9.5.0.

    gradle --no-daemon clean testDebugUnitTest lintDebug assembleDebug

APK Debug đầu ra: app/build/outputs/apk/debug/app-debug.apk.

## GitHub Actions

- **NQV Browser Android CI**: unit test, Android Lint, assembleDebug, kiểm tra APK và upload artifact.
- **NQV Browser 1.3.0 Emulator UI Verification**: build, khởi chạy Android emulator có KVM, thao tác UI qua ADB, chụp ảnh thật bằng adb screencap, upload ảnh và APK.
- Một run CI thành công riêng lẻ không chứng minh các tương tác trên emulator đã chạy. Chỉ đánh dấu nghiệm thu emulator khi job kết thúc **SUCCESS** và ảnh artifact được mở/kiểm tra.

## Kiểm tra thiết bị thật

Sau khi nghiệm thu emulator, tiếp tục thử trên Vivo X200 Pro/OriginOS để kiểm tra chính sách pin nền, quyền thông báo, tải tệp và đăng nhập website. Emulator không thay thế kiểm tra trên thiết bị thật.

**© Nông Quang Vinh**
