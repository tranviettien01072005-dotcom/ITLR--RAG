/* Journey: mục tiêu → kế hoạch → nộp bài → huấn luyện viên.
   Server giữ toàn bộ trạng thái; client chỉ gửi yêu cầu có CSRF + idempotency key. */
(function () {
  "use strict";

  function csrfToken() {
    var m = document.cookie.match(/(?:^|;\s*)csrf=([a-f0-9]+)/);
    return m ? m[1] : "";
  }

  function uuid() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") return window.crypto.randomUUID();
    var bytes = new Uint8Array(16);
    window.crypto.getRandomValues(bytes);
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    var hex = Array.prototype.map.call(bytes, function (b) { return b.toString(16).padStart(2, "0"); }).join("");
    return hex.slice(0, 8) + "-" + hex.slice(8, 12) + "-" + hex.slice(12, 16) + "-" + hex.slice(16, 20) + "-" + hex.slice(20);
  }

  function message(kind, text) {
    var box = document.getElementById("journey-message");
    if (!box) return;
    box.textContent = "";
    if (!text) return;
    var p = document.createElement("p");
    p.className = kind === "error" ? "alert" : "notice";
    p.textContent = text;
    box.appendChild(p);
  }

  function esc(text) {
    return String(text == null ? "" : text).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  async function postJson(url, body) {
    var res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
      body: JSON.stringify(body),
    });
    var data = await res.json().catch(function () { return null; });
    if (!res.ok) {
      var err = new Error((data && (data.message || data.error)) || ("HTTP " + res.status));
      err.status = res.status;
      err.payload = data;
      throw err;
    }
    return data;
  }

  /* ── Bắt đầu kế hoạch ─────────────────────────────────────────────────── */
  var startForm = document.getElementById("journey-start-form");
  if (startForm) {
    var projectInput = startForm.querySelector("#project-slug");
    var goalInput = startForm.querySelector("#goal");
    var quizTrack = "";
    function updateQuiz() {
      var selected = projectInput.value;
      var goal = goalInput.value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
      var deployment = selected === "deploy-app" || (selected === "auto" && /\bdeploy(?:ment)?\b|trien khai|\bdocker\b|\bdevops\b/.test(goal));
      var nextTrack = deployment ? "devops" : "python";
      if (nextTrack === quizTrack) return;
      quizTrack = nextTrack;
      startForm.querySelectorAll("[data-quiz-track]").forEach(function (group) {
        var active = group.dataset.quizTrack === quizTrack;
        group.hidden = !active;
        group.querySelectorAll("input").forEach(function (input) {
          input.disabled = !active;
          input.required = active;
          input.checked = false;
        });
      });
    }
    projectInput.addEventListener("change", updateQuiz);
    goalInput.addEventListener("input", updateQuiz);
    updateQuiz();
    startForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      var questions = startForm.querySelectorAll('[data-quiz-track="' + quizTrack + '"] .journey-question');
      var answers = Array.from(questions, function (question) {
        var el = question.querySelector("input:checked");
        return el ? Number(el.value) : null;
      });
      if (answers.some(function (a) { return a === null; })) {
        message("error", "Hãy trả lời đủ " + questions.length + " tình huống.");
        return;
      }
      var rating = startForm.querySelector('input[name="self_rating"]:checked');
      var btn = startForm.querySelector('button[type="submit"]');
      btn.disabled = true;
      message("", "Đang tạo kế hoạch…");
      try {
        await postJson("/api/journey/start", {
          goal: startForm.querySelector("#goal").value.trim(),
          weekly_minutes: Number(startForm.querySelector("#weekly_minutes").value),
          self_rating: rating ? Number(rating.value) : 1,
          experience: startForm.querySelector("#experience").value.trim(),
          answers: answers,
          assessment_version: startForm.dataset.assessmentVersion,
          track: quizTrack,
          project_slug: projectInput.value,
          request_id: uuid(),
        });
        window.location.href = "/journey?notice=" + encodeURIComponent("Đã tạo kế hoạch. Nhiệm vụ đầu tiên đã mở.");
      } catch (err) {
        btn.disabled = false;
        message("error", err.message || "Không tạo được kế hoạch.");
      }
    });
  }

  /* ── Nộp bài ──────────────────────────────────────────────────────────── */
  var submitForm = document.getElementById("journey-submit-form");
  if (submitForm) {
    submitForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      var taskId = submitForm.getAttribute("data-task-id");
      var btn = submitForm.querySelector('button[type="submit"]');
      var content = submitForm.querySelector("#submission-content").value;
      if (!content.trim()) { message("error", "Bài nộp không được để trống."); return; }
      btn.disabled = true;
      message("", "Đang review tĩnh bài nộp… Bạn có thể tải lại trang để xem trạng thái hoặc hủy tác vụ.");
      try {
        var data = await postJson("/api/journey/tasks/" + encodeURIComponent(taskId) + "/submit", {
          content: content,
          language: submitForm.querySelector("#submission-language").value,
          request_id: uuid(),
        });
        if (data && data.duplicate) {
          message("", "Bài nộp này đã được xử lý trước đó.");
        }
        window.location.reload();
      } catch (err) {
        btn.disabled = false;
        var detail = err.payload && err.payload.steps && err.payload.steps.length
          ? " (" + err.payload.steps.map(function (s) { return s.tool + ": " + s.status; }).join(", ") + ")"
          : "";
        message("error", (err.message || "Không đánh giá được bài nộp.") + detail);
      }
    });
  }

  var isbnForm = document.getElementById("isbn-form");
  if (isbnForm) {
    isbnForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      var button = isbnForm.querySelector('button[type="submit"]');
      var result = document.getElementById("isbn-result");
      button.disabled = true;
      try {
        var taskId = encodeURIComponent(isbnForm.dataset.taskId);
        var data = await postJson("/api/journey/tasks/" + taskId + "/isbn", {
          match: isbnForm.elements.namedItem("match").value,
          missing: isbnForm.elements.namedItem("missing").value,
        });
        result.textContent = data.passed ? "Đã đạt bài áp dụng ISBN (trắc nghiệm)." :
          "Cần thử lại. Hãy xét khi nào vòng lặp đã kiểm tra hết danh sách.";
        if (data.passed) isbnForm.hidden = true;
      } catch (err) {
        result.textContent = err.message || "Không thể kiểm tra đáp án.";
      } finally {
        button.disabled = false;
      }
    });
  }

  /* ── Huấn luyện viên ──────────────────────────────────────────────────── */
  var chatForm = document.getElementById("journey-chat-form");
  if (chatForm) {
    chatForm.querySelectorAll("[data-coach-exercise]").forEach(function (button) {
      button.addEventListener("click", function () {
        var input = chatForm.querySelector("#chat-message");
        input.value = button.getAttribute("data-coach-exercise");
        input.focus();
      });
    });
    chatForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      var taskId = chatForm.getAttribute("data-task-id");
      var input = chatForm.querySelector("#chat-message");
      var text = input.value.trim();
      if (!text) return;
      var btn = chatForm.querySelector('button[type="submit"]');
      var list = document.getElementById("journey-messages");
      btn.disabled = true;
      message("", "Đang hỏi huấn luyện viên…");

      var pending = document.createElement("article");
      pending.className = "journey-message journey-message-user";
      pending.innerHTML = '<p class="meta">Bạn</p><p>' + esc(text) + "</p>";
      list.appendChild(pending);
      pending.scrollIntoView({ block: "nearest" });

      try {
        var data = await postJson("/api/journey/tasks/" + encodeURIComponent(taskId) + "/chat", {
          message: text,
          hint_level: Number(chatForm.querySelector("#hint-level").value),
          request_id: uuid(),
        });
        var result = data.result || {};
        var reply = document.createElement("article");
        reply.className = "journey-message journey-message-assistant";
        reply.innerHTML = '<p class="meta">Trợ lý · chế độ ' + esc(result.mode || "?") +
          " · bằng chứng " + esc(result.evidence_status || "?") + "</p>" +
          '<div class="journey-answer">' + (data.answer_html || "<p>" + esc(result.answer || "") + "</p>") + "</div>";
        if (result.limits && result.limits.length) {
          var note = document.createElement("p");
          note.className = "meta";
          note.textContent = result.limits.join(" ");
          reply.appendChild(note);
        }
        list.appendChild(reply);
        reply.scrollIntoView({ block: "nearest" });
        input.value = "";
        message("", "");
      } catch (err) {
        pending.remove();
        message("error", err.message || "Không nhận được phản hồi.");
      } finally {
        btn.disabled = false;
      }
    });
  }

  /* ── Hủy tác vụ đang chạy ─────────────────────────────────────────────── */
  document.querySelectorAll("[data-cancel-run]").forEach(function (button) {
    button.addEventListener("click", async function () {
      var runId = button.getAttribute("data-cancel-run");
      button.disabled = true;
      try {
        await postJson("/api/journey/runs/" + encodeURIComponent(runId) + "/cancel", {});
        window.location.reload();
      } catch (err) {
        button.disabled = false;
        message("error", err.message || "Không hủy được tác vụ.");
      }
    });
  });
})();
