# NQV Browser

**Trình duyệt Android gọn nhẹ, giao diện tiếng Việt và chặn quảng cáo theo danh sách lọc.**

- **Package:** `vn.nongquangvinh.nqvbrowser`
- **Phiên bản mã nguồn:** `1.0.0`
- **Android tối thiểu:** Android 10 (API 29)
- **Giao diện:** tiếng Việt, phong cách kính lỏng với bề mặt trong mờ và tương phản cao
- **Tác giả:** © Nông Quang Vinh
- **Bản quyền trong ứng dụng:** dòng “© Nông Quang Vinh” hiển thị thường trực ở chân màn hình chính và trong mục Menu → Giới thiệu.

## Tính năng

- Duyệt website bằng Android WebView, thanh địa chỉ kiêm tìm kiếm, quay lại/tiến tới/tải lại và trang bắt đầu.
- Mở nhiều tab, chuyển tab và đóng tab.
- Lịch sử duyệt web tối đa 300 mục và dấu trang tối đa 500 mục, lưu trên thiết bị.
- Tải tệp bằng Android Download Manager vào thư mục `Download`.
- Chế độ riêng tư chạy trong tiến trình Android riêng với thư mục dữ liệu WebView tách biệt; không ghi lịch sử hoặc dấu trang. Tiến trình và hồ sơ riêng tư được dọn khi đóng phiên.
- Chọn Google, Bing, DuckDuckGo hoặc Cốc Cốc làm công cụ tìm kiếm mặc định.
- Bật/tắt chặn quảng cáo; đếm số yêu cầu tài nguyên bị chặn trên trang đang mở.
- Bộ lọc tích hợp và cập nhật EasyList + EasyPrivacy tối đa mỗi 24 giờ khi có mạng. Người dùng cũng có thể cập nhật thủ công.
- Chặn cửa sổ bật lên theo cấu hình WebView, yêu cầu thao tác người dùng trước khi phát media và từ chối nội dung hỗn hợp HTTP trong trang HTTPS.

## Cấu trúc dự án

```text
.
├── .github/workflows/android-ci.yml
├── app/
│   ├── src/main/
│   │   ├── java/vn/nongquangvinh/nqvbrowser/
│   │   │   ├── AdBlockEngine.kt
│   │   │   ├── BrowserModels.kt
│   │   │   ├── FilterUpdater.kt
│   │   │   ├── MainActivity.kt
│   │   │   ├── NQVBApplication.kt
│   │   │   └── PrivateActivity.kt
│   │   └── res/
│   └── src/test/java/.../AdBlockEngineTest.kt
├── HUONG_DAN_SU_DUNG.md
└── TIEU_CHI_NGHIEM_THU.md
```

## Build trên máy tính

Yêu cầu JDK 17, Android SDK Platform 35, Android Build Tools 35.0.0 và Gradle 8.9.

```bash
gradle --no-daemon clean testDebugUnitTest lintDebug assembleDebug
```

APK Debug cài đặt được nằm tại:

```text
app/build/outputs/apk/debug/app-debug.apk
```

APK Debug dùng đúng application ID `vn.nongquangvinh.nqvbrowser` và được Android ký bằng debug key tự sinh. Bản Debug có thể cài trực tiếp để thử nghiệm.

## GitHub Actions

Workflow `.github/workflows/android-ci.yml` chạy unit test, Android Lint và build APK mỗi khi push/PR vào `main` hoặc `master`, hoặc khi chạy thủ công. Khi job thành công, tải artifact **NQV-Browser-debug-APK** trong mục Actions → workflow run → Artifacts.

## Thông tin bản quyền trong ứng dụng

Dòng chữ **© Nông Quang Vinh** được hiển thị rõ ràng ở chân giao diện chính (luôn hiện khi sử dụng trình duyệt) và trong hộp thoại **Menu → Giới thiệu**. Trang bắt đầu cũng có dòng bản quyền ở cuối nội dung.

## Cách chặn quảng cáo hoạt động

`AdBlockEngine` triển khai tập con có hiệu năng tốt của cú pháp bộ lọc mạng phổ biến: domain anchor `||`, wildcard `*`, separator `^`, ngoại lệ `@@`, loại tài nguyên, tùy chọn `third-party` và `domain=`. Các quy tắc được lập chỉ mục theo hostname/keyword để tránh quét toàn bộ danh sách trên mỗi yêu cầu. Bộ đếm thể hiện số request phụ bị chặn trong lần tải trang hiện tại, không phải số quảng cáo hiển thị được xác nhận bằng mắt.

Bên cạnh đó, trình duyệt áp dụng một số CSS selector phổ biến để ẩn vùng quảng cáo thông dụng. Danh sách lọc bên ngoài do nhà cung cấp duy trì, không được nhúng nguyên văn vào mã nguồn ứng dụng.

## Giới hạn cần biết

- Đây là bản nền tảng 1.0.0 dùng Android WebView, không phải Chromium fork. Một số website có thể hoạt động khác Chrome đầy đủ.
- Không thể cam kết loại bỏ 100% quảng cáo. Quảng cáo phát cùng luồng video, quảng cáo first-party, quảng cáo được dựng động bằng script hoặc nội dung do website tự chèn có thể không bị nhận diện.
- EasyList/EasyPrivacy chứa nhiều dạng cú pháp nâng cao. Engine hiện xử lý nhóm network rule phổ biến đã nêu ở trên; cosmetic filter, scriptlet, redirect/resource replacement và một số tùy chọn nâng cao chưa được hỗ trợ đầy đủ.
- Khi trang bật/tắt ad blocker, cần tải lại trang để áp dụng nhất quán. Quy tắc chặn tài nguyên không thể gỡ nội dung đã được tải trước đó.
- Bộ đếm là số yêu cầu mạng bị chặn, có thể cao hơn số quảng cáo nhìn thấy vì một quảng cáo có thể tạo nhiều request.
- Không có đồng bộ đám mây; lịch sử và dấu trang nằm trong dữ liệu ứng dụng trên thiết bị.

## Quyền riêng tư và bảo mật

Ứng dụng chỉ khai báo quyền Internet, trạng thái mạng và thông báo tải xuống. Không tích hợp SDK quảng cáo, phân tích hành vi hoặc JavaScript bridge vào trang web. WebView tắt cửa sổ tự mở, chặn mixed content và bật Safe Browsing khi Android hỗ trợ. Danh sách lọc chỉ tải từ `easylist.to` qua HTTPS.

Chế độ riêng tư dùng tiến trình và profile WebView riêng. Tải tệp do người dùng khởi chạy vẫn được lưu vào thư mục Download của thiết bị; vì vậy tệp đã tải không tự biến mất khi đóng tab riêng tư.

## Giấy phép và nguồn bộ lọc

Mã ứng dụng thuộc dự án NQV Browser. EasyList và EasyPrivacy được tải từ nhà cung cấp tương ứng khi người dùng cập nhật; cần tuân thủ giấy phép/điều khoản của từng danh sách lọc và website nguồn. Dự án không tuyên bố sở hữu các danh sách này.

## Trạng thái xác minh GitHub Actions

- **Workflow:** NQV Browser Android CI
- **Run đã xác minh:** [#2 — thành công](https://github.com/nongquangvinh22/nqv-browser-android/actions/runs/47830659764)
- **Commit:** `c21c24a547492ed38af056c0a4f81e4fe0e7f762`
- **Kết quả:** `testDebugUnitTest`, `lintDebug`, `assembleDebug`, kiểm tra APK và upload artifact đều thành công.
- **Artifact:** `NQV-Browser-debug-APK`
- **APK:** 2,479,735 byte (xấp xỉ 2.36 MiB)
- **SHA-256 APK:** `01279da1b61244c84985218f70a09d5414aa9f1d793961cdd0fe2c1af75283f5`

Bản trên là APK Debug do GitHub Actions tạo và ký bằng debug key của runner. Artifact được lưu theo thời hạn của GitHub Actions; tải trong run liên kết ở trên.

**Kiểm thử thiết bị:** CI xác nhận compile, unit test, lint và đóng gói. Chưa có kết quả kiểm thử thao tác thực tế trên Vivo X200 Pro; hiệu năng cuộn/tải trang và hành vi riêng tư cần được nghiệm thu thêm trên thiết bị Android thật.

Phân loại third-party hiện dùng quy tắc miền đăng ký cấp hai cùng danh sách ngắn các hậu tố công khai nhiều nhãn thường gặp; chưa tích hợp toàn bộ Public Suffix List. Một số tên miền theo quốc gia có cấu trúc đặc biệt có thể cần bổ sung hậu tố để phân loại chính xác hơn.
