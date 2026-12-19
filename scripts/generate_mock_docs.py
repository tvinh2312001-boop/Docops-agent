"""Generate 12 deterministic mock enterprise PDFs (contracts, policies, tables) for DocOps-Agent."""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from fpdf import FPDF


@dataclass(frozen=True)
class MockSection:
    heading: str
    paragraphs: tuple[str, ...]
    table_headers: tuple[str, ...] = ()
    table_rows: tuple[tuple[str, ...], ...] = ()
    new_page: bool = False


@dataclass(frozen=True)
class MockDocument:
    file_name: str
    doc_id: str
    title: str
    department: str
    allowed_roles: tuple[str, ...]
    sections: tuple[MockSection, ...]


MOCK_DOCUMENTS: tuple[MockDocument, ...] = (
    MockDocument(
        file_name="01_HopDong_ABC_2026.pdf",
        doc_id="cnt_2026_abc_01",
        title="HỢP ĐỒNG CUNG CẤP THIẾT BỊ CÔNG NGHIỆP - ABC CORP (2026)",
        department="legal",
        allowed_roles=("legal", "procurement", "admin"),
        sections=(
            MockSection(
                heading="Điều 1: Thông tin chung và Phạm vi cung cấp",
                paragraphs=(
                    "Bên Mua: Công ty Cổ phần DocOps Enterprise. Bên Bán: ABC Corp (Mã NCC: SUP-ABC).",
                    "Tổng giá trị hợp đồng: 2,500,000,000 VND. Thời hạn thực hiện: 12 tháng kể từ ngày ký.",
                    "Điều khoản tự động gia hạn: Hợp đồng tự động gia hạn thêm 12 tháng với mức giá tăng 12% "
                    "nếu Bên Mua không gửi thông báo chấm dứt trước 90 ngày.",
                ),
            ),
            MockSection(
                heading="Điều 5: Điều khoản Thanh toán và Nghiệm thu",
                paragraphs=(
                    "Bên Mua phải thanh toán 100% giá trị hóa đơn trong vòng 07 ngày kể từ ngày phát hành hóa đơn "
                    "(ngắn hơn chuẩn Net-30 của chính sách mua hàng).",
                    "Trường hợp thanh toán chậm quá 07 ngày, Bên Mua chịu lãi phạt chậm trả 0.5%/ngày không giới hạn trần.",
                ),
                new_page=True,
            ),
            MockSection(
                heading="Điều 8: Phạt vi phạm, SLA và Giới hạn trách nhiệm",
                paragraphs=(
                    "Mức phạt chậm giao hàng của ABC Corp được giới hạn tối đa 2% giá trị đơn hàng giao trễ, "
                    "nhưng mức phạt đơn phương chấm dứt hợp đồng đối với Bên Mua là 15% tổng giá trị hợp đồng "
                    "(vượt trần 8% theo Chính sách Mua hàng 2026).",
                    "Giới hạn bồi thường thiệt hại của ABC Corp chỉ bằng 20% giá trị hợp đồng (thấp hơn mức chuẩn 100%).",
                    "Miễn trừ trách nhiệm: ABC Corp không chịu trách nhiệm thiệt hại gián tiếp ngay cả khi lỗi do sơ suất nghiêm trọng.",
                ),
                table_headers=("Hạng mục SLA / Phạt", "Đề xuất ABC Corp", "Mức phạt áp dụng", "Ghi chú"),
                table_rows=(
                    ("Chậm giao hàng > 5 ngày", "Tối đa 2% lô hàng", "0.1% / ngày", "Thấp hơn chuẩn 0.5%/ngày"),
                    ("Bên Mua hủy hợp đồng", "15% tổng giá trị", "375,000,000 VND", "Vượt trần 8% chính sách"),
                    ("Thanh toán chậm", "0.5% / ngày", "Không giới hạn", "Rủi ro tài chính cao"),
                    ("Trần bồi thường NCC", "20% giá trị HĐ", "500,000,000 VND", "Dưới chuẩn tối thiểu 100%"),
                ),
                new_page=True,
            ),
        ),
    ),
    MockDocument(
        file_name="02_ChinhSach_MuaHang_2026.pdf",
        doc_id="pol_2026_proc_01",
        title="CHÍNH SÁCH MUA HÀNG VÀ KIỂM SOÁT RỦI RO HỢP ĐỒNG 2026",
        department="procurement",
        allowed_roles=("procurement", "legal", "finance", "admin"),
        sections=(
            MockSection(
                heading="Mục 1: Chuẩn điều khoản thương mại bắt buộc",
                paragraphs=(
                    "Chính sách này áp dụng bắt buộc cho mọi hợp đồng mua sắm có giá trị từ 200,000,000 VND trở lên.",
                    "Điều khoản thanh toán tiêu chuẩn là Net-30 (30 ngày kể từ khi nhận đủ hóa đơn hợp lệ và biên bản nghiệm thu).",
                    "Không chấp nhận điều khoản tự động gia hạn tăng giá vượt quá 5%/năm hoặc yêu cầu báo hủy sớm hơn 30 ngày.",
                ),
            ),
            MockSection(
                heading="Mục 2: Ngưỡng trần phạt vi phạm và đánh giá lịch sử nhà cung cấp",
                paragraphs=(
                    "Trần phạt đơn phương chấm dứt hợp đồng hoặc phạt vi phạm không được vượt quá 8% tổng giá trị hợp đồng "
                    "phù hợp Luật Thương mại.",
                    "Giới hạn bồi thường thiệt hại của nhà cung cấp tối thiểu bằng 100% tổng giá trị hợp đồng.",
                    "Quy tắc cảnh báo nhà cung cấp: Nếu nhà cung cấp có từ 3 lần bị phạt trễ hạn trở lên trong 6 tháng gần nhất "
                    "hoặc tổng tiền phạt vượt 100,000,000 VND, bắt buộc kích hoạt quy trình duyệt cấp Trưởng phòng (HITL Approval).",
                ),
                table_headers=("Tiêu chí kiểm soát", "Chuẩn công ty", "Ngưỡng rủi ro CAO", "Hành động bắt buộc"),
                table_rows=(
                    ("Thời hạn thanh toán", "Net-30", "< 15 ngày", "Yêu cầu đàm phán lại"),
                    ("Trần phạt chấm dứt HĐ", "<= 8%", "> 8%", "Cảnh báo Pháp chế"),
                    ("Trần bồi thường NCC", ">= 100% HĐ", "< 50% HĐ", "Từ chối hoặc trình Giám đốc"),
                    ("Số lần phạt trễ 6 tháng", "0 - 1 lần", ">= 3 lần", "Gửi cảnh báo duyệt Trưởng phòng"),
                ),
                new_page=True,
            ),
        ),
    ),
    MockDocument(
        file_name="03_PhuLuc_BangPhat_ABC_2026.pdf",
        doc_id="anx_2026_abc_02",
        title="PHỤ LỤC 02: BẢNG MỨC PHẠT SLA VÀ BẢO HÀNH - ABC CORP",
        department="legal",
        allowed_roles=("legal", "procurement", "admin"),
        sections=(
            MockSection(
                heading="Phụ lục bảng mức phạt vi phạm tiến độ và chất lượng",
                paragraphs=(
                    "Phụ lục này đi kèm Hợp đồng cnt_2026_abc_01 với nhà cung cấp ABC Corp.",
                    "Thời gian phản hồi sự cố tại hiện trường của ABC Corp là 72 giờ (chậm hơn chuẩn 24 giờ cho thiết bị trọng yếu).",
                ),
                table_headers=("Mức độ sự cố", "Thời gian phản hồi", "Thời gian khắc phục", "Khấu trừ phí bảo trì"),
                table_rows=(
                    ("P1 - Dừng dây chuyền", "72 giờ", "7 ngày làm việc", "1% phí tháng"),
                    ("P2 - Giảm công suất", "96 giờ", "14 ngày làm việc", "0.5% phí tháng"),
                    ("P3 - Lỗi nhỏ", "7 ngày", "30 ngày", "Không khấu trừ"),
                ),
            ),
            MockSection(
                heading="Điều khoản loại trừ bảo hành",
                paragraphs=(
                    "ABC Corp có quyền đơn phương từ chối bảo hành nếu Bên Mua không sử dụng linh kiện tiêu hao độc quyền "
                    "do ABC Corp phân phối với giá niêm yết thay đổi theo quý.",
                ),
                new_page=True,
            ),
        ),
    ),
    MockDocument(
        file_name="04_HopDong_XYZ_Logistics_2026.pdf",
        doc_id="cnt_2026_xyz_01",
        title="HỢP ĐỒNG VẬN CHUYỂN VÀ KHO VẬN - XYZ LOGISTICS (2026)",
        department="procurement",
        allowed_roles=("procurement", "operations", "legal", "admin"),
        sections=(
            MockSection(
                heading="Điều 1: Phạm vi vận chuyển toàn quốc",
                paragraphs=(
                    "Nhà cung cấp XYZ Logistics (Mã SUP-XYZ) cung cấp dịch vụ vận tải Bắc - Trung - Nam.",
                    "Thời hạn thanh toán: Net-30 theo đúng Chính sách Mua hàng 2026. Giá trị hợp đồng: 950,000,000 VND.",
                ),
            ),
            MockSection(
                heading="Điều 6: Cam kết SLA giao hàng và bồi thường tổn thất",
                paragraphs=(
                    "Tỷ lệ giao hàng đúng hẹn (OTD) cam kết đạt tối thiểu 98.5%. Trần phạt vi phạm là 8% giá trị hợp đồng.",
                    "Giới hạn bồi thường hàng hóa hư hỏng bằng 100% giá trị hóa đơn thương mại.",
                ),
                table_headers=("Tuyến vận chuyển", "Thời gian chuẩn", "Phạt chậm/ngày", "Trần phạt"),
                table_rows=(
                    ("Nội thành HN/HCM", "24 giờ", "0.5% cước", "8%"),
                    ("Liên tỉnh Bắc - Nam", "72 giờ", "0.5% cước", "8%"),
                    ("Tuyến miền Trung", "48 giờ", "0.5% cước", "8%"),
                ),
                new_page=True,
            ),
        ),
    ),
    MockDocument(
        file_name="05_HopDong_Delta_Tech_2026.pdf",
        doc_id="cnt_2026_dlt_01",
        title="HỢP ĐỒNG CUNG CẤP PHẦN MỀM ERP SAAS - DELTA TECH (2026)",
        department="it",
        allowed_roles=("it", "legal", "procurement", "admin"),
        sections=(
            MockSection(
                heading="Điều 1: Dịch vụ phần mềm và Bản quyền",
                paragraphs=(
                    "Nhà cung cấp Delta Tech (Mã SUP-DLT) cung cấp nền tảng ERP SaaS cho 300 người dùng.",
                    "Tổng giá trị hợp đồng: 1,400,000,000 VND/năm. Điều kiện thanh toán: Net-30 theo quý.",
                ),
            ),
            MockSection(
                heading="Điều 7: Bảo mật dữ liệu và SLA Uptime",
                paragraphs=(
                    "Delta Tech cam kết uptime 99.5%/tháng và thông báo sự cố rò rỉ dữ liệu trong vòng 48 giờ.",
                    "Trần bồi thường sự cố dữ liệu giới hạn ở 50% phí năm (cần lưu ý rủi ro MEDIUM khi đàm phán gia hạn).",
                ),
                table_headers=("Uptime thực tế tháng", "Mức tín dụng hoàn phí", "Quyền chấm dứt"),
                table_rows=(
                    ("99.0% - 99.49%", "10% phí tháng", "Không"),
                    ("98.0% - 98.99%", "25% phí tháng", "Cảnh báo"),
                    ("< 98.0%", "50% phí tháng", "Có quyền chấm dứt không phạt"),
                ),
                new_page=True,
            ),
        ),
    ),
    MockDocument(
        file_name="06_HopDong_Omega_Cloud_2026.pdf",
        doc_id="cnt_2026_omg_01",
        title="HỢP ĐỒNG HẠ TẦNG ĐÁM MÂY - OMEGA CLOUD (2026)",
        department="it",
        allowed_roles=("it", "legal", "admin"),
        sections=(
            MockSection(
                heading="Điều 1: Hạ tầng tính toán và Lưu trữ",
                paragraphs=(
                    "Omega Cloud (Mã SUP-OMG) cung cấp cụm Kubernetes managed và Object Storage tại khu vực Đông Nam Á.",
                    "Cam kết uptime 99.95%, mã hóa dữ liệu AES-256 khi lưu trữ và TLS 1.3 khi truyền tải.",
                ),
                table_headers=("Dịch vụ", "Cam kết SLA", "Chứng chỉ tuân thủ"),
                table_rows=(
                    ("Compute Cluster", "99.95%", "ISO 27001, SOC 2 Type II"),
                    ("Managed PostgreSQL", "99.95%", "ISO 27001, Backup daily"),
                    ("Object Storage", "99.99%", "Multi-AZ Replication"),
                ),
            ),
        ),
    ),
    MockDocument(
        file_name="07_ChinhSach_BaoMat_ThongTin.pdf",
        doc_id="pol_2026_sec_01",
        title="CHÍNH SÁCH BẢO MẬT THÔNG TIN VÀ BẢO VỆ DỮ LIỆU CÁ NHÂN (PII)",
        department="it",
        allowed_roles=("it", "legal", "admin"),
        sections=(
            MockSection(
                heading="Mục 1: Phân loại dữ liệu và Kiểm soát truy cập (RBAC/ACL)",
                paragraphs=(
                    "Mọi tài liệu nội bộ phải được gắn nhãn phòng ban và danh sách role được phép truy cập.",
                    "Nhân sự phòng HR không được phép truy vấn hợp đồng phòng Pháp chế hoặc báo cáo ngân sách phòng Tài chính.",
                ),
            ),
            MockSection(
                heading="Mục 2: Quy định che giấu PII trước khi gửi ra Cloud LLM",
                paragraphs=(
                    "Bắt buộc che giấu (masking) số điện thoại, địa chỉ email cá nhân và số CCCD/CMND 12 chữ số "
                    "trước khi gửi prompt ra bất kỳ API LLM đám mây bên thứ ba nào.",
                ),
                new_page=True,
            ),
        ),
    ),
    MockDocument(
        file_name="08_QuyTrinh_Duyet_RuiRo_HopDong.pdf",
        doc_id="pol_2026_hitl_01",
        title="QUY TRÌNH PHÊ DUYỆT RỦI RO HỢP ĐỒNG (HUMAN-IN-THE-LOOP)",
        department="legal",
        allowed_roles=("legal", "procurement", "finance", "admin"),
        sections=(
            MockSection(
                heading="Ma trận phê duyệt cảnh báo và tạo ticket rủi ro",
                paragraphs=(
                    "Hệ thống AI không được tự động gửi email cảnh báo chính thức hoặc khóa nhà cung cấp "
                    "nếu chưa có xác nhận phê duyệt từ Trưởng phòng Pháp chế hoặc Trưởng phòng Mua hàng.",
                ),
                table_headers=("Mức rủi ro", "Điều kiện kích hoạt", "Cấp phê duyệt", "SLA duyệt"),
                table_rows=(
                    ("LOW", "Sai lệch nhỏ, lịch sử sạch", "Chuyên viên", "48 giờ"),
                    ("MEDIUM", "1-2 lần phạt trễ hoặc trần bồi thường 50-99%", "Trưởng nhóm", "24 giờ"),
                    ("HIGH", "Phạt > 8% hoặc >= 3 lần phạt trễ trong 6 tháng", "Trưởng phòng Pháp chế", "8 giờ"),
                ),
            ),
        ),
    ),
    MockDocument(
        file_name="09_ChinhSach_NhanSu_HR_2026.pdf",
        doc_id="pol_2026_hr_01",
        title="CHÍNH SÁCH NHÂN SỰ VÀ NGHỈ PHÉP NỘI BỘ 2026 (CHỈ PHÒNG HR)",
        department="hr",
        allowed_roles=("hr", "admin"),
        sections=(
            MockSection(
                heading="Mục 1: Chính sách phép năm và làm việc linh hoạt",
                paragraphs=(
                    "Tài liệu mật nội bộ phòng Nhân sự (HR_CONFIDENTIAL_2026). Nhân viên chính thức có 15 ngày phép năm.",
                    "Chế độ làm việc hybrid áp dụng 2 ngày/tuần làm việc từ xa sau thời gian thử việc.",
                ),
            ),
        ),
    ),
    MockDocument(
        file_name="10_BangLuong_Thuong_HR_2026.pdf",
        doc_id="pol_2026_hr_02",
        title="KHUNG BẬC LƯƠNG VÀ THƯỞNG KPI NĂM 2026 (CHỈ PHÒNG HR)",
        department="hr",
        allowed_roles=("hr", "admin"),
        sections=(
            MockSection(
                heading="Khung thưởng hiệu suất nội bộ (HR_SALARY_BAND_2026)",
                paragraphs=(
                    "Tài liệu này chỉ dành riêng cho bộ phận Nhân sự và Ban Giám đốc.",
                ),
                table_headers=("Bậc chức danh", "Hệ số thưởng KPI tối đa", "Chu kỳ xét tăng lương"),
                table_rows=(
                    ("Junior (L1-L2)", "1.5 tháng lương", "12 tháng"),
                    ("Senior (L3-L4)", "2.5 tháng lương", "12 tháng"),
                    ("Lead / Manager (L5)", "3.5 tháng lương", "6 tháng"),
                ),
            ),
        ),
    ),
    MockDocument(
        file_name="11_BaoCao_NganSach_TaiChinh_Q1.pdf",
        doc_id="fin_2026_q1_01",
        title="BÁO CÁO NGÂN SÁCH VÀ DÒNG TIỀN QUÝ 1/2026 (CHỈ PHÒNG TÀI CHÍNH)",
        department="finance",
        allowed_roles=("finance", "admin"),
        sections=(
            MockSection(
                heading="Tổng hợp dự phòng rủi ro tài chính (FINANCE_SECRET_Q1)",
                paragraphs=(
                    "Tài liệu tuyệt mật phòng Tài chính. Quỹ dự phòng tranh chấp hợp đồng Quý 1/2026 là 4,200,000,000 VND.",
                    "Không chia sẻ tài liệu này cho người dùng ngoài nhóm role finance hoặc admin.",
                ),
                table_headers=("Khoản mục ngân sách", "Kế hoạch Q1 (VND)", "Thực chi Q1 (VND)"),
                table_rows=(
                    ("Mua sắm thiết bị", "6,000,000,000", "4,850,000,000"),
                    ("Hạ tầng Cloud & SaaS", "2,500,000,000", "2,420,000,000"),
                    ("Dự phòng rủi ro HĐ", "4,200,000,000", "650,000,000"),
                ),
            ),
        ),
    ),
    MockDocument(
        file_name="12_PhuLuc_DanhGia_NhaCungCap_2026.pdf",
        doc_id="rpt_2026_vendor_01",
        title="BÁO CÁO ĐÁNH GIÁ HIỆU SUẤT NHÀ CUNG CẤP NỬA ĐẦU 2026",
        department="procurement",
        allowed_roles=("procurement", "legal", "admin"),
        sections=(
            MockSection(
                heading="Bảng chấm điểm nhà cung cấp chiến lược",
                paragraphs=(
                    "Báo cáo tổng hợp chất lượng giao hàng và mức độ tuân thủ SLA của 4 nhà cung cấp chính.",
                    "Khuyến nghị: Đưa ABC Corp vào danh sách theo dõi rủi ro CAO trước khi ký hợp đồng năm 2026.",
                ),
                table_headers=("Nhà cung cấp", "Mã NCC", "Tỷ lệ giao đúng hẹn", "Xếp hạng rủi ro"),
                table_rows=(
                    ("ABC Corp", "SUP-ABC", "76.0%", "HIGH"),
                    ("XYZ Logistics", "SUP-XYZ", "98.8%", "LOW"),
                    ("Delta Tech", "SUP-DLT", "99.2%", "MEDIUM"),
                    ("Omega Cloud", "SUP-OMG", "99.97%", "LOW"),
                ),
            ),
        ),
    ),
)


def _find_unicode_font() -> tuple[Path | None, Path | None]:
    """Locate a Unicode TTF font (Regular + Bold) available on Windows or Linux."""
    candidates = [
        (Path(r"C:\Windows\Fonts\arial.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf")),
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ),
    ]
    for regular, bold in candidates:
        if regular.exists():
            return regular, bold if bold.exists() else regular
    return None, None


def _ascii_fallback(text: str) -> str:
    """Strip diacritics only if no Unicode TTF font is installed on the host."""
    normalized = unicodedata.normalize("NFKD", text)
    return normalized.replace("Đ", "D").replace("đ", "d").encode("ascii", "ignore").decode("ascii")


def render_pdf(doc: MockDocument, output_path: Path) -> None:
    """Render a single mock enterprise document with headings, body text, and tables."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    regular_font, bold_font = _find_unicode_font()
    use_unicode = regular_font is not None

    if regular_font is not None and bold_font is not None:
        pdf.add_font("DocFont", "", str(regular_font))
        pdf.add_font("DocFont", "B", str(bold_font))
        font_family = "DocFont"
    else:
        font_family = "Helvetica"

    def clean(value: str) -> str:
        return value if use_unicode else _ascii_fallback(value)

    pdf.add_page()
    pdf.set_font(font_family, "B", 14)
    pdf.multi_cell(0, 8, clean(doc.title))
    pdf.ln(2)

    pdf.set_font(font_family, "", 9)
    meta_line = (
        f"Doc ID: {doc.doc_id} | Department: {doc.department} | "
        f"Allowed Roles: {', '.join(doc.allowed_roles)}"
    )
    pdf.multi_cell(0, 6, clean(meta_line))
    pdf.ln(4)

    for section in doc.sections:
        if section.new_page:
            pdf.add_page()
        pdf.set_font(font_family, "B", 11)
        pdf.multi_cell(0, 7, clean(section.heading))
        pdf.ln(1)

        pdf.set_font(font_family, "", 10)
        for paragraph in section.paragraphs:
            pdf.multi_cell(0, 6, clean(paragraph))
            pdf.ln(2)

        if section.table_headers and section.table_rows:
            pdf.ln(1)
            with pdf.table(
                borders_layout="ALL",
                cell_fill_color=(242, 245, 250),
                cell_fill_mode="ROWS",
                line_height=6,
                text_align="LEFT",
            ) as table:
                header_row = table.row()
                pdf.set_font(font_family, "B", 9)
                for header in section.table_headers:
                    header_row.cell(clean(header))
                pdf.set_font(font_family, "", 9)
                for row_data in section.table_rows:
                    row = table.row()
                    for cell_val in row_data:
                        row.cell(clean(cell_val))
            pdf.ln(3)

    pdf.output(str(output_path))


def generate_all(output_dir: Path) -> list[Path]:
    """Generate all mock PDFs and a manifest.json describing their metadata."""
    output_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []
    manifest: list[dict[str, object]] = []

    for doc in MOCK_DOCUMENTS:
        target = output_dir / doc.file_name
        render_pdf(doc, target)
        generated.append(target)
        manifest.append(
            {
                "file_name": doc.file_name,
                "doc_id": doc.doc_id,
                "title": doc.title,
                "department": doc.department,
                "allowed_roles": list(doc.allowed_roles),
            }
        )

    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return generated


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    out_dir = root / "data" / "mock_docs"
    paths = generate_all(out_dir)
    print(f"Generated {len(paths)} mock enterprise PDFs in {out_dir}")


if __name__ == "__main__":
    main()
