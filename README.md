# NQV Browser 2.0.1

**Trình duyệt Android tiếng Việt, giao diện sáng tự nhiên, đa tab, riêng tư, phát nền và chặn quảng cáo bằng Brave adblock-rust.**

| Thông tin | Giá trị |
|---|---|
| Package | `vn.nongquangvinh.nqvbrowser` |
| Phiên bản | **2.0.1** · versionCode **9** |
| Android tối thiểu | Android 10 (API 29) |
| compileSdk / targetSdk | 37 / 35 |
| Build toolchain | JDK 21 · AGP 9.3.1 · Kotlin tích hợp AGP (KGP 2.4.10) · Gradle 9.5.0 · Build Tools 36.0.0 |
| Bản quyền | **© Nông Quang Vinh** |

## Nâng cấp 2.0.1

- **Phát nền:** khi người dùng bật tính năng, foreground service mediaPlayback được khởi chạy khi Activity còn ở foreground; service giữ tham chiếu mạnh tới WebView đang phát, quản lý audio focus, MediaSession, notification Play/Pause/Stop và wake lock chỉ trong lúc phát. Khi Activity bị đóng, WebView phát hiện tại không bị hủy; service giữ session đến khi người dùng dừng hoặc media kết thúc. Service có bộ dò media nền riêng. Điều này khắc phục lỗi vòng đời trong 2.0, nhưng không thể bảo đảm vượt qua mọi cơ chế chấm dứt tiến trình độc quyền của OEM. Vivo X200 Pro/OriginOS vẫn phải được kiểm tra thủ công.
- **Thanh công cụ trên:** năm nút điều hướng/tab/menu được chuyển lên hàng công cụ ở đầu ứng dụng, ngay dưới thanh địa chỉ. Thanh dưới và footer cố định bị bỏ; khi ẩn thanh trình duyệt, WebView mở rộng vào toàn bộ vùng nội dung.
- **Desktop site:** có công tắc trong Cài đặt và mục trong menu. User-Agent, wide viewport và yêu cầu layout desktop được đặt trước khi tải lại trang; YouTube có tham số tương thích desktop riêng. Bản thân website vẫn có thể từ chối hoặc không cung cấp desktop layout.
- **Cửa hàng tiện ích:** Android System WebView không triển khai hệ extension/CRX của Chrome desktop, vì vậy NQV Browser **không cài trực tiếp extension từ Chrome Web Store**. Thay vào đó, app có kho userscript nội bộ, lưu trạng thái cài đặt và thực thi JavaScript/CSS tích hợp trong từng WebView sau khi trang tải. Phiên bản 2.0.1 có các công cụ mẫu: Chế độ đọc gọn, Giao diện đọc ban đêm và Giảm chuyển động. Không thực thi tệp extension nhị phân hoặc mã tùy ý tải từ nguồn không xác thực.
- **Liquid Glass:** menu, Cài đặt, lưới tab, Lịch sử, Dấu trang, Tải xuống, nhật ký chặn, Giới thiệu và các hộp thoại dùng bề mặt mờ bán trong suốt, viền sáng, góc bo mềm và làm mờ nền trên Android hỗ trợ blur; nền dự phòng vẫn giữ độ tương phản đọc được.
- **Hiệu năng cuộn:** giảm tần suất thăm dò media trên luồng UI, bật hardware layer cho WebView, bỏ footer/toolbar dưới khỏi vùng nội dung, bổ sung FrameMetrics và thu thập gfxinfo trong acceptance. Chỉ số emulator là dữ liệu CI, không đại diện kết quả trên màn hình Vivo.
- Giữ nguyên Brave adblock-rust/JNI, toàn bộ bộ lọc và tài nguyên, cookie, ẩn danh, lịch sử, dấu trang, tải xuống, thumbnail tab, mini player, toàn màn hình, logo và **© Nông Quang Vinh**. Không cắt thư viện hoặc bộ lọc để giảm APK.

## Trải nghiệm trình duyệt

NQV Browser sử dụng giao diện sáng nền trắng-xanh tự nhiên, thanh địa chỉ trắng và khiên xanh **“Đã chặn N QC”**. Thanh công cụ gọn nằm ngay dưới thanh địa chỉ ở đầu ứng dụng, gồm **Quay lại / Tiến tới / Trang chủ / Tab / Menu**. Không còn thanh điều hướng cố định dưới màn hình; WebView chiếm phần không gian còn lại. Logo NQV là vector Android được thiết kế riêng cho ứng dụng.

Thanh trình duyệt tự ẩn ngay khi cuộn trang xuống và hiện lại khi cuộn lên hoặc chạm; nút Trang chủ mở tab mới, không ghi đè tab đang xem. Các nút dùng bề mặt kính mờ bán trong suốt, viền sáng và góc bo mềm. Lưới tab hỗ trợ xem tiêu đề, favicon, URL, tìm, mở, chuyển và đóng tab. Lịch sử có tiêu đề, URL rút gọn và thời gian truy cập.

## Tính năng

- **Đa tab:** WebView riêng theo từng tab, lưới tab hai cột và bộ đếm tab.
- **Lịch sử và dấu trang:** lịch sử thường được lưu cục bộ; bookmark dùng SQLite và có thể được lưu chủ động từ tab ẩn danh.
- **Ẩn danh:** Activity chạy ở process `:private` với WebView data directory riêng. Lịch sử private không ghi vào lịch sử thường; cookie/cache/WebStorage riêng được dọn khi đóng phiên. Bookmark là thao tác lưu chủ động và được chia sẻ giữa hai profile.
- **Cookie:** profile thường bật CookieManager và flush cookie để website có thể duy trì phiên. Việc đăng nhập Google/Gmail/YouTube vẫn phụ thuộc chính sách và xác minh của website.
- **Tải xuống:** HTTP/HTTPS qua Android DownloadManager, kèm User-Agent, cookie và Referer khi có.
- **Phát nền:** công tắc trong Cài đặt; foreground service loại `mediaPlayback`, MediaSession, notification Play/Pause/Stop, dò media nhanh hơn và giữ WebView sống khi Activity chuyển nền. Thiết bị thật vẫn cần xác minh chính sách pin/OriginOS.
- **Nhật ký chặn:** chạm khiên để xem host, URL, loại request, thời gian và quy tắc ghi nhận.
- **Giới thiệu:** hiển thị phiên bản **2.0.1** và **© Nông Quang Vinh**.

## Nền tảng kế thừa 2.0

- **YouTube desktop:** áp dụng User-Agent máy tính trước khi tải trang khi URL có `?app=desktop` hoặc bật chế độ desktop; áp dụng layout viewport desktop kiểu Chrome (~980 CSS px) và cho phép cuộn ngang khi cần; không ép CSS `100vw`, `max-width` hay `overflow:hidden` làm co/cắt header. Tài nguyên player/API/thumbnail và media segment được xử lý theo host và loại tài nguyên; endpoint quảng cáo/đo lường đã nhận diện vẫn đi qua adblock-rust.
- **Tab và Trang chủ:** Trang chủ mở tab mới, giữ nguyên trang cũ trong lưới tab để có thể quay lại.
- **Lịch sử:** ghi đồng bộ vào bộ nhớ cục bộ ở profile thường; phiên ẩn danh không ghi lịch sử và hiển thị thông báo giải thích.
- **Phát nền:** duy trì foreground service loại `mediaPlayback`, MediaSession và wake lock trong thời gian phát; kiểm tra notification và màn hình tắt bằng emulator, sau đó xác minh riêng trên OriginOS.
- **Toàn màn hình trình duyệt:** thanh địa chỉ và thanh công cụ ẩn khi vuốt xuống nội dung, hiện lại khi vuốt lên hoặc chạm trang.
- **Liquid Glass:** nút bo tròn, nền kính mờ bán trong suốt, viền sáng và bóng mềm; chữ và trạng thái vẫn có tương phản cao.
- Giữ nguyên mọi tính năng, engine, thư viện, bộ lọc, tài nguyên và **© Nông Quang Vinh**. Không cắt thư viện để giảm dung lượng APK.

## Engine chặn quảng cáo đầy đủ

NQV Browser tích hợp **Brave adblock-rust 0.13.x** qua wrapper Kotlin/JNI `io.github.mlm-games:adblock:0.1.3`. Đây là engine Rust native, không phải matcher Kotlin tự viết hoặc thư viện C++ AdblockAndroid cũ.

Các khả năng engine wrapper sử dụng:
- Kiểm tra request mạng theo URL nguồn và loại tài nguyên, hỗ trợ quy tắc chặn, ngoại lệ và important.
- Quyết định redirect/rewrite được chuyển thành response cho WebView; redirect tài nguyên `data:` được phục vụ trực tiếp.
- Cosmetic selectors và scriptlet được lấy theo URL trang và inject vào WebView.
- Tài nguyên scriptlet/redirect `adblock/resources.json` được đóng gói đầy đủ và nạp cùng engine; không loại bỏ chỉ để giảm APK.

### Danh sách bộ lọc

WorkManager thực hiện đồng bộ lần đầu khi có mạng nếu chưa có cache, sau đó cập nhật định kỳ mỗi 24 giờ. Các danh sách tải qua HTTPS, lưu trong thư mục riêng của ứng dụng và dùng lại khi ngoại tuyến.

| Nguồn | Danh sách |
|---|---|
| EasyList | EasyList |
| EasyPrivacy | EasyPrivacy |
| uBlock Origin | Filters và Privacy |
| AdGuard | Base, Tracking Protection, Mobile Ads |

Bộ quy tắc tích hợp tối thiểu vẫn hoạt động trước lần tải bộ lọc đầu tiên. Một lần tải lỗi không làm xóa cache tốt đã có. Mục Cài đặt hiển thị số danh sách và quy tắc đã nạp cùng thời điểm cập nhật.

### Hỗ trợ YouTube

NQV có helper riêng trong trang để nhận diện một số giao diện quảng cáo/overlay và thao tác với nút bỏ qua khi website cung cấp. Đây là lớp hỗ trợ bổ sung, không phải cam kết loại bỏ mọi quảng cáo video. Quảng cáo server-side, quảng cáo trong luồng, DRM hoặc thay đổi player của YouTube có thể vẫn xuất hiện. Watchdog DOM tổng hợp chỉ xác minh logic helper, không chứng minh Google đã phân phát quảng cáo thật trong phiên kiểm tra.

## Nguồn và giấy phép

| Thành phần | Giấy phép / thông tin |
|---|---|
| Wrapper Kotlin/JNI `mlm-games/adblock-rs-kt-wrapper` | MPL-2.0 · [mã nguồn](https://github.com/mlm-games/adblock-rs-kt-wrapper) · [LICENSE](LICENSES/MPL-2.0.txt) |
| Brave `adblock-rust` | Engine native upstream · [mã nguồn](https://github.com/brave/adblock-rust) |
| Asset `adblock/resources.json` đi kèm wrapper | GPL-3.0 · [LICENSE](LICENSES/GPL-3.0.txt) |
| EasyList / EasyPrivacy | [publisher](https://github.com/easylist/easylist) · tuân thủ thông báo/điều khoản upstream |
| uBlock Origin filter assets | [publisher](https://github.com/uBlockOrigin/uAssets) · tuân thủ LICENSE upstream |
| AdGuard filter lists | [publisher](https://github.com/AdguardTeam/AdguardFilters) · tuân thủ LICENSE/điều khoản upstream |
| NQV Browser | **© Nông Quang Vinh** |

Danh sách lọc được tải từ publisher, không đóng gói nội dung danh sách vào APK. Xem [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) để xem URL từng subscription, attribution và thông tin phân phối. Các danh sách lọc vẫn thuộc điều khoản của nhà phát hành tương ứng.

NQV Browser không cam kết chặn 100% quảng cáo. Bộ đếm biểu thị request engine đã chặn, không phải số quảng cáo người dùng nhìn thấy.

## Nâng cấp 1.3.3

- Lưới tab bổ sung ảnh xem trước được chụp trực tiếp từ WebView; giữ tiêu đề, favicon, URL và tìm kiếm.
- Thanh công cụ đổi trạng thái theo hướng ngón tay ở cuối cử chỉ; không dùng biến động `scrollY` do viewport resize để suy ra người dùng cuộn ngược, tránh ẩn/hiện toolbar liên tục.
- Menu bổ sung chia sẻ trang, tìm trong trang, yêu cầu phiên bản desktop và ghim lối tắt.
- Loại bỏ shortcut và lựa chọn công cụ tìm kiếm mang thương hiệu trình duyệt khác.
- Mini player HTML5 dùng custom fullscreen surface của WebView, thu nhỏ thành cửa sổ nổi kéo được, tối đa 35% bề ngang; video giữ 16:9, controls có Play/Pause, Mở lại và Đóng. Vuốt xuống thu nhỏ; vuốt lên hoặc chạm Mở lại khôi phục. YouTube helper yêu cầu fullscreen trên video đang phát để chuyển custom surface qua `WebChromeClient` vào cửa sổ nổi native. Nếu Chromium từ chối swipe vì thiếu transient user activation/Permissions Policy, giao diện hiện nút **Thu nhỏ video**; chạm nút sẽ gọi requestFullscreen trong trusted click. Chỉ callback native thật mới được tính thành công; DOM-only CSS resize không được xem là mini-player hoạt động.
- Khi YouTube/player không phát sự kiện fullscreen, mini player native không thể được bảo đảm cho mọi phiên. Trường hợp swipe bị từ chối sẽ có nút chạm để thử lại; không tuyên bố hỗ trợ mọi luồng DRM hoặc player tùy biến.
- Emulator có fixture video HTML5 cục bộ để xác minh callback `onShowCustomView` / `onHideCustomView`, cửa sổ nổi, kéo, nút điều khiển, vuốt xuống/ lên và đóng/mở lại. Fixture này xác minh luồng HTML5 chung; YouTube chỉ tương thích khi player phát sự kiện fullscreen mà WebView hỗ trợ.
- Cuộn mượt, mini player, thumbnail tab, menu, rà soát thương hiệu và full màn phải được xác nhận bằng emulator + Vivo; không đánh dấu đạt chỉ dựa vào build.

## Nâng cấp 1.3.3

- Menu được thiết kế lại thành bottom sheet phong cách Chrome: năm nút nhanh Quay lại, Tiến tới, Dấu trang, Tải xuống và Làm mới; từng hành động có icon; mục được chia thành nhóm bằng đường kẻ rõ ràng.
- Menu giữ đầy đủ thao tác: tab mới, tab ẩn danh, lịch sử, dấu trang, tải xuống, lưu/bỏ dấu trang, chia sẻ, tìm trong trang, yêu cầu trang desktop, ghim màn hình chính, Cài đặt, Giới thiệu, bật/tắt adblock và cập nhật danh sách chặn.
- Theme hệ thống chuyển sang Material Light. Chữ chính #202124, chữ phụ #5F6368, bề mặt trắng #FFFFFF và nền #F8F9FA; tránh hoàn toàn chữ xám nhạt trên nền tối.
- Cài đặt được bố trí thành các thẻ trắng, tăng cỡ chữ và khoảng cách; vẫn giữ công tắc phát nền, lựa chọn tìm kiếm, thông tin Brave adblock-rust, các danh sách lọc, số quy tắc, giấy phép và bản quyền.
- Logo mới do chủ dự án cung cấp (`app/src/main/res/drawable/nqv_logo.png`) được dùng trong thanh đầu trang, trang chủ, Giới thiệu, biểu tượng ghim trang và adaptive launcher icon. Không loại bỏ hoặc thay thế engine/thư viện hiện có.
- Giao diện menu được triển khai bằng Android Views của dự án; không sao chép mã nguồn Chromium hoặc mã GPL-3.0 vào phần UI. Tham chiếu UX là ảnh mẫu do chủ dự án cung cấp.
- Lịch sử, dấu trang, tải xuống, nhật ký chặn, lưới tab và Giới thiệu dùng màu chữ tương phản cao hơn. Màn hình Tải xuống có danh sách DownloadManager trong app, hiển thị tên tệp và trạng thái, vẫn giữ liên kết mở trình quản lý của Android.
- Giữ nguyên WebView, Brave adblock-rust/JNI, mini-player, phát nền, cookie, ẩn danh, tab thumbnail, fullscreen và các tính năng đã có ở 1.3.1. Không loại bỏ thư viện hay bộ lọc để giảm kích thước APK.

## Build từ mã nguồn

Yêu cầu:
- JDK 21
- Android SDK Platform 37 preview
- Android Build Tools 36.0.0
- Android Gradle Plugin 9.3.1
- Kotlin compiler tích hợp AGP 9.3.1 (KGP 2.4.10)
- Gradle 9.5.0

Build và kiểm thử:

```bash
gradle --no-daemon clean testDebugUnitTest lintDebug assembleDebug
```

APK Debug: `app/build/outputs/apk/debug/app-debug.apk`.

## GitHub Actions

- **NQV Browser Android CI:** unit tests, Android Lint, assembleDebug, kiểm tra APK/SHA-256 và upload artifact `NQV-Browser-debug-APK`.
- **NQV Browser 2.0.1 Emulator UI Verification:** build, boot emulator x86_64 có KVM, cài app, chạy Bash acceptance runner, kiểm tra đầy đủ ma trận chức năng, menu Chrome-style và độ tương phản, chụp ảnh bằng `adb screencap` và upload APK + evidence.
- Chỉ xem emulator là đạt nếu workflow kết thúc **SUCCESS** và artifact chứa đủ ảnh/evidence tương ứng; một APK build xanh không chứng minh các tương tác đã chạy.
- Xem `TIEU_CHI_NGHIEM_THU.md` để đối chiếu ID và file bằng chứng.

## Fixture nghiệm thu emulator

Workflow giao diện sử dụng fixture HTTPS cục bộ `https://nqv-fixture.test/`, được đóng gói riêng trong `app/src/debug/assets` và chỉ được WebView intercept khi APK có cờ `FLAG_DEBUGGABLE`. Bản Release không có asset hoặc route intercept này. Trạng thái cookie/cosmetic được xác minh qua `document.title` → `WebView.onReceivedTitle` → tiêu đề tab trong lưới tab; test không đọc marker từ HTML source. Tệp thử tải xuống vẫn được tải qua HTTPS công khai bằng Android DownloadManager.

## Kiểm thử trên thiết bị thật

Emulator không thay thế kiểm thử trên Vivo X200 Pro/OriginOS. Cần kiểm tra riêng chính sách pin và quyền thông báo khi khóa màn hình, đăng nhập tài khoản do người dùng sở hữu, tải tệp và hành vi cookie sau khi đóng/mở ứng dụng.

**© Nông Quang Vinh**


## Nâng cấp 1.3.3

- Nút Trang chủ mở một tab mới và giữ nguyên tab hiện tại, URL, trạng thái cuộn và lịch sử điều hướng.
- Lịch sử thường được ghi bền vững, có log chẩn đoán và hiển thị tiêu đề/URL/thời gian; tab ẩn danh hiện hộp thoại giải thích rõ lịch sử không được lưu.
- YouTube giữ các tài nguyên lõi của player/API/thumbnail, đồng thời tiếp tục áp dụng bộ lọc cho host quảng cáo và endpoint theo dõi đã nhận diện. Không tuyên bố chặn mọi quảng cáo YouTube.
- Phát nền được dò thường xuyên hơn, có khoảng ân hạn trước khi kết luận media đã dừng, khôi phục WebView khi Activity trở lại và duy trì foreground media service/MediaSession.
- Thanh trình duyệt ẩn sau thao tác cuộn xuống ngay cả ở phần đầu trang; chạm hoặc cuộn lên để hiện lại.
- Thanh địa chỉ, thanh điều hướng, nút thao tác và thẻ menu sử dụng kính mờ bán trong suốt, viền sáng, bóng mềm và góc bo tròn; giữ tương phản chữ.
- Giữ nguyên Brave adblock-rust/JNI, toàn bộ bộ lọc/tài nguyên, mini player, thumbnail tab, cookie, tải xuống, ẩn danh, menu Chrome-style và © Nông Quang Vinh.
