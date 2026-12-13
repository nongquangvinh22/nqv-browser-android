# NQV Browser 2.0.3

**Trình duyệt Android tiếng Việt, giao diện sáng tự nhiên, đa tab, riêng tư, phát nền và chặn quảng cáo bằng Brave adblock-rust.**

| Thông tin | Giá trị |
|---|---|
| Package | `vn.nongquangvinh.nqvbrowser` |
| Phiên bản | **2.0.3** · versionCode **11** |
| Android tối thiểu | Android 10 (API 29) |
| compileSdk / targetSdk | 37 / 35 |
| Build toolchain | JDK 21 · AGP 9.3.1 · Kotlin tích hợp AGP (KGP 2.4.10) · Gradle 9.5.0 · Build Tools 36.0.0 |
| Bản quyền | **© Nông Quang Vinh** |

## Nâng cấp 2.0.3 · sửa 4 lỗi nghiệm thu Vivo

- Chrome compact chrome: toolbar một hàng cao 46dp, logo/ô địa chỉ/khiên/tab/menu được thu gọn; WebView được chừa vùng an toàn phía dưới toolbar để logo trang chủ không bị lớp công cụ che. URL hiển thị được giải mã phần percent-encoding để dễ đọc; URL điều hướng thực vẫn giữ nguyên.
- Google Search suggestions: ô địa chỉ native và ô tìm kiếm trang chủ gửi truy vấn sau debounce tới Google Suggest (client=firefox), hiển thị tối đa 7 gợi ý và cho phép chạm để tìm ngay. Cần mạng; nếu Google Suggest không truy cập được thì vẫn nhập/tìm bình thường.
- Video tools: thanh công cụ được thu nhỏ, có nút Thu gọn, tự ẩn sau 4,2 giây, chạm video để hiện lại; trạng thái ẩn/hiện lưu trong localStorage của website.
- Chẩn đoán phát nền: Cài đặt có trang trạng thái service foreground, MediaSession, wake lock, quyền/thông báo media thực tế, tiết kiệm pin, miễn tối ưu pin, WebView renderer, sự kiện/lý do dừng và Android process-exit reason gần nhất. Mục Giới thiệu có trang Nguồn & giấy phép, phân biệt dependency đang dùng với dự án chỉ được đánh giá tham khảo. Audio focus do Chromium/WebView quản lý; ứng dụng không tranh chấp bằng AudioFocusRequest thứ hai. Các mục tự khởi động/chạy nền của OriginOS phải được kiểm tra thủ công trên Vivo.
- Giới hạn nghiệm thu: emulator chỉ chứng minh service/notification/session/lifecycle và đường phục hồi mô phỏng; không chứng minh âm thanh thực sự còn phát sau khi khóa màn hình trên Vivo X200 Pro. Không ghi PASS phần này nếu chưa có xác nhận từ máy thật.

## Trải nghiệm trình duyệt

NQV Browser dùng một hàng chrome gọn: logo NQV, thanh địa chỉ + khiên chặn, bộ đếm tab và Menu; Quay lại, Tiến tới và Trang chủ được đưa vào menu để giải phóng diện tích trang. Ở tab mới, thanh địa chỉ native ẩn để chỉ còn một ô tìm kiếm trong trang chủ. WebView chiếm phần diện tích còn lại, khung ngoài bo tròn và clip nội dung theo cùng bán kính với bề mặt Liquid Glass.

Thanh chrome trượt lên/xuống bằng animation mà không thay đổi kích thước đo của WebView trong lúc cuộn; trang không bị giật do đổi chiều cao viewport. Trang chủ mới có logo NQV ở giữa, một ô tìm kiếm duy nhất, lối tắt hình tròn, thẻ Tiếp tục duyệt và nhóm tin tức. Lưới tab hỗ trợ thumbnail, favicon, tiêu đề, URL, tìm, mở, chuyển và đóng tab. Lịch sử có tiêu đề, URL rút gọn và thời gian truy cập.

## Tính năng

- **Đa tab:** WebView riêng theo từng tab, lưới tab hai cột và bộ đếm tab.
- **Lịch sử và dấu trang:** lịch sử thường được lưu cục bộ; bookmark dùng SQLite và có thể được lưu chủ động từ tab ẩn danh.
- **Ẩn danh:** Activity chạy ở process `:private` với WebView data directory riêng. Lịch sử private không ghi vào lịch sử thường; cookie/cache/WebStorage riêng được dọn khi đóng phiên. Bookmark là thao tác lưu chủ động và được chia sẻ giữa hai profile.
- **Cookie:** profile thường bật CookieManager và flush cookie để website có thể duy trì phiên. Việc đăng nhập Google/Gmail/YouTube vẫn phụ thuộc chính sách và xác minh của website.
- **Tải xuống:** URL HTTP/HTTPS thật đi qua Android DownloadManager, kèm User-Agent, cookie và Referer; khi provider thiếu hoặc request bị treo, fallback tải trực tiếp HTTP(S) rồi ghi vào `MediaStore.Downloads`. Bộ ghi chung xác minh tên file, số byte, `IS_PENDING=0` và thư mục công khai trước khi báo thành công. Fixture HTTPS ảo chỉ tồn tại trong Debug; nếu DownloadManager không hoàn tất, nó dùng payload Debug đóng gói để kiểm tra đường ghi MediaStore mà không phụ thuộc một request mạng phụ.
- **Phát nền:** công tắc trong Cài đặt; foreground service loại `mediaPlayback`, MediaSession và notification Play/Pause/Stop. Với HTML media, WebView/Chromium tự quản lý Android AudioFocusDelegate; service không phát sinh AudioFocusRequest thứ hai vì có thể làm Chromium tự mất focus và dừng nhạc. WebView được giữ tham chiếu khi Activity rời task và không bị huỷ khi còn phiên media. Không thể bảo đảm vượt qua Force stop, tắt tiến trình thủ công hoặc chính sách OriginOS giết tiến trình; vẫn cần xác minh trên Vivo.
- **Desktop site:** công tắc trong menu và Cài đặt; thay User-Agent + viewport trước khi điều hướng, có thể chuyển lại mobile.
- **Cửa hàng tiện ích:** kho userscript Android tích hợp; cài JavaScript qua HTTPS với metadata @name và @match, bật/tắt/gỡ và chỉ inject trên website được khai báo. Android WebView **không hỗ trợ** gói extension Chrome Web Store hoặc API chrome.*; các API GM_*, extension service worker và quyền Chrome không được mô phỏng.
- **Nhật ký chặn:** chạm khiên để xem host, URL, loại request, thời gian và quy tắc ghi nhận.
- **Giới thiệu:** hiển thị phiên bản **2.0.2** và **© Nông Quang Vinh**.

## Nâng cấp 2.0.2 · giao diện gọn, dịch trang và media nền

- **Chrome tối giản:** trên website chỉ còn một hàng logo/khiên + thanh địa chỉ + số tab + Menu; Quay lại/Tiến tới/Trang chủ ở menu. Trang tab mới ẩn thanh địa chỉ native để chỉ còn một ô tìm kiếm.
- **Cuộn liên tục:** toolbar là lớp overlay chỉ animate translationY/alpha; không thay đổi LayoutParams hay đo lại WebView trong lúc cuộn. Có log chuyển động và bài đo frame metrics trong emulator; tốc độ GPU/OriginOS cần đo riêng trên Vivo.
- **Liquid Glass đồng bộ:** khung WebView được bo tròn và clip theo cùng outline của bề mặt trình duyệt; các sheet/nút giữ độ tương phản cao.
- **Dịch trang:** menu và Cài đặt có bật/tắt dịch tiếng Việt. ML Kit nhận diện ngôn ngữ trên thiết bị, tải mô hình dịch theo cặp ngôn ngữ khi cần, lưu văn bản gốc để khôi phục. Bản dịch hiện giới hạn tối đa 2.000 nút văn bản mỗi lượt, xử lý theo lô 40 đoạn để tránh tạo tải bộ nhớ quá lớn trên trang dài.
- **Điều hướng nghiệm thu:** runner đọc `topResumedActivity` và gọi đúng Debug-only receiver trong tiến trình đang foreground: `NavigationAcceptanceTestReceiver` cho `MainActivity`, hoặc `PrivateNavigationAcceptanceTestReceiver` trong `:private` cho `PrivateActivity`; mỗi yêu cầu vẫn nhận một snapshot mới của active tab ID, URL thật từ WebView, loại trang, trạng thái thanh công cụ/omnibox, modal đang mở và bounds native. Với Trang chủ, WebView tự trả DOMRect mới của đúng input `#q`; tọa độ được quy đổi từ bounds WebView do Android View cung cấp trong cùng snapshot, kiểm chứng CSS viewport + DPR + nhãn HTML. Với website, dùng `getGlobalVisibleRect` của native EditText và cây accessibility mới. Modal hướng dẫn video, Menu, Cài đặt, tab grid và panel Tải xuống phải được nhận diện/đóng qua control thật; khi quay lại Android Downloads phải xác nhận Activity Downloads ở foreground trước khi Back. Website khi toolbar ẩn chỉ khôi phục sau khi snapshot Activity xác nhận hidden và kiểm tra TOUCH_UP_OBSERVED → TOUCH_REVEAL → CHROME_SHOWN. Logcat cũ không còn là nguồn xác định trang/tab hiện hành; log PAGE_STARTED/ADDRESS_SUBMIT/NATIVE_DOWNLOAD chỉ dùng làm bằng chứng sau thao tác. Mọi URL sau Enter phải khớp chính xác; URL tải thử còn phải xác minh payload bytes công khai.
- **YouTube:** CSS layout guard để tiêu đề video không bị cắt; mini-player sticky/fixed được đo để chừa khoảng trống cuối trang; observer tránh lặp cập nhật khi body padding không đổi.
- **Thanh video nổi:** bốn công cụ Tải video / Nghe nền / Ghim video (PiP) / Phim ảnh có chú thích một lần. DownloadManager chỉ tải được URL media HTTP(S) trực tiếp; blob, HLS/DASH phân đoạn, DRM hoặc nguồn không cấp URL trực tiếp không thể bảo đảm tải thành một tệp offline.
- **Trang chủ:** logo NQV, một ô tìm kiếm, lối tắt icon tròn, Tiếp tục duyệt với thumbnail và Tin tức; giữ © Nông Quang Vinh.
- **Giữ nguyên** adblock-rust/JNI, bộ lọc và tài nguyên, cookie, profile ẩn danh, tabs/thumbnails, mini-player native, tải xuống, desktop site, userscript store, Liquid Glass và bản quyền. Không gỡ thư viện.

## Nâng cấp lớn 2.0

- **YouTube desktop:** áp dụng User-Agent máy tính trước khi tải trang khi URL có `?app=desktop` hoặc bật chế độ desktop; áp dụng layout viewport desktop kiểu Chrome (~980 CSS px) và cho phép cuộn ngang khi cần; không ép CSS `100vw`, `max-width` hay `overflow:hidden` làm co/cắt header. Tài nguyên player/API/thumbnail và media segment được xử lý theo host và loại tài nguyên; endpoint quảng cáo/đo lường đã nhận diện vẫn đi qua adblock-rust.
- **Tab và Trang chủ:** Trang chủ mở tab mới, giữ nguyên trang cũ trong lưới tab để có thể quay lại.
- **Lịch sử:** ghi đồng bộ vào bộ nhớ cục bộ ở profile thường; phiên ẩn danh không ghi lịch sử và hiển thị thông báo giải thích.
- **Phát nền:** duy trì foreground service loại `mediaPlayback`, MediaSession, Chromium-managed WebView AudioFocusDelegate, wake lock và notification điều khiển; không tạo AudioFocusRequest thứ hai cạnh tranh với Chromium. Emulator mô phỏng Home + màn hình tắt; hành vi tiết kiệm pin/khởi động lại tiến trình của OriginOS phải được kiểm tra trên Vivo.
- **Toàn màn hình trình duyệt:** thanh địa chỉ và thanh công cụ ẩn khi vuốt xuống nội dung, hiện lại khi vuốt lên hoặc chạm trang.
- **Liquid Glass:** menu, Cài đặt, Lịch sử, Dấu trang, Tải xuống, lưới tab, nhật ký chặn, Giới thiệu và hộp thoại dùng nền kính mờ bán trong suốt, blur-behind trên Android 12+, viền sáng và bóng mềm; thiết bị Android 10 dùng nền translucent fallback, chữ vẫn có tương phản cao.
- Giữ nguyên mọi tính năng, engine, thư viện, bộ lọc, tài nguyên và **© Nông Quang Vinh**. Không cắt thư viện để giảm dung lượng APK.

## Nâng cấp 2.0.1 · sửa lỗi theo kiểm thử Vivo

- Chuyển toàn bộ hàng điều hướng lên trên WebView, bỏ thanh công cụ cố định phía dưới; WebView dùng vùng chiều cao còn lại.
- Phát nền: foreground service giữ WebView renderer bằng tham chiếu mạnh trong thời gian phiên phát, không chủ động dừng service khi Activity bị đóng trong khi media đang chạy; Chromium/WebView quản lý focus gain/loss/duck cho HTML media và notification có Play/Pause/Stop. Force stop, force-kill tiến trình, thiết bị hết pin hoặc firmware OriginOS cưỡng chế chấm dứt ứng dụng vẫn có thể làm gián đoạn; không tuyên bố vượt qua các giới hạn hệ điều hành.
- Desktop site có công tắc riêng trong menu và Cài đặt. Thay UA/viewport trước request chính, lưu lựa chọn cho các tab.
- Cửa hàng tiện ích NQV hỗ trợ userscript HTTPS có metadata @name và @match, bật/tắt/gỡ và inject sau khi trang tải. Không hỗ trợ Chrome Web Store, API chrome.*, extension service worker hay đầy đủ API Greasemonkey/Tampermonkey.
- Dialog/panel đồng nhất Liquid Glass; blur-behind dùng khi Android hỗ trợ, có translucent fallback và màu chữ tương phản.
- Giảm polling media không cần thiết và bật renderer priority important cho tab; vẫn phải đo frame thật trên Vivo X200 Pro vì kết quả emulator không đại diện GPU/OriginOS của thiết bị.
- Giữ nguyên Brave adblock-rust/JNI, toàn bộ filter/resource, mini-player, thumbnail, cookie, tải xuống, ẩn danh, full-screen và © Nông Quang Vinh. Không loại thư viện hoặc bộ lọc để giảm APK.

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

- **NQV Browser 2.0.2 Android CI:** unit tests, Android Lint, `assembleDebug`, kiểm tra APK/SHA-256 và upload artifact `NQV-Browser-2.0.2-debug-APK`.
- **NQV Browser 2.0.2 Emulator UI Verification:** build, boot emulator x86_64 có KVM, cài app, chạy Bash acceptance runner, kiểm tra ma trận chức năng 2.0.2 (gồm trang tab mới sau reload, điều phối mọi native toolbar tap và vòng lặp ẩn/hiện), chụp ảnh bằng `adb screencap` và upload APK + evidence.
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


### Nghiệm thu trường tìm kiếm Trang chủ 2.0.2

Trường tìm kiếm duy nhất của trang tab mới có nhãn truy cập riêng, NQV Browser home search field, gắn trực tiếp với phần tử input. Acceptance ưu tiên node EditText thực tế; khi WebView không xuất node input chưa focus, runner lấy bounds mới của nhãn label for q, chạm vùng input có thể xác minh, nhập URL rồi xác nhận toàn bộ URL xuất hiện trước khi gửi. Không dùng điểm chạm đoán theo tỷ lệ màn hình.
- **HTML5 video mini-player acceptance:** runner chạm tâm accessibility bounds thật của nút fixture; `NQV_MINI_PLAY_CLICK` và `NQV_MINI_VIDEO_PLAYING` được đọc từ tag `NQV-WebConsole` (JavaScript console của trang), còn `HTML5_FULLSCREEN_SHOWN` được đọc riêng từ `NQV-MiniPlayer` (native WebChromeClient). Hai log channel được xác minh độc lập trước khi tiếp tục test mini-player native.


## Nghiệm thu phát hành 2.0.2

Đối chiếu mã nguồn và APK: `versionName=2.0.2`, `versionCode=10`, package `vn.nongquangvinh.nqvbrowser`. Ảnh `07-about-version.png` trong artifact cho thấy mục **Giới thiệu** hiển thị Phiên bản 2.0.2 và © Nông Quang Vinh; `31-settings-version-copyright.png` là ảnh đối chiếu bổ sung.

Emulator UI Verification tạo artifact `NQV-Browser-2.0.2-APK-and-Emulator-Screenshots` gồm APK debug, ảnh chụp màn hình và log/Accessibility evidence. Tám nhóm nghiệm thu được tập hợp như sau:

| Nhóm | Phạm vi được kiểm chứng | Ảnh/log trong artifact Emulator |
|---|---|---|
| 1. Nhập URL và điều hướng | Ô tìm kiếm Trang chủ và omnibox native, kiểm tra URL nhập/đọc lại và trạng thái điều hướng mới. | `01-home-search-url-entry.png`, `01-native-omnibox-url-entry.png`, `01-url-navigation-started.txt`, `navigation-state-snapshot.txt` |
| 2. Tab và riêng tư | Lưới/tìm/chuyển/đóng tab, cookie thường/ẩn danh, lịch sử riêng tư không lưu, bookmark và giữ tab cũ khi mở Trang chủ. | `02-tab-grid.png`, `03-tab-switched.png`, `17-private-cookie-isolated.png`, `18-private-history-not-saved.png`, `32-home-preserves-tab-grid.png` |
| 3. Chặn quảng cáo và YouTube | Nhật ký chặn ghi nhận quy tắc `adblock-rust`; trang YouTube desktop/embed và helper được kiểm tra trong WebView. | `10-ad-block-log.png`, `33-youtube-desktop-page.png`, `23-youtube-embed-ui.txt`, `06-youtube-ad-watchdog-test.txt` |
| 4. Tải xuống | DownloadManager hiển thị tệp hoàn tất; runner xác minh nội dung, số byte và tệp được xuất bản. | `13-download-manager.png`, `13-download-content.txt`, `13-download-system-diagnostics.txt` |
| 5. Phát nền và phục hồi service | Foreground service, MediaSession/notification và nhánh tự phục hồi khi service-only stop trong khi Activity/WebView vẫn tồn tại. | `04-background-service-recovered.png`, `04-background-service-recovery.txt`, `05-background-notification.png`, `05-screen-off-media-service.txt`, `42-background-audio-focus.txt` |
| 6. Mini-player và công cụ video | HTML5 native mini-player, thu nhỏ/mở rộng cùng custom surface, bốn nút video và bật/tắt Chế độ phim ảnh. | `22-html5-video-fullscreen.png`, `22-html5-miniplayer.png`, `22-html5-miniplayer-expanded.png`, `23-video-tools-four-actions.png`, `23-video-cinema-toggle-log.txt` |
| 7. Dịch trang ML Kit | Nhận diện English, tải mô hình en→vi, áp dụng bản dịch vào DOM; tắt dịch khôi phục nguyên văn. | `67-translation-source-english.png`, `67-translation-page-vietnamese.png`, `67-translation-settings-enabled.png`, `67-translation-original-restored.png`, `67-translation-page-result.txt` |
| 8. Giao diện và thương hiệu | Toolbar một hàng, Liquid Glass, trạng thái version và dòng bản quyền trong Giới thiệu. | `45-top-toolbar.png`, `36-liquid-glass-controls.png`, `07-about-version.png`, `31-settings-version-copyright.png`, `app-metadata.txt` |

**Giới hạn kiểm chứng:** CI/emulator không xác nhận âm thanh thật còn phát trên Vivo X200 Pro khi OriginOS khóa màn hình hoặc áp dụng chính sách pin; việc đó cần thử trên máy thật. YouTube embed được nạp trong WebView nhưng Google trả trang yêu cầu đăng nhập/xác minh bot (mã player 150 trong lần chạy này), nên không tuyên bố đã phát video YouTube thật. Watchdog quảng cáo dùng fixture DOM tổng hợp. Mini-player native được xác minh trên fixture HTML5; khả năng PiP và hành vi player YouTube còn phụ thuộc ROM/website.


## Liquid Glass touch UI · 2.0.3

The browser chrome, menu, tab cards, Settings and primary native actions now share one touch-feedback system:

- **Android 13+** uses the View-native QWEA0 LiquidGlass v2.0.11 AGSL lens for a bounded number of visible primary controls. The live pointer position drives the lens highlight/refraction and a subtle press bulge; the control springs back on release.
- **Android 10–12** uses AndroidX DynamicAnimation spring physics and a local radial highlight/rim. It does not require a GPU lens renderer or a continuously captured blurred background.
- **WebView home and floating video controls** use a small CSS radial highlight that follows the pointer, with a short press/release spring transition. No permanent animation loop is used.
- **Native Switch, SeekBar, EditText and WebView touch/scroll/media handlers remain native**; the effect is attached as a passive overlay to controls whose native gesture handling must not be intercepted.
- A small number of controls use the AGSL lens per visible screen; the rest use the lighter fallback. QWEA0 backdrop blur, chromatic-aberration passes and always-on sensor sampling are disabled for this UI so the touch effect does not add continuous work while idle.
- Haptic feedback uses the Android system touch-feedback setting. Reduced-motion CSS disables the web control transition.

### UI source and license inventory

| Source | License | Use in NQV Browser |
|---|---|---|
| [QWEA0/Liquid-Glass-Android v2.0.11](https://github.com/QWEA0/Liquid-Glass-Android) | MIT | Integrated View-native AGSL touch lens on Android 13+; license in LICENSES/QWEA0-Liquid-Glass-Android-MIT.txt. |
| [AndroidX DynamicAnimation](https://developer.android.com/jetpack/androidx/releases/dynamicanimation) | Apache-2.0 | Integrated lightweight spring fallback; license in LICENSES/Apache-2.0.txt. |
| [Prismal](https://github.com/styropyr0/Prismal) | MIT | Interaction / radial-glow reference only; no code copied or dependency packaged. |
| [BlurView](https://github.com/Dimezis/BlurView) | Apache-2.0 | Reviewed only; not packaged to avoid adding a second backdrop-capture/blur path. |
| [Material Components for Android](https://github.com/material-components/material-components-android) | Apache-2.0 | View component reference only; not packaged. |
| [Material Symbols](https://github.com/google/material-design-icons) | Apache-2.0 | Icon reference only; not packaged. |
| [Lucide](https://github.com/lucide-icons/lucide) | ISC | Icon reference only; not packaged. |
| [Phosphor](https://github.com/phosphor-icons/core) | MIT | Icon reference only; not packaged. |
| [Liquid Glass CSS reference](https://github.com/nikdelvin/liquid-glass) | MIT | Technique reference only; home-page CSS is NQV-authored, with no source copied. |
