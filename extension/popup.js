const box = document.getElementById("on");
chrome.storage.local.get({ on: true }).then(({ on }) => { box.checked = on; });
box.addEventListener("change", () => chrome.storage.local.set({ on: box.checked }));
