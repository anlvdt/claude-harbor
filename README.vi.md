# Claude Harbor

**Mỗi tài khoản một app Claude. Chuyển phiên Code đang làm khi cần đổi tài khoản.**

[Tải 0.5.4 cho Apple Silicon](https://github.com/anlvdt/claude-harbor/releases/tag/v0.5.4) · [English](README.md)

Cần macOS 14 trở lên, Command Line Tools và Claude Desktop. Bản này ký ad-hoc, chưa được Apple công chứng.

Chọn biểu tượng thùng rác ở cuối dòng. **Chỉ gỡ app, giữ hồ sơ** gỡ app trong `~/Applications`, các bản sao lưu app và lịch cập nhật. Nhấn **Cài lại** để tiếp tục. **Xóa vĩnh viễn** yêu cầu nhập đúng tên app và xóa cả dữ liệu riêng trên máy, không thể hoàn tác. Tệp dự án bên ngoài, cấu hình Magpie dùng chung, dữ liệu đám mây và bản đã chuyển sang hồ sơ khác vẫn được giữ.

Dùng **Chuyển** trên dòng tài khoản để chọn sẵn nguồn. Nút đổi chiều giữ từ khóa và xóa lựa chọn phiên. Dùng ↑ hoặc ↓ để chọn kết quả và kiểm tra chiều chuyển trước khi xác nhận. Menu Tài khoản hiển thị phím tắt ⌘1–⌘9 theo số thứ tự của từng app có thể mở.

- **Nhân bản Claude** (⌘N) tạo app trong `~/Applications` từ `/Applications/Claude.app`. Đăng nhập riêng trong app mới, mở Code và tạo phiên Local để khởi tạo hồ sơ.
- **Chuyển phiên** (⌘T) cho phép chọn nguồn, đích và một phiên đã lưu thuộc dự án. Kiểm tra tên, đường dẫn và thời điểm. Lưu công việc ở đích trước khi xác nhận. Harbor mở app đích để bạn chọn phiên và tiếp tục. Quá trình đang chạy, quyền truy cập và đăng nhập không đi theo phiên.
- Trong **Tài khoản → Nâng cao · Lịch sử một dự án**, chọn một dự án khi cần cả lịch sử và bộ nhớ của dự án đó. Không có thao tác sao chép toàn tài khoản. Các phiên không xác định được dự án và thư mục chung như Downloads bị loại. Chỉ hỗ trợ Claude Code local trên cùng máy.
- **Tự cập nhật** được bật riêng cho mỗi app đã cài. Harbor kiểm tra bản phát hành mỗi 30 phút khi máy hoạt động. Khi thấy **Đã tải**, lưu công việc rồi chọn **Thoát và cài** hoặc thoát app bằng ⌘Q. Đóng cửa sổ có thể vẫn để app chạy. Khi app thoát, Harbor yêu cầu macOS cài bản đã tải và thử lại sau mỗi 3 phút nếu bận. Harbor dùng bản chính thức đã xác minh trên máy nếu khớp, hoặc tải từ `downloads.claude.ai` rồi kiểm tra chữ ký Anthropic. Tắt công tắc để gỡ lịch của app tương ứng. Chọn **Cập nhật** để kiểm tra ngay.
- Chạy `python3 build.py` trên macOS có Command Line Tools để tạo ZIP ký ad-hoc. Các bản cài cũ ở dưới chỉ mô tả giao diện 0.4.0.

<details>
<summary>Tài liệu lưu trữ cho 0.4.0</summary>

[v0.4.0](https://github.com/anlvdt/claude-harbor/releases/tag/v0.4.0) · [English](README.md)

![Claude Harbor 0.4.0 bằng tiếng Anh ở chế độ sáng](docs/screenshots/claude-harbor-0.4.0-en-light.png)

Ảnh chụp giao diện tiếng Anh của AppKit v0.4.0 ngày 15/10/2026, dùng tài khoản và lịch sử minh họa. Chọn **Language / Ngôn ngữ → English** để dùng giao diện này.

<details>
<summary>Xem giao diện tối</summary>

![Claude Harbor 0.4.0 bằng tiếng Anh ở chế độ tối](docs/screenshots/claude-harbor-0.4.0-en-dark.png)

</details>

## Cách dùng

1. Cài Claude Desktop chính thức tại `/Applications/Claude.app`. Cần macOS 14+, Apple Silicon và Apple Command Line Tools (`xcode-select --install`).
2. Tải [ZIP v0.4.0 cho Apple Silicon](https://github.com/anlvdt/claude-harbor/releases/download/v0.4.0/Claude-Harbor-0.4.0-macOS-arm64.zip), giải nén rồi đặt **Claude Harbor.app** trong Applications.
3. Bấm **+ Thêm tài khoản**, đặt tên rồi đăng nhập trong bản Claude mới.
4. Mở tab **Code**, tạo một phiên **Local**, quay lại Harbor bấm **Làm mới**.
5. Khi có ít nhất hai profile sẵn sàng, chọn ô **Sync** ở các profile được phép chia sẻ lịch sử, rồi bấm **Đồng bộ đã chọn**. App chờ trả lời xong, đóng các app đang chạy, sao lưu và đồng bộ, xác minh kết quả rồi chỉ mở lại các app đã chạy trước đó. Nếu xác minh thất bại, các app vẫn đóng để bạn kiểm tra báo cáo.

**Mở / Mở tất cả** để chạy các tài khoản đồng thời. Menu **C≋** trên thanh menu giúp mở nhanh và đồng bộ. **Báo cáo & hoạt động** xem kết quả gần đây và mở thư mục báo cáo/bản sao lưu.

**v0.4.0 (build 4) đã phát hành.** Tình trạng clone hiển thị ngay tại profile; nút **Sửa** tạo lại app khi đã đóng các profile; **Kiểm tra → Phục hồi** xử lý giao dịch dở dang. Cửa sổ và menu bar cùng báo tiến trình, chỉ cho dừng lúc chờ trả lời. [Hướng dẫn release](docs/release-0.3.0.md) ghi rõ cách kiểm tra checksum, lựa chọn ký và giới hạn kiểm thử.

Giao diện mới co giãn theo cửa sổ và theo chế độ sáng/tối của macOS. Mỗi tài khoản có nhãn trạng thái, lựa chọn **Đồng bộ** và thao tác mở/sửa riêng; vùng đồng bộ giải thích rõ điều kiện còn thiếu. Form thêm tài khoản báo lỗi ngay tại trường tên và giữ nội dung nếu tạo thất bại. Phím tắt: **⌘N** thêm, **⌘O** mở tất cả, **⌘R** làm mới, **⌘I** kiểm tra và **⌘Return** đồng bộ.

Bản công khai v0.4.0 và build mặc định ký ad-hoc, chưa được Apple notarize; macOS có thể yêu cầu bạn cho phép mở app tải về. Giao diện hỗ trợ English và Tiếng Việt. Build 0.4.0 hỗ trợ tùy chọn Developer ID + hardened runtime và notarization bằng identity/profile Keychain có sẵn; máy chuẩn bị release không có identity hợp lệ hay metadata profile notarytool nên chưa kiểm thử luồng Apple thực tế.

**Nhập lịch sử…** chọn thư mục cấu hình Code chứa `projects`, tùy chọn metadata Desktop và xác nhận các tài khoản nhận. **Xác minh lịch sử** kiểm tra riêng tính nhất quán. Hai thao tác cần ít nhất một profile đã chọn và sẵn sàng, đóng các clone và xử lý lỗi chặn/phục hồi trước. Nhật ký hoạt động chỉ lưu thời gian, loại thao tác, kết quả và số lượng; báo cáo chi tiết có thể chứa thông tin riêng tư.

<img src="docs/screenshots/claude-harbor-0.4.0-en-add-account.png" alt="Form thêm tài khoản bằng tiếng Anh trong Claude Harbor 0.4.0" width="520">

<details>
<summary>Xem Reports & Activity bằng tiếng Anh</summary>

![Báo cáo và nhật ký bằng tiếng Anh trong Claude Harbor 0.4.0](docs/screenshots/claude-harbor-0.4.0-en-reports.png)

Ví dụ gồm kết quả đồng bộ, xác minh và các thao tác gần đây. Báo cáo chi tiết và bản sao lưu được giữ trên máy của bạn.

</details>

## Kiểm tra bản tải về

Bản 0.4.0 có **147 test Python**, test UI/backend và form Swift, cùng bộ test bản dịch đủ 16 mã lỗi backend. [CI macOS](https://github.com/anlvdt/claude-harbor/actions/workflows/ci.yml) build và kiểm tra app/ZIP/SHA256; release notes dẫn đến lần CI thành công dùng để tạo tệp phát hành.

Tải cả ZIP và [tệp SHA256](https://github.com/anlvdt/claude-harbor/releases/download/v0.4.0/Claude-Harbor-0.4.0-macOS-arm64.zip.sha256) vào cùng thư mục, rồi chạy:

```sh
shasum -a 256 -c Claude-Harbor-0.4.0-macOS-arm64.zip.sha256
```

Bộ thử headless tạo/sửa clone Claude thật và sync/xác minh dữ liệu mẫu, không mở Electron. Đã kiểm tra nâng cấp Harbor và trình xem báo cáo trên app đã cài. Đăng nhập, trả lời Code thật và mở lại clone sau repair vẫn cần kiểm thử thủ công.

## Chọn ngôn ngữ

Bản 0.4.0 hỗ trợ **English và Tiếng Việt**. Mở **Language / Ngôn ngữ → System, English hoặc Tiếng Việt** trên menu chính hoặc biểu tượng menu bar. System dùng ngôn ngữ macOS được hỗ trợ và chọn English nếu không có. Lựa chọn được lưu lại, áp dụng ngay khi app rảnh; cần kết thúc thao tác hoặc đóng hộp thoại trước khi đổi.

Tên tài khoản, nội dung hội thoại và báo cáo gốc giữ nguyên. Hộp thoại do macOS quản lý và lỗi hệ thống theo ngôn ngữ macOS. Khi đổi ngôn ngữ, thông báo gần nhất giữ nguyên bản gốc để không che mất cảnh báo đang có.

## Đã hỗ trợ

- Mỗi bản Claude có dữ liệu đăng nhập riêng.
- Đồng bộ transcript và đăng ký phiên giữa các profile đã chọn để hiện trong sidebar Code.
- Nhập lịch sử local cũ/đã lưu trữ theo nguồn và đích được chỉ định rõ ràng.
- Giữ nhiều nhánh nếu hội thoại được tiếp tục khác nhau giữa các tài khoản.
- Journal bền vững, sao lưu và phục hồi giao dịch dở dang trước khi ghi tiếp.
- **Kiểm tra** clone/profile và repair có chủ đích sau khi Claude Desktop đổi phiên bản.
- Profile chưa đăng nhập / chưa mở Code được báo chờ; các profile khác vẫn đồng bộ.

Đã đối chiếu thực tế **3.146 nhóm phiên ở ba profile**, không thiếu bản sao và không khác nội dung hội thoại trong phạm vi đã đồng bộ.

## Giới hạn

Chỉ đồng bộ **Code local trên cùng máy** của các profile đã chọn. Chưa hỗ trợ Chat web, Cowork, cloud hoặc nhiều máy; không tự khôi phục transcript đã xóa hay trên ổ chưa kết nối. Cần đóng các bản Claude trong lúc ghi đồng bộ. Sau khi Claude Desktop đổi phiên bản, dùng **Kiểm tra** rồi repair từng clone đã đóng nếu cần.

Preset Magpie là cấu hình gateway local đã kiểm chứng, chưa phải trình cấu hình API/model bất kỳ. Model cụ thể phụ thuộc routing của Magpie.

[Chi tiết cài đặt, build và dữ liệu](README.md) · [Cách đồng bộ](docs/session-sync.md).

Mã nguồn MIT. Đây là công cụ cộng đồng độc lập, không phải sản phẩm chính thức của Anthropic.

</details>
