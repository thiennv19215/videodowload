const form = document.querySelector("#download-form");
const urlInput = document.querySelector("#video-url");
const button = form.querySelector("button[type='submit']");
const buttonLabel = button.querySelector(".button-label");
const modeTabs = [...document.querySelectorAll(".mode-tab")];
const mediaTabs = [...document.querySelectorAll(".media-tab")];
const mediaSwitch = document.querySelector("#media-switch");
const statusPanel = document.querySelector("#status-panel");
const statusText = document.querySelector("#status-text");
const resultSection = document.querySelector("#result-section");
const formNote = document.querySelector("#form-note");

const MAX_URLS = 20;
const CLIENT_CONCURRENCY = 3;
let activeMode = "link";
let activeMedia = "video";
let singleResult = null;
let batchItems = [];

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function parseUrls(text) {
  const candidates = String(text || "")
    .split(/[\s,]+/)
    .map((value) => value.trim().replace(/[)>\]}.,;]+$/, ""))
    .filter((value) => /^https?:\/\//i.test(value));
  return [...new Set(candidates)].slice(0, MAX_URLS);
}

function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds <= 0) return "";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainder = Math.floor(seconds % 60);
  return hours
    ? `${hours}:${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`
    : `${minutes}:${String(remainder).padStart(2, "0")}`;
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "Không rõ dung lượng";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value >= 10 || unit === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[unit]}`;
}

function formatsFor(data) {
  const formats = Array.isArray(data?.formats) ? data.formats : [];
  return formats.filter((format) => format.type === activeMedia);
}

function preferredFormat(data) {
  const formats = formatsFor(data);
  if (activeMedia === "video") {
    return formats.find((format) => format.has_video && format.has_audio) || formats[0] || null;
  }
  return formats[0] || null;
}

function setLoading(isLoading, message = "Đang lấy thông tin video…") {
  button.disabled = isLoading;
  buttonLabel.textContent = isLoading ? "Đang xử lý" : activeMode === "link" ? "Tải về" : "Xem kênh";
  statusText.textContent = message;
  statusPanel.hidden = !isLoading;
}

function resetResult() {
  singleResult = null;
  batchItems = [];
  resultSection.replaceChildren();
  resultSection.hidden = true;
}

function showError(message) {
  singleResult = null;
  batchItems = [];
  resultSection.replaceChildren();
  const card = element("div", "empty-result");
  card.append(element("div", "empty-icon", "!"));
  card.append(element("h2", "", "Không thể xử lý liên kết"));
  card.append(element("p", "", message || "Vui lòng thử lại sau."));
  resultSection.append(card);
  resultSection.hidden = false;
}

function createDownloadLink(format) {
  const row = element("div", "format-row");
  const details = element("div");
  const name = element("div", "format-name");
  const badge = element("span", "format-badge", (format.ext || format.type || "file").toUpperCase());
  name.append(badge, document.createTextNode(format.label || "Tải xuống"));

  const notes = [formatBytes(format.filesize)];
  if (format.type === "video" && format.has_video && !format.has_audio) notes.push("Không có âm thanh");
  if (format.type === "audio") notes.push("Âm thanh gốc");
  details.append(name, element("p", "format-detail", notes.join(" · ")));

  const link = element("a", "download-link");
  link.href = format.download_url || format.stream_url;
  link.setAttribute("download", "");
  link.append(document.createTextNode("↓ "), document.createTextNode("Tải"));
  row.append(details, link);
  return row;
}

function renderVideo(data) {
  singleResult = data;
  batchItems = [];
  resultSection.replaceChildren();
  const card = element("article", "video-result");
  const summary = element("div", "video-summary");

  if (data.thumbnail) {
    const image = element("img", "video-thumbnail");
    image.src = data.thumbnail;
    image.alt = "Ảnh xem trước video";
    image.loading = "lazy";
    summary.append(image);
  } else {
    summary.classList.add("video-summary-no-image");
  }

  const copy = element("div");
  copy.append(element("p", "video-kicker", data.source || "VIDEO"));
  copy.append(element("h2", "video-title", data.title || "Video không có tiêu đề"));
  const metadata = [data.author, formatDuration(data.duration)].filter(Boolean).join(" · ");
  if (metadata) copy.append(element("p", "video-meta", metadata));
  summary.append(copy);
  card.append(summary);

  const formats = formatsFor(data);
  if (formats.length) {
    const list = element("div", "format-list");
    formats.forEach((format) => list.append(createDownloadLink(format)));
    card.append(list);
  } else {
    const typeName = activeMedia === "audio" ? "âm thanh trực tiếp" : "video trực tiếp";
    card.append(element("p", "video-meta", `Nền tảng không trả về định dạng ${typeName}.`));
  }

  resultSection.append(card);
  resultSection.hidden = false;
  resultSection.scrollIntoView({ behavior: "smooth", block: "start" });
}

function createSkeletonCard() {
  const card = element("article", "batch-card");
  card.append(element("div", "batch-thumb skeleton-block"));
  const body = element("div", "batch-card-body");
  body.append(element("div", "skeleton-line"), element("div", "skeleton-line short"));
  card.append(body);
  return card;
}

function renderBatchCard(index) {
  const item = batchItems[index];
  const slot = document.querySelector(`[data-batch-index="${index}"]`);
  if (!slot) return;
  slot.replaceChildren();

  if (item.status === "loading") {
    slot.append(createSkeletonCard());
    return;
  }

  const card = element("article", "batch-card");
  if (item.status === "error") {
    card.append(element("div", "batch-thumb empty-icon", "!"));
    const body = element("div", "batch-card-body");
    body.append(element("h3", "batch-card-title", "Không thể đọc video"));
    body.append(element("p", "batch-error", item.error || "Lỗi không xác định"));
    card.append(body);
    slot.append(card);
    return;
  }

  const data = item.data;
  if (data.thumbnail) {
    const image = element("img", "batch-thumb");
    image.src = data.thumbnail;
    image.alt = "";
    image.loading = "lazy";
    card.append(image);
  } else {
    card.append(element("div", "batch-thumb empty-icon", activeMedia === "audio" ? "♪" : "▶"));
  }

  const body = element("div", "batch-card-body");
  body.append(element("h3", "batch-card-title", data.title || "Video không có tiêu đề"));
  body.append(
    element(
      "p",
      "batch-card-meta",
      [data.source, data.author, formatDuration(data.duration)].filter(Boolean).join(" · "),
    ),
  );

  const formats = formatsFor(data);
  if (!formats.length) {
    body.append(element("p", "batch-error", activeMedia === "audio" ? "Không có luồng âm thanh trực tiếp" : "Không có luồng video trực tiếp"));
  } else {
    const actions = element("div", "batch-actions");
    const select = element("select", "format-select");
    select.setAttribute("aria-label", `Chọn chất lượng cho ${data.title || "video"}`);
    const preferred = preferredFormat(data);
    formats.forEach((format, formatIndex) => {
      const option = element(
        "option",
        "",
        `${format.label || format.ext} · ${formatBytes(format.filesize)}`,
      );
      option.value = String(formatIndex);
      option.selected = format === preferred;
      select.append(option);
    });
    item.selectedFormatIndex = Math.max(0, formats.indexOf(preferred));
    select.addEventListener("change", () => {
      item.selectedFormatIndex = Number(select.value);
    });

    const download = element("a", "download-link", "↓ Tải");
    const updateDownloadUrl = () => {
      const selected = formats[item.selectedFormatIndex] || formats[0];
      download.href = selected.download_url || selected.stream_url;
    };
    updateDownloadUrl();
    select.addEventListener("change", updateDownloadUrl);
    download.setAttribute("download", "");
    actions.append(select, download);
    body.append(actions);
  }
  card.append(body);
  slot.append(card);
}

function selectedBatchUrls() {
  return batchItems.flatMap((item) => {
    if (item.status !== "ready") return [];
    const formats = formatsFor(item.data);
    const selected = formats[item.selectedFormatIndex] || preferredFormat(item.data);
    return selected ? [selected.download_url || selected.stream_url] : [];
  });
}

function updateBatchHeader() {
  const ready = batchItems.filter((item) => item.status === "ready").length;
  const count = document.querySelector("#batch-count");
  const downloadAll = document.querySelector("#download-all");
  if (count) count.textContent = `${ready}/${batchItems.length} video sẵn sàng`;
  if (downloadAll) downloadAll.disabled = selectedBatchUrls().length === 0;
}

function renderBatchShell(urls) {
  singleResult = null;
  batchItems = urls.map((url) => ({ url, status: "loading", data: null, error: "", selectedFormatIndex: 0 }));
  resultSection.replaceChildren();

  const header = element("div", "batch-header");
  header.append(element("h2", "", "Danh sách video"));
  const controls = element("div");
  const count = element("span", "video-meta", `0/${urls.length} video sẵn sàng`);
  count.id = "batch-count";
  const downloadAll = element("button", "download-all-button", "Tải tất cả");
  downloadAll.id = "download-all";
  downloadAll.type = "button";
  downloadAll.disabled = true;
  downloadAll.addEventListener("click", () => {
    selectedBatchUrls().forEach((url) => {
      const anchor = element("a");
      anchor.href = url;
      anchor.setAttribute("download", "");
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
    });
  });
  controls.append(count, document.createTextNode(" "), downloadAll);
  header.append(controls);

  const list = element("div", "batch-list");
  urls.forEach((_, index) => {
    const slot = element("div");
    slot.dataset.batchIndex = String(index);
    slot.append(createSkeletonCard());
    list.append(slot);
  });
  resultSection.append(header, list);
  resultSection.hidden = false;
  resultSection.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function fetchJson(endpoint, body) {
  const response = await fetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((item) => item.msg || "Dữ liệu không hợp lệ").join(" · ")
      : data.detail;
    throw new Error(detail || "Máy chủ không thể xử lý liên kết này.");
  }
  return data;
}

async function fetchBatch(urls) {
  let cursor = 0;
  let completed = 0;
  const runner = async () => {
    while (cursor < urls.length) {
      const index = cursor;
      cursor += 1;
      try {
        batchItems[index].data = await fetchJson("/api/extract", { url: urls[index] });
        batchItems[index].status = "ready";
      } catch (error) {
        batchItems[index].status = "error";
        batchItems[index].error = error instanceof Error ? error.message : "Đã có lỗi xảy ra";
      }
      completed += 1;
      statusText.textContent = `Đã xử lý ${completed}/${urls.length} liên kết…`;
      renderBatchCard(index);
      updateBatchHeader();
    }
  };
  await Promise.all(Array.from({ length: Math.min(CLIENT_CONCURRENCY, urls.length) }, runner));
}

function renderChannel(data) {
  singleResult = null;
  batchItems = [];
  resultSection.replaceChildren();
  const items = Array.isArray(data.items) ? data.items : [];
  if (!items.length) {
    showError("Kênh chưa có video công khai hoặc nền tảng không hỗ trợ liệt kê kênh.");
    return;
  }

  const list = element("div", "channel-list");
  items.forEach((item) => {
    const card = element("article", "channel-item");
    if (item.thumbnail) {
      const image = element("img", "channel-thumb");
      image.src = item.thumbnail;
      image.alt = "";
      image.loading = "lazy";
      card.append(image);
    }
    const copy = element("div");
    copy.append(element("h3", "channel-title", item.title || "Video"));
    const action = element("button", "channel-action", "Chọn video");
    action.type = "button";
    action.addEventListener("click", () => {
      setMode("link");
      urlInput.value = item.url;
      resizeInput();
      form.requestSubmit();
    });
    copy.append(action);
    card.append(copy);
    list.append(card);
  });
  resultSection.append(list);
  resultSection.hidden = false;
  resultSection.scrollIntoView({ behavior: "smooth", block: "start" });
}

function setMode(mode) {
  activeMode = mode;
  modeTabs.forEach((tab) => {
    const selected = tab.dataset.mode === mode;
    tab.classList.toggle("is-active", selected);
    tab.setAttribute("aria-selected", String(selected));
  });
  mediaSwitch.hidden = mode !== "link";
  urlInput.placeholder = mode === "link" ? "Dán một hoặc nhiều liên kết video…" : "Dán liên kết kênh hoặc playlist…";
  buttonLabel.textContent = mode === "link" ? "Tải về" : "Xem kênh";
  formNote.textContent = mode === "link"
    ? `Có thể dán tối đa ${MAX_URLS} liên kết, phân tách bằng dấu phẩy hoặc xuống dòng.`
    : "Liệt kê tối đa 30 video công khai mới nhất từ kênh hoặc playlist.";
  resetResult();
  urlInput.focus();
}

function setMedia(media) {
  activeMedia = media;
  mediaTabs.forEach((tab) => {
    const selected = tab.dataset.media === media;
    tab.classList.toggle("is-active", selected);
    tab.setAttribute("aria-selected", String(selected));
  });
  if (singleResult) renderVideo(singleResult);
  if (batchItems.length) {
    batchItems.forEach((_, index) => renderBatchCard(index));
    updateBatchHeader();
  }
}

function resizeInput() {
  urlInput.style.height = "auto";
  urlInput.style.height = `${Math.min(urlInput.scrollHeight, 150)}px`;
}

modeTabs.forEach((tab) => tab.addEventListener("click", () => setMode(tab.dataset.mode)));
mediaTabs.forEach((tab) => tab.addEventListener("click", () => setMedia(tab.dataset.media)));
urlInput.addEventListener("input", resizeInput);
urlInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const urls = parseUrls(urlInput.value);
  if (!urls.length) {
    showError("Hãy nhập ít nhất một liên kết http hoặc https hợp lệ.");
    return;
  }

  resetResult();
  setLoading(true, activeMode === "link" ? "Đang lấy các lựa chọn tải…" : "Đang đọc danh sách video…");
  try {
    if (activeMode === "channel") {
      const data = await fetchJson("/api/channel", { url: urls[0], limit: 30 });
      renderChannel(data);
    } else if (urls.length === 1) {
      renderVideo(await fetchJson("/api/extract", { url: urls[0] }));
    } else {
      renderBatchShell(urls);
      await fetchBatch(urls);
    }
  } catch (error) {
    showError(error instanceof Error ? error.message : "Đã có lỗi xảy ra.");
  } finally {
    setLoading(false);
  }
});
