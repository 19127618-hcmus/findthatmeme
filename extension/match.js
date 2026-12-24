// Dò meme hợp với câu đang gõ, chạy hoàn toàn trên máy. Dữ liệu từ /suggest.json (app/suggest.py).
// normalize và fold phải cho ra cùng kết quả với words() và fold() trong app/db.py.

const TONES = new Map();
for (const [v, w, marks] of [["o", "a", "àáảãạ"], ["o", "e", "èéẻẽẹ"], ["u", "y", "ỳýỷỹỵ"]])
  [...{ o: "òóỏõọ", u: "ùúủũụ" }[v]].forEach((u, i) => TONES.set(u + w, v + [...marks][i]));
const TONE_RE = new RegExp([...TONES.keys()].join("|"), "g");
// Cách viết tắt hay gặp khi chat
const SHORT = { k: "không", ko: "không", hok: "không", hong: "không", hông: "không", khum: "không", dc: "được", đc: "được", j: "gì", z: "vậy", zậy: "vậy",
  ng: "người", ny: "người yêu", nyc: "người yêu cũ", bt: "biết", vs: "với", r: "rồi", ntn: "như thế nào", mk: "mình", cx: "cũng", trc: "trước" };

export const normalize = s => (s.normalize("NFC").toLowerCase().replace(TONE_RE, m => TONES.get(m)).match(/[\p{L}\p{N}]+/gu) || []);
export const fold = s => s.replace(/đ/g, "d").normalize("NFD").replace(/\p{M}/gu, "");

function messageWords(text) {
  const out = [];
  for (let w of normalize(text)) {
    w = w.replace(/(\p{L})\1{2,}/gu, "$1").replace(/^((?:ha|hi|he|hu|hô|kk))\1+.*$/u, "$1$1");  // "buồnnnn", "hahahaha"
    out.push(...(SHORT[w] || w).split(" "));
  }
  return out;
}

const LAST_WORDS = 24;     // tin dài thì chỉ xét phần vừa gõ
const MEANING = 0.8;       // ảnh cùng nhóm nghĩa so với ảnh có đúng từ khóa đó
const SUBJECT = 0.35;      // "con mèo đang khóc": "khóc" mới là ý chính
const OLD = 0.6;           // ý ở đầu câu còn chừng này so với ý vừa gõ
const UNTONED = 0.8;       // gõ không dấu, dễ đoán nhầm hơn
const MIN = 0.45, CUT = 0.4;

export class Matcher {
  constructor(data) {
    this.memes = data.memes;
    this.groups = data.groups;
    this.subjects = new Set(data.subjects);
    this.skip = new Set(data.skip);
    this.terms = new Map(Object.entries(data.terms));
    // Cụm có trong bảng nghĩa mà không ảnh nào gắn thì vẫn chiếm chỗ, để "buồn cười" không khớp tag "buồn"
    this.tags = new Map([...Object.keys(data.terms).map(t => [t, []]), ...Object.entries(data.tags)]);
    this.foldedTerms = this.#folded(this.terms, (a, b) => [...new Set([...a, ...b])]);
    this.foldedTags = this.#folded(this.tags, (a, b) => [...a, ...b]);
    this.maxWords = Math.max(...[...this.tags.keys()].map(t => t.split(" ").length));
  }

  #folded(map, merge) {
    const skip = new Set([...this.skip].map(fold)), out = new Map();
    for (const [term, value] of map) {
      const key = fold(term);
      if (!skip.has(key)) out.set(key, out.has(key) ? merge(out.get(key), value) : value);
    }
    return out;
  }

  // Tách theo cụm dài nhất trước: [{at, size, value}]
  #split(words, map) {
    const out = [];
    for (let i = 0; i < words.length;) {
      let size = Math.min(this.maxWords, words.length - i);
      for (; size; size--) {
        const key = words.slice(i, i + size).join(" ");
        if (map.has(key) && !(size === 1 && this.skip.has(key))) {
          out.push({ at: i, size, value: map.get(key) });
          break;
        }
      }
      i += size || 1;
    }
    return out;
  }

  find(text, limit = 12) {
    const words = messageWords(text).slice(-LAST_WORDS);
    if (!words.length) return [];
    const plain = words.every(w => fold(w) === w);
    const scores = new Map();
    // Mỗi ý chỉ tính một lần cho mỗi ảnh: khớp từ khóa hay khớp nghĩa, lấy cái cao hơn
    const add = (unit, pairs, factor) => {
      const recent = OLD + (1 - OLD) * (unit.at + unit.size) / words.length;
      const k = factor * recent * (1 + 0.2 * (Math.min(unit.size, 4) - 1)) * (plain ? UNTONED * (unit.size === 1 ? 0.7 : 1) : 1) / 100;
      for (let i = 0; i < pairs.length; i += 2) {
        let ideas = scores.get(pairs[i]);
        if (!ideas) scores.set(pairs[i], ideas = new Map());
        ideas.set(unit.at, Math.max(ideas.get(unit.at) || 0, k * pairs[i + 1]));
      }
    };
    const isSubject = groups => groups?.length && groups.every(g => this.subjects.has(g));
    const terms = plain ? this.foldedTerms : this.terms;
    for (const unit of this.#split(words, plain ? this.foldedTags : this.tags))
      add(unit, unit.value, isSubject(terms.get(words.slice(unit.at, unit.at + unit.size).join(" "))) ? SUBJECT : 1);
    for (const unit of this.#split(words, terms))
      for (const g of unit.value) add(unit, this.groups[g], this.subjects.has(g) ? SUBJECT : MEANING);

    const ranked = [...scores].map(([i, ideas]) => [i, [...ideas.values()].reduce((a, b) => a + b, 0)]).sort((a, b) => b[1] - a[1] || a[0] - b[0]);
    // Chỉ nhắc tới con vật thì vẫn gợi ý, nhưng một từ khớp mờ nhạt khác thì thôi
    const best = ranked[0]?.[1] || 0, floor = best >= MIN ? MIN * 0.7 : SUBJECT * 0.45;
    return ranked.filter(([, s]) => s >= Math.max(floor, best * CUT)).slice(0, limit).map(([i]) => this.memes[i]);
  }
}
