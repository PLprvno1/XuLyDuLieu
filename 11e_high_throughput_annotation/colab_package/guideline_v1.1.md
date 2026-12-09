# Hướng dẫn gán nhãn cảm xúc Highlands Coffee · v1.1

## Đơn vị gán nhãn

Đọc toàn bộ bình luận và xác định thái độ tổng thể mà **người viết** thể hiện về Highlands Coffee hoặc trải nghiệm liên quan. Bắt đầu bằng `raw_comment`. Khi cần giải nghĩa, đối chiếu `clean_comment_basic` và `clean_comment_teencode`. Nếu các bản khác nhau về nghĩa, ưu tiên cách đọc bản gốc và ghi chú đoạn khác nhau. Giữ cách hiểu tự nhiên của tiếng Việt, gồm dấu, cách xưng hô, phủ định, emoji và ký tự nhấn mạnh.

Polarity là chiều của thái độ (tích cực, trung tính hoặc tiêu cực). Intensity là mức độ mạnh hay yếu của thái độ đó. Aspect là khía cạnh được đánh giá, chẳng hạn đồ uống, nhân viên, giá hoặc không gian. Pilot chỉ yêu cầu polarity tổng thể. Có thể ghi `mixed_sentiment=true` khi người viết thể hiện cả khen và chê.

## Chọn nhãn hoặc trạng thái

Các ví dụ dưới đây được viết riêng để minh họa quy tắc.

| Kết quả | Dấu hiệu trong văn bản | Ví dụ |
|---|---|---|
| **Positive** | Người viết hài lòng, khen, giới thiệu hoặc cho biết muốn quay lại. | “Nước ngon, nhân viên nhiệt tình, mình sẽ quay lại.” |
| **Neutral** | Người viết chủ yếu cung cấp thông tin, mô tả hoặc hỏi, hoặc dùng lời lẽ thông thường mà không thể hiện thái độ đánh giá rõ ràng. | “Quán có hai tầng và chỗ ngồi ngoài trời.” |
| **Negative** | Người viết phàn nàn, chỉ trích hoặc thể hiện trải nghiệm không hài lòng. | “Chờ nước quá lâu, nhân viên phục vụ thiếu nhiệt tình.” |
| **Uncertain** | Có tín hiệu đánh giá, nhưng chưa xác định được chiều cảm xúc đáng tin cậy hoặc hai chiều cân nhau. Ghi lý do để phân xử. | “Cà phê ngon, phục vụ chậm quá.” |
| **Exclude** | Spam, lạc đề, không hiểu được, chỉ có ký tự rời rạc hoặc thiếu căn cứ để xác định nội dung liên quan. Ghi lý do loại. | “...” |

`Uncertain` và `Exclude` là trạng thái xử lý. Chỉ ba nhãn polarity được dùng khi có quyết định gán nhãn. Với nội dung mô tả rõ và thiếu dấu hiệu đánh giá, chọn Neutral. Với nội dung có dấu hiệu đánh giá nhưng không đủ căn cứ xác định chiều, chọn Uncertain.

## Các tình huống cần đọc kỹ

| Tình huống | Quy tắc áp dụng | Ví dụ |
|---|---|---|
| Vừa khen vừa chê | Gắn cờ mixed và tìm thái độ chi phối qua kết luận, hệ quả, ý định quay lại hoặc trọng tâm câu. Nếu hai chiều ngang nhau hoặc không phân xử được, chọn Uncertain. | “Nước ngon nhưng chờ cả tiếng, chắc mình không quay lại.” → Negative, mixed. |
| Phủ định | Xác định cụm bị phủ định và nghĩa của toàn câu. | “Không ngon như lần trước.” → Negative. “Không phải chờ lâu, phục vụ nhanh.” → Positive. |
| Mỉa mai | Dựa vào sự lệch rõ giữa lời biểu đạt và sự việc. Nếu mỉa mai chỉ là phỏng đoán, chọn Uncertain. | “Nhanh ghê, có đúng 45 phút mới có nước 🙃.” → Negative. |
| Chỉ có emoji | Chọn polarity nếu biểu tượng thể hiện thái độ rõ theo ngữ cảnh của một review về quán. Nếu còn nhiều cách hiểu hợp lý, chọn Uncertain. | “👍👍” → Positive. “🙃” → Uncertain. |
| Chỉ có vài từ | Dùng các từ hiện có. Câu ngắn có thể mang thái độ rõ. Một địa chỉ hoặc thông tin độc lập có thể là Neutral. | “Ngon!” → Positive. “Tầng 2” → Neutral. |
| Viết tắt hoặc teencode | Dùng nghĩa trong ngữ cảnh; đối chiếu hai bản làm sạch khi cần. Ghi lại từ có nhiều cách hiểu nếu nó ảnh hưởng đến polarity. | “Chờ lâu quá, ko quay lại.” → Negative. |
| Nhiều khía cạnh | Đánh giá toàn bình luận và dùng nhận định tổng kết nếu có. Gắn mixed khi các khía cạnh được đánh giá theo hai chiều. | “Hơi đắt, nhưng nước ngon và mình vẫn sẽ quay lại.” → Positive, mixed. |
| Rating cao, văn bản phàn nàn | Gán nhãn theo phàn nàn nếu đó là thái độ người viết thể hiện. Tình huống này nhằm minh họa nguyên tắc, rating nguồn được ẩn. | “Quán quá ồn, mình phải chuyển chỗ hai lần.” → Negative. |
| Rating thấp, văn bản khen | Gán nhãn theo lời khen nếu đó là thái độ người viết thể hiện. | “Nhân viên dễ thương, pha đúng vị mình thích.” → Positive. |
| Dẫn lời người khác | Gán nhãn theo thái độ người viết. Nếu người viết chỉ tường thuật rõ, có thể chọn Neutral. Nếu không rõ họ đang tường thuật hay đồng tình, chọn Uncertain. | “Bạn mình chê đắng, còn mình rất thích.” → Positive, với một quan điểm được dẫn lại. |
| Sắc thái yếu hoặc chủ thể mơ hồ | Đọc cả câu và ngữ cảnh. Các cụm “uống cũng được”, “tạm ổn” và “bình thường” có thể diễn đạt mô tả, chấp nhận nhẹ hoặc thất vọng. Dùng dấu hiệu trong phần còn lại của bình luận để xác định chiều. | “Tệ quá” đứng sau một đoạn khó xác định đối tượng → Uncertain. |

Nếu người viết tự nói đến sao hoặc điểm trong câu, vẫn đọc toàn văn và dựa vào nhận xét về trải nghiệm. Nếu câu chỉ ghi điểm và thiếu nhận xét, chọn Uncertain khi câu có liên quan nhưng thái độ qua văn bản chưa đủ rõ. Ghi `mixed_sentiment` theo cảm xúc của người viết; lời chê của người được trích dẫn không tự tạo cờ mixed.

## Phân biệt sắc thái nhẹ và lời đánh giá mơ hồ

| Kết quả | Ví dụ | Căn cứ |
|---|---|---|
| **Neutral** | “Quán phục vụ theo cách bình thường, gọi và nhận ly ở quầy.” | “Bình thường” dẫn vào mô tả quy trình. |
| **Positive yếu** | “Uống cũng được, vị vừa miệng, lần sau mình vẫn gọi.” | Lời khen nhẹ và ý định gọi lại. |
| **Negative nhẹ** | “Tạm ổn, nhưng ly này hơi nhạt, mình hơi thất vọng.” | Thất vọng rõ với cường độ nhẹ. |
| **Uncertain** | “Uống cũng được…” | Có tín hiệu đánh giá, nhưng có thể là chấp nhận hoặc thất vọng nhẹ. |

Ở câu phủ định, mỉa mai hoặc có nhiều khía cạnh, đọc đến hết câu và cân nhắc trọng tâm trước khi chọn nhãn. Ghi lý do nếu ngữ cảnh còn phù hợp với nhiều cách hiểu. Confidence phản ánh mức độ chắc chắn của người gán nhãn. Một nhận xét tiêu cực nhẹ vẫn có thể được gán với confidence cao nếu chiều cảm xúc rõ.

## Ghi kết quả

| Trường | Cách điền |
|---|---|
| `annotation_status` | `labeled` khi chọn một polarity, `uncertain` khi cần phân xử, `exclude` khi nội dung không thể dùng. Ô trống nghĩa là chưa xử lý. |
| `sentiment_label` | `Positive`, `Neutral` hoặc `Negative` khi trạng thái là `labeled`. Để trống khi dùng hai trạng thái còn lại. |
| `annotation_confidence` | `high` nếu bằng chứng rõ, `medium` nếu vẫn cần diễn giải ngữ cảnh, `low` nếu mơ hồ. Mức này mô tả độ chắc chắn về quyết định, không đo cường độ cảm xúc. |
| `mixed_sentiment` | `true` khi có bằng chứng khen và chê từ người viết; `false` khi đã đọc và không thấy cả hai chiều. Có thể bỏ trống nếu nội dung bị loại. |
| `uncertainty_reason` | Bắt buộc với `uncertain` hoặc `exclude`. Ghi ngắn gọn, ví dụ `balanced_mixed`, `sarcasm_ambiguous`, `target_unclear`, `emoji_ambiguous`, `insufficient_context`, `unreadable`, `spam`, `off_topic`. |
| `annotation_note` | Có thể dẫn cụm từ đã dùng làm bằng chứng hoặc ghi điều còn phân vân. |

Mỗi người dùng một bản CSV riêng, giữ nguyên ID, văn bản và phiên bản hướng dẫn. Chỉ chia sẻ file đã hoàn thành khi cả hai đã nộp vòng độc lập. Nếu dùng bảng tính, nhập CSV qua chức năng **Import** với UTF-8 và kiểu **Text** cho toàn bộ cột dữ liệu, để giữ nguyên các câu có xuống dòng hoặc bắt đầu bằng ký tự đặc biệt. Ghi câu hỏi của mình vào ghi chú và tiếp tục các dòng khác. Những câu bất đồng được phân xử sau khi hai lượt độc lập kết thúc.
