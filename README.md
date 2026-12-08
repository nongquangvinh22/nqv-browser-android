# NQV Browser 1.1.0

**Trình duyệt Android tiếng Việt, gọn nhẹ, chặn quảng cáo và tracker, giao diện kính lỏng.**

- **Package:** `vn.nongquangvinh.nqvbrowser`
- **Phiên bản:** 1.1.0 (versionCode 2)
- **Android tối thiểu:** Android 10 (API 29)
- **Build:** Android WebView · Kotlin · Gradle 8.9 · Android Gradle Plugin 8.7.3
- **Tác giả/bản quyền:** **© Nông Quang Vinh**

## Điểm mới trong 1.1.0

1. **Quản lý tab dạng lưới:** hai cột thẻ, nhận diện tab đang mở/riêng tư, tìm theo tiêu đề hoặc URL, chuyển tab và đóng tab riêng lẻ.
2. **Lịch sử dễ đọc:** tiêu đề có tối đa hai dòng, URL dài rút gọn ở giữa, có thời điểm truy cập và danh sách cuộn.
3. **Phát media nền:** phát hiện audio/video HTML đang chạy và khởi chạy foreground service loại `mediaPlayback`; Activity không gọi `WebView.onPause()` để tránh tự dừng xử lý media. Có thông báo nền khi phát hiện nội dung đang chạy.
4. **Nhật ký chặn:** chạm vào ô “Chặn N” để xem host, URL, loại tài nguyên và thời điểm từng request bị chặn (giữ tối đa 500 bản ghi gần nhất của tab).
5. **Dấu trang trong riêng tư:** có thể thêm/bỏ dấu trang ngay cả ở tab riêng tư. Dấu trang được lưu bền vững trong SQLite dùng chung giữa hai tiến trình. Đây là hành động lưu có chủ ý; lịch sử của phiên riêng tư vẫn không được ghi.
6. **Cookie bền vững:** bật chấp nhận cookie và cookie bên thứ ba cho WebView; flush cookie sau khi trang hoàn tất và khi Activity tạm dừng để giữ đăng nhập trên profile thường.
7. **Tải xuống:** WebView DownloadListener chuyển liên kết HTTP/HTTPS sang Android DownloadManager; gửi kèm User-Agent, cookie và Referer, lưu trong thư mục Download với tên duy nhất.
8. **Logo NQV:** biểu tượng ứng dụng dạng monogram NQV mới.
9. **Toàn màn hình trang web:** trang website tự ẩn thanh trình duyệt; nút nổi “Hiện thanh công cụ” để quay lại điều khiển, nút ⛶ trên thanh công cụ để vào lại toàn màn hình.

## Tính năng nền tảng

- Thanh địa chỉ kiêm tìm kiếm; chọn Google, Bing, DuckDuckGo hoặc Cốc Cốc.
- Nhiều tab WebView; quay lại/tiến tới/tải lại và trang bắt đầu.
- Lịch sử duyệt web tối đa 300 mục; dấu trang tối đa 500 mục.
- Tải tệp qua Android Download Manager.
- Chế độ riêng tư chạy trong tiến trình/profile WebView riêng; cookie, cache và WebStorage riêng được dọn khi kết thúc phiên.
- Bật/tắt chặn quảng cáo và tracker theo danh sách bộ lọc; bộ đếm theo số request bị chặn.
- EasyList + EasyPrivacy được tải qua HTTPS và làm mới tối đa 24 giờ/lần khi có mạng.
- Giao diện tiếng Việt, bề mặt kính lỏng có độ tương phản đủ đọc; biểu tượng NQV.
- **© Nông Quang Vinh** hiện ở chân giao diện chính, chân trang bắt đầu và mục Menu → Giới thiệu.

## Phát nhạc/video nền hoạt động thế nào?

NQV Browser kiểm tra các phần tử HTML `audio`/`video` đang phát. Khi phát hiện, app khởi động foreground service Android khai báo loại `mediaPlayback`, hiển thị thông báo “Đang phát trong nền” và giữ tiến trình ở mức ưu tiên media. App không chủ động gọi `WebView.onPause()` khi Activity tạm dừng.

**Giới hạn:** đây không phải công cụ ép mọi website phát nền. Một số website tự dừng media khi trang bị ẩn, nội dung DRM/iframe bên ngoài hoặc cơ chế tiết kiệm pin của hệ thống có thể vẫn tạm dừng phát. Cần thử từng website trên thiết bị thực. Foreground service giúp duy trì tiến trình nhưng không thể ghi đè chính sách của website hoặc Android.

## Cookie và chế độ riêng tư

- Profile thường dùng kho cookie WebView bền vững; cookie được flush xuống storage khi trang tải xong và khi app tạm dừng.
- Cho phép third-party cookies để tăng tương thích đăng nhập, nhưng một website vẫn có thể áp dụng chính sách cookie riêng hoặc yêu cầu xác minh thêm.
- Tab riêng tư có WebView data directory ở tiến trình `:private`; khi đóng phiên, app xóa cookie/storage/cache của profile đó.
- Dấu trang lưu từ tab riêng tư vẫn được giữ vì người dùng đã chủ động chọn **Lưu dấu trang**. Lịch sử riêng tư không ghi vào lịch sử thường.

## Tải xuống

Các liên kết tải HTTP/HTTPS được chuyển sang DownloadManager và lưu ở thư mục **Download** với tiền tố `NQV-`. DownloadManager hiển thị thông báo tiến trình/kết quả. Một số liên kết dạng `blob:`, nội dung yêu cầu xác thực tùy chỉnh hoặc website chỉ tải qua script riêng có thể không được DownloadManager xử lý trực tiếp.

## Cấu trúc dự án

```text
.
├── .github/workflows/android-ci.yml
├── app/src/main/java/vn/nongquangvinh/nqvbrowser/
│   ├── AdBlockEngine.kt
│   ├── BookmarkStore.kt
│   ├── BrowserModels.kt
│   ├── FilterUpdater.kt
│   ├── MainActivity.kt
│   ├── MediaPlaybackService.kt
│   ├── NQVBApplication.kt
│   └── PrivateActivity.kt
├── HUONG_DAN_SU_DUNG.md
├── TIEU_CHI_NGHIEM_THU.md
└── BAO_CAO_KIEM_TRA.md
```

## Build trên máy tính

Yêu cầu JDK 17, Android SDK Platform 35, Build Tools 35.0.0 và Gradle 8.9.

```bash
gradle --no-daemon clean testDebugUnitTest lintDebug assembleDebug
```

APK Debug đầu ra:

```text
app/build/outputs/apk/debug/app-debug.apk
```

## GitHub Actions

Workflow **NQV Browser Android CI** chạy unit test, Android Lint, assemble APK, kiểm tra file APK khác rỗng và upload:
- `NQV-Browser-debug-APK` — APK cài đặt được, lưu 30 ngày.
- `NQV-Browser-build-reports` — báo cáo unit test/Lint, lưu 14 ngày.

Mở tab Actions → chọn run xanh → Artifacts để tải.

## Kết quả build 1.1.0

- **GitHub Actions run #29:** [SUCCESS](https://github.com/nongquangvinh22/nqv-browser-android/actions/runs/48045735762)
- **Commit đã build:** `efa2e780446f146d9855c5e4cc2212f7235b8b56`
- **Kích thước APK:** 2,517,253 byte (xấp xỉ 2.40 MiB)
- **SHA-256 APK:** `d6295888180e583cba0eb4975e4d86ffb5036ada4835e2f882f6d01a3dfe4cac`
- **Package:** `vn.nongquangvinh.nqvbrowser`

Đây là APK Debug ký bằng debug key của runner. Không phải APK Release ký bằng khóa phát hành cá nhân.

## Phạm vi xác minh và giới hạn

CI xác nhận unit test, lint, compile và đóng gói APK. Chưa chạy kiểm thử thao tác thực tế 1.1.0 trên Vivo X200 Pro; cần xác nhận thêm phát nhạc/video nền trên YouTube và một trang audio, đăng nhập Gmail/YouTube rồi đóng/mở app, tải file có yêu cầu cookie, tab grid, nhật ký chặn và toàn màn hình.

Engine chặn quảng cáo hỗ trợ tập con các network rule thông dụng (host/wildcard/separator, exception, loại tài nguyên, domain và third-party). Không cam kết chặn 100% quảng cáo; quảng cáo first-party, quảng cáo ghép vào luồng video, cosmetic filters/scriptlets nâng cao hoặc nội dung website dựng động có thể vẫn xuất hiện. Bộ đếm là số request bị chặn, không phải số quảng cáo nhìn thấy.

Third-party site matching dùng bộ suffix phổ biến gọn nhẹ, chưa tích hợp toàn bộ Public Suffix List.

## Bản quyền

**© Nông Quang Vinh** — hiển thị ở màn hình chính, trang bắt đầu và Menu → Giới thiệu.
