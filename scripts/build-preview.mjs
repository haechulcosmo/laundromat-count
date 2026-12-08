import { mkdir, readFile, writeFile } from "node:fs/promises";

// Test hosting is public. Never copy production row data or connect production APIs.
const now = "2026-11";
const groups = [
  ["2025-11", "더런드리", "신규오픈"],
  [now, "더런드리", "신규오픈"],
  [now, "버블맨24", "기존/양도매장"],
  [now, "호텔런드리", "기존/양도매장"],
  [now, "개인", "기존/양도매장"],
  [now, "개인", "사용자검토필요"],
];
const data = {
  auditedFrom: "2025-11", completedThrough: now, updatedAt: now + "-30",
  records: groups.map(([month, brand, judgment], i) => ({
    id: i + 1, month, date: month + "-15T00:00:00", brand, judgment,
    name: "테스트 매장 " + (i + 1), address: "", phone: "", source: "예시 데이터",
  })),
};
const source = await readFile(new URL("../index.html", import.meta.url), "utf8");
const marker = /const APP_DATA = .*?;const MANUAL_REASON_MARKERS/s;
if (!marker.test(source)) throw new Error("APP_DATA marker missing");
const html = source.replace(marker, () => `const APP_DATA = ${JSON.stringify(data)};const MANUAL_REASON_MARKERS`)
  .replace("</title>", " · 테스트</title>")
  .replace("await loadLatestAppData();", "/* 테스트에서는 운영 데이터를 불러오지 않습니다. */")
  .replace('script.src = "./cloud.js";', "return; // 테스트에서는 갱신 요청을 보내지 않습니다.");
const folder = new URL("../firebase-preview/", import.meta.url);
await mkdir(folder, { recursive: true });
await writeFile(new URL("index.html", folder), html);
