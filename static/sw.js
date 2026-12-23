// Chỉ dùng khi web được mở từ icon trên màn hình chính (đăng ký ở cuối index.html).
// Hiện ngay bản đã lưu trên máy rồi tải bản mới phía sau cho lần mở kế tiếp. Chỉ lưu hai thứ công khai này, không bao giờ lưu /api/*.
const CACHE = "shell-1", PATHS = ["/", "/first.json"];

async function update(path) {
  const res = await fetch(path, { cache: "no-cache" });
  if (res.ok && !res.redirected) await (await caches.open(CACHE)).put(path, res.clone());
  return res;
}

self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(Promise.all(PATHS.map(update))); });
self.addEventListener("activate", e => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k !== CACHE) await caches.delete(k);
  await clients.claim();
})()));
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || !PATHS.includes(u.pathname)) return;
  const fresh = update(u.pathname);
  e.waitUntil(fresh.catch(() => {}));
  e.respondWith(caches.match(u.pathname, { cacheName: CACHE }).then(hit => hit || fresh));
});
