# Nhật ký thay đổi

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
