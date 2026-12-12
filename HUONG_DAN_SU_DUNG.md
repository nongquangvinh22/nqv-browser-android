# Hướng dẫn sử dụng NQV Browser 2.0.2

## 1. Mở website và tìm kiếm

Chạm thanh địa chỉ, nhập URL hoặc từ khóa rồi chọn **Đi**. Chuỗi dạng tên miền sẽ mở bằng HTTPS; từ khóa sẽ tìm bằng công cụ mặc định. Đổi công cụ tìm kiếm trong **••• → Cài đặt**.

## 2. Quản lý tab dạng lưới

Chạm nút số tab ở góc trên bên phải hoặc nút **Tab mới**. Màn hình quản lý hiển thị thẻ hai cột:
- Chạm thẻ hoặc **Mở** để chuyển sang tab.
- Dùng ô tìm kiếm để lọc theo tiêu đề hoặc địa chỉ.
- Chạm **×** trên thẻ để đóng đúng tab đó.
- Dùng **＋ Tab mới** để tạo tab mới.

## 3. Chuyển đổi giữa tab thường và tab ẩn danh

- Ở thanh trên, nhãn **Thường** cho biết đang dùng profile thường; chạm nhãn để mở cửa sổ ẩn danh.
- Khi vào profile riêng tư, nhãn chuyển thành **Ẩn danh** trên nền tối. Chạm nhãn để quay lại profile thường.
- Cũng có thể mở **••• → Mở cửa sổ ẩn danh** hoặc chọn **Chuyển sang tab thường** trong menu.
- Trong cửa sổ ẩn danh, chọn **Tab ẩn danh mới** để mở thêm tab cùng phiên.
- Chọn **Đóng phiên ẩn danh** trong menu hoặc dùng nút Back khi không còn trang trước rồi xác nhận **Đóng phiên** để đóng toàn bộ tab ẩn danh.

**Quyền riêng tư:** tab ẩn danh chạy trong tiến trình WebView và kho dữ liệu riêng. Trang không được thêm vào lịch sử duyệt thường. Cookie chỉ tồn tại trong profile của phiên ẩn danh, không được đồng bộ sang tab thường; khi đóng phiên, app xóa cookie, cache và WebStorage. Nếu tiến trình riêng tư phải khởi động lại, dữ liệu profile cũ cũng bị xóa trước khi tạo WebView mới. Chuyển qua tab thường chỉ đổi cửa sổ đang hiển thị, không tự đóng phiên ẩn danh.

## 4. Thanh trình duyệt gọn và chế độ toàn màn hình

Thanh trên website gồm thanh địa chỉ/khiên chặn, số tab và Menu. Quay lại, Tiến tới và Trang chủ nằm trong Menu. Trên tab mới, thanh địa chỉ native ẩn và chỉ còn một ô tìm kiếm trong trang chủ.

Khi cuộn xuống, hàng chrome trượt lên nhưng không đổi kích thước WebView trong lúc cuộn; cuộn lên hoặc chạm trang để hiện lại.

### Toàn màn hình

Khi website tải xong, thanh trình duyệt tự ẩn để trang chiếm gần toàn bộ diện tích ứng dụng.
- Chạm nút nổi **Hiện thanh công cụ** ở cạnh trên để hiện lại thanh địa chỉ/nút điều hướng.
- Khi thanh công cụ đang hiện, chạm nút **⛶** trên thanh đầu để vào lại chế độ toàn màn hình.
- Nút Back của Android vẫn điều hướng về trang trước; nút nổi giúp hiện lại thanh công cụ.

## 5. Dịch trang sang tiếng Việt

Chọn **Menu → Dịch trang sang tiếng Việt** hoặc bật công tắc trong **Cài đặt**. Lần đầu, ML Kit có thể tải mô hình ngôn ngữ khi có mạng; nội dung văn bản được dịch trên thiết bị. Tắt dịch để khôi phục văn bản gốc. Văn bản nằm trong ảnh/canvas, vùng nhập liệu và nội dung động mới nạp không được dịch tự động.

## 6. Lịch sử duyệt web

Mở **••• → Lịch sử duyệt web**. Mỗi mục hiển thị tiêu đề tối đa hai dòng, URL một dòng được rút gọn ở giữa và thời gian truy cập. Chạm mục để mở lại. Nút **Xóa lịch sử** xóa toàn bộ lịch sử thường.

Phiên ẩn danh không ghi lịch sử vào danh sách thường.

## 7. Dấu trang trong cả tab thường và riêng tư

Đang ở trang muốn lưu, chạm **☆**. Khi đã lưu, chạm lại để bỏ dấu trang. Mở **••• → Dấu trang** để xem, mở hoặc bỏ dấu trang.

**Lưu ý:** dấu trang tạo trong tab ẩn danh được lưu vào danh sách dấu trang chung vì người dùng chủ động chọn lưu. Lịch sử và cookie ẩn danh vẫn tách biệt.

## 8. Nhật ký quảng cáo đã chặn

Chạm trực tiếp vào ô **Chặn N** ở đầu trình duyệt. Danh sách hiển thị host/domain, URL request, loại tài nguyên và thời điểm chặn. Mỗi tab giữ tối đa 500 bản ghi gần nhất.

## 9. Phát nhạc/video nền

Khi một trang đang phát audio/video HTML, NQV Browser phát hiện hoạt động media và khởi động foreground service `mediaPlayback`. Một thông báo “Đang phát trong nền” xuất hiện khi hệ thống cho phép. Một số website tự dừng khi trang bị ẩn hoặc do tiết kiệm pin/DRM/iframe; ứng dụng không thể bỏ qua chính sách của website hay Android.

## 10. Cookie và đăng nhập

Profile thường giữ cookie WebView trên thiết bị; app bật chấp nhận cookie và third-party cookies, đồng thời flush cookie sau khi trang tải và khi app tạm dừng.

Profile ẩn danh dùng kho cookie khác. Cookie trong phiên có thể phục vụ đăng nhập khi đang sử dụng; app không flush cookie riêng tư và sẽ xóa cookie/cache/WebStorage khi đóng phiên. Chuyển sang tab thường không sao chép cookie.

## 11. Tải xuống tệp

Chạm liên kết tải HTTP/HTTPS trên website. NQV Browser dùng Android DownloadManager, gửi User-Agent/cookie/Referer khi có và lưu tệp tại **Download** với tiền tố `NQV-`. Nếu DownloadManager của ROM không khả dụng hoặc bị treo, trình duyệt tải trực tiếp URL HTTP(S) rồi xuất bản qua MediaStore; tệp chỉ được báo hoàn tất sau khi đã kiểm tra kích thước và trạng thái công khai. Fixture nghiệm thu HTTPS chỉ có trong Debug APK.

## 12. Video và công cụ nổi

Khi trang có video, thanh NQV hiển thị Tải video, Nghe nền, Ghim video và Phim ảnh. Tải video cần URL media HTTP(S) trực tiếp; nguồn blob, HLS/DASH phân đoạn hoặc DRM có thể không tải được. Ghim video dùng PiP của Android; khả năng hiển thị tùy phiên bản trang/video và hệ điều hành.

## 13. Dấu hiệu logo và bản quyền

Biểu tượng ứng dụng hiển thị monogram **NQV**. Dòng **© Nông Quang Vinh** có mặt ở chân giao diện chính, trang bắt đầu và **Menu → Giới thiệu**.

© Nông Quang Vinh
