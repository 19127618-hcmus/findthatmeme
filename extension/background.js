// Tìm meme qua API chung với web và tải ảnh cho content.js. Chỉ nhận phần chữ sau /meme, chữ khác người dùng gõ không tới đây.
import { SITE } from "./config.js";

const LIMIT = 20;
const FRESH = 10 * 60 * 1000, KEEP = 100;  // gõ lại câu vừa tìm thì khỏi gọi API
const cache = new Map();                    // câu tìm -> { at, memes, partial }

const absolute = url => new URL(url, SITE).href;

// credentials: "omit" để luôn chỉ ra ảnh công khai, kể cả khi đang đăng nhập admin trên web
async function get(path, what) {
  const r = await fetch(absolute(path), { credentials: "omit" });
  if (!r.ok) throw new Error(`${what} lỗi ${r.status}`);
  return r;
}

// Giống web: lượt đầu trả ngay ảnh khớp chữ, partial = còn phải gọi lại với full để máy chủ chạy model tìm ảnh gần nghĩa
async function find({ q, full }) {
  const hit = cache.get(q);
  if (hit && Date.now() - hit.at < FRESH && !(full && hit.partial)) return hit;
  let memes, partial = false;
  if (q) {
    const r = await get("/api/memes?" + new URLSearchParams({ q, limit: LIMIT, ...(full && { full: 1 }) }), "Tìm meme");
    memes = await r.json();
    partial = !full && r.headers.has("X-Partial");
  } else memes = (await (await get("/first.json", "Tải meme")).json()).memes.slice(0, LIMIT);  // chưa gõ gì: ảnh hay dùng, CDN giữ sẵn
  const found = { at: Date.now(), partial, memes: memes.map(({ id, url, thumb, title, duration }) => ({ id, url, thumb, title, duration })) };
  cache.delete(q);
  cache.set(q, found);
  if (cache.size > KEEP) cache.delete(cache.keys().next().value);
  return found;
}

async function file({ url }) {
  const blob = await (await get(url, "Tải ảnh")).blob(), bytes = new Uint8Array(await blob.arrayBuffer());
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return { type: blob.type, base64: btoa(s) };
}

const HANDLERS = {
  find,
  file,
  // Đếm lượt dùng như nút copy trên web, để ảnh hay dùng lên đầu trang chủ. Chỉ gửi số của ảnh.
  used: async ({ id }) => { await fetch(`${SITE}/api/memes/${Number(id)}/use`, { method: "POST" }); },
};

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  const run = sender.id === chrome.runtime.id && Object.hasOwn(HANDLERS, msg.do) && HANDLERS[msg.do];
  if (!run) return;
  Promise.resolve(run(msg)).then(value => reply({ value }), e => reply({ error: e.message }));
  return true;
});

// Dọn danh sách từ khóa và ảnh mà bản 1.0 lưu trên máy
chrome.runtime.onInstalled.addListener(() => { chrome.storage.local.remove("index"); caches.delete("thumbs-v1"); });
