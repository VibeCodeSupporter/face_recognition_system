"""Generate professional QA Test Case & Execution Report Excel workbook for FaceAccess.

Run:
    python backend/scripts/generate_test_report.py
"""

from __future__ import annotations

from pathlib import Path
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
OUTPUT_PATH = ROOT_DIR / "docs" / "testing" / "FaceAccess_Test_Cases_Report.xlsx"

# Color palette (Professional Sky Blue + Slate + Status semantic colors)
NAVY_FILL = PatternFill("solid", fgColor="0F172A")
HEADER_FILL = PatternFill("solid", fgColor="0284C7")
SUBHEADER_FILL = PatternFill("solid", fgColor="E0F2FE")
ALT_ROW_FILL = PatternFill("solid", fgColor="F8FAFC")
WHITE_FILL = PatternFill("solid", fgColor="FFFFFF")

PASS_FILL = PatternFill("solid", fgColor="DCFCE7")
PASS_FONT = Font(name="Segoe UI", size=10, bold=True, color="166534")

FAIL_FILL = PatternFill("solid", fgColor="FEE2E2")
FAIL_FONT = Font(name="Segoe UI", size=10, bold=True, color="991B1B")

MANUAL_FILL = PatternFill("solid", fgColor="FEF9C3")
MANUAL_FONT = Font(name="Segoe UI", size=10, bold=True, color="854D0E")

TITLE_FONT = Font(name="Segoe UI", size=15, bold=True, color="FFFFFF")
HEADER_FONT = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
SECTION_FONT = Font(name="Segoe UI", size=11, bold=True, color="0369A1")
BODY_FONT = Font(name="Segoe UI", size=10, color="1E293B")
BOLD_FONT = Font(name="Segoe UI", size=10, bold=True, color="0F172A")

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


BACKEND_CASES = [
    ("BE-AUTH-01", "Health & DB", "Kiểm tra kết nối hệ thống và Supabase", "Critical",
     "Backend đang chạy và có kết nối Supabase",
     "1. Gửi GET /api/v1/health kèm header x-api-key hợp lệ",
     "x-api-key: <BACKEND_API_KEY>",
     "HTTP 200 OK; data = {status: 'ok', database: 'connected'}",
     "PASS", "Đã kiểm chứng qua pytest (test_real_health)."),

    ("BE-AUTH-02", "Auth", "Chặn truy cập API khi thiếu hoặc sai xác thực", "Critical",
     "Không truyền header xác thực hoặc truyền sai key",
     "1. Gửi GET /api/v1/users không có header\n2. Gửi GET /api/v1/users với x-api-key='invalid'",
     "x-api-key: invalid",
     "HTTP 401 UNAUTHORIZED cho cả 2 trường hợp",
     "PASS", "Đã kiểm chứng qua pytest (test_authentication)."),

    ("BE-AUTH-03", "Auth", "Đăng nhập tài khoản admin cấp cao", "Critical",
     "Tài khoản admin tồn tại trong admins.json",
     "1. Gửi POST /api/v1/auth/login với tài khoản admin\n2. Kiểm tra JWT token và danh sách permissions",
     '{"username": "admin", "password": "admin123"}',
     "HTTP 200 OK; role='admin', permissions=['*']",
     "PASS", "Đã kiểm chứng qua pytest (test_rbac_and_logs)."),

    ("BE-AUTH-04", "Auth", "Đăng nhập tài khoản operator", "Critical",
     "Tài khoản operator tồn tại trong admins.json",
     "1. Gửi POST /api/v1/auth/login với tài khoản operator\n2. Gọi GET /api/v1/auth/me bằng Bearer token",
     '{"username": "operator", "password": "operator123"}',
     "HTTP 200 OK; role='operator', trả về đúng danh sách permissions",
     "PASS", "Đã kiểm chứng qua pytest (test_rbac_and_logs)."),

    ("BE-AUTH-05", "Auth", "Đăng nhập sai mật khẩu", "High",
     "Backend đang chạy",
     "1. Gửi POST /api/v1/auth/login với mật khẩu sai",
     '{"username": "admin", "password": "wrong_password"}',
     "HTTP 401 INVALID_CREDENTIALS",
     "PASS", "Trả về thông báo tiếng Việt hợp lệ."),

    ("BE-RBAC-01", "RBAC", "Operator xem và tìm kiếm tất cả danh mục cho phép", "High",
     "Đã đăng nhập tài khoản operator",
     "1. Gọi GET /users, /devices, /registration-sessions, /access-logs, /deletion-history với Bearer token của operator",
     "Authorization: Bearer <operator_token>",
     "Tất cả đều trả về HTTP 200 OK",
     "PASS", "Đã kiểm chứng qua pytest (test_rbac_and_logs)."),

    ("BE-RBAC-02", "RBAC", "Operator thêm mới Face Embedding cho người chưa có dữ liệu", "Critical",
     "User chưa có bản ghi trong face_embeddings",
     "1. Đăng nhập operator\n2. Gửi PUT /api/v1/users/{id}/face-embedding",
     "Vector hợp lệ 512 chiều",
     "HTTP 200 OK; lưu embedding thành công",
     "PASS", "Đã kiểm chứng qua pytest (test_rbac_and_logs)."),

    ("BE-RBAC-03", "RBAC", "Chặn Operator ghi đè Face Embedding đã tồn tại", "Critical",
     "User đã có bản ghi trong face_embeddings",
     "1. Đăng nhập operator\n2. Gửi PUT /api/v1/users/{id}/face-embedding lên user đã có vector",
     "Vector mới 512 chiều",
     "HTTP 403 FORBIDDEN (không cho phép ghi đè)",
     "PASS", "Đã kiểm chứng qua pytest (test_rbac_and_logs)."),

    ("BE-RBAC-04", "RBAC", "Chặn Operator thực hiện các thao tác sửa/xóa nhạy cảm", "Critical",
     "Đã đăng nhập tài khoản operator",
     "1. Gửi PATCH/DELETE /users/{id}, DELETE /face-embedding, POST/PATCH/DELETE /devices, PATCH/DELETE /sessions, DELETE /access-logs, DELETE /deletion-history",
     "Authorization: Bearer <operator_token>",
     "Tất cả trả về HTTP 403 FORBIDDEN",
     "PASS", "Đã kiểm chứng qua pytest (test_rbac_and_logs)."),

    ("BE-RBAC-05", "RBAC", "Kiểm tra test tự động phân quyền operator sau khi bạn mở thêm quyền", "Medium",
     "Bạn vừa thêm 'users:create' và 'sessions:create' vào backend/app/rbac.py",
     "1. Chạy pytest backend/tests/test_rbac_and_logs.py",
     "ROLE_OPERATOR có users:create, sessions:create",
     "Test case cũ kỳ vọng 403 cho POST /users nhưng thực tế trả 201 theo cấu hình mới",
     "FAIL", "Lưu ý QA: Test script test_rbac_and_logs.py viết trước khi bạn mở thêm quyền cho operator nên cần cập nhật lại assertion nếu giữ 2 quyền này."),

    ("BE-RBAC-06", "RBAC", "Admin cấp cao thực hiện đầy đủ CRUD và xóa dữ liệu", "Critical",
     "Đã đăng nhập tài khoản admin",
     "1. Tạo/sửa/xóa User\n2. Ghi đè/xóa Embedding\n3. Xóa Session & Access Log",
     "Authorization: Bearer <admin_token>",
     "Tất cả thao tác thành công (200/201/204)",
     "PASS", "Đã kiểm chứng qua pytest (test_rbac_and_logs)."),

    ("BE-VAL-01", "Validation", "Kiểm tra body JSON null và thiếu trường bắt buộc", "High",
     "Backend đang chạy",
     "1. Gửi body 'null' vào POST/PATCH /users, /devices\n2. Gửi thiếu user_code, device_code, user_id, device_id",
     "Body: null hoặc thiếu field required",
     "HTTP 400 VALIDATION_ERROR kèm details chỉ rõ path lỗi",
     "PASS", "Đã kiểm chứng 9/9 case trong test_null_requests.py."),

    ("BE-VAL-02", "Validation", "Kiểm tra JSON lỗi cú pháp và giới hạn 128 KB", "Medium",
     "Backend đang chạy",
     "1. Gửi raw '{bad-json'\n2. Gửi payload lớn hơn 128 KB (140,000 ký tự)",
     "Payload > 128 KB",
     "HTTP 400 INVALID_JSON và HTTP 413 BODY_TOO_LARGE",
     "PASS", "Đã kiểm chứng trong test_integration.py."),

    ("BE-VAL-03", "Validation", "Kiểm tra giới hạn độ dài image_url (Base64)", "High",
     "DTO FaceEmbeddingPut đã nâng text(100000)",
     "1. Chạy script demo_upload_face_image.py gửi ảnh JPEG Base64 (~5.4 KB)",
     "data:image/jpeg;base64,... (5435 ký tự)",
     "HTTP 200 OK; lưu được chuỗi Base64 vào DB",
     "PASS", "Đã kiểm chứng encode ảnh NV002/front.png (5435 ký tự) & DTO text(100000)."),

    ("BE-SESS-01", "Sessions & WS", "Tạo phiên mới bắn trigger WebSocket cho thiết bị và Portal", "Critical",
     "Thiết bị & Portal đang kết nối WebSocket",
     "1. Kết nối WS /ws/devices/{id} và /ws/portal\n2. Gọi POST /registration-sessions",
     '{"user_id": "<uuid>", "device_id": "<uuid>"}',
     "HTTP 201; Device nhận NEW_REGISTRATION_SESSION, Portal nhận SESSION_CREATED",
     "PASS", "Đã kiểm chứng trong test_simulation.py."),

    ("BE-SESS-02", "Sessions & WS", "Giới hạn tối đa 10 phiên pending cho 1 thiết bị", "High",
     "Thiết bị đã có sẵn 10 phiên pending",
     "1. Tạo liên tiếp 10 phiên pending\n2. Tạo thêm phiên thứ 11",
     "11 phiên cho cùng 1 device_id",
     "10 phiên đầu 201; phiên thứ 11 trả HTTP 429 DEVICE_QUEUE_FULL",
     "PASS", "Đã kiểm chứng trong test_simulation.py và SQL trigger."),

    ("BE-SESS-03", "Sessions", "Chặn tạo phiên nếu người dùng đã có Face Embedding", "Critical",
     "User đã có dữ liệu trong face_embeddings",
     "1. Gọi POST /registration-sessions cho user đã có embedding",
     '{"user_id": "<registered_uuid>", "device_id": "<uuid>"}',
     "HTTP 409 USER_ALREADY_REGISTERED",
     "PASS", "Đã kiểm chứng trên Backend và trigger PostgreSQL."),

    ("BE-SESS-04", "Sessions", "Chặn tạo phiên trùng lặp khi user đang có phiên pending", "High",
     "User đang có 1 phiên pending chưa hết hạn",
     "1. Gọi POST /registration-sessions lần 2 cho cùng user đó",
     '{"user_id": "<pending_user_uuid>", "device_id": "<uuid>"}',
     "HTTP 409 USER_HAS_PENDING_SESSION",
     "PASS", "Đã kiểm chứng qua API & trigger SQL."),

    ("BE-SESS-05", "Sessions", "Có Face Embedding xong tự động hoàn tất & xóa phiên pending", "Critical",
     "User đang có 1 phiên pending",
     "1. Gửi PUT /users/{id}/face-embedding\n2. Gọi GET /registration-sessions/{session_id}\n3. Kiểm tra /deletion-history",
     "Vector 512D hợp lệ",
     "Phiên tự hoàn tất & xóa khỏi bảng active (GET trả 404); có bản ghi trong deletion_history; WS bắn SESSION_FINALIZED",
     "PASS", "Đã kiểm chứng trong test_simulation.py & test_rbac_and_logs.py."),

    ("BE-LOG-01", "Access Logs", "Gửi Access Log granted bằng user_code và denied với null user", "Critical",
     "Thiết bị tồn tại; user_code NV002 tồn tại",
     "1. Gửi POST /access-logs với user_id='NV002', result='granted'\n2. Gửi POST /access-logs với user_id=null, result='denied'",
     "user_id='NV002' / null",
     "Cả 2 trả 201; NV002 tự phân giải sang UUID; bắn WS NEW_ACCESS_LOG",
     "PASS", "Đã kiểm chứng với Backend & WebSocket portal."),

    ("BE-LOG-02", "Access Logs", "Kiểm tra Idempotency khi thiết bị offline đồng bộ lại", "Critical",
     "Log có sẵn id UUID trong DB",
     "1. Gửi lại cùng JSON với id cũ\n2. Gửi lại cùng id nhưng sửa result/confidence",
     "Same UUID + same/different body",
     "Trùng dữ liệu -> HTTP 200 (không tạo bản ghi mới); Khác dữ liệu -> HTTP 409 LOG_ID_CONFLICT",
     "PASS", "Đã kiểm chứng trong test_simulation.py."),

    ("BE-LOG-03", "Access Logs", "Truy vấn lịch sử truy cập theo khoảng thời gian", "High",
     "Có log ở nhiều khung giờ/ngày khác nhau",
     "1. Gọi GET /access-logs?start_time=...&end_time=...\n2. Gọi với start_time > end_time",
     "start_time=10:00+07:00, end_time=10:59+07:00",
     "Trả đúng các log trong khoảng giờ; start > end trả 400 VALIDATION_ERROR",
     "PASS", "Đã kiểm chứng cả Mock DB & Supabase thật."),

    ("BE-LOG-04", "Access Logs", "Xóa lịch sử truy cập theo giờ / ngày / tháng", "Critical",
     "Đăng nhập quyền admin; có dữ liệu log ở các mốc thời gian",
     "1. Gọi DELETE /access-logs?start_time=...&end_time=... theo giờ, ngày, tháng",
     "Khung giờ/ngày/tháng chuẩn +07:00",
     "HTTP 200 trả về deleted_count chính xác; bắn WS LOGS_DELETED & DELETION_HISTORY_CREATED",
     "PASS", "Đã kiểm chứng trong test_rbac_and_logs.py."),

    ("BE-DEL-01", "Deletion History", "Lưu vết đầy đủ khi xóa User, Device, Session, Access Log", "High",
     "Thực hiện các thao tác xóa qua API",
     "1. Xóa User, Device, Session, Access Log\n2. Gọi GET /api/v1/deletion-history?entity_type=...",
     "entity_type = user/device/session/access_log",
     "Hiển thị đủ bản ghi, lý do xóa, người thực hiện và snapshot dữ liệu gốc",
     "PASS", "Đã kiểm chứng trong test_rbac_and_logs.py."),
]

FRONTEND_CASES = [
    ("FE-BUILD-01", "Build & Lint", "Kiểm tra mã nguồn Frontend (oxlint) và build production", "Critical",
     "Đã cài node_modules trong web_portal",
     "1. Chạy npm run lint\n2. Chạy npm run build",
     "web_portal/",
     "0 lỗi lint; build thành công ra thư mục dist/",
     "PASS", "Đã kiểm chứng thực tế: 0 errors, build 1.52s."),

    ("FE-AUTH-01", "Auth & Layout", "Đăng nhập tài khoản admin cấp cao trên Web Portal", "Critical",
     "Backend đang chạy; mở trang /#/login",
     "1. Nhập admin / admin123\n2. Bấm Đăng nhập hệ thống\n3. Quan sát góc trên bên phải Header",
     "admin / admin123",
     "Chuyển vào Dashboard; hiển thị tên và badge vàng 'Cấp cao · Toàn quyền'",
     "MANUAL", "Thực hiện kiểm thử trực tiếp trên trình duyệt."),

    ("FE-AUTH-02", "Auth & Layout", "Đăng nhập tài khoản operator trên Web Portal", "Critical",
     "Backend đang chạy; mở trang /#/login",
     "1. Nhập operator / operator123\n2. Bấm Đăng nhập hệ thống\n3. Quan sát badge vai trò trên Header",
     "operator / operator123",
     "Chuyển vào Dashboard; hiển thị badge xanh 'Vận hành · Xem & Embedding'",
     "MANUAL", "Thực hiện kiểm thử trực tiếp trên trình duyệt."),

    ("FE-AUTH-03", "Auth & Layout", "Đăng nhập sai mật khẩu / để trống trường", "High",
     "Mở trang /#/login",
     "1. Để trống username/password và bấm Đăng nhập\n2. Nhập sai password",
     "admin / sai_mat_khau",
     "Validate form báo đỏ khi trống; hiện Alert lỗi tiếng Việt khi sai mật khẩu",
     "MANUAL", "Kiểm tra giao diện thông báo lỗi."),

    ("FE-AUTH-04", "Auth & Layout", "Giữ nguyên phiên đăng nhập và quyền khi bấm F5", "High",
     "Đã đăng nhập bằng admin hoặc operator",
     "1. Mở một trang bất kỳ (VD: Lịch sử truy cập)\n2. Bấm F5 tải lại trình duyệt",
     "F5 / Reload",
     "Không bị đẩy ra Login; giữ đúng vai trò và nút bấm theo quyền",
     "MANUAL", "Kiểm tra sessionStorage + /auth/me."),

    ("FE-AUTH-05", "Profile", "Cập nhật họ tên và đổi mật khẩu trong Hồ sơ Quản trị viên", "Medium",
     "Đã đăng nhập",
     "1. Bấm vào tên tài khoản ở Header\n2. Đổi họ tên / mật khẩu mới -> Lưu thay đổi\n3. Đăng xuất và đăng nhập lại bằng mật khẩu mới",
     "Mật khẩu mới >= 6 ký tự",
     "Cập nhật thành công; giữ nguyên role cũ; đăng nhập lại bằng mật khẩu mới OK",
     "MANUAL", "Test cho cả admin và operator."),

    ("FE-USER-01", "Users", "Tìm kiếm và lọc đa chiều danh sách người dùng", "High",
     "Có danh sách nhân viên nhiều phòng ban",
     "1. Gõ tên / mã NV / email vào ô tìm kiếm\n2. Chọn lọc Trạng thái, Phòng ban, Chức danh\n3. Bấm Xóa lọc",
     "Từ khóa: 'NV002', phòng ban, trạng thái",
     "Bảng lọc chính xác ngay lập tức; bộ đếm 'Hiển thị X / Y' cập nhật đúng",
     "MANUAL", "Kiểm tra tìm tiếng Việt có dấu / không dấu."),

    ("FE-USER-02", "Users RBAC", "Kiểm tra ẩn/hiện nút thao tác theo quyền của Operator", "Critical",
     "Đăng nhập bằng operator",
     "1. Vào mục Người dùng\n2. Kiểm tra các nút ở góc phải và cột Thao tác",
     "Role: operator",
     "Ẩn nút Sửa và Xóa người dùng; chỉ giữ Xem chi tiết và Vector khuôn mặt (nếu mở users:create thì hiện Thêm mới)",
     "MANUAL", "Đối chiếu với cấu hình trong rbac.py."),

    ("FE-EMB-01", "Face Modal", "Hiển thị ảnh Base64 và bố cục 2 cột khi đã có khuôn mặt", "High",
     "Đã chạy demo_upload_face_image.py cho user (VD: NV002)",
     "1. Vào Người dùng -> bấm biểu tượng mặt cười ở dòng NV002\n2. Bấm vào ảnh để phóng to",
     "User đã có embedding + image_url Base64",
     "Hiển thị 2 cột cân đối (ảnh 170x170 bên trái, bảng tóm tắt bên phải); ẩn chuỗi JSON/Base64 thô; phóng to ảnh nét",
     "MANUAL", "Kiểm tra với cả quyền admin và operator."),

    ("FE-EMB-02", "Face Modal", "Hiển thị gọn gàng cho người chưa có dữ liệu khuôn mặt", "High",
     "Chọn user đầu tiên hoặc user chưa có embedding",
     "1. Bấm biểu tượng mặt cười ở user chưa đăng ký khuôn mặt",
     "User chưa có bản ghi face_embeddings",
     "Hiển thị khung 2 cột placeholder 'Chưa có ảnh khuôn mặt' + trạng thái Chưa đăng ký; form JSON ẩn trong Collapse",
     "MANUAL", "Đảm bảo không nháy form cũ khi đang tải."),

    ("FE-EMB-03", "Face Modal", "Chặn Operator sửa/xóa embedding đã tồn tại trên UI", "Critical",
     "Đăng nhập operator; mở modal của user đã có embedding",
     "1. Mở FaceEmbeddingModal của user đã có mặt",
     "Role: operator",
     "Ẩn nút Xóa dữ liệu & Lưu thay đổi; hiện thông báo chỉ cho phép xem",
     "MANUAL", "Đảm bảo an toàn dữ liệu khuôn mặt."),

    ("FE-DEV-01", "Devices", "Tìm kiếm thiết bị theo tên, mã hoặc vị trí lắp đặt", "High",
     "Có từ 2 thiết bị trở lên",
     "1. Gõ một phần tên thiết bị (VD: 'Cửa chính') hoặc mã vào ô tìm kiếm\n2. Lọc Online/Offline",
     "Từ khóa không dấu / có dấu",
     "Tìm thấy thiết bị khớp mà không cần gõ chính xác toàn bộ mã",
     "MANUAL", "Kiểm tra thêm nút Xóa lọc."),

    ("FE-DEV-02", "Devices RBAC", "Admin thêm mới thiết bị nhận device_token; Operator chỉ xem", "High",
     "Test lần lượt bằng admin và operator",
     "1. Admin: bấm Thêm thiết bị -> điền thông tin -> Lưu\n2. Operator: vào mục Thiết bị",
     "device_code, name, settings",
     "Admin tạo xong hiện popup device_token; Operator không thấy nút Thêm/Sửa/Xóa",
     "MANUAL", "Kiểm tra tab Devices."),

    ("FE-SESS-01", "Sessions", "Tạo phiên đăng ký mới và nhận trigger trên thiết bị", "Critical",
     "Mở song song Web Portal và attendance_app",
     "1. Trên Web, vào Phiên đăng ký -> Tạo phiên mới cho nhân viên chưa có mặt\n2. Quan sát attendance_app",
     "User active chưa có embedding",
     "Tạo phiên thành công; attendance_app tự bật tab Register và hiện tên người cần đăng ký",
     "MANUAL", "Test luồng E2E Web <-> Device."),

    ("FE-SESS-02", "Sessions", "Chặn tạo phiên cho nhân viên đã có Face Embedding", "Critical",
     "Chọn nhân viên đã có dữ liệu khuôn mặt",
     "1. Bấm Tạo phiên mới -> chọn nhân viên đã có embedding -> Tạo phiên",
     "User đã có embedding",
     "Hiển thị thông báo lỗi: 'Người dùng này đã đăng ký khuôn mặt trong hệ thống...'",
     "MANUAL", "Ngăn chặn ghi đè khuôn mặt trái phép."),

    ("FE-SESS-03", "Sessions", "Tự động hoàn tất và xóa phiên trên Web sau khi chụp đủ 5 góc", "Critical",
     "Đang có phiên pending cho NV chưa có mặt",
     "1. Trên attendance_app, chọn người đó và chụp đủ 5 tư thế\n2. Quan sát tab Phiên đăng ký trên Web (không bấm F5)",
     "5 pose khuôn mặt",
     "Phiên biến mất khỏi danh sách active trên Web và xuất hiện trong tab Lịch sử đã xóa",
     "MANUAL", "Kiểm tra cập nhật realtime WebSocket."),

    ("FE-LOG-01", "Access Logs", "Nhận diện khuôn mặt cập nhật Access Log realtime (không F5)", "Critical",
     "Mở sẵn trang Lịch sử truy cập trên Web; mở camera trên attendance_app",
     "1. Đưa mặt nhân viên đã đăng ký vào camera attendance_app\n2. Quan sát bảng Lịch sử truy cập trên Web",
     "Nhân viên đã đăng ký",
     "Dòng nhật ký mới (Avatar + Tên + Mã NV + độ tin cậy) tự chèn lên đầu bảng ngay lập tức",
     "MANUAL", "Kiểm tra cả trường hợp Người lạ (Từ chối)."),

    ("FE-LOG-02", "Access Logs", "Truy xuất lịch sử truy cập theo khoảng thời gian & bộ lọc", "High",
     "Có dữ liệu log ở nhiều ngày/giờ khác nhau",
     "1. Chọn khoảng thời gian trên RangePicker (hoặc chọn nhanh 'Hôm nay', '7 ngày qua')\n2. Kết hợp lọc Nhân viên / Thiết bị / Kết quả",
     "Khoảng thời gian UTC+7",
     "Bảng hiển thị đúng các sự kiện nằm trong khoảng thời gian và bộ lọc đã chọn",
     "MANUAL", "Kiểm tra cả nút Xóa lọc."),

    ("FE-LOG-03", "Access Logs", "Xuất báo cáo CSV theo khoảng thời gian đang lọc", "High",
     "Đang lọc danh sách log có dữ liệu",
     "1. Bấm nút 'Truy xuất CSV'\n2. Mở file .csv tải về bằng Microsoft Excel",
     "File lich_su_truy_cap_*.csv",
     "Tải file thành công; tiếng Việt có dấu hiển thị chuẩn (UTF-8 BOM), đúng dữ liệu đang lọc",
     "MANUAL", "Test cho cả admin và operator."),

    ("FE-LOG-04", "Access Logs", "Admin xóa lịch sử truy cập theo Giờ / Ngày / Tháng", "Critical",
     "Đăng nhập admin; có log thử nghiệm",
     "1. Bấm nút đỏ 'Xóa lịch sử'\n2. Lần lượt chọn chế độ Theo giờ, Theo ngày, Theo tháng\n3. Kiểm tra dòng preview thời gian và bấm Xác nhận xóa",
     "Chế độ hour / day / month",
     "Xóa đúng số lượng bản ghi trong khung giờ/ngày/tháng UTC+7; bảng tự làm mới; ghi nhận vào tab Lịch sử đã xóa",
     "MANUAL", "Operator phải không nhìn thấy nút 'Xóa lịch sử'."),

    ("FE-DEL-01", "Deletion History", "Theo dõi các đối tượng đã xóa ở tab 'Lịch sử đã xóa'", "High",
     "Đã thực hiện xóa User/Device/Session/Access Log trước đó",
     "1. Chọn menu 'Lịch sử đã xóa'\n2. Lọc theo từng loại đối tượng và gõ tìm kiếm\n3. Bấm biểu tượng mắt để xem chi tiết Snapshot",
     "Loại: user / device / session / access_log",
     "Hiển thị đúng thời gian xóa, lý do, người thực hiện và JSON dữ liệu gốc trước khi xóa",
     "MANUAL", "Kiểm tra thêm tính năng Dọn sạch nhật ký ở quyền admin."),
]

GUIDE_ROWS = [
    ("1. NGUYÊN TẮC LẬP TEST CASE CHUẨN QA",
     "Một Test Case chuyên nghiệp luôn trả lời 4 câu hỏi: Kiểm tra cái gì? Cần điều kiện gì? Làm các bước nào? Kết quả đúng là gì?\n"
     "• Happy Path (Luồng chuẩn): Nhập dữ liệu hợp lệ, thao tác đúng quy trình (VD: tạo phiên -> chụp 5 góc -> hoàn tất).\n"
     "• Negative Testing (Luồng lỗi): Nhập sai mật khẩu, thiếu trường bắt buộc, gửi JSON lỗi, quá 128KB.\n"
     "• Boundary Value (Giá trị biên): Giới hạn tối đa 10 phiên chờ trên 1 thiết bị (test phiên thứ 10 đạt, thứ 11 bị chặn); khoảng thời gian 00:00:00 đến 23:59:59.\n"
     "• Security & RBAC (Bảo mật & Phân quyền): Dùng tài khoản operator cố tình gọi API của admin qua F12/Postman/curl để đảm bảo Backend vẫn chặn 403 chứ không chỉ ẩn nút trên Frontend.\n"
     "• Realtime & Sync: Mở 2 màn hình song song (Web Portal + attendance_app) để kiểm chứng WebSocket không cần F5."),

    ("2. CÁCH CHẠY TEST TỰ ĐỘNG BACKEND (PYTEST)",
     "Mở PowerShell tại thư mục gốc dự án (e:\\Personal_Documents\\face_recognition_system) và chạy:\n"
     "  $env:PYTHONPATH=\"backend\"\n"
     "  pytest backend/tests/test_simulation.py backend/tests/test_null_requests.py backend/tests/test_commands.py -v\n"
     "• Chạy test RBAC & xóa log: pytest backend/tests/test_rbac_and_logs.py -v\n"
     "  (Lưu ý: Bạn vừa thêm quyền users:create và sessions:create cho operator nên cần cập nhật lại kỳ vọng trong test_rbac_and_logs.py nếu muốn giữ 2 quyền đó).\n"
     "• Chạy kiểm tra API thật (Swagger): Khởi động python backend/run.py rồi mở http://127.0.0.1:5000/docs để thử trực tiếp từng endpoint."),

    ("3. CÁCH TEST FRONTEND NHƯ TESTER CHUYÊN NGHIỆP",
     "1. Mở F12 (DevTools) -> Tab Console và Network trước khi bấm nút để bắt mọi lỗi JS ngầm hoặc HTTP 4xx/5xx.\n"
     "2. Tab Network -> chọn WS (WebSockets) để kiểm tra kết nối ws://127.0.0.1:5000/api/v1/ws/portal có trạng thái 101 Switching Protocols và nhận frame JSON khi quẹt mặt hay không.\n"
     "3. Test phân quyền trên 2 trình duyệt / 2 cửa sổ ẩn danh khác nhau (1 cửa sổ đăng nhập admin, 1 cửa sổ đăng nhập operator).\n"
     "4. Test Responsive: Kéo nhỏ cửa sổ trình duyệt hoặc bật chế độ Mobile/Tablet trong F12 để kiểm tra bảng và modal không bị tràn chữ.\n"
     "5. Sau khi sửa code Frontend: luôn chạy 'cd web_portal; npm run lint; npm run build' để đảm bảo 0 lỗi trước khi nghiệm thu."),

    ("4. QUY TRÌNH GHI NHẬN LỖI (BUG REPORT TEMPLATE)",
     "Khi phát hiện một Test Case bị FAIL, Tester cần ghi lại đủ 5 thông tin để Dev sửa nhanh:\n"
     "• [Bug ID] + Tên lỗi ngắn gọn (VD: BUG-01: Nút Xóa lịch sử vẫn hiện với operator)\n"
     "• Mức độ nghiêm trọng (Severity): Critical (chết app/lộ bảo mật) / High (sai nghiệp vụ) / Medium / Low (lỗi giao diện nhẹ)\n"
     "• Các bước tái hiện (Steps to reproduce): Ghi chính xác từng cú click, tài khoản đang dùng, dữ liệu đã nhập\n"
     "• Kết quả thực tế vs Mong đợi + Ảnh chụp màn hình / Mã request_id trong thông báo lỗi của Backend."),
]


def style_range(ws, row_idx, max_col, fill=None, font=None, align=None):
    for col in range(1, max_col + 1):
        cell = ws.cell(row=row_idx, column=col)
        if fill:
            cell.fill = fill
        if font:
            cell.font = font
        if align:
            cell.alignment = align
        cell.border = THIN_BORDER


def build_case_sheet(wb, title: str, subtitle: str, cases: list[tuple]):
    ws = wb.create_sheet(title=title)
    ws.views.sheetView[0].showGridLines = True

    # Title banner
    ws.merge_cells("A1:K1")
    ws["A1"] = subtitle
    ws["A1"].fill = NAVY_FILL
    ws["A1"].font = TITLE_FONT
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 34

    ws.merge_cells("A2:K2")
    ws["A2"] = "Dự án: FaceAccess | Môi trường: Backend FastAPI + Supabase + Web Portal React + Edge App"
    ws["A2"].fill = SUBHEADER_FILL
    ws["A2"].font = SECTION_FONT
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 22

    headers = [
        "STT",
        "Test ID",
        "Module",
        "Tên Test Case",
        "Độ ưu tiên",
        "Điều kiện tiên quyết",
        "Các bước thực hiện",
        "Dữ liệu đầu vào",
        "Kết quả mong đợi",
        "Trạng thái",
        "Kết quả thực tế / Ghi chú",
    ]
    header_row = 4
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=header_row, column=col_idx, value=h)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER
    ws.row_dimensions[header_row].height = 28

    for idx, case in enumerate(cases, 1):
        r = header_row + idx
        row_values = [idx, *case]
        fill = ALT_ROW_FILL if idx % 2 == 0 else WHITE_FILL
        for col_idx, val in enumerate(row_values, 1):
            cell = ws.cell(row=r, column=col_idx, value=val)
            cell.fill = fill
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            horiz = "center" if col_idx in {1, 2, 5, 10} else "left"
            cell.alignment = Alignment(horizontal=horiz, vertical="top", wrap_text=True)

            if col_idx == 2:
                cell.font = BOLD_FONT
            elif col_idx == 10:
                if val == "PASS":
                    cell.fill = PASS_FILL
                    cell.font = PASS_FONT
                elif val == "FAIL":
                    cell.fill = FAIL_FILL
                    cell.font = FAIL_FONT
                else:
                    cell.fill = MANUAL_FILL
                    cell.font = MANUAL_FONT

        # Dynamic height based on longest multi-line cell
        max_lines = max(str(v).count("\n") + max(1, len(str(v)) // 38) for v in row_values)
        ws.row_dimensions[r].height = max(32, min(110, max_lines * 15 + 8))

    widths = [6, 14, 16, 30, 12, 26, 38, 26, 36, 13, 38]
    for col_idx, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = w

    ws.freeze_panes = "A5"
    ws.auto_filter.ref = f"A4:K{header_row + len(cases)}"
    return header_row + 1, header_row + len(cases)


def build_summary_sheet(wb, be_range: tuple[int, int], fe_range: tuple[int, int]):
    ws = wb.active
    ws.title = "Tong_Quan"
    ws.views.sheetView[0].showGridLines = True

    ws.merge_cells("A1:F1")
    ws["A1"] = "BÁO CÁO TỔNG HỢP KIỂM THỬ HỆ THỐNG FACEACCESS (QA REPORT)"
    ws["A1"].fill = NAVY_FILL
    ws["A1"].font = TITLE_FONT
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 36

    meta = [
        ("Tên hệ thống", "FaceAccess — Hệ thống Kiểm soát Ra vào & Nhận diện Khuôn mặt"),
        ("Phạm vi kiểm thử", "Backend API (FastAPI + RBAC + WebSocket + Supabase), Web Portal (React + AntD), Tích hợp Thiết bị"),
        ("Tài khoản kiểm thử", "admin / admin123 (Cấp cao · Toàn quyền)  |  operator / operator123 (Vận hành)"),
        ("Ngày lập báo cáo", "30/11/2026"),
    ]
    for idx, (k, v) in enumerate(meta, 3):
        ws.cell(row=idx, column=1, value=k).font = BOLD_FONT
        ws.cell(row=idx, column=1).fill = SUBHEADER_FILL
        ws.cell(row=idx, column=1).border = THIN_BORDER
        ws.merge_cells(start_row=idx, start_column=2, end_row=idx, end_column=6)
        ws.cell(row=idx, column=2, value=v).font = BODY_FONT
        style_range(ws, idx, 6)
        ws.cell(row=idx, column=1).fill = SUBHEADER_FILL
        ws.cell(row=idx, column=1).font = BOLD_FONT
        ws.row_dimensions[idx].height = 22

    # Summary Table with Formulas
    start_tbl = 8
    ws.merge_cells(f"A{start_tbl}:F{start_tbl}")
    ws[f"A{start_tbl}"] = "THỐNG KÊ KẾT QUẢ KIỂM THỬ (TỰ ĐỘNG CẬP NHẬT THEO CÔNG THỨC)"
    ws[f"A{start_tbl}"].fill = HEADER_FILL
    ws[f"A{start_tbl}"].font = HEADER_FONT
    ws[f"A{start_tbl}"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[start_tbl].height = 26

    cols = ["Hạng mục (Sheet)", "Tổng số Case", "PASS (Đạt)", "FAIL (Lỗi / Cần sửa)", "MANUAL (Test trình duyệt)", "Tỷ lệ PASS tự động"]
    hr = start_tbl + 1
    for c, h in enumerate(cols, 1):
        cell = ws.cell(row=hr, column=c, value=h)
        cell.fill = SUBHEADER_FILL
        cell.font = BOLD_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER
    ws.row_dimensions[hr].height = 26

    be_s, be_e = be_range
    fe_s, fe_e = fe_range
    rows_formula = [
        ("Backend API, RBAC, Triggers & WebSocket",
         f"=COUNTA(TestCase_Backend!B{be_s}:B{be_e})",
         f'=COUNTIF(TestCase_Backend!J{be_s}:J{be_e},"PASS")',
         f'=COUNTIF(TestCase_Backend!J{be_s}:J{be_e},"FAIL")',
         f'=COUNTIF(TestCase_Backend!J{be_s}:J{be_e},"MANUAL")',
         f"=IF((C{hr+1}+D{hr+1})>0, C{hr+1}/(C{hr+1}+D{hr+1}), 0)"),
        ("Frontend Web Portal (UI/UX, RBAC & Realtime)",
         f"=COUNTA(TestCase_Frontend!B{fe_s}:B{fe_e})",
         f'=COUNTIF(TestCase_Frontend!J{fe_s}:J{fe_e},"PASS")',
         f'=COUNTIF(TestCase_Frontend!J{fe_s}:J{fe_e},"FAIL")',
         f'=COUNTIF(TestCase_Frontend!J{fe_s}:J{fe_e},"MANUAL")',
         f"=IF((C{hr+2}+D{hr+2})>0, C{hr+2}/(C{hr+2}+D{hr+2}), 0)"),
        ("TỔNG CỘNG TOÀN HỆ THỐNG",
         f"=SUM(B{hr+1}:B{hr+2})",
         f"=SUM(C{hr+1}:C{hr+2})",
         f"=SUM(D{hr+1}:D{hr+2})",
         f"=SUM(E{hr+1}:E{hr+2})",
         f"=IF((C{hr+3}+D{hr+3})>0, C{hr+3}/(C{hr+3}+D{hr+3}), 0)"),
    ]

    for idx, row_vals in enumerate(rows_formula, 1):
        r = hr + idx
        is_total = idx == 3
        for c, val in enumerate(row_vals, 1):
            cell = ws.cell(row=r, column=c, value=val)
            cell.border = THIN_BORDER
            cell.fill = SUBHEADER_FILL if is_total else WHITE_FILL
            cell.font = BOLD_FONT if (is_total or c == 1) else BODY_FONT
            cell.alignment = Alignment(horizontal="left" if c == 1 else "center", vertical="center")
            if c == 6:
                cell.number_format = "0.0%"
            if c == 3 and not is_total:
                cell.fill = PASS_FILL
                cell.font = PASS_FONT
            elif c == 4 and not is_total:
                cell.fill = FAIL_FILL
                cell.font = FAIL_FONT
            elif c == 5 and not is_total:
                cell.fill = MANUAL_FILL
                cell.font = MANUAL_FONT
        ws.row_dimensions[r].height = 24

    note_row = hr + 5
    ws.merge_cells(f"A{note_row}:F{note_row}")
    ws[f"A{note_row}"] = (
        "Ghi chú: Cột Trạng thái trên các sheet chi tiết chấp nhận 3 giá trị chuẩn: PASS, FAIL, MANUAL. "
        "Khi bạn test xong các mục MANUAL trên trình duyệt, hãy đổi trạng thái sang PASS hoặc FAIL — bảng tổng hợp này sẽ tự động tính lại."
    )
    ws[f"A{note_row}"].font = Font(name="Segoe UI", size=10, italic=True, color="475569")
    ws[f"A{note_row}"].alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[note_row].height = 36

    widths = [42, 16, 16, 20, 24, 22]
    for c, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(c)].width = w


def build_guide_sheet(wb):
    ws = wb.create_sheet(title="Huong_Dan_Test")
    ws.views.sheetView[0].showGridLines = True

    ws.merge_cells("A1:B1")
    ws["A1"] = "HƯỚNG DẪN LẬP TEST CASE & QUY TRÌNH KIỂM THỬ (QA GUIDE)"
    ws["A1"].fill = NAVY_FILL
    ws["A1"].font = TITLE_FONT
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 34

    ws.cell(row=3, column=1, value="Hạng mục").fill = HEADER_FILL
    ws.cell(row=3, column=1).font = HEADER_FONT
    ws.cell(row=3, column=1).alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(row=3, column=1).border = THIN_BORDER

    ws.cell(row=3, column=2, value="Hướng dẫn chi tiết cho Tester").fill = HEADER_FILL
    ws.cell(row=3, column=2).font = HEADER_FONT
    ws.cell(row=3, column=2).alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(row=3, column=2).border = THIN_BORDER
    ws.row_dimensions[3].height = 26

    for idx, (section, body) in enumerate(GUIDE_ROWS, 4):
        c1 = ws.cell(row=idx, column=1, value=section)
        c1.fill = SUBHEADER_FILL
        c1.font = BOLD_FONT
        c1.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        c1.border = THIN_BORDER

        c2 = ws.cell(row=idx, column=2, value=body)
        c2.fill = WHITE_FILL
        c2.font = BODY_FONT
        c2.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        c2.border = THIN_BORDER

        line_count = body.count("\n") + 3
        ws.row_dimensions[idx].height = max(70, line_count * 16)

    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 105


def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    # Create Summary sheet first, then detail sheets, then fill summary with exact row ranges
    be_range = build_case_sheet(
        wb,
        "TestCase_Backend",
        "DANH SÁCH TEST CASE BACKEND (API, RBAC, VALIDATION, WEBSOCKET & DATABASE TRIGGERS)",
        BACKEND_CASES,
    )
    fe_range = build_case_sheet(
        wb,
        "TestCase_Frontend",
        "DANH SÁCH TEST CASE FRONTEND (WEB PORTAL REACT, RBAC UI & REALTIME E2E)",
        FRONTEND_CASES,
    )
    build_summary_sheet(wb, be_range, fe_range)
    build_guide_sheet(wb)
    wb.save(OUTPUT_PATH)
    print(f"Generated Excel QA report: {OUTPUT_PATH}")
    print(f"Backend cases: {len(BACKEND_CASES)} | Frontend cases: {len(FRONTEND_CASES)}")


if __name__ == "__main__":
    main()

