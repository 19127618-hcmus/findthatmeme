// Giữ danh sách từ khóa, dò meme và tải ảnh cho content.js. Chữ người dùng gõ chỉ đi từ trang tới đây, không gửi ra ngoài máy.
import { SITE } from "./config.js";
import { Matcher } from "./match.js";

const FRESH = 30 * 60 * 1000;   // danh sách cũ hơn chừng này thì tải lại phía sau, vẫn dùng bản cũ trong lúc chờ
const RETRY = 60 * 1000;
const THUMBS = "thumbs-v1";
let matcher, savedAt = 0, triedAt = 0, loading, refreshing;

function use(data, at) { matcher = new Matcher(data); savedAt = at; }

async function refresh() {
  triedAt = Date.now();
  const r = await fetch(`${SITE}/suggest.json`, { credentials: "omit" });
  if (!r.ok) throw new Error(`suggest.json: ${r.status}`);
  const data = await r.json();
  use(data, Date.now());
  await chrome.storage.local.set({ index: { data, at: savedAt } });
  const keep = new Set(data.memes.map(m => absolute(m.thumb))), cache = await caches.open(THUMBS);
  for (const req of await cache.keys()) if (!keep.has(req.url)) await cache.delete(req);  // ảnh đã bị xoá khỏi kho
}

async function ready() {
  loading ??= chrome.storage.local.get("index").then(({ index }) => { if (index) use(index.data, index.at); });
  await loading;
  if (Date.now() - savedAt > FRESH && Date.now() - triedAt > RETRY)
    refreshing = refresh().catch(e => console.warn("Không tải được danh sách meme:", e.message));
  if (!matcher) await refreshing;
  return matcher;
}

const absolute = url => new URL(url, SITE).href;

async function toBase64(blob) {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return { type: blob.type, base64: btoa(s) };
}

async function download(url, cached) {
  url = absolute(url);
  const cache = cached && await caches.open(THUMBS);
  let r = cache && await cache.match(url);
  if (!r) {
    r = await fetch(url, { credentials: "omit" });
    if (!r.ok) throw new Error(`Tải ảnh lỗi ${r.status}`);
    if (cache) await cache.put(url, r.clone());
  }
  return toBase64(await r.blob());
}

const HANDLERS = {
  find: async ({ text }) => (await ready())?.find(text) || [],
  thumb: ({ url }) => download(url, true),
  file: ({ url }) => download(url, false),
  // Đếm lượt dùng như nút copy trên web, để ảnh hay dùng lên đầu trang chủ. Chỉ gửi số của ảnh.
  used: async ({ id }) => { await fetch(`${SITE}/api/memes/${Number(id)}/use`, { method: "POST" }); },
};

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  const run = sender.id === chrome.runtime.id && Object.hasOwn(HANDLERS, msg.do) && HANDLERS[msg.do];
  if (!run) return;
  Promise.resolve(run(msg)).then(value => reply({ value }), e => reply({ error: e.message }));
  return true;
});

// Vừa cài hoặc cập nhật thì lấy danh sách mới ngay, không chờ bản cũ hết hạn
chrome.runtime.onInstalled.addListener(() => { savedAt = 0; ready().then(() => refreshing ?? refresh()).catch(() => {}); });
