# GitHub Actions và tải APK NQV Browser

Repository: [nongquangvinh22/nqv-browser-android](https://github.com/nongquangvinh22/nqv-browser-android)

## Workflow CI

Workflow **NQV Browser Android CI** tự chạy khi có push hoặc pull request vào `main`/`master`, ngoài ra có thể chạy thủ công trong tab **Actions → NQV Browser Android CI → Run workflow**.

Các bước bắt buộc:
1. Cài JDK 17 và Android SDK Platform 35.
2. Cài Gradle 8.9.
3. Chạy `clean testDebugUnitTest lintDebug assembleDebug`.
4. Kiểm tra APK đầu ra không rỗng và in SHA-256.
5. Tải artifact `NQV-Browser-debug-APK` lên workflow run, thời hạn lưu 30 ngày.
6. Tải báo cáo test và lint dưới artifact `NQV-Browser-build-reports`.

## Tải APK

Mở repository → **Actions** → chọn workflow run có trạng thái xanh → mục **Artifacts** → tải `NQV-Browser-debug-APK`. Giải nén ZIP artifact để lấy `app-debug.apk`.

APK Debug dùng package `vn.nongquangvinh.nqvbrowser`, tương thích Android 10 trở lên. Đây là bản debug ký bằng khóa debug do CI tạo; không dùng khóa phát hành cá nhân.

## Kiểm tra bản quyền

Trong APK, kiểm tra:
- Dòng **© Nông Quang Vinh** ở chân giao diện chính.
- Dòng **© Nông Quang Vinh · NQV Browser** ở cuối trang bắt đầu.
- Menu **Giới thiệu** có dòng **© Nông Quang Vinh**.
