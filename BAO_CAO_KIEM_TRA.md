# Báo cáo kiểm tra NQV Browser 1.0.0

Ngày xác minh: 07/12/2026

## Kết quả GitHub Actions

- Repository: https://github.com/nongquangvinh22/nqv-browser-android
- Workflow: NQV Browser Android CI
- Run #2: https://github.com/nongquangvinh22/nqv-browser-android/actions/runs/47831296657
- Commit được build: 07d9ac9af1b9b896b28d859545274e9efdd0bd6b
- Kết luận cuối: **success**

Các bước đã hoàn thành thành công:
1. Checkout source.
2. Thiết lập JDK 17.
3. Thiết lập Android SDK và Android Platform 35 / Build Tools 35.0.0.
4. Thiết lập Gradle 8.9.
5. Chạy clean testDebugUnitTest lintDebug assembleDebug.
6. Kiểm tra file APK đầu ra khác rỗng.
7. Upload artifact APK.
8. Upload báo cáo kiểm thử.

## APK được tạo

- Artifact: NQV-Browser-debug-APK
- Tên file bên trong: app-debug.apk
- Kích thước: **2,479,735 byte** (xấp xỉ 2.36 MiB)
- SHA-256: d4f9159d47e668b5e149234abbdb9956419d22936b2e5bb0ee8faec27e8dcdd2
- Package cấu hình trong Gradle: vn.nongquangvinh.nqvbrowser
- Android tối thiểu: API 29 (Android 10)

Đây là APK Debug do GitHub Actions tạo và ký bằng debug key của runner. Đây không phải bản release ký bằng khóa phát hành riêng.

## Bản quyền trong giao diện

Đã kiểm tra mã nguồn MainActivity.kt có:
- Dòng © Nông Quang Vinh ở chân giao diện chính.
- Dòng © Nông Quang Vinh · NQV Browser ở cuối trang bắt đầu.
- Mục Menu → Giới thiệu mở hộp thoại “Giới thiệu NQV Browser” và có dòng © Nông Quang Vinh.

## Kiểm thử logic và phạm vi

Engine lọc có 6 unit tests cho host rule, subdomain cùng website, third-party, ngoại lệ, loại tài nguyên/domain và main-frame. GitHub Actions đã báo testDebugUnitTest success. lintDebug và assembleDebug cũng success.

## Các giới hạn còn phải nghiệm thu trên thiết bị thật

- Chưa thực hiện kiểm thử thao tác trực tiếp trên Vivo X200 Pro.
- Chưa đo FPS cuộn trang, thời gian tải trang, mức RAM hoặc pin trên thiết bị thật.
- Không cam kết chặn toàn bộ quảng cáo; quảng cáo first-party, quảng cáo ghép vào luồng video hoặc nội dung website dựng động có thể còn xuất hiện.
- Bộ cú pháp EasyList được hỗ trợ là tập con cho network rules thông dụng; các cosmetic filter/scriptlet và một số tùy chọn nâng cao không được hỗ trợ đầy đủ.
- Tính năng riêng tư dùng tiến trình/profile WebView riêng, nhưng cần thực nghiệm đóng-mở phiên và xác minh cookie/storage trên thiết bị mục tiêu trước khi xem là nghiệm thu bảo mật đầy đủ.

## Kết luận

**Build GitHub Actions #2 thành công và APK Debug đã được tạo, kiểm tra, lưu thành artifact.** Phần CI đã đạt. Kiểm thử trải nghiệm và hiệu năng trên Vivo X200 Pro vẫn là bước nghiệm thu riêng, chưa được xác nhận trong báo cáo này.
