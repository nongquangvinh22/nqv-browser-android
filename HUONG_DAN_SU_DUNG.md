# Hướng dẫn sử dụng NQV Browser 1.1.0

## 1. Mở website và tìm kiếm

Chạm thanh địa chỉ, nhập URL hoặc từ khóa rồi chọn **Đi**. Chuỗi dạng tên miền sẽ mở bằng HTTPS; từ khóa sẽ tìm bằng công cụ mặc định. Đổi công cụ tìm kiếm trong **••• → Cài đặt**.

## 2. Quản lý tab dạng lưới

Chạm nút số tab ở góc trên bên phải hoặc nút **Tab mới**. Màn hình quản lý hiển thị thẻ hai cột:
- Chạm thẻ hoặc **Mở** để chuyển sang tab.
- Dùng ô tìm kiếm để lọc theo tiêu đề hoặc địa chỉ.
- Chạm **×** trên thẻ để đóng đúng tab đó.
- Dùng **＋ Tab mới** để tạo tab mới.
Thẻ đang xem và tab riêng tư có nhãn riêng.

## 3. Chế độ toàn màn hình

Khi website tải xong, thanh trình duyệt tự ẩn để trang chiếm gần toàn bộ diện tích ứng dụng.
- Chạm nút nổi **Hiện thanh công cụ** ở cạnh trên để hiện lại thanh địa chỉ/nút điều hướng.
- Khi thanh công cụ đang hiện, chạm nút **⛶** trên thanh đầu để vào lại chế độ toàn màn hình.
- Nút Back của Android vẫn điều hướng về trang trước; nút nổi giúp hiện lại thanh công cụ.

## 4. Lịch sử duyệt web

Mở **••• → Lịch sử duyệt web**. Mỗi mục hiển thị tiêu đề tối đa hai dòng, URL một dòng được rút gọn ở giữa và thời gian truy cập. Chạm mục để mở lại. Nút **Xóa lịch sử** xóa toàn bộ lịch sử thường.

Phiên riêng tư không ghi lịch sử vào danh sách thường.

## 5. Dấu trang trong cả tab thường và riêng tư

Đang ở trang muốn lưu, chạm **☆**. Khi đã lưu, chạm lại để bỏ dấu trang. Mở **••• → Dấu trang** để xem, mở hoặc bỏ dấu trang.

**Lưu ý quyền riêng tư:** dấu trang tạo trong tab riêng tư được lưu vào danh sách dấu trang chung vì người dùng chủ động chọn lưu. Lịch sử và cookie riêng tư vẫn tách biệt, không tự nhập vào profile thường.

## 6. Nhật ký quảng cáo đã chặn

Chạm trực tiếp vào ô **Chặn N** ở đầu trình duyệt. Danh sách hiển thị:
- Host/domain bị chặn.
- URL request (có rút gọn nếu dài).
- Loại tài nguyên và thời điểm chặn.

Mỗi tab giữ tối đa 500 bản ghi gần nhất. Chuyển sang trang khác sẽ tạo bộ đếm và nhật ký mới cho trang đó. Ô đếm chỉ mở nhật ký; bật/tắt chặn quảng cáo ở **••• → Cài đặt** hoặc menu tương ứng. Sau khi đổi trạng thái chặn, trang được tải lại.

Bộ đếm là số yêu cầu mạng bị chặn, không phải số quảng cáo trực quan.

## 7. Phát nhạc/video nền

Khi một trang đang phát audio/video HTML, NQV Browser phát hiện hoạt động media và khởi động foreground service `mediaPlayback`. Một thông báo “Đang phát trong nền” xuất hiện khi hệ thống cho phép hiển thị thông báo. App không gọi `WebView.onPause()` khi chuyển sang app khác để tránh tự dừng media.

Thử phát nội dung trước khi chuyển app hoặc tắt màn hình. Một số website tự dừng khi trang bị ẩn, video DRM/iframe hoặc tiết kiệm pin của hệ thống có thể vẫn ngắt phát. Tính năng này không thể bỏ qua chính sách của website hoặc Android.

## 8. Cookie và đăng nhập

Profile duyệt thường giữ cookie WebView trên thiết bị. App bật chấp nhận cookie và third-party cookies; cookie được flush sau khi trang tải và khi app tạm dừng. Có thể đóng/mở NQV Browser để kiểm tra phiên đăng nhập.

Một số dịch vụ có thể yêu cầu xác minh thêm hoặc áp dụng chính sách cookie riêng; bật third-party cookie không bảo đảm mọi website đều duy trì đăng nhập.

Tab riêng tư dùng profile khác và xóa dữ liệu profile khi đóng phiên.

## 9. Tải xuống tệp

Chạm liên kết tải HTTP/HTTPS trên website. NQV Browser gửi liên kết sang Android DownloadManager, kèm cookie và Referer của trang khi có. Tệp lưu tại **Download** với tên có tiền tố `NQV-`; xem tiến trình trong thông báo Android hoặc **••• → Tải xuống**.

Liên kết `blob:` hoặc tải được dựng bằng script riêng có thể không được hỗ trợ bởi DownloadManager.

## 10. Dấu hiệu logo và bản quyền

Biểu tượng ứng dụng hiển thị monogram **NQV**. Dòng **© Nông Quang Vinh** có mặt ở chân giao diện chính, trang bắt đầu và **Menu → Giới thiệu**.

© Nông Quang Vinh
