(() => {
  const tokenKey = "cavt-demo-access-token";
  const documentStatusLabels = {
    approved: { en: "Approved", ar: "معتمد" },
    draft: { en: "Draft", ar: "مسودة" },
    superseded: { en: "Superseded", ar: "مستبدل" },
    pending: { en: "Pending", ar: "قيد المراجعة" },
    rejected: { en: "Rejected", ar: "مرفوض" },
  };
  const roleLabels = {
    staff: { en: "Staff", ar: "موظف" },
    reviewer: { en: "Reviewer", ar: "مراجع" },
  };
  const translations = {
    en: {
      "PRIVATE DOCUMENT WORKSPACE": "PRIVATE DOCUMENT WORKSPACE",
      "Find the right record.": "Find the right record.",
      "Know why it matters.": "Know why it matters.",
      "Search authorized records, inspect every source, and keep filing decisions in human hands.": "Search authorized records, inspect every source, and keep filing decisions in human hands.",
      "Review-first demo": "Review-first demo",
      "Only records granted to your account are searchable. Offline multilingual vector and full-text search supports extractive answers with source citations. Filing suggestions are previews; confirmation never changes source files.": "Only records granted to your account are searchable. Offline multilingual vector and full-text search supports extractive answers with source citations. Filing suggestions are previews; confirmation never changes source files.",
      "GET STARTED": "GET STARTED",
      "Sign in to your workspace": "Sign in to your workspace",
      "Use an account provisioned for this demo environment.": "Use an account provisioned for this demo environment.",
      "Session token stays in this browser tab and is cleared when you sign out.": "Session token stays in this browser tab and is cleared when you sign out.",
      "Sign in": "Sign in",
      "Your workspace": "Your workspace",
      "Refresh records": "Refresh records",
      "Sign out": "Sign out",
      "ASK THE RECORDS": "ASK THE RECORDS",
      "What do you need to find?": "What do you need to find?",
      "Find a document": "Find a document",
      "Find agreement records": "Find agreement records",
      "Find follow-up records": "Find follow-up records",
      "Filing recommendation": "Filing recommendation",
      "Auto": "Auto",
      "English": "English",
      "Document ID": "Document ID",
      "Previous versions": "Previous versions",
      "Superseded": "Superseded",
      "Quoted evidence is in another language; text is unchanged. No machine translation was performed.": "Quoted evidence is in another language; text is unchanged. No machine translation was performed.",
      "Report to review": "Report to review",
      "Only documents you can access are listed.": "Only documents you can access are listed.",
      "Grounded in authorized records, not open-web search.": "Grounded in authorized records, not open-web search.",
      "No supported answer was found in the records available to your account.": "No supported answer was found in the records available to your account.",
      "Source": "Source",
      "Status": "Status",
      "Shared folder": "Shared folder",
      "Not specified": "Not specified",
      "ACCESSIBLE RECORDS": "ACCESSIBLE RECORDS",
      "Your library": "Your library",
      "HUMAN REVIEW": "HUMAN REVIEW",
      "Review queue": "Review queue",
      "PRIVATE BY DESIGN": "PRIVATE BY DESIGN",
      "Source-cited · Human-reviewed · Synthetic data": "Source-cited · Human-reviewed · Synthetic data",
    },
    ar: {
      "PRIVATE DOCUMENT WORKSPACE": "مساحة عمل خاصة للمستندات",
      "Find the right record.": "اعثر على السجل المناسب.",
      "Know why it matters.": "واعرف سبب أهميته.",
      "Search authorized records, inspect every source, and keep filing decisions in human hands.": "ابحث في السجلات المصرح بها، وراجع كل مصدر، واترك قرارات الإيداع للمراجعة البشرية.",
      "Review-first demo": "عرض تجريبي مع مراجعة بشرية",
      "Only records granted to your account are searchable. Offline multilingual vector and full-text search supports extractive answers with source citations. Filing suggestions are previews; confirmation never changes source files.": "لا يمكن البحث إلا في السجلات المصرح بها لحسابك. يدعم البحث الدلالي متعدد اللغات دون اتصال واسترجاع النص الكامل إجابات مقتبسة مع مصادرها. مقترحات الإيداع للمراجعة فقط؛ ولا يغيّر التأكيد الملفات المصدرية.",
      "GET STARTED": "ابدأ",
      "Sign in to your workspace": "سجّل الدخول إلى مساحة عملك",
      "Use an account provisioned for this demo environment.": "استخدم حساباً مخصصاً لهذه البيئة التجريبية.",
      "Session token stays in this browser tab and is cleared when you sign out.": "يبقى رمز الجلسة في علامة التبويب الحالية ويُحذف عند تسجيل الخروج.",
      "Sign in": "تسجيل الدخول",
      "Your workspace": "مساحة عملك",
      "Refresh records": "تحديث السجلات",
      "Sign out": "تسجيل الخروج",
      "ASK THE RECORDS": "اسأل السجلات",
      "What do you need to find?": "ما الذي تريد العثور عليه؟",
      "Find a document": "العثور على مستند",
      "Find agreement records": "العثور على سجلات الاتفاقيات",
      "Find follow-up records": "العثور على سجلات المتابعة",
      "Filing recommendation": "توصية الإيداع",
      "Auto": "تلقائي",
      "English": "الإنجليزية",
      "Document ID": "معرّف المستند",
      "Previous versions": "الإصدارات السابقة",
      "Superseded": "مستبدل",
      "Quoted evidence is in another language; text is unchanged. No machine translation was performed.": "الاقتباس بلغته الأصلية دون تغيير. لم تُجرَ ترجمة آلية.",
      "Report to review": "التقرير المطلوب مراجعته",
      "Only documents you can access are listed.": "تظهر هنا المستندات المصرح لك بالوصول إليها فقط.",
      "Grounded in authorized records, not open-web search.": "الإجابة مستندة إلى السجلات المصرح بها، وليست بحثاً مفتوحاً على الإنترنت.",
      "No supported answer was found in the records available to your account.": "لم نعثر على إجابة مدعومة في السجلات المتاحة لحسابك.",
      "Source": "المصدر",
      "Status": "الحالة",
      "Shared folder": "المجلد المشترك",
      "Not specified": "غير محدد",
      "ACCESSIBLE RECORDS": "السجلات المتاحة",
      "Your library": "مكتبتك",
      "HUMAN REVIEW": "مراجعة بشرية",
      "Review queue": "قائمة المراجعة",
      "PRIVATE BY DESIGN": "خصوصية مدمجة",
      "Source-cited · Human-reviewed · Synthetic data": "موثق بالمصادر · مراجعة بشرية · بيانات اصطناعية",
    },
  };
  const state = {
    token: sessionStorage.getItem(tokenKey),
    locale: (() => {
      try {
        return JSON.parse(localStorage.getItem("cavt-ui-locale") || "{}").lang === "ar"
          ? "ar"
          : "en";
      } catch {
        return "en";
      }
    })(),
    roles: [],
    documents: [],
    pendingPreviews: [],
    selectedPreview: null,
  };
  const byId = (id) => document.getElementById(id);
  function detectQuestionLanguage(question) {
    const arabicLetters = (question.match(/[\u0621-\u064A\u066E-\u06D3\u06FA-\u06FC]/g) || []).length;
    const latinLetters = (question.match(/[A-Za-z]/g) || []).length;
    return arabicLetters > latinLetters ? "ar" : "en";
  }
  function answerLocale() {
    const selected = byId("locale").value;
    return selected === "auto"
      ? detectQuestionLanguage(byId("question").value)
      : selected;
  }
  const elements = {
    apiStatus: byId("api-status"),
    loginPanel: byId("login-panel"),
    loginForm: byId("login-form"),
    loginMessage: byId("login-message"),
    workspace: byId("workspace"),
    workspaceUser: byId("workspace-user"),
    workspaceRole: byId("workspace-role"),
    records: byId("records-list"),
    recordsEmpty: byId("records-empty"),
    recordCount: byId("record-count"),
    followups: byId("followups-list"),
    followupsEmpty: byId("followups-empty"),
    reviewList: byId("review-list"),
    reviewHint: byId("review-hint"),
    reviewCount: byId("review-count"),
    reviewDetail: byId("review-detail"),
    auditPanel: byId("audit-panel"),
    auditList: byId("audit-list"),
    auditEmpty: byId("audit-empty"),
    task: byId("task"),
    documentField: byId("document-field"),
    documentId: byId("document-id"),
    askForm: byId("ask-form"),
    askSubmit: byId("ask-submit"),
    uploadForm: byId("upload-form"),
    uploadMessage: byId("upload-message"),
    answer: byId("answer-output"),
    language: byId("language-toggle"),
  };

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function setDirectText(element, text) {
    for (const child of [...element.childNodes]) {
      if (child.nodeType === Node.TEXT_NODE) child.remove();
    }
    element.insertBefore(document.createTextNode(` ${text} `), element.firstChild);
  }

  function applyLanguage() {
    const strings = translations[state.locale];
    document.documentElement.lang = state.locale;
    document.documentElement.dir = state.locale === "ar" ? "rtl" : "ltr";
    byId("hero-first").textContent = strings["Find the right record."];
    byId("hero-second").textContent = strings["Know why it matters."];
    byId("intro-copy").textContent = strings[
      "Search authorized records, inspect every source, and keep filing decisions in human hands."
    ];
    byId("footer-copy").textContent = strings[
      "Source-cited · Human-reviewed · Synthetic data"
    ];
    byId("privacy-copy").textContent = strings[
      "Session token stays in this browser tab and is cleared when you sign out."
    ];
    byId("language-toggle").setAttribute(
      "aria-label",
      state.locale === "ar" ? "تغيير اللغة" : "Switch language",
    );
    if (elements.workspaceRole) {
      elements.workspaceRole.textContent = state.roles.length
        ? state.roles.map((role) => roleLabels[role]?.[state.locale] || role).join(" · ")
        : (state.locale === "ar" ? "الدور غير متاح" : "Role unavailable");
    }
    for (const element of document.querySelectorAll("[data-en][data-ar]")) {
      setDirectText(element, element.dataset[state.locale]);
    }
    for (const [english, translated] of Object.entries(strings)) {
      const candidates = document.querySelectorAll("h1, h2, p, .eyebrow, .section-kicker, .notice strong, .notice p span, .footer span, option");
      for (const element of candidates) {
        const key = element.dataset.translationKey || element.textContent.trim();
        if (key === english) {
          element.dataset.translationKey = english;
          element.textContent = state.locale === "ar" ? translated : english;
        }
      }
    }
    byId("question").placeholder = state.locale === "ar"
      ? "مثال: ما الإجراء المعتمد للوصول إلى السجلات؟"
      : "e.g. Which approved procedure covers record access?";
    elements.language.textContent = state.locale === "ar" ? "English" : "العربية";
  }

  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (state.token) headers.set("Authorization", `Bearer ${state.token}`);
    if (
      options.body !== undefined
      && !(options.body instanceof FormData)
    ) headers.set("Content-Type", "application/json");
    let response;
    try {
      response = await fetch(path, { ...options, headers });
    } catch {
      throw new Error("Cannot reach the CAVT API. Check that the local server is running.");
    }
    const isJson = response.headers.get("content-type")?.includes("application/json");
    const payload = isJson ? await response.json() : await response.text();
    if (!response.ok) {
      const detail = typeof payload === "object" && payload !== null ? payload.detail : "";
      if (response.status === 401 && state.token) clearSession();
      throw new Error(detail || `Request failed (${response.status}).`);
    }
    return payload;
  }

  function clearSession() {
    state.token = null;
    state.documents = [];
    state.pendingPreviews = [];
    state.selectedPreview = null;
    sessionStorage.removeItem(tokenKey);
    elements.workspace.classList.add("hidden");
    elements.loginPanel.classList.remove("hidden");
    elements.loginMessage.textContent = "";
    elements.answer.replaceChildren();
    renderRecords();
    renderPreviewQueue();
  }

  async function checkApi() {
    try {
      const response = await fetch("/api/health");
      if (!response.ok) throw new Error("API unavailable");
      let readyResponse = await fetch("/api/ready");
      const ready = readyResponse.ok ? await readyResponse.json() : { ready: false };
      elements.apiStatus.className = ready.ready ? "status-pill online" : "status-pill offline";
      elements.apiStatus.replaceChildren(
        node("i"),
        document.createTextNode(ready.ready ? "System ready" : "API online · retrieval not ready"),
      );
    } catch {
      elements.apiStatus.className = "status-pill offline";
      elements.apiStatus.replaceChildren(node("i"), document.createTextNode("API offline"));
    }
  }

  async function startWorkspace(username, roles = []) {
    elements.loginPanel.classList.add("hidden");
    elements.workspace.classList.remove("hidden");
    elements.workspaceUser.textContent = username || "Signed in";
    elements.workspaceRole.textContent = roles.length
      ? roles.map((role) => roleLabels[role]?.[state.locale] || role).join(" · ")
      : (state.locale === "ar" ? "الدور غير متاح" : "Role unavailable");
    const canFile = roles.includes("staff");
    document
      .querySelector('.workspace-nav a[href="/filing.html"]')
      ?.classList.toggle("hidden", !canFile);
    const filingOption = byId("task").querySelector('option[value="filing"]');
    if (filingOption) filingOption.hidden = !canFile;
    elements.auditPanel.classList.toggle(
      "hidden",
      !state.roles.includes("reviewer"),
    );
    await Promise.all([
      loadDocuments(),
      loadFollowups(),
      loadPreviewQueue(),
      ...(state.roles.includes("reviewer") ? [loadAudit()] : []),
    ]);
  }

  async function loadDocuments() {
    elements.records.replaceChildren();
    elements.recordsEmpty.textContent = "Loading your authorized records…";
    elements.recordCount.textContent = "…";
    try {
      state.documents = await api("/api/documents");
      renderRecords();
      renderDocumentChoices();
    } catch (error) {
      state.documents = [];
      renderRecords(error.message);
    }
  }

  function renderRecords(error) {
    elements.records.replaceChildren();
    elements.recordCount.textContent = String(state.documents.length);
    elements.recordsEmpty.classList.toggle("hidden", state.documents.length > 0);
    if (error) {
      elements.recordsEmpty.classList.remove("hidden");
      elements.recordsEmpty.textContent = error;
    } else if (state.documents.length === 0) {
      elements.recordsEmpty.textContent = state.token
        ? "No records are currently shared with this account."
        : "Sign in to load records shared with your account.";
    }
    for (const record of state.documents) {
      const item = node("li", "record-item");
      item.append(node("span", "record-icon", "▤"));
      const info = node("span", "record-info");
      info.append(node("strong", "", record.title));
      info.append(node("span", "", `Record ${record.id}`));
      item.append(info);
      elements.records.append(item);
    }
  }

  function renderDocumentChoices() {
    elements.documentId.replaceChildren();
    for (const record of state.documents) {
      const option = node("option", "", record.title);
      option.value = String(record.id);
      elements.documentId.append(option);
    }
    if (!state.documents.length) {
      const option = node("option", "", "No accessible records");
      option.value = "";
      elements.documentId.append(option);
    }
    elements.documentId.disabled = !state.documents.length;
  }

  async function loadFollowups() {
    elements.followups.replaceChildren();
    elements.followupsEmpty.textContent = state.locale === "ar"
      ? "جارٍ تحميل المراسلات المصرح بها..."
      : "Loading authorized follow-up correspondence…";
    try {
      const followups = await api("/api/followups");
      elements.followupsEmpty.classList.toggle("hidden", followups.length > 0);
      if (!followups.length) {
        elements.followupsEmpty.textContent = state.locale === "ar"
          ? "لا توجد مراسلات متابعة متاحة."
          : "No follow-up correspondence is available.";
      }
      for (const followup of followups) {
        const item = node("li", "record-item");
        const info = node("span", "record-info");
        info.append(node("strong", "", followup.title));
        info.append(node(
          "span",
          "",
          `${followup.reference || `#${followup.document_id}`} · ${followup.due_date || (state.locale === "ar" ? "موعد غير محدد" : "No due date")} · ${followup.uncertain ? (state.locale === "ar" ? "حالة غير مؤكدة" : "Status uncertain") : followup.status || ""}`,
        ));
        item.append(info);
        if (followup.evidence?.quote) {
          const evidence = node("span", "followup-evidence", followup.evidence.quote);
          evidence.setAttribute("dir", "auto");
          item.append(evidence);
        }
        elements.followups.append(item);
      }
    } catch (error) {
      elements.followupsEmpty.classList.remove("hidden");
      elements.followupsEmpty.textContent = error.message;
    }
  }

  async function loadAudit() {
    elements.auditList.replaceChildren();
    try {
      const events = await api("/api/audit?limit=50");
      elements.auditEmpty.classList.toggle("hidden", events.length > 0);
      if (!events.length) {
        elements.auditEmpty.textContent = state.locale === "ar"
          ? "لا توجد أحداث مراجعة مصرح بها."
          : "No authorized audit events are available.";
      }
      for (const event of events) {
        const item = node("li", "record-item");
        const info = node("span", "record-info");
        info.append(node("strong", "", event.action));
        info.append(node(
          "span",
          "",
          `${event.actor_username || "System"} · ${event.resource_type} ${event.resource_id} · ${new Date(event.created_at).toLocaleString()}`,
        ));
        item.append(info);
        elements.auditList.append(item);
      }
    } catch (error) {
      elements.auditEmpty.classList.remove("hidden");
      elements.auditEmpty.textContent = error.message;
    }
  }

  async function loadPreviewQueue() {
    elements.reviewList.replaceChildren();
    elements.reviewHint.textContent = "Loading assigned previews…";
    elements.reviewCount.textContent = "…";
    elements.reviewDetail.classList.add("hidden");
    try {
      state.pendingPreviews = await api("/api/previews?state=pending");
      renderPreviewQueue();
    } catch (error) {
      state.pendingPreviews = [];
      elements.reviewCount.textContent = "—";
      elements.reviewHint.textContent = error.message.includes("permissions")
        ? "Reviewer access is required to see assigned previews."
        : error.message;
      elements.reviewHint.classList.remove("hidden");
    }
  }

  function renderPreviewQueue() {
    elements.reviewList.replaceChildren();
    elements.reviewCount.textContent = String(state.pendingPreviews.length);
    elements.reviewHint.classList.toggle("hidden", state.pendingPreviews.length > 0);
    if (!state.pendingPreviews.length) {
      elements.reviewHint.textContent = state.token
        ? "No pending previews are assigned to this account (reviewer access required)."
        : "Pending previews assigned to your reviewer account appear here.";
    }
    for (const preview of state.pendingPreviews) {
      const button = node("button", "review-item");
      button.type = "button";
      button.setAttribute("aria-current", String(state.selectedPreview === preview.id));
      const title = state.documents.find((item) => item.id === preview.document_id)?.title
        || `Document ${preview.document_id}`;
      button.append(node("span", "", title));
      button.append(node("small", "", `#${preview.id} · rev ${preview.revision}`));
      button.addEventListener("click", () => openPreview(preview.id));
      elements.reviewList.append(button);
    }
  }

  async function openPreview(id) {
    state.selectedPreview = id;
    renderPreviewQueue();
    elements.reviewDetail.classList.remove("hidden");
    elements.reviewDetail.replaceChildren(node("p", "empty-state", "Loading preview…"));
    try {
      renderPreviewDetail(await api(`/api/previews/${id}`));
    } catch (error) {
      elements.reviewDetail.replaceChildren(node("div", "error-box", error.message));
    }
  }

  function renderPreviewDetail(data) {
    const preview = data.preview;
    elements.reviewDetail.replaceChildren();
    elements.reviewDetail.append(node("h3", "", "Suggested filing"));
    const fields = node("div", "review-fields");
    for (const [label, value] of [
      ["Category", preview.category],
      ["Department", preview.department],
      ["Folder", preview.folder],
      ["Tags", preview.tags.join(", ")],
      ["Expires", new Date(preview.expires_at).toLocaleString()],
    ]) {
      const row = node("div");
      row.append(node("strong", "", `${label}: `), document.createTextNode(value || "Not set"));
      fields.append(row);
    }
    elements.reviewDetail.append(fields);
    for (const citation of data.citations || []) {
      const citationBox = node("div", "citation");
      citationBox.append(node("div", "citation-title", `${citation.title} · p. ${citation.page}`));
      citationBox.append(node("p", "citation-quote", citation.quote));
      elements.reviewDetail.append(citationBox);
    }
    const buttons = node("div", "review-buttons");
    const confirmButton = node("button", "button button-success", "Confirm (simulated)");
    confirmButton.type = "button";
    confirmButton.addEventListener("click", () => decidePreview(preview, "confirm"));
    const rejectButton = node("button", "button button-danger", "Reject");
    rejectButton.type = "button";
    rejectButton.addEventListener("click", () => decidePreview(preview, "reject"));
    buttons.append(confirmButton, rejectButton);
    elements.reviewDetail.append(buttons);
  }

  async function decidePreview(preview, action) {
    if (action === "confirm" && !window.confirm("Confirm this simulated preview? No official record will be changed.")) return;
    const reason = action === "reject" ? window.prompt("Why are you rejecting this filing suggestion?") : null;
    if (action === "reject" && (!reason || !reason.trim())) return;
    const button = elements.reviewDetail.querySelector("button");
    if (button) button.disabled = true;
    try {
      await api(`/api/previews/${preview.id}/${action}`, {
        method: "POST",
        body: JSON.stringify(action === "confirm"
          ? { revision: preview.revision, confirmed: true }
          : { revision: preview.revision, reason: reason.trim() }),
      });
      elements.reviewDetail.replaceChildren(node("p", "empty-state", `Preview ${action === "confirm" ? "confirmed (simulated)" : "rejected"}.`));
      await loadPreviewQueue();
    } catch (error) {
      elements.reviewDetail.replaceChildren(node("div", "error-box", error.message));
    }
  }

  function renderAnswer(result, locale) {
    elements.answer.replaceChildren();
    const card = node("article", "answer-card");
    const meta = node("div", "answer-meta");
    meta.append(node("span", "answer-state", result.state));
    meta.firstChild.dataset.state = result.state;
    meta.append(node("span", "", result.elapsed_ms == null ? "" : `${result.elapsed_ms} ms`));
    card.append(meta);
    if (result.state === "insufficient") {
      const noAnswer = node(
        "p",
        "no-answer-state",
        result.answer || (
          locale === "ar"
            ? "لم نعثر على إجابة موثقة في مستنداتك."
            : "No verified answer found in your documents."
        ),
      );
      noAnswer.setAttribute("role", "status");
      noAnswer.setAttribute("dir", "auto");
      card.append(noAnswer);
    } else if (result.state === "conflict") {
      const conflict = node(
        "p",
        "answer-warning",
        locale === "ar"
          ? "توجد مصادر متعارضة؛ راجع الاقتباسات أدناه جنبًا إلى جنب."
          : "Conflicting sources found; compare the cited passages below.",
      );
      conflict.setAttribute("role", "status");
      card.append(conflict);
    } else if (result.answer?.trim()) {
      const answerText = node("p", "answer-text", result.answer);
      answerText.setAttribute("dir", "auto");
      card.append(answerText);
    }
    if (result.preview) {
      const filing = node("div", "citation");
      filing.append(node("div", "citation-title", "Filing suggestion · pending human review"));
      filing.append(node("p", "citation-quote", `${result.preview.category || "Uncategorized"} · ${result.preview.folder || "No destination"}`));
      card.append(filing);
      const refresh = node("button", "button button-quiet", "Refresh review queue");
      refresh.type = "button";
      refresh.addEventListener("click", loadPreviewQueue);
      card.append(refresh);
    }
    if (result.citations?.length) {
      const citations = node("div", "citation-list");
      citations.setAttribute("aria-label", "Answer sources");
      const hasLanguageMismatch = result.citations.some((citation) => {
        const evidenceLanguage = citation.language?.split(/[-_]/)[0]?.toLowerCase();
        return ["ar", "en"].includes(evidenceLanguage)
          && evidenceLanguage !== locale;
      });
      if (hasLanguageMismatch) {
        card.append(node(
          "p",
          "language-mismatch-note",
          translations[locale]["Quoted evidence is in another language; text is unchanged. No machine translation was performed."],
        ));
      }
      for (const citation of result.citations) {
        const item = node("div", "citation");
        item.append(node("div", "citation-title", `${citation.title} · page ${citation.page}`));
        const source = citation.source === "diwan"
          ? "DIWAN"
          : citation.source === "shared"
            ? translations[locale]["Shared folder"]
            : translations[locale]["Not specified"];
        const status = citation.status
          ? documentStatusLabels[citation.status]?.[locale] || citation.status
          : translations[locale]["Not specified"];
        const details = node("p", "citation-source-meta");
        details.setAttribute("dir", "auto");
        details.append(document.createTextNode(
          `${translations[locale]["Document ID"]}: ${citation.document_id} · ${translations[locale]["Source"]}: ${source} · ${translations[locale]["Status"]}: ${status} · ${locale === "ar" ? "الإصدار" : "Version"}: ${citation.version || translations[locale]["Not specified"]} · ${locale === "ar" ? "التاريخ" : "Date"}: `,
        ));
        const dateValue = node(
          "span",
          "citation-date",
          citation.date || translations[locale]["Not specified"],
        );
        dateValue.setAttribute("dir", "ltr");
        details.append(dateValue);
        item.append(details);
        const quote = node("p", "citation-quote");
        quote.setAttribute("dir", "auto");
        quote.append(node("mark", "citation-highlight", citation.quote));
        item.append(quote);
        if (citation.previous_versions?.length) {
          const history = node("div", "previous-version-history");
          history.append(node(
            "p",
            "citation-source-meta",
            translations[locale]["Previous versions"],
          ));
          const list = node("ul", "previous-version-list");
          for (const version of citation.previous_versions) {
            const target = `previous-${citation.id}-${version.document_id}`;
            const row = node("li", "previous-version");
            row.id = target;
            const link = node(
              "a",
              "previous-version-link",
              `${version.source_record_id || version.document_id} · v${version.version}`,
            );
            link.href = `#${target}`;
            row.append(link);
            row.append(node(
              "span",
              "previous-version-status",
              translations[locale]["Superseded"],
            ));
            const previousDate = node(
              "span",
              "citation-date",
              version.date || translations[locale]["Not specified"],
            );
            previousDate.setAttribute("dir", "ltr");
            row.append(
              node("span", "previous-version-title", version.title),
              previousDate,
            );
            list.append(row);
          }
          history.append(list);
          item.append(history);
        }
        citations.append(item);
      }
      card.append(citations);
    }
    for (const warning of result.warnings || []) {
      card.append(node("div", "answer-warning", warning.message));
    }
    elements.answer.append(card);
  }

  elements.loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    elements.loginMessage.textContent = "";
    const submit = elements.loginForm.querySelector("button[type=submit]");
    submit.disabled = true;
    try {
      const form = new FormData(elements.loginForm);
      const payload = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          username: form.get("username"),
          password: form.get("password"),
        }),
      });
      state.token = payload.access_token;
      sessionStorage.setItem(tokenKey, state.token);
      state.roles = payload.roles || [];
      await startWorkspace(payload.username, state.roles);
    } catch (error) {
      elements.loginMessage.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });

  elements.task.addEventListener("change", () => {
    elements.documentField.classList.toggle("hidden", elements.task.value !== "filing");
  });
  for (const button of document.querySelectorAll(".example-question")) {
    button.addEventListener("click", () => {
      const locale = state.locale;
      const queryKey = locale === "ar" ? "queryAr" : "queryEn";
      byId("question").value = button.dataset[queryKey];
      if (button.dataset.task) elements.task.value = button.dataset.task;
      byId("question").focus();
    });
  }
  elements.askForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    elements.answer.replaceChildren();
    elements.askSubmit.disabled = true;
    elements.askSubmit.textContent = "Working…";
    const payload = {
      task: elements.task.value,
      question: byId("question").value.trim(),
      locale: answerLocale(),
    };
    if (payload.task === "filing") payload.document_id = Number(elements.documentId.value);
    try {
      renderAnswer(await api("/api/ask", {
        method: "POST",
        body: JSON.stringify(payload),
      }), payload.locale);
      if (payload.task === "filing") await loadPreviewQueue();
    } catch (error) {
      const card = node("article", "answer-card");
      const meta = node("div", "answer-meta");
      const errorState = node("span", "answer-state", state.locale === "ar" ? "خطأ" : "Error");
      errorState.dataset.state = "error";
      meta.append(errorState);
      card.append(meta, node("div", "error-box", error.message));
      elements.answer.append(card);
    } finally {
      elements.askSubmit.disabled = false;
      elements.askSubmit.replaceChildren(document.createTextNode("Ask "), node("span", "", "→"));
    }
  });
  elements.uploadForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = elements.uploadForm.querySelector("button[type=submit]");
    submit.disabled = true;
    elements.uploadMessage.textContent = "";
    try {
      const payload = await api("/api/documents/upload", {
        method: "POST",
        body: new FormData(elements.uploadForm),
      });
      elements.uploadMessage.textContent = state.locale === "ar"
        ? `تمت الفهرسة محليًا: ${payload.chunk_count} مقطع.`
        : `Indexed locally: ${payload.chunk_count} passage(s).`;
      elements.uploadForm.reset();
      await loadDocuments();
    } catch (error) {
      elements.uploadMessage.textContent = error.message;
      elements.uploadMessage.setAttribute("role", "alert");
    } finally {
      submit.disabled = false;
    }
  });

  byId("refresh-documents").addEventListener("click", loadDocuments);
  byId("refresh-followups").addEventListener("click", loadFollowups);
  byId("refresh-audit").addEventListener("click", loadAudit);
  byId("sign-out").addEventListener("click", clearSession);
  elements.language.addEventListener("click", () => {
    state.locale = state.locale === "en" ? "ar" : "en";
    localStorage.setItem("cavt-ui-locale", JSON.stringify({ lang: state.locale }));
    applyLanguage();
  });

  applyLanguage();
  checkApi();
  if (state.token) {
    api("/api/auth/me")
      .then((profile) => {
        state.roles = profile.roles || [];
        return startWorkspace(profile.username, state.roles);
      })
      .catch((error) => {
        elements.loginMessage.textContent = error.message;
      });
  }
})();
