const MERCHANT_PROMPTS = [
  'Kiểm tra hồ sơ pháp lý và giấy phép của cơ sở của tôi',
  'Giấy phép chuyên ngành nào của cơ sở của tôi sắp hết hạn?',
  'Kiểm tra hợp đồng thuê mặt bằng và sổ công nợ thuê của tôi',
  'Tra cứu số lượng thẻ nhân sự cửa hàng đang hiệu lực',
  'Hướng dẫn nộp giấy phép và đăng ký thi công fit-out trên cổng kinh doanh',
  'Quy định và điều kiện thi công fit-out gian hàng thương mại',
  'Quy định cấp mới và thu hồi thẻ nhân sự cơ sở kinh doanh',
  'Quy định khung giờ nhập hàng và vận chuyển tại khu thương mại',
  'Tiêu chuẩn an toàn PCCC và vệ sinh thực phẩm đối với gian hàng',
  'Điều kiện để cửa hàng được hiển thị trên danh bạ ưu đãi cư dân',
];

const EXECUTIVE_PROMPTS = [
  'Tổng hợp tình hình vận hành toàn khu và đề xuất công việc ưu tiên',
  'Xem các yêu cầu dịch vụ đang mở và nguy cơ quá hạn SLA',
  'Phân tích tình hình công nợ tòa nhà và khoản thu chờ đối soát',
  'Tổng hợp lịch sử thiết bị và đề xuất kế hoạch bảo trì định kỳ',
  'Tổng hợp ca trực, tình hình tuần tra và sự cố an ninh trong ca',
  'Phân loại phản ánh cư dân và tìm yêu cầu trùng lặp',
  'Tổng hợp hồ sơ kinh doanh và giấy phép sắp hết hạn',
  'Hướng dẫn mở Báo cáo điều hành và theo dõi chỉ số KPI',
  'Hướng dẫn duyệt hồ sơ nhân sự và kiểm soát phê duyệt độc lập',
  'Hướng dẫn duyệt nội quy chờ duyệt để công bố cho kho tri thức AI',
];

const ADMIN_PROMPTS = [
  'Tổng hợp tình hình vận hành khu đô thị và đề xuất công việc ưu tiên',
  'Hướng dẫn duyệt hồ sơ nhân sự và cấp phát tài khoản nhân viên',
  'Hướng dẫn duyệt nội quy chờ duyệt và công bố nguồn cho AI',
  'Hướng dẫn quản trị kho tri thức AI và đồng bộ chỉ mục tài liệu',
  'Hướng dẫn kiểm tra bảng đánh giá chất lượng AI và câu hỏi chưa có đáp án',
  'Hướng dẫn nhập dữ liệu căn hộ hàng loạt và kiểm tra nhật ký import',
  'Mở tra cứu căn hộ 360 để kiểm tra danh mục căn hộ',
  'Quy định phân quyền RBAC và kiểm soát phê duyệt độc lập 2 bước',
  'Quy định bảo vệ dữ liệu cá nhân và an toàn thông tin hệ thống',
  'Hướng dẫn xem thông báo và cảnh báo vận hành hệ thống',
];

const CSKH_PROMPTS = [
  'Phân loại phản ánh mới, tìm yêu cầu trùng và soạn phản hồi cư dân',
  'Xem các yêu cầu dịch vụ đang mở và cảnh báo quá hạn SLA',
  'Quầy lễ tân hiện đang có bao nhiêu bưu phẩm chờ cư dân nhận?',
  'Mở tra cứu căn hộ 360 để hỗ trợ hồ sơ cư dân',
  'Hướng dẫn mở danh sách yêu cầu dịch vụ để tiếp nhận và điều phối',
  'Hướng dẫn duyệt nội quy chờ duyệt và quản lý dịch vụ cư dân',
  'Hướng dẫn mở hội thoại hỗ trợ trực tuyến với cư dân',
  'Thủ tục đăng ký chuyển đồ lớn và thi công sửa chữa căn hộ',
  'Quy trình tiếp nhận, lưu giữ và bàn giao bưu phẩm tại quầy lễ tân',
  'Biểu phí gửi xe, giờ mở cửa hồ bơi và quy định tiện ích nội khu',
];

const FINANCE_PROMPTS = [
  'Phân tích tình hình công nợ tòa nhà và tổng hợp hóa đơn quá hạn',
  'Kiểm tra các khoản thu bất thường hoặc chuyển khoản chờ đối soát',
  'Hướng dẫn mở phân hệ tài chính để phát hành hóa đơn và đối soát',
  'Mở tra cứu căn hộ 360 để đối chiếu thông tin căn hộ và công nợ',
  'Quy trình đối soát khoản thu chuyển khoản chưa gắn căn hộ',
  'Quy định xử lý khoản trả thừa, bù trừ kỳ sau và hoàn tiền độc lập',
  'Quy định xử lý giao dịch phát sinh thuộc kỳ kế toán đã khóa',
  'Biểu phí quản lý vận hành, phí gửi xe tháng và phụ thu tiện ích',
  'Quy trình nhắc nợ, tạm ngưng dịch vụ và thu hồi công nợ quá hạn',
  'Quy định quản lý tiền cọc thi công fit-out và đặt cọc tiện ích',
];

const TECHNICAL_LEAD_PROMPTS = [
  'Tổng hợp lịch sử thiết bị và đề xuất kế hoạch bảo trì định kỳ',
  'Xem các yêu cầu dịch vụ kỹ thuật đang mở cần ưu tiên SLA',
  'Hướng dẫn mở phân hệ bảo trì thiết bị và lập lịch bảo trì phòng ngừa',
  'Hướng dẫn mở danh sách phiếu công việc kỹ thuật để điều phối nhân sự',
  'Mở tra cứu căn hộ 360 để xem thông tin kỹ thuật căn hộ',
  'Quy trình kiểm tra kỹ thuật hệ thống PCCC, máy phát điện và trạm bơm',
  'Quy trình ứng cứu khẩn cấp sự cố kẹt thang máy và mất điện tòa nhà',
  'Quy định và điều kiện thẩm định kỹ thuật thi công fit-out',
  'Quy trình chốt chỉ số công tơ điện nước và kiểm tra sai lệch bất thường',
  'Quy định an toàn điện, khóa nguồn LOTO và nghiệm thu bằng chứng ảnh',
];

const TECHNICIAN_PROMPTS = [
  'Xem công việc của tôi và các phiếu được giao trong ca trực',
  'Tra cứu lịch sử thiết bị và phiếu bảo trì kỹ thuật được giao',
  'Hướng dẫn mở danh sách công việc kỹ thuật để cập nhật checklist và ảnh',
  'Hướng dẫn mở lịch trực và ca làm việc kỹ thuật được phân công',
  'Quy trình xử lý sự cố rò nước, tắc thoát sàn và khóa van khẩn cấp',
  'Quy trình an toàn điện và khóa nguồn LOTO trước khi sửa chữa',
  'Quy trình ứng phó ban đầu khi có báo cháy hoặc sự cố thang máy',
  'Quy định chụp ảnh bằng chứng trước và sau sửa chữa để nghiệm thu',
  'Quy trình kiểm tra và ghi nhận chỉ số đồng hồ điện nước hiện trường',
  'Quy định tác phong và an toàn khi vào sửa chữa bên trong căn hộ',
];

const SECURITY_PROMPTS = [
  'Tổng hợp ca trực, tình hình tuần tra và sự cố an ninh trong ca',
  'Hỗ trợ soạn nội dung bàn giao ca trực an ninh hiện tại',
  'Xem công việc của tôi và phản ánh an ninh cần xử lý trong ca',
  'Quầy lễ tân hiện đang có bao nhiêu bưu phẩm chờ cư dân nhận?',
  'Hướng dẫn mở phân hệ ca trực an ninh để điểm danh tuần tra và báo cáo',
  'Mở tra cứu căn hộ 360 để xác minh thông tin hỗ trợ an ninh tòa nhà',
  'Quy trình tuần tra điểm chốt và xử lý khi bỏ lỡ khung giờ tuần tra',
  'Quy trình ứng phó khẩn cấp báo cháy, sơ tán và phối hợp PCCC',
  'Quy định kiểm soát nhà thầu thi công, thẻ nhân sự cửa hàng và giao hàng',
  'Biểu phí gửi xe khách vãng lai, xử lý mất thẻ xe và đỗ xe sai quy định',
];

const CLEANING_PROMPTS = [
  'Xem công việc của tôi và danh sách ca vệ sinh được giao trong ca',
  'Kiểm tra công việc quá hạn hoặc khu vực vệ sinh cần làm lại',
  'Hướng dẫn mở phân hệ ca vệ sinh để hoàn thành checklist khu vực',
  'Hướng dẫn mở lịch trực để xem phân công ca vệ sinh trong tuần',
  'Tiêu chuẩn quy trình vệ sinh sảnh chính, thang máy và hành lang tầng',
  'Quy định phân loại rác tại nguồn và khung giờ vận chuyển rác sinh hoạt',
  'Quy định pha chế hóa chất vệ sinh an toàn và đặt biển cảnh báo sàn ướt',
  'Quy định chụp ảnh bằng chứng trước và sau vệ sinh để nghiệm thu',
  'Tiêu chuẩn vệ sinh khu vực hồ bơi, phòng gym, khu BBQ và nhà vệ sinh',
  'Quy trình xử lý sự cố tràn chất lỏng, mảnh vỡ và kiểm soát côn trùng',
];

const COMMERCIAL_MANAGER_PROMPTS = [
  'Tổng hợp hồ sơ kinh doanh đang hoạt động và trạng thái giấy phép',
  'Kiểm tra các giấy phép kinh doanh sắp hết hạn hoặc đã quá hạn',
  'Hướng dẫn mở phân hệ kinh doanh để cấp mã mời và thẩm định hồ sơ',
  'Danh bạ cửa hàng nội khu nào đang mở và đủ điều kiện hiển thị?',
  'Quy trình tiếp nhận đăng ký hộ kinh doanh và hậu kiểm giấy phép chuyên ngành',
  'Quy định hợp đồng thuê mặt bằng shophouse, tiền cọc và bàn giao',
  'Quy định phối hợp thẩm định và giám sát thi công fit-out gian hàng',
  'Quy định định mức cấp mới, gia hạn và thu hồi thẻ nhân sự cửa hàng',
  'Quy chế xét duyệt ưu đãi cư dân và tổng hợp bình chọn đề xuất tiện ích',
  'Hướng dẫn xem thông báo hạn giấy phép và hồ sơ thương mại cần xử lý',
];

const STAFF_ROLE_ORDER = [
  ['director', 'EXECUTIVE', 'Điều hành & Ban giám đốc', EXECUTIVE_PROMPTS],
  ['admin', 'ADMIN', 'Quản trị hệ thống & Tri thức AI', ADMIN_PROMPTS],
  ['cskh', 'CSKH', 'Chăm sóc khách hàng & Lễ tân', CSKH_PROMPTS],
  ['accountant', 'FINANCE', 'Kế toán, Tài chính & Công nợ', FINANCE_PROMPTS],
  ['technical_lead', 'TECHNICAL_LEAD', 'Quản lý Kỹ thuật & Bảo trì MEP', TECHNICAL_LEAD_PROMPTS],
  ['technician', 'TECHNICIAN', 'Kỹ thuật viên hiện trường', TECHNICIAN_PROMPTS],
  ['security', 'SECURITY', 'An ninh, Tuần tra & Kiểm soát', SECURITY_PROMPTS],
  ['cleaning', 'CLEANING', 'Vệ sinh, Cảnh quan & Môi trường', CLEANING_PROMPTS],
  ['commercial_manager', 'COMMERCIAL_MANAGER', 'Kinh doanh & Mặt bằng thương mại', COMMERCIAL_MANAGER_PROMPTS],
];

export function getResidentFallbackQuickPrompts({
  canFinance = true,
  canPayment = true,
  canRequests = true,
  canBooking = true,
  canDocuments = true,
  canParcels = true,
  canDirectory = true,
} = {}) {
  const candidates = [
    [canFinance, 'Kiểm tra công nợ và hóa đơn căn hộ hiện tại'],
    [canFinance, 'Tiền điện tháng này của căn hộ biến động thế nào?'],
    [canFinance || canPayment, 'Mở mục thanh toán hóa đơn trực tuyến ở đâu?'],
    [canParcels, 'Kiểm tra có bưu phẩm nào đang chờ nhận tại quầy không?'],
    [canRequests, 'Xem trạng thái các yêu cầu dịch vụ của tôi'],
    [canRequests, 'Báo sự cố kỹ thuật trong căn hộ cần kiểm tra'],
    [canDocuments, 'Giờ mở cửa và quy định sử dụng hồ bơi, phòng gym'],
    [canDocuments, 'Biểu phí gửi xe máy, ô tô và quy định cấp thẻ xe'],
    [canBooking, 'Mở mục đặt lịch tiện ích BBQ và sân thể thao ở đâu?'],
    [canDirectory || canDocuments, 'Cửa hàng nội khu nào đang mở cửa và có ưu đãi cư dân?'],
    [canDocuments, 'Thủ tục đăng ký chuyển đồ lớn và sửa chữa căn hộ'],
    [canDocuments, 'Quy định nuôi thú cưng và phân loại rác sinh hoạt'],
    [canDocuments, 'Thủ tục ủy quyền nhận bưu phẩm và đăng ký khách đến thăm'],
    [canDocuments, 'Quy định an toàn PCCC và thoát nạn cho cư dân tòa nhà'],
    [canRequests, 'Báo hỏng đèn chiếu sáng khu vực hành lang chung'],
    [true, 'Hướng dẫn xem thông báo của ban quản lý khu đô thị'],
  ];
  const selected = [];
  for (const [allowed, prompt] of candidates) {
    if (allowed && !selected.includes(prompt)) selected.push(prompt);
    if (selected.length >= 10) break;
  }
  return selected;
}

export function getMerchantFallbackQuickPrompts() {
  return [...MERCHANT_PROMPTS];
}

export function getStaffFallbackPromptGroups(roles = []) {
  const roleSet = new Set(Array.isArray(roles) ? roles : []);
  const groups = [];
  const seen = new Set();
  for (const [role, code, label, prompts] of STAFF_ROLE_ORDER) {
    if (roleSet.has(role) && !seen.has(code)) {
      seen.add(code);
      groups.push({ code, label, prompts: [...prompts] });
    }
  }
  if (seen.has('EXECUTIVE')) {
    for (const supCode of ['FINANCE', 'CSKH', 'TECHNICAL_LEAD', 'SECURITY', 'COMMERCIAL_MANAGER']) {
      if (!seen.has(supCode)) {
        const entry = STAFF_ROLE_ORDER.find(([, code]) => code === supCode);
        if (entry) {
          seen.add(supCode);
          groups.push({ code: entry[1], label: entry[2], prompts: [...entry[3]] });
        }
      }
    }
  }
  return groups;
}

export function getStaffFallbackQuickPrompts(account) {
  const groups = getStaffFallbackPromptGroups(account?.roles || []);
  if (groups.length > 0) return groups[0].prompts;
  return ['Hướng dẫn xem thông báo và cảnh báo vận hành hệ thống'];
}
