// Gõ "/meme mèo khóc" trong ô bình luận / tin nhắn thì hiện dải meme phía trên, chọn một ảnh thì đính file vào ô đó. Không bao giờ tự gửi.
// Chỉ phần chữ sau /meme được gửi đi tìm; chữ khác trong ô không rời khỏi trang.
(() => {
  const EDITOR = '[contenteditable="true"][role="textbox"]';
  // Ô viết bài đăng cũng là loại ô này nhưng không phải bình luận hay tin nhắn
  const POST = /on your mind|đang nghĩ gì|write something|viết gì đó|create a (public )?post|tạo bài viết|say something about|hãy nói gì đó/i;
  // Bộ gõ Telex biến "meme" thành "mêm". Câu tìm nằm từ /meme tới con trỏ, không có dấu / bên trong
  const COMMAND = /(?:^|\s)\/(?:meme|mêm|mêmê|mêmme)(?:\s+([^/\n]{0,80}))?$/i;
  const WAIT = 300;         // ngừng gõ chừng này mới gọi API
  const WAIT_FULL = 500;    // chờ thêm chừng này mới nhờ máy chủ chạy model, để không chạy cho câu đang gõ dở
  const TILE = 84, GAP = 8;

  const CSS = `
    :host { all: initial; }
    .bar { position: fixed; inset: auto; margin: 0; padding: 6px; border: 0; box-sizing: border-box; border-radius: 14px; overflow: visible;
      background: #fff; box-shadow: 0 2px 16px rgba(0,0,0,.22); font: 13px/1.4 system-ui, sans-serif; color: #16151B; }
    .row { position: relative; display: flex; gap: 6px; overflow-x: auto; overscroll-behavior: contain; scrollbar-width: none; border-radius: 10px; }
    button { all: unset; box-sizing: border-box; cursor: pointer; }
    .tile { position: relative; flex: none; width: ${TILE}px; height: ${TILE}px; border-radius: 10px; overflow: hidden; background: rgba(125,125,135,.16); }
    .tile canvas { width: 100%; height: 100%; display: block; }
    .tile.on, .close:focus-visible { outline: 3px solid #6A57F2; outline-offset: -3px; }
    .hint { padding: 5px 4px 0; font-size: 11.5px; opacity: .65; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .row.old, .tile.busy canvas { opacity: .35; }
    .kind { position: absolute; left: 5px; bottom: 5px; padding: 1px 5px; border-radius: 5px; background: rgba(0,0,0,.65); color: #fff; font-size: 10px; font-weight: 600; }
    .close { position: absolute; top: -9px; right: -7px; width: 22px; height: 22px; border-radius: 50%; background: #16151B; color: #fff; text-align: center; font-size: 15px; line-height: 21px; }
    .note { padding: 6px 8px; }
    [hidden] { display: none; }
    .dark { background: #26272B; color: #fff; } .dark .close { background: #fff; color: #16151B; }`;

  // query: câu đang tìm, null = không ở trong lệnh /meme · closed: người dùng đã tắt dải cho lệnh này · moved: đã tự chọn ảnh, đừng xáo lại
  let on = true, editor = null, watcher = null, timer = 0, tick = 0, turn = 0, query = null, closed = false, moved = false, noteTimer = 0;
  let host, bar, row, note, hint;

  const ask = async msg => {
    const r = await chrome.runtime.sendMessage(msg);
    if (!r || r.error) throw new Error(r?.error || "Không có trả lời");
    return r.value;
  };
  const alive = () => !!chrome.runtime?.id;  // extension vừa cập nhật thì bản đang chạy trong trang mất liên lạc

  // ---------- Theo dõi ô đang gõ ----------

  const isPost = el => ["aria-label", "aria-placeholder", "placeholder"].some(a => POST.test(el.getAttribute(a) || ""));

  function attach(el) {
    if (el === editor) return;
    detach();
    if (!on || isPost(el)) return;
    editor = el;
    // Trình soạn thảo của Facebook tự vẽ lại nội dung, nhiều lúc không phát sự kiện input
    watcher = new MutationObserver(changed);
    watcher.observe(el, { childList: true, characterData: true, subtree: true });
    changed();
  }

  function detach() {
    watcher?.disconnect();
    editor = watcher = null;
    reset();
    hide();
  }

  function reset() {
    clearTimeout(timer);
    turn++;
    query = null;
    closed = moved = false;
  }

  // Lệnh /meme ngay trước con trỏ: { q, node, start, end }, không có thì null
  function command() {
    const sel = getSelection();
    if (!editor || !sel.isCollapsed || !editor.contains(sel.anchorNode)) return null;
    let node = sel.anchorNode, end = sel.anchorOffset;
    if (node.nodeType !== Node.TEXT_NODE) {  // con trỏ đứng sau một thẻ thì lấy đoạn chữ cuối của thẻ đó
      node = node.childNodes[end - 1];
      while (node?.lastChild) node = node.lastChild;
      if (node?.nodeType !== Node.TEXT_NODE) return null;
      end = node.length;
    }
    const text = node.data.slice(0, end), found = COMMAND.exec(text.normalize("NFC"));
    return found && { q: (found[1] || "").trim().replace(/\s+/g, " ").toLowerCase(), node, start: text.lastIndexOf("/"), end };
  }

  function changed() { tick ||= setTimeout(update, 0); }

  function update() {
    clearTimeout(tick);
    tick = 0;
    if (!editor) return;
    if (!alive()) return detach();
    const q = command()?.q ?? null;
    if (q === null) { if (query !== null) { reset(); hide(); } return; }
    if (closed || q === query) return;
    query = q;
    moved = false;
    clearTimeout(timer);
    turn++;
    if (!bar?.matches(":popover-open")) say("Đang tìm meme…", true);
    row.classList.add("old");  // ảnh của câu trước: còn hiện cho đỡ nháy nhưng Enter chưa chọn được
    timer = setTimeout(search, q ? WAIT : 0, q, turn);
  }

  async function search(q, mine) {
    const current = () => mine === turn && editor && !closed;
    try {
      const first = await ask({ do: "find", q });
      if (!current()) return;
      if (first.memes.length) show(first.memes);
      if (first.partial) {
        await new Promise(r => setTimeout(r, WAIT_FULL));
        if (!current()) return;
        const { memes } = await ask({ do: "find", q, full: true }).catch(e => { if (first.memes.length) return first; throw e; });
        if (!current() || moved) return;
        if (memes.length) return show(memes);
      }
      if (!first.memes.length) say("Không có meme nào khớp, thử từ khác nhé", true);
    } catch (e) { if (current()) say("Không tìm được meme, bạn thử lại sau nhé", true); }
  }

  document.addEventListener("selectionchange", () => { if (editor) changed(); });

  // Bắt phím trước trang: đang ở lệnh /meme thì Enter là chọn ảnh, không được để trang gửi luôn chữ "/meme ..."
  window.addEventListener("keydown", e => {
    if (!editor || e.isComposing || !editor.contains(e.target)) return;
    if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
    if (!["Enter", "Escape", "ArrowLeft", "ArrowRight"].includes(e.key)) return;
    update();  // chữ vừa gõ có thể chưa kịp xử lý
    if (query === null || closed || !bar.matches(":popover-open")) return;
    const ready = !row.hidden && !row.classList.contains("old");
    if (e.key.startsWith("Arrow")) {
      if (!ready) return;
      move(e.key === "ArrowRight" ? 1 : -1);
    } else if (e.key === "Escape") dismiss();
    else if (ready) row.querySelector(".on")?.click();
    e.preventDefault();
    e.stopImmediatePropagation();
  }, true);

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
    close.setAttribute("aria-label", "Đóng tìm meme");
    close.addEventListener("click", dismiss);
    hint = document.createElement("div");
    hint.className = "hint";
    bar.append(row, note, hint, close);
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

  function dismiss() { closed = true; clearTimeout(timer); turn++; hide(); }

  function select(t) {
    row.querySelector(".on")?.classList.remove("on");
    if (!t) return;
    t.classList.add("on");
    if (t.offsetLeft < row.scrollLeft) row.scrollLeft = t.offsetLeft;
    else if (t.offsetLeft + TILE > row.scrollLeft + row.clientWidth) row.scrollLeft = t.offsetLeft + TILE - row.clientWidth;
  }

  function move(step) {
    moved = true;
    const tiles = [...row.children], at = tiles.indexOf(row.querySelector(".on"));
    select(tiles[(at + step + tiles.length) % tiles.length]);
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
    row.hidden = hint.hidden = false;
    row.classList.remove("old");
    hint.textContent = query ? "← → chọn · Enter đính · Esc đóng" : "Gõ tiếp để tìm, vd: /meme mèo khóc";
    // Giữ lại ô đã vẽ: gõ thêm một chữ mà vẫn ra ảnh cũ thì không nháy
    const old = new Map([...row.children].map(t => [t.dataset.id, t]));
    row.replaceChildren(...memes.map(m => old.get(String(m.id)) || tile(m)));
    select(row.firstChild);
    open();
    row.scrollLeft = 0;
  }

  function say(text, stay) {
    if (!host) build();
    row.hidden = hint.hidden = true;
    note.hidden = false;
    note.textContent = text;
    open();
    clearTimeout(noteTimer);
    if (!stay) noteTimer = setTimeout(hide, 6000);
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
    b.addEventListener("mousemove", () => { if (!b.classList.contains("on")) { moved = true; select(b); } });
    draw(m, canvas).catch(() => { if (b.classList.contains("on") && row.children.length > 1) move(1); b.remove(); });
    return b;
  }

  // Vẽ lên canvas thay vì dùng <img>: CSP của Facebook không cho tải ảnh từ tên miền khác
  async function draw(m, canvas) {
    const thumb = extOf(m.url) === "gif" ? m.thumb.replace(/\.webp$/, ".still.webp") : m.thumb;  // giống gridSrc trên web
    const data = await ask({ do: "file", url: thumb }).catch(e => { if (m.duration) throw e; return ask({ do: "file", url: m.url }); });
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

  // Xoá chữ "/meme ..." như lúc người dùng bôi đen rồi bấm xoá. Phải báo beforeinput trước: execCommand không phát sự kiện này,
  // nên trong ô chỉ có mỗi lệnh thì trình soạn thảo (Lexical) tưởng nội dung bị phá và khôi phục lại chữ.
  async function eraseCommand(target) {
    const settle = () => new Promise(r => setTimeout(r, 20));  // trình soạn thảo đọc vùng chọn và vẽ lại sau một nhịp
    const erasers = [
      () => target.dispatchEvent(new InputEvent("beforeinput", { inputType: "deleteContentBackward", bubbles: true, cancelable: true, composed: true })),
      () => document.execCommand("delete"),
    ];
    for (const erase of erasers) {
      const found = command();
      if (!found) return;
      getSelection().setBaseAndExtent(found.node, found.start, found.node, found.end);
      await settle();
      erase();
      await settle();
      if (!getSelection().isCollapsed) getSelection().collapseToEnd();  // chưa xoá được thì trả con trỏ về cuối để thử cách sau
    }
  }

  async function pick(m, button) {
    if (row.querySelector(".busy") || row.classList.contains("old")) return;
    const target = editor;
    button.classList.add("busy");
    try {
      let blob = toBlob(await ask({ do: "file", url: m.url })), ext = extOf(m.url);
      if (ext === "webp") { blob = await toPng(blob); ext = "png"; }
      if (!target?.isConnected || target !== editor) return;
      const data = new DataTransfer();
      data.items.add(new File([blob], `meme-${m.id}.${ext}`, { type: blob.type }));
      target.focus();
      dismiss();
      await eraseCommand(target);
      update();
      // Giống hệt lúc người dùng tự dán ảnh. Trang nhận file thì nó chặn hành động mặc định.
      const taken = !target.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true, composed: true }));
      if (!taken) await copyInstead(m, blob, ext);
      ask({ do: "used", id: m.id }).catch(() => {});
    } catch (e) {
      say("Không đính được meme này, bạn thử lại nhé", query !== null);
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
