# NQV Browser 1.2.0

**Trình duyệt Android tiếng Việt, gọn nhẹ, chặn quảng cáo và tracker, giao diện sáng theo phong cách trình duyệt di động.**

- **Package:** `vn.nongquangvinh.nqvbrowser`
- **Phiên bản:** 1.2.0 (versionCode 3)
- **Android tối thiểu:** Android 10 (API 29)
- **Build:** Android WebView · Kotlin · Gradle 8.9 · Android Gradle Plugin 8.7.3
- **Tác giả/bản quyền:** **© Nông Quang Vinh**

## Điểm mới trong 1.2.0

- **Giao diện trình duyệt tự nhiên:** nền sáng trung tính, thanh địa chỉ trắng, nút điều hướng và màu nhấn xanh dương; bỏ nền gradient/kính lỏng đậm.
- **Chế độ ẩn danh:** mở từ menu; nhãn “Ẩn danh” màu tối dễ nhận biết; chạm nhãn hoặc chọn menu để chuyển qua lại giữa tab thường và tab ẩn danh.
- **Cô lập phiên ẩn danh:** tiến trình `:private` và WebView data directory riêng; không ghi lịch sử; cookie không được flush từ phiên riêng tư; khi đóng phiên, cookie, cache và WebStorage được xóa. Profile cũ cũng được xóa khi tiến trình ẩn danh khởi động lại.
- **Giữ phiên khi chuyển chế độ:** chuyển sang tab thường chỉ đưa cửa sổ thường lên trước, không tự đóng phiên ẩn danh; có lệnh **Đóng phiên ẩn danh** để đóng toàn bộ tab và xóa dữ liệu phiên.

## Tính năng

- Thanh địa chỉ kiêm tìm kiếm; chọn Google, Bing, DuckDuckGo hoặc Cốc Cốc.
- Nhiều tab WebView; quản lý tab dạng lưới, tìm, chuyển và đóng tab.
- Lịch sử duyệt web tối đa 300 mục; dấu trang tối đa 500 mục.
- Tải tệp HTTP/HTTPS qua Android DownloadManager.
- Chế độ ẩn danh chạy trong tiến trình/profile WebView riêng; lịch sử không ghi, cookie không dùng chung với profile thường và dữ liệu phiên được dọn khi đóng.
- Chặn quảng cáo và tracker theo danh sách lọc; chạm bộ đếm để xem nhật ký request.
- EasyList + EasyPrivacy được tải qua HTTPS và làm mới tối đa 24 giờ/lần khi có mạng.
- Phát hiện audio/video HTML và foreground service loại mediaPlayback để hỗ trợ phát nền.
- Toàn màn hình website: thanh công cụ tự ẩn, có nút nổi để hiện lại.
- Giao diện tiếng Việt sáng, nền trung tính, thanh địa chỉ và nút theo phong cách trình duyệt di động; biểu tượng NQV.
- **© Nông Quang Vinh** hiện ở chân giao diện chính, chân trang bắt đầu và mục Menu → Giới thiệu.

## Chuyển đổi giữa thường và ẩn danh

Trên thanh trên cùng, nhãn **Thường** cho biết đang ở profile thông thường. Chạm nhãn để mở cửa sổ ẩn danh. Khi ở ẩn danh, nhãn chuyển sang màu tối và ghi **Ẩn danh**; chạm nhãn để quay lại profile thường.

Menu thường có **Mở cửa sổ ẩn danh**. Menu ẩn danh có **Tab ẩn danh mới**, **Chuyển sang tab thường** và **Đóng phiên ẩn danh**. Chuyển chế độ không tự đóng cửa sổ ẩn danh; hai Activity được đưa lên trước riêng biệt, WebView profile không được hợp nhất.

Tab ẩn danh chạy ở tiến trình `:private`, có data directory WebView riêng. Lịch sử không được ghi vào lịch sử thường. Cookie trong phiên được dùng để website đăng nhập hoạt động nhưng không được app flush từ phiên riêng tư; khi đóng phiên, app xóa cookie, cache và WebStorage. Nếu tiến trình riêng tư phải khởi động lại, dữ liệu profile cũ cũng được xóa trước khi tạo WebView mới.

**Lưu ý:** dấu trang được lưu khi người dùng chủ động chạm nút lưu vẫn dùng chung giữa hai profile. Đây là hành động lưu có chủ ý, không phải lịch sử duyệt.

## Phát nhạc/video nền

NQV Browser kiểm tra các phần tử HTML `audio`/`video` đang phát. Khi phát hiện, app khởi chạy foreground service loại `mediaPlayback`. Một số website tự dừng media khi trang bị ẩn, nội dung DRM/iframe hoặc cơ chế tiết kiệm pin có thể vẫn tạm dừng phát; foreground service không ghi đè được chính sách của website hoặc Android.

## Tải xuống

Liên kết HTTP/HTTPS được chuyển sang DownloadManager, kèm User-Agent, cookie và Referer khi có. File được lưu vào thư mục **Download** với tên duy nhất. Liên kết `blob:` hoặc tải dựng bằng script riêng có thể không được DownloadManager xử lý trực tiếp.

## Build trên máy tính

Yêu cầu JDK 17, Android SDK Platform 35, Build Tools 35.0.0 và Gradle 8.9.

```bash
gradle --no-daemon clean testDebugUnitTest lintDebug assembleDebug
```

APK Debug đầu ra: `app/build/outputs/apk/debug/app-debug.apk`.

## GitHub Actions

Workflow **NQV Browser Android CI** chạy unit test, Android Lint, assemble APK, kiểm tra file APK khác rỗng và upload:
- `NQV-Browser-debug-APK` — APK cài đặt được, lưu 30 ngày.
- `NQV-Browser-build-reports` — báo cáo unit test/Lint, lưu 14 ngày.

Mở tab Actions → chọn run xanh → Artifacts để tải. Thông tin run và checksum APK 1.2.0 sẽ được cập nhật sau khi CI hoàn tất.

## Kết quả GitHub Actions 1.2.0

- **Run #47:** [SUCCESS](https://github.com/nongquangvinh22/nqv-browser-android/actions/runs/48049558691)
- **Commit đã build:** `02e59511b3ed0f68fa5ce9a6cdaed4865896f831`
- **APK Debug:** 2,520,537 byte (xấp xỉ 2.40 MiB)
- **SHA-256:** `aa7f0516a3cfbff253d1c9cc4bd53ede8a0aeb518c5b0e30026cf65ebdba5693`
- **Package:** `vn.nongquangvinh.nqvbrowser`

Đây là APK Debug được GitHub Actions tạo và ký bằng debug key của runner, không phải bản Release ký bằng khóa phát hành cá nhân.

## Giới hạn

- NQV Browser dùng Android WebView, không phải Chromium fork.
- Không thể cam kết chặn 100% quảng cáo; quảng cáo first-party, trong luồng video, cosmetic filters/scriptlets nâng cao hoặc nội dung website dựng động có thể vẫn xuất hiện.
- Bộ đếm quảng cáo là số request bị chặn, không phải số quảng cáo nhìn thấy.
- Phát nền, đăng nhập và tải xuống vẫn chịu chính sách của website/Android.
- Chưa thay thế kiểm thử thực tế trên Vivo X200 Pro.

## Bản quyền

**© Nông Quang Vinh** — hiển thị ở màn hình chính, trang bắt đầu và Menu → Giới thiệu.
