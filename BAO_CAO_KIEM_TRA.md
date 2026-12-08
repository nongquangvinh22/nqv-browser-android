# Báo cáo kiểm tra NQV Browser 1.2.0

Ngày cập nhật: 08/12/2026

## Thay đổi trong source

- Giao diện chuyển sang nền sáng trung tính, thanh địa chỉ trắng, nút màu xanh dương và status/navigation bar sáng.
- Nhãn trên thanh đầu hiển thị **Thường** hoặc **Ẩn danh**; chạm nhãn để chuyển profile.
- Menu thường có **Mở cửa sổ ẩn danh**; menu ẩn danh có **Tab ẩn danh mới**, **Chuyển sang tab thường** và **Đóng phiên ẩn danh**.
- Activity thường và ẩn danh giữ profile WebView ở hai tiến trình riêng; chuyển profile dùng REORDER_TO_FRONT để giữ phiên đang tồn tại.
- Phiên ẩn danh không ghi lịch sử và không gọi CookieManager.flush; khi đóng phiên, app xóa WebStorage, cookie và cache.
- NQVBApplication xóa data directory riêng tư khi tiến trình :private khởi động mới để dọn dữ liệu còn sót nếu tiến trình cũ bị hệ thống kết thúc.

## Kiểm thử CI

- **GitHub Actions run #42:** https://github.com/nongquangvinh22/nqv-browser-android/actions/runs/48048783554
- **Commit:** 556c60d2db8f5c9d9d1b01617d3569f389430df4
- **Kết luận:** **SUCCESS**
- **Các bước:** testDebugUnitTest, lintDebug, assembleDebug, kiểm tra APK và upload artifact đều thành công.

## APK 1.2.0

- Artifact: NQV-Browser-debug-APK
- File: app-debug.apk
- Kích thước: **2,520,537 byte** (xấp xỉ 2.40 MiB)
- SHA-256: `2cbe3a83ed5b7bc47de1853a90f0fece25b0b2f47dc3f50dce64072781963944`
- Package: `vn.nongquangvinh.nqvbrowser`
- Version: 1.2.0 (versionCode 3)
- Min SDK: 29 (Android 10)

APK được lấy từ artifact run #42, giải nén không lỗi và được nhận dạng là Android APK có APK Signing Block. Đây là Debug build ký bằng debug key của GitHub runner.

## Lưu ý kiểm thử thiết bị

Chưa xác minh thao tác trực tiếp trên Vivo X200 Pro. Cần kiểm tra chuyển đổi qua lại giữa profile, đăng nhập trong ẩn danh, đóng phiên rồi mở lại, và xác nhận cookie/lịch sử không đi sang profile thường.

Dấu trang vẫn được lưu dùng chung khi người dùng chủ động chọn lưu; đây là hành vi đã được thiết kế ở 1.1.0 và không được xem là lịch sử duyệt.

## Bản quyền

Mã nguồn duy trì **© Nông Quang Vinh** ở màn hình chính, trang bắt đầu và Menu → Giới thiệu.
