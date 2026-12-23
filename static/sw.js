// Chỉ dùng khi web được mở từ icon trên màn hình chính (đăng ký ở cuối index.html).
// Hiện ngay bản đã lưu trên máy rồi tải bản mới phía sau cho lần mở kế tiếp. Chỉ lưu hai thứ công khai này, không bao giờ lưu /api/*.
// Đổi số của CACHE thì mọi app đã lưu tự tải lại một lần sang bản mới: chỉ dùng khi bản cũ không tự cập nhật được (vd chưa có nút "Cập nhật").
const CACHE = "shell-2", PATHS = ["/", "/first.json"];

async function update(path) {
  const res = await fetch(path, { cache: "no-cache" });
  if (res.ok && !res.redirected) await (await caches.open(CACHE)).put(path, res.clone());
  return res;
}

self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(Promise.all(PATHS.map(update))); });
self.addEventListener("activate", e => e.waitUntil((async () => {
  const old = (await caches.keys()).filter(k => k !== CACHE);
  for (const k of old) await caches.delete(k);
  await clients.claim();
  // Không chờ navigate: trang mới lại phải chờ service worker này kích hoạt xong
  if (old.length) for (const c of await clients.matchAll({ type: "window" })) c.navigate(c.url).catch(() => {});
})()));
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || !PATHS.includes(u.pathname)) return;
  const fresh = update(u.pathname);
  e.waitUntil(fresh.catch(() => {}));
  e.respondWith(caches.match(u.pathname, { cacheName: CACHE }).then(hit => hit || fresh));
});
