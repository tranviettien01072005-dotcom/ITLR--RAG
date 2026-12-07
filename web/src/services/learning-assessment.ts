/** Versioned placement guidance, not a certificate or a runtime skills assessment.
 * Keep answer keys here on the server; publish only explicit public fields.
 */
import { z } from "zod";

export type DiagnosticTrack = "python" | "web" | "devops";
type Stage = 0 | 1 | 2;
type Skill = "foundations" | "build" | "practice";
interface Question {
  id: string;
  prompt: string;
  options: [string, string, string, string];
  skill: Skill;
  stage: Stage;
  correct: number;
  explanation: string;
}

const unknownOption = "Chưa biết / chưa thực hành";
function q(id: string, stage: Stage, prompt: string, options: [string, string, string], correct: number, explanation: string): Question {
  return { id, stage, skill: (["foundations", "build", "practice"] as const)[stage], prompt,
    options: [...options, unknownOption], correct, explanation };
}

const questions: Record<DiagnosticTrack, Question[]> = {
  python: [
    q("py-v2-alias", 0,
      "Bạn có a = [1, 2], rồi gán b = a và gọi b.append(3). Khi in a, kết quả là gì và vì sao?",
      ["[1, 2], vì phép gán luôn sao chép danh sách", "[1, 2, 3], vì a và b cùng tham chiếu một danh sách", "Lỗi vì chỉ a mới được phép thay đổi danh sách"], 1,
      "Phép gán b = a không sao chép danh sách. Hai tên trỏ đến cùng đối tượng nên append qua b cũng làm dữ liệu nhìn qua a thay đổi. Muốn bản sao nông có thể dùng a.copy()."),
    q("py-v2-input", 0,
      "Chương trình đọc tuổi bằng int(input()). Người dùng nhập 'abc' và chương trình dừng với ValueError. Bạn nên xử lý thế nào?",
      ["Bắt ValueError ở bước chuyển kiểu và yêu cầu nhập lại", "Bắt mọi lỗi rồi coi tuổi là 0 và tiếp tục như thành công", "Xóa bước chuyển kiểu và so sánh chuỗi tuổi với số"], 0,
      "Cần kiểm tra dữ liệu tại ranh giới nhập. Bắt đúng ValueError giúp thông báo và cho nhập lại mà không che các lỗi lập trình khác hoặc biến đầu vào sai thành một giá trị hợp lệ giả."),
    q("py-v2-default", 1,
      "Hàm def add(x, items=[]): items.append(x); return items giữ lại dữ liệu từ lần gọi trước. Cách sửa phù hợp là gì?",
      ["Đổi tên biến items để Python tạo danh sách mới", "Đặt items = [] thành biến toàn cục", "Dùng items=None và tạo danh sách mới trong hàm khi items is None"], 2,
      "Giá trị mặc định được tạo lúc định nghĩa hàm, nên danh sách mutable bị dùng chung. None làm dấu hiệu để tạo danh sách cho mỗi lần gọi mà vẫn tôn trọng danh sách do người gọi truyền vào."),
    q("py-v2-missing", 1,
      "Bạn đọc cấu hình dạng dict, trong đó timeout là tùy chọn và mặc định cần là 30. Biểu thức nào tránh KeyError khi khóa vắng mặt?",
      ["config['timeout'] or 30, vì truy cập khóa thiếu luôn trả None", "config.get('timeout', 30), sau đó kiểm tra kiểu và miền giá trị", "try mọi câu lệnh trong chương trình rồi bỏ qua toàn bộ exception"], 1,
      "dict.get trả mặc định khi khóa không tồn tại. Nó không kiểm tra kiểu hay thay thế giá trị None của khóa đã có; cấu hình vẫn cần được kiểm tra trước khi sử dụng."),
    q("py-v2-tests", 2,
      "Bạn viết hàm đọc file JSON. Muốn kiểm thử ổn định mà không sửa dữ liệu người dùng, bộ ca kiểm thử nào hợp lý nhất?",
      ["Dùng file tạm, thử JSON hợp lệ, JSON hỏng và file không tồn tại; kiểm cả giá trị lẫn lỗi", "Chỉ chạy một lần với file thật trên máy mình", "Ghi đè file cấu hình đang phục vụ để xem ứng dụng có chịu được không"], 0,
      "Fixture/file tạm giúp cô lập tác động. Các trường hợp hợp lệ, sai định dạng và thiếu file kiểm các nhánh hành vi khác nhau; cần assert đầu ra hoặc lỗi cụ thể, không chỉ thấy chương trình chạy xong."),
    q("py-v2-debug", 2,
      "Một bài test thất bại vì hàm tính tổng trả kết quả sai ở danh sách rỗng. Bước xử lý nào giúp tránh lỗi tái diễn?",
      ["Đổi expected của test cho khớp kết quả hiện tại", "Bọc hàm bằng except Exception rồi trả 0 cho mọi trường hợp", "Giữ ca tái hiện, xác định nguyên nhân, sửa hàm rồi chạy lại ca rỗng và các ca đang đúng"], 2,
      "Test tái hiện phải phản ánh yêu cầu. Sửa nguyên nhân rồi chạy cả ca lỗi và hồi quy giúp kiểm chứng hành vi mới; đổi expected tùy tiện hoặc nuốt mọi lỗi chỉ làm mất tín hiệu lỗi."),
  ],
  web: [
    q("web-v2-form", 0,
      "Một form đăng nhập chỉ có chữ gợi ý trong input; người dùng bàn phím và trình đọc màn hình khó xác định trường. Bạn sửa thế nào?",
      ["Thêm label liên kết với id của input, dùng button submit và kiểm tra thao tác bàn phím", "Thay mọi điều khiển bằng div có onclick", "Chỉ thêm màu đỏ và giữ nguyên cấu trúc"], 0,
      "Label cung cấp tên rõ ràng cho điều khiển, còn input/button HTML có sẵn hành vi bàn phím. Placeholder hoặc màu sắc đơn lẻ không thay thế được nhãn và cấu trúc form."),
    q("web-v2-http", 0,
      "Khi gửi form, tab Network cho thấy API trả HTTP 422 với thông báo email không hợp lệ. Bạn nên kiểm tra điều gì trước?",
      ["Tắt mọi kiểm tra dữ liệu ở server", "Xóa cache trình duyệt và đổi màu nút gửi", "So sánh request payload với contract API và hiển thị lỗi cho trường email"], 2,
      "Response 422 cùng thông báo cụ thể cho biết server đã nhận request nhưng từ chối dữ liệu. Đối chiếu payload và contract để sửa đầu vào; không bỏ validation để che lỗi."),
    q("web-v2-race", 1,
      "Ô tìm kiếm gửi request khi gõ. Kết quả truy vấn cũ về chậm và ghi đè kết quả mới. Cách xử lý nào bảo vệ giao diện đúng?",
      ["Luôn hiển thị response đến cuối cùng, dù thuộc query nào", "Gắn phiên bản request và chỉ nhận bản mới nhất; có thể hủy request cũ", "Tăng timeout để các response luôn về đúng thứ tự"], 1,
      "Thứ tự response không được đảm bảo bởi mạng. Kiểm tra request/version hiện hành trước khi cập nhật UI ngăn kết quả cũ ghi đè; abort giảm công việc thừa nhưng vẫn cần kiểm tra tính hiện hành."),
    q("web-v2-xss", 1,
      "Trang bình luận nhận chuỗi từ người dùng, có thể chứa <img onerror=...>. Nếu chỉ cần hiển thị văn bản, cách render nào phù hợp?",
      ["Gán textContent hoặc dùng template tự escape nội dung", "Nối chuỗi trực tiếp vào innerHTML", "Chỉ xóa từ script rồi đưa chuỗi còn lại vào HTML"], 0,
      "Nội dung người dùng là dữ liệu, không phải markup tin cậy. textContent/escaping hiển thị ký tự thay vì thực thi HTML; xóa một từ khóa không bao phủ được nhiều hình thức XSS khác."),
    q("web-v2-auth", 2,
      "API /orders/123 trả đơn của người khác nếu người dùng đổi ID trên URL. Cách sửa đúng nằm ở đâu?",
      ["Ẩn đường dẫn khỏi menu để người dùng không nhìn thấy", "Chỉ kiểm tra ID có phải số hay không", "Kiểm tra quyền sở hữu/quyền truy cập ở server cho từng request và thêm test truy cập chéo"], 2,
      "Đăng nhập hoặc ID đúng định dạng chưa chứng minh quyền đọc bản ghi. Server phải kiểm tra đối tượng theo danh tính/quyền của người gọi; test với hai tài khoản giúp phát hiện lỗi truy cập chéo."),
    q("web-v2-recovery", 2,
      "Người dùng bấm lưu hai lần vì mạng chậm và tạo hai đơn hàng. Thiết kế nào giải quyết cả retry lẫn nhấp lặp?",
      ["Chỉ đổi chữ nút thành Đang lưu", "Dùng idempotency key và ràng buộc ở server; UI khóa nút khi chờ và cho thử lại có kiểm soát", "Giả định người dùng sẽ không nhấp lặp"], 1,
      "Khóa nút cải thiện trải nghiệm nhưng không ngăn retry từ mạng hoặc client khác. Idempotency được thực thi ở server và transaction/ràng buộc phù hợp mới bảo vệ thao tác ghi khỏi bị lặp."),
  ],
  devops: [
    q("ops-v2-observe", 0,
      "Ứng dụng local không trả lời ở cổng 3000 sau khi bạn khởi động. Bước kiểm tra đầu tiên nào cung cấp bằng chứng hữu ích nhất?",
      ["Tắt toàn bộ firewall và mở mọi cổng ra Internet", "Khởi động lại máy nhiều lần cho đến khi hết lỗi", "Xem log khởi động, kiểm tra tiến trình/cổng lắng nghe và thử HTTP trên localhost"], 2,
      "Log, trạng thái tiến trình và cổng giúp phân biệt lỗi khởi động, sai cổng với lỗi HTTP. Kiểm tra local trước khi thay đổi mạng; mở mọi cổng không chỉ ra nguyên nhân và có thể tạo rủi ro."),
    q("ops-v2-secret", 0,
      "Bạn cần đưa API key cho ứng dụng container. Cách nào tránh lưu key vào lịch sử Git và các layer của image?",
      ["Viết key trong Dockerfile ENV rồi xóa dòng đó ở commit sau", "Cấp secret lúc chạy từ nơi quản lý riêng; không commit .env và không COPY nó vào image", "Đổi tên key thành biến bí mật rồi commit giá trị thật"], 1,
      "Đổi tên hoặc xóa dòng ở commit sau không xóa dữ liệu đã lưu trong Git/image layers. Secret nên được cấp lúc chạy, kiểm soát truy cập và loại khỏi build context/log; .gitignore không tự xóa secret đã bị theo dõi."),
    q("ops-v2-ports", 1,
      "Container chạy dịch vụ cổng 8080. Bạn chỉ muốn mở cổng 3000 trên máy mình để thực hành. Mapping nào giới hạn truy cập ở localhost?",
      ["127.0.0.1:3000:8080", "0.0.0.0:3000:8080 vì 0.0.0.0 chỉ có nghĩa localhost", "8080:3000 vì cổng ứng dụng phải đứng trước"], 0,
      "Mapping có dạng HOST_IP:HOST_PORT:CONTAINER_PORT. Bind 127.0.0.1 giới hạn cổng host vào loopback; 0.0.0.0 lắng nghe trên các giao diện mạng của host và không chỉ là localhost."),
    q("ops-v2-data", 1,
      "Sau khi xóa và tạo lại container database, dữ liệu biến mất. Bạn cần cải thiện thiết kế lưu trữ như thế nào?",
      ["Đổi tên container nhưng vẫn ghi dữ liệu chỉ vào writable layer", "Dùng latest để image tự giữ dữ liệu", "Dùng volume/bind mount phù hợp, đồng thời kiểm thử backup và restore trên dữ liệu thử"], 2,
      "Writable layer của container không phải cơ chế lưu trữ bền vững khi thay container. Volume giúp tách vòng đời dữ liệu, nhưng không thay thế backup; restore phải được thử để biết bản sao có dùng được."),
    q("ops-v2-health", 2,
      "Dashboard báo container running nhưng khách hàng vẫn nhận HTTP 500. Bạn nên dùng tiêu chí nào trước khi chuyển traffic sang bản mới?",
      ["Chỉ cần tiến trình chưa thoát là đủ", "Kiểm readiness và luồng HTTP thiết yếu; đối chiếu log và có điều kiện rollback rõ ràng", "Chờ một khoảng cố định rồi đánh dấu thành công dù chưa kiểm tra"], 1,
      "Running chỉ mô tả trạng thái tiến trình, không xác nhận ứng dụng phục vụ đúng. Readiness và kiểm thử luồng thiết yếu cung cấp bằng chứng phù hợp trước khi chuyển traffic; cần quan sát lỗi và chuẩn bị rollback."),
    q("ops-v2-rollback", 2,
      "Bản deploy mới lỗi sau khi thay đổi schema database. Nhận định nào đúng khi lập kế hoạch rollback?",
      ["Quay lại image cũ chưa chắc khôi phục schema/dữ liệu; cần kiểm tương thích và phương án phục hồi đã thử", "Đổi image về bản cũ luôn hoàn tác toàn bộ migration", "Xóa volume để hệ thống tự quay về dữ liệu cũ"], 0,
      "Image và trạng thái database có vòng đời riêng. Rollback cần xét schema tương thích ngược, migration và dữ liệu; phục hồi từ backup cũng có giới hạn mất dữ liệu và phải được diễn tập trước."),
  ],
};

const labels: Record<DiagnosticTrack, [string, string, string]> = {
  python: ["Dữ liệu và xử lý đầu vào", "Hàm và cấu hình", "Kiểm thử và gỡ lỗi"],
  web: ["Giao diện và HTTP", "Bất đồng bộ và render an toàn", "Quyền truy cập và thao tác ghi"],
  devops: ["Quan sát và quản lý secret", "Container, mạng và dữ liệu", "Readiness và phục hồi"],
};
const validTrack = z.enum(["python", "web", "devops"]);
const validAnswers = z.array(z.number().int().min(0).max(3)).length(6);

export function publicDiagnostic(track: DiagnosticTrack) {
  return {
    version: "v2" as const,
    questions: questions[validTrack.parse(track)].map(({ id, prompt, options, skill, stage }) => ({
      id, prompt, options: [...options], skill, stage,
    })),
  };
}

export function assessDiagnostic(track: DiagnosticTrack, input: unknown) {
  const selectedTrack = validTrack.parse(track);
  const answers = validAnswers.parse(input);
  const bank = questions[selectedTrack];
  const correctCount = bank.reduce((count, question, index) => count + Number(answers[index] === question.correct), 0);
  const skills = ([0, 1, 2] as const).map(stage => ({
    id: (["foundations", "build", "practice"] as const)[stage],
    label: labels[selectedTrack][stage], stage,
    score: bank.reduce((count, question, index) => count + Number(question.stage === stage && answers[index] === question.correct), 0),
    total: bank.filter(question => question.stage === stage).length,
  }));
  return {
    version: "v2" as const,
    // Preserve the existing 0–3 DB/agent input contract; exact count is separate.
    score: Math.round(correctCount * 3 / bank.length),
    correct_count: correctCount,
    total: bank.length,
    level: (correctCount >= 5 && skills[0].score === skills[0].total ? "intermediate" : "beginner") as "beginner" | "intermediate",
    skills,
    review: bank.map((question, index) => ({ question_id: question.id, prompt: question.prompt,
      selected: answers[index], correct: question.correct, explanation: question.explanation })),
  };
}
