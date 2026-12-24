# Các khóa luận trước cho thấy điều gì

**Đọc ngày 24/12/2026.** Nguồn: 78 khóa luận ngành Kỹ thuật phần mềm của hai học kỳ năm 2025–2026 và bốn phiếu nhận xét. Đã xem tên đề tài của tất cả, mục lục của bảy khóa luận gần nhất với đề tài, và chỉ đọc kỹ những phần được nêu dưới đây. Không có tên đề tài nào về MLOps, nên đây là tham khảo về **cách trình bày và đánh giá**, không phải căn cứ cho con số.

| Khóa luận | Họ làm gì | Nhóm áp dụng |
|---|---|---|
| Auto-scaling dự đoán cho Kubernetes | So hệ thống đề xuất với cách có sẵn trên cùng một ngày dữ liệu phát lại, một bảng số, nêu cả phần tốt hơn (sai số) lẫn phần tốn hơn (tài nguyên). Tách "mô hình dự báo tốt không" khỏi "hệ thống tốt hơn không" | Hai thí nghiệm riêng như vậy; bảng A, B, C có cả lợi ích và chi phí |
| Cùng khóa luận trên | Khoảng dự báo 20 phút = 15 phút tạo máy + 2 phút khởi động + 3 phút dự phòng. Một phần tính được, một phần tự đặt | Ghi phép tính cho giá trị tính được; phần tự đặt phải có phép so |
| Thương mại điện tử theo microservices và DevOps | Bảng: mục tiêu, kịch bản, tiêu chí đạt, loại bằng chứng. Bảng mốc thời gian khôi phục | Viết bảng này cho phần vận hành **trước** khi chạy 2019 |
| Phát hiện ảnh giả (cùng giảng viên hướng dẫn) | Đặt tỷ lệ báo động giả chấp nhận được trước (1%), rồi đọc kết quả tại ngưỡng đó | Trình bày mức cảnh báo theo tỷ lệ báo nhầm |
| Chatbot gợi ý sản phẩm | Bốn trọng số cố định 0,35; 0,30; 0,20; 0,15 | Không làm như vậy: xem câu hỏi phản biện dưới đây |

## Câu hỏi phản biện đáng chú ý nhất

Với khóa luận dùng bốn trọng số cố định, cán bộ phản biện yêu cầu trình bày trước hội đồng "căn cứ xác định các hệ số trọng số (dựa trên tài liệu tham khảo, kinh nghiệm thực nghiệm hay kết quả tối ưu hóa), đồng thời phân tích ảnh hưởng của việc thay đổi các hệ số này". Đây là câu hỏi 3 của giảng viên cho đề tài này, thêm một vế: **đổi giá trị thì kết quả đổi bao nhiêu**. Sổ căn cứ của nhóm vì vậy ghi cả hai vế.

Các nhận xét khác lặp lại: thiếu đánh giá định lượng, thiếu giám sát và cảnh báo, thiếu tài liệu triển khai, chưa kiểm chứng với người dùng.

## Bố cục

Các khóa luận có thí nghiệm do cùng giảng viên hướng dẫn thường đi theo thứ tự: bối cảnh và phát biểu bài toán, nghiên cứu liên quan, phương pháp và dữ liệu, kết quả, thảo luận, hạn chế. Báo cáo của nhóm nên theo thứ tự này, với "thảo luận" tách khỏi "kết quả".
