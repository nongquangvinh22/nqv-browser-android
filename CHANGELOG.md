# Nhật ký thay đổi


## 2.0.2

- Thu gọn browser chrome thành một hàng; chuyển Quay lại/Tiến tới/Trang chủ vào Menu và ẩn omnibox native trên tab mới để giữ một ô tìm kiếm.
- Giữ WebView ở cùng kích thước khi toolbar trượt ẩn/hiện, bo tròn khung trang theo Liquid Glass.
- Thêm dịch trang sang tiếng Việt qua ML Kit, có thể bật/tắt từ Menu và Cài đặt.
- Chuyển thiết lập Phát nền mặc định sang ON đối với cài mới/khóa chưa từng lưu; vẫn giữ lựa chọn OFF có chủ ý.
- Thay đường kích hoạt self-stop dựa trên Activity `singleTop` (lệnh đã bị instance đang chạy nhận nhưng không tới hook kiểm thử) bằng explicit Debug-only BroadcastReceiver; sửa log `onDestroy` để ghi trạng thái FGS trước và sau cleanup, xác nhận teardown thật rồi mới yêu cầu monitor tái tạo service/MediaSession/notification.
- Viết lại bài thử phục hồi FGS để hủy thật service component bằng Debug-only self-stop (không dùng `am stopservice` vốn báo Error stopping service với FGS đang hoạt động); xác nhận onDestroy, monitor recovery, MediaSession PLAYING, WebView media còn phát và notification được tái tạo.
- Cô lập test monitor-recovery: Debug-only receiver tạm chặn JS `NQV_MEDIA_PLAYING` callback nhưng giữ nguyên HTMLMediaElement và Chromium AudioFocus, bắt buộc Activity monitor tự phục hồi FGS/MediaSession/notification rồi release cờ test.
- Củng cố media foreground service và thêm phục hồi khi service bị dừng nhưng Activity/WebView vẫn còn media đang phát; xác nhận MediaSession/notification được khôi phục.\n- Viết lại điều hướng menu nghiệm thu theo trạng thái hiện tại, định vị lại accessibility bounds trước thao tác; không mở/đóng Menu bằng cú chạm lặp không xác định.\n- Bổ sung fixture tiếng Anh Debug để kiểm thử dịch nội dung trang sang tiếng Việt và khôi phục nguyên văn khi tắt.\n- Cải thiện khoảng cách title YouTube, chừa đáy cho mini-player; bổ sung bốn điều khiển video nổi.
- Thiết kế lại tab mới với logo, một ô tìm kiếm, shortcut, Tiếp tục duyệt, Tin tức và © Nông Quang Vinh.
- Cập nhật kiểm thử emulator, metadata và tài liệu lên versionName 2.0.2 / versionCode 10.


- Cập nhật state resolver theo `ACTIVE_TAB_SELECTED` + `PAGE_STARTED/PAGE_FINISHED`; việc đổi tab không reload không còn khiến runner dùng navigation marker của tab trước. Khi active page là Trang chủ, chỉ cho phép input HTML/DOMRect; không dùng omnibox native stale.
- Đồng bộ marker submit giữa input HTML Trang chủ và omnibox native (`ADDRESS_SUBMIT_RECEIVED`) để kiểm chứng URL tải thử qua đúng đường `navigate()` → DownloadManager.

## 1.2.0

- Làm mới giao diện theo kiểu trình duyệt di động thực tế: nền sáng trung tính, thanh địa chỉ trắng, nút xanh dương và toolbar gọn.
- Thêm chế độ ẩn danh từ menu, nhãn tối “Ẩn danh” và thao tác chạm nhãn để chuyển nhanh giữa tab thường/ẩn danh.
- Hai profile thường/ẩn danh chạy ở hai tiến trình WebView tách biệt; chuyển chế độ giữ phiên ẩn danh trong task.
- Phiên ẩn danh không ghi lịch sử, không flush cookie; khi đóng phiên xóa cookie, cache và WebStorage. Profile cũ được xóa khi tiến trình riêng tư khởi động lại.
- Thêm lệnh “Đóng phiên ẩn danh” trong menu và xác nhận khi nhấn Back để đóng cửa sổ cuối cùng.
- Giữ **© Nông Quang Vinh** ở giao diện chính, trang bắt đầu và About.

## 1.1.0

- Quản lý tab dạng lưới hai cột, tìm kiếm, chuyển và đóng tab.
- Thiết kế lại lịch sử với tiêu đề rõ, URL rút gọn và thời gian truy cập.
- Thêm phát hiện HTML audio/video và foreground service mediaPlayback để hỗ trợ phát nền.
- Chạm bộ đếm quảng cáo để mở nhật ký host/URL/loại tài nguyên/thời gian chặn.
- Chuyển dấu trang sang SQLite dùng chung giữa tiến trình thường và riêng tư; có thể lưu dấu trang trong private tab theo hành động chủ động.
- Bật cookie và third-party cookie cho WebView, flush cookie khi trang hoàn tất và app tạm dừng.
- Nâng tải xuống qua Android DownloadManager, mang theo User-Agent/cookie/Referer và tên tệp duy nhất trong Download.
- Tự ẩn thanh trình duyệt khi xem website; có nút hiện lại và nút vào lại toàn màn hình.
- Làm mới biểu tượng monogram NQV.

## 1.0.0

- Trình duyệt Android WebView, tab, lịch sử, dấu trang, tải xuống và phiên riêng tư.
- Engine bộ lọc network rule cơ bản của EasyList/EasyPrivacy.
- Viết lại sạch `enter_url` thành state machine cho trang chủ, omnibox native, toolbar ẩn và cold relaunch; thêm DOMRect fallback có kiểm chứng khi UIAutomator gộp WebView subtree, xác minh input echo + navigation start thay vì đoán tọa độ hoặc chỉ đợi cố định.
- Siết bằng chứng FGS recovery theo thứ tự: SERVICE_DESTROYED → FGS_RECOVERY_REQUIRED → MEDIA_OWNER_VERIFIED → MediaSession PLAYING → WebView probe vẫn jsResult=true; không chấp nhận marker nằm trước thời điểm service bị hủy.
- Hoàn thiện submit omnibox: xử lý cả IME_ACTION_GO và hardware Enter ACTION_UP, chống submit trùng; route Debug download ghi ADDRESS_SUBMIT_RECEIVED/NATIVE_DOWNLOAD_DISPATCHED. Acceptance phân biệt PAGE_STARTED cho WebView với native DownloadManager/MediaStore dispatch, trong khi vẫn bắt buộc verify file công khai và exact payload.
- Viết lại phần nghiệm thu hướng dẫn video lần đầu: nhận diện đúng Android AlertDialog qua `android:id/alertTitle` + `android:id/button1`, ghi ảnh/XML/text, nhấn nút bằng bounds mới, xác minh dialog đóng và preference đã lưu; bộ điều phối `locate`/native-toolbar tự xử lý modal nếu nó xuất hiện bất đồng bộ, đồng thời kiểm tra không hiện lại ở lần điều hướng sau.
- Sửa tải xuống với bộ ghi MediaStore dùng chung: ghi pending → stream đầy đủ → publish → đọc ngược xác minh tên/kích thước/IS_PENDING/RELATIVE_PATH; xóa hàng chưa hoàn tất khi lỗi. Fallback HTTP(S) giữ User-Agent/cookie/Referer và log stage/exception/stack. Fixture HTTPS Debug dùng payload đóng gói khi DownloadManager không hoàn tất, vẫn kiểm tra file công khai và toàn bộ bytes.
- Sửa Debug navigation snapshot cho cửa sổ ẩn danh chạy ở tiến trình Android `:private`: thêm receiver riêng trong tiến trình này và để runner chọn receiver theo `topResumedActivity`, tránh đọc nhầm MainActivity nền. Không thay đổi profile cookie hay cơ chế cô lập dữ liệu.
- Sửa false failure HTML5 mini-player acceptance: JavaScript click/playing markers được ghi dưới `NQV-WebConsole`, còn `HTML5_FULLSCREEN_SHOWN` là native `NQV-MiniPlayer`; runner đọc riêng hai channel, xác minh tâm accessibility bounds vật lý và lưu log tách biệt. Không đổi hoặc giảm kiểm tra mini-player.
