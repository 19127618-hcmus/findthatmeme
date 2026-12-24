// Theo dõi ô bình luận / tin nhắn đang gõ, hiện dải meme phía trên, bấm vào thì đính file vào ô đó. Không bao giờ tự gửi.
(() => {
  const EDITOR = '[contenteditable="true"][role="textbox"]';
  // Ô viết bài đăng cũng là loại ô này nhưng không phải bình luận hay tin nhắn
  const POST = /on your mind|đang nghĩ gì|write something|viết gì đó|create a (public )?post|tạo bài viết|say something about|hãy nói gì đó/i;
  const WAIT = 250, TILE = 84, GAP = 8;

  const CSS = `
    :host { all: initial; }
    .bar { position: fixed; inset: auto; margin: 0; padding: 6px; border: 0; box-sizing: border-box; border-radius: 14px; overflow: visible;
      background: #fff; box-shadow: 0 2px 16px rgba(0,0,0,.22); font: 13px/1.4 system-ui, sans-serif; color: #16151B; }
    .row { display: flex; gap: 6px; overflow-x: auto; overscroll-behavior: contain; scrollbar-width: none; border-radius: 10px; }
    button { all: unset; box-sizing: border-box; cursor: pointer; }
    .tile { position: relative; flex: none; width: ${TILE}px; height: ${TILE}px; border-radius: 10px; overflow: hidden; background: rgba(125,125,135,.16); }
    .tile canvas { width: 100%; height: 100%; display: block; }
    .tile:hover, .tile:focus-visible, .close:focus-visible { outline: 2px solid #6A57F2; outline-offset: -2px; }
    .tile.busy canvas { opacity: .35; }
    .kind { position: absolute; left: 5px; bottom: 5px; padding: 1px 5px; border-radius: 5px; background: rgba(0,0,0,.65); color: #fff; font-size: 10px; font-weight: 600; }
    .close { position: absolute; top: -9px; right: -7px; width: 22px; height: 22px; border-radius: 50%; background: #16151B; color: #fff; text-align: center; font-size: 15px; line-height: 21px; }
    .note { padding: 6px 8px; }
    [hidden] { display: none; }
    .dark { background: #26272B; color: #fff; } .dark .close { background: #fff; color: #16151B; }`;

  let on = true, editor = null, watcher = null, timer = 0, turn = 0, shown = "", closed = false, noteTimer = 0;
  let host, bar, row, note;

  const ask = async msg => {
    const r = await chrome.runtime.sendMessage(msg);
    if (!r || r.error) throw new Error(r?.error || "Không có trả lời");
    return r.value;
  };
  const alive = () => !!chrome.runtime?.id;  // extension vừa cập nhật thì bản đang chạy trong trang mất liên lạc

  // ---------- Theo dõi ô đang gõ ----------

  const textOf = el => el.innerText.replace(/[\u200b\ufeff]/g, "").trim();
  const isPost = el => ["aria-label", "aria-placeholder", "placeholder"].some(a => POST.test(el.getAttribute(a) || ""));

  function attach(el) {
    if (el === editor) return;
    detach();
    if (!on || isPost(el)) return;
    editor = el;
    closed = false;
    shown = textOf(el);  // chữ có sẵn từ trước thì chờ người dùng gõ tiếp
    // Trình soạn thảo của Facebook tự vẽ lại nội dung, nhiều lúc không phát sự kiện input
    watcher = new MutationObserver(changed);
    watcher.observe(el, { childList: true, characterData: true, subtree: true });
  }

  function detach() {
    watcher?.disconnect();
    clearTimeout(timer);
    turn++;
    editor = watcher = null;
    hide();
  }

  function changed() {
    clearTimeout(timer);
    if (!textOf(editor)) { closed = false; shown = ""; turn++; return hide(); }  // vừa gửi hoặc xoá hết
    timer = setTimeout(update, WAIT);
  }

  async function update() {
    if (!alive()) return detach();
    const text = textOf(editor), mine = ++turn;
    if (text === shown || closed) return;
    shown = text;
    try {
      const memes = await ask({ do: "find", text: text.slice(-300) });
      if (mine === turn && editor) memes.length ? show(memes) : hide();
    } catch (e) { hide(); }
  }

  document.addEventListener("focusin", e => {
    const el = e.target.closest?.(EDITOR);
    if (el) attach(el);
    else if (e.target !== host) detach();
  }, true);
  document.addEventListener("focusout", () => setTimeout(() => {
    if (editor && document.hasFocus() && !editor.contains(document.activeElement) && document.activeElement !== host) detach();
  }, 150), true);

  // ---------- Dải meme ----------

  function build() {
    host = document.createElement("div");
    const root = host.attachShadow({ mode: "closed" });
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(CSS);
    root.adoptedStyleSheets = [sheet];
    bar = document.createElement("div");
    bar.className = "bar";
    bar.popover = "manual";  // nằm trên mọi hộp thoại của trang
    row = document.createElement("div");
    row.className = "row";
    note = document.createElement("div");
    note.className = "note";
    note.setAttribute("role", "status");
    const close = document.createElement("button");
    close.className = "close";
    close.textContent = "×";
    close.setAttribute("aria-label", "Ẩn gợi ý meme");
    close.addEventListener("click", () => { closed = true; hide(); });
    bar.append(row, note, close);
    root.append(bar);
    // Không cướp con trỏ khỏi ô đang gõ, và không để trang tưởng là bấm ra ngoài hộp thoại
    bar.addEventListener("mousedown", e => e.preventDefault());
    for (const type of ["pointerdown", "mousedown", "pointerup", "mouseup", "click", "keydown"]) host.addEventListener(type, e => e.stopPropagation());
    row.addEventListener("wheel", e => {  // lăn chuột dọc để xem thêm meme
      if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) { row.scrollLeft += e.deltaY; e.preventDefault(); }
    }, { passive: false });
    window.addEventListener("resize", place);
    document.addEventListener("scroll", place, { capture: true, passive: true });
    new ResizeObserver(place).observe(bar);
  }

  function open() {
    if (!host) build();
    if (!host.isConnected) document.documentElement.append(host);
    const root = document.documentElement;
    bar.classList.toggle("dark", root.classList.contains("__fb-dark-mode") || getComputedStyle(root).colorScheme === "dark");
    if (!bar.matches(":popover-open")) bar.showPopover();
    place();
  }

  function hide() {
    clearTimeout(noteTimer);
    if (bar?.matches(":popover-open")) bar.hidePopover();
  }

  function place() {
    if (!editor || !bar.matches(":popover-open")) return;
    const box = editor.getBoundingClientRect();
    if (!editor.isConnected || !box.width || box.bottom < 0 || box.top > innerHeight) return hide();
    const width = Math.min(Math.max(box.width + 40, 300), 560, innerWidth - 2 * GAP);
    bar.style.maxWidth = `${width}px`;
    const { offsetHeight: h, offsetWidth: w } = bar;
    const above = box.top - h - GAP - 6;
    bar.style.left = `${Math.max(GAP, Math.min(box.left - 12, innerWidth - w - GAP))}px`;
    bar.style.top = `${above >= GAP ? above : box.bottom + GAP + 6}px`;
  }

  function show(memes) {
    if (!host) build();
    clearTimeout(noteTimer);
    note.hidden = true;
    row.hidden = false;
    // Giữ lại ô đã vẽ: gõ thêm một chữ mà vẫn ra ảnh cũ thì không nháy
    const old = new Map([...row.children].map(t => [t.dataset.id, t]));
    row.replaceChildren(...memes.map(m => old.get(String(m.id)) || tile(m)));
    row.scrollLeft = 0;
    open();
  }

  function say(text) {
    if (!host) build();
    row.hidden = true;
    note.hidden = false;
    note.textContent = text;
    open();
    clearTimeout(noteTimer);
    noteTimer = setTimeout(hide, 6000);
  }

  const toBlob = ({ base64, type }) => new Blob([Uint8Array.from(atob(base64), c => c.charCodeAt(0))], { type });
  const extOf = url => url.split(".").pop().toLowerCase();

  function tile(m) {
    const b = document.createElement("button");
    b.className = "tile";
    b.dataset.id = m.id;
    b.title = m.title || "";
    b.setAttribute("aria-label", `Đính meme: ${m.title || ""}`);
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = TILE * 2;
    b.append(canvas);
    const kind = m.duration ? "Video" : extOf(m.url) === "gif" ? "GIF" : "";
    if (kind) {
      const label = document.createElement("span");
      label.className = "kind";
      label.textContent = kind;
      b.append(label);
    }
    b.addEventListener("click", () => pick(m, b));
    draw(m, canvas).catch(() => b.remove());
    return b;
  }

  // Vẽ lên canvas thay vì dùng <img>: CSP của Facebook không cho tải ảnh từ tên miền khác
  async function draw(m, canvas) {
    const data = await ask({ do: "thumb", url: m.thumb }).catch(e => { if (m.duration) throw e; return ask({ do: "thumb", url: m.url }); });
    const img = await createImageBitmap(toBlob(data));
    const side = canvas.width, k = Math.max(side / img.width, side / img.height);
    canvas.getContext("2d").drawImage(img, (side - img.width * k) / 2, (side - img.height * k) / 3, img.width * k, img.height * k);
    img.close();
  }

  // ---------- Đính vào ô đang gõ ----------

  async function toPng(blob) {
    const img = await createImageBitmap(blob), c = new OffscreenCanvas(img.width, img.height);
    c.getContext("2d").drawImage(img, 0, 0);
    img.close();
    return c.convertToBlob({ type: "image/png" });
  }

  async function pick(m, button) {
    if (row.querySelector(".busy")) return;
    const target = editor;
    button.classList.add("busy");
    try {
      let blob = toBlob(await ask({ do: "file", url: m.url })), ext = extOf(m.url);
      if (ext === "webp") { blob = await toPng(blob); ext = "png"; }
      if (!target?.isConnected || target !== editor) return;
      const data = new DataTransfer();
      data.items.add(new File([blob], `meme-${m.id}.${ext}`, { type: blob.type }));
      target.focus();
      // Giống hệt lúc người dùng tự dán ảnh. Trang nhận file thì nó chặn hành động mặc định.
      const taken = !target.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true, composed: true }));
      if (taken) { closed = true; hide(); }  // tin này có meme rồi, gửi xong thì gợi ý lại
      else await copyInstead(m, blob, ext);
      ask({ do: "used", id: m.id }).catch(() => {});
    } catch (e) {
      say("Không đính được meme này, bạn thử lại nhé");
    } finally { button.classList.remove("busy"); }
  }

  async function copyInstead(m, blob, ext) {
    const key = /mac/i.test(navigator.platform) ? "⌘V" : "Ctrl+V";
    if (ext === "gif" || m.duration) {
      await navigator.clipboard.writeText(`https://findthatmeme.vercel.app/m/${m.id}`);
      return say(`Ô này không nhận file. Đã copy link, bấm ${key} để dán`);
    }
    await navigator.clipboard.write([new ClipboardItem({ "image/png": ext === "png" ? blob : await toPng(blob) })]);
    say(`Đã copy ảnh, bấm ${key} để dán`);
  }

  // ---------- Bật tắt ----------

  const start = () => { const el = document.activeElement?.closest?.(EDITOR); if (el) attach(el); };
  chrome.storage.local.get({ on: true }).then(v => { on = v.on; on ? start() : detach(); });
  chrome.storage.onChanged.addListener(c => { if (c.on) { on = c.on.newValue; on ? start() : detach(); } });
})();
