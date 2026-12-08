# Báo cáo kiểm tra NQV Browser 1.1.0

Ngày xác minh: 08/12/2026

## GitHub Actions

- Repository: https://github.com/nongquangvinh22/nqv-browser-android
- Workflow: NQV Browser Android CI
- Run #29: https://github.com/nongquangvinh22/nqv-browser-android/actions/runs/48045735762
- Commit đã build: efa2e780446f146d9855c5e4cc2212f7235b8b56
- Kết luận run: **SUCCESS**

Các bước CI đều thành công:
1. Checkout.
2. JDK 17.
3. Android SDK + Platform 35 + Build Tools 35.0.0.
4. Gradle 8.9.
5. clean testDebugUnitTest lintDebug assembleDebug.
6. Kiểm tra APK không rỗng.
7. Upload artifact APK.
8. Upload báo cáo unit test/Lint.

## APK

- Artifact: NQV-Browser-debug-APK
- File: app-debug.apk
- Kích thước: **2,517,253 byte** (xấp xỉ 2.40 MiB)
- SHA-256: `d6295888180e583cba0eb4975e4d86ffb5036ada4835e2f882f6d01a3dfe4cac`
- Package: `vn.nongquangvinh.nqvbrowser`
- Version: 1.1.0 (versionCode 2)
- Min SDK: 29 (Android 10)

APK được lấy từ artifact run #24, giải nén kiểm tra không lỗi và được nhận dạng là Android package có APK Signing Block. Đây là Debug build ký bằng debug key của GitHub runner, không phải Release ký bằng khóa phát hành cá nhân.

## Tính năng mới đã có trong source build

- Tab grid/search/close/switch.
- History row có maxLines/ellipsize và timestamp.
- HTML audio/video monitor + mediaPlayback foreground service.
- Block request journal theo tab, tối đa 500 record.
- Bookmark SQLite dùng chung giữa process thường/riêng tư.
- WebView cookie + third-party cookie và flush.
- DownloadManager gửi cookie/Referer/User-Agent.
- Tự ẩn toolbar khi mở website, overlay hiện lại.
- NQV icon vector mới.
- Giữ `© Nông Quang Vinh` ở màn hình chính, trang bắt đầu và About.

## Chưa xác minh trên thiết bị thật

Chưa có kiểm thử 1.1.0 trực tiếp trên Vivo X200 Pro. Cần xác nhận: YouTube phát khi chuyển app/tắt màn hình; website giữ đăng nhập sau khi đóng/mở; download link yêu cầu cookie; thao tác grid/history; nhật ký block; private bookmarks và fullscreen.

Foreground service loại mediaPlayback giúp giữ tiến trình nhưng không thể ép website tiếp tục phát nếu website chủ động dừng khi trang bị ẩn hoặc nội dung DRM/iframe có chính sách riêng. Các hạn chế này được ghi rõ trong README và hướng dẫn.

## Bản quyền

Mã nguồn duy trì **© Nông Quang Vinh** ở chân giao diện chính, trang bắt đầu và Menu → Giới thiệu.
